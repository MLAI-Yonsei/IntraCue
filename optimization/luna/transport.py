import asyncio
import json
import os
from pathlib import Path
import shutil
import tempfile
from time import monotonic

from intracue.memory import require, sha
from ..state import save
from .workspace import SKILL, MOUNT

MODEL = "gpt-6-luna"
URL = "https://api.openai.com/v1/responses"
LIMIT = 60
TIMEOUT = 2700
CLI_HOME = "/agent-home/codex"


def payload(body):
    require(body.get("model")==MODEL, "Unexpected editor model")
    options = dict(body,store=False,reasoning=dict(body.get("reasoning") or {},effort="high"))
    if "tools" in options:
        options["tools"] = [t for t in options["tools"] if t.get("type") in ("function","custom")]
    return options


class Budget:
    def __init__(self,limit):
        require(type(limit) is int and 0 < limit <= 1500,"Invalid total request limit")
        self.limit = limit
        self.counts = {}
        self.total = 0

    def take(self,step,role):
        k = (step,role)
        n = self.counts.get(k,0)
        require(n<LIMIT and self.total<self.limit,"Request budget exhausted")
        self.counts[k] = n+1
        self.total += 1
        return self.total


def verify_model(data):
    name = data.get("model")
    require(not name or name==MODEL or name.startswith(MODEL+"-"),"Unexpected response model")
    return data.get("usage") or {}


class Gateway:
    def __init__(self,client,key,budget,role,step,folder):
        self.client,self.key,self.budget = client,key,budget
        self.role,self.step,self.folder = role,step,folder
        self.failed = False
        self.completed = 0
        self.tasks = set()

    async def accept(self,reader,writer):
        task = asyncio.current_task()
        self.tasks.add(task)
        record = dict(role=self.role,step=self.step,model=MODEL,effort="high",
                      status=0,completed=False)
        start = monotonic()
        sent = False
        try:
            block = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"),30)
            line,*headers = block.decode("ascii").split("\r\n")
            require(line.split()[:2]==["POST","/v1/responses"], "Unexpected request")
            sizes = [int(h.split(":",1)[1]) for h in headers if h.lower().startswith("content-length:")]
            require(len(sizes)==1 and 0<sizes[0]<=8_000_000,"Incorrect request length")
            body = payload(json.loads(await asyncio.wait_for(reader.readexactly(sizes[0]),60)))
            limit = body.get("max_output_tokens")
            require(limit is None or (type(limit) is int and limit>0), "Invalid token limit")
            record["max_output_tokens"] = limit
            require(not self.failed,"Editor failed")
            record["request"] = self.budget.take(self.step,self.role)
            async with self.client.stream("POST",URL,json=body,headers={"Authorization":"Bearer "+self.key}) as reply:
                record["status"] = reply.status_code
                require(reply.status_code==200, "Editor request failed")
                mime = reply.headers.get("content-type","").split(";")[0]
                require(mime in ("application/json","text/event-stream"),"Unexpected response format")
                writer.write(f"HTTP/1.1 200 OK\r\nContent-Type: {mime}\r\nConnection: close\r\n\r\n".encode())
                sent = True
                if mime=="text/event-stream":
                    async for line in reply.aiter_lines():
                        if line.startswith("data:"):
                            value = line[5:].strip()
                            if value and value!="[DONE]":
                                event = json.loads(value)
                                result = event.get("response") or {}
                                usage = verify_model(result)
                                if usage:
                                    record["usage"] = usage
                                require(event.get("type") not in ("response.failed","error"), "Editor stream failed")
                                if event.get("type")=="response.completed":
                                    record["completed"] = True
                        writer.write((line+"\n").encode())
                        await writer.drain()
                else:
                    raw = await reply.aread()
                    result = json.loads(raw)
                    record["usage"] = verify_model(result)
                    record["completed"] = result.get("status")=="completed"
                    writer.write(raw)
                    await writer.drain()
            require(record["completed"],"Incomplete editor response")
            self.completed += 1
        except Exception as err:
            self.failed = True
            record["error"] = type(err).__name__
            if not sent:
                writer.write(b"HTTP/1.1 400 Bad Request\r\nConnection: close\r\nContent-Length: 0\r\n\r\n")
        finally:
            record["elapsed"] = round(monotonic()-start,4)
            with (self.folder/"requests.jsonl").open("a") as out:
                print(json.dumps(record),file=out)
            writer.close()
            self.tasks.discard(task)


def find_tool(name, path=None):
    found = str(path) if path else shutil.which(name)
    require(found and Path(found).is_file() and os.access(found, os.X_OK), "Missing executable "+name)
    return Path(found).resolve()


def model_card(path):
    cards = json.loads(path.read_bytes())["models"]
    card, = [m for m in cards if m["slug"]==MODEL]
    card.pop("tool_mode",None)
    card.update(use_responses_lite=False,experimental_supported_tools=[])
    return {"models":[card]}


def command(work, role, step, temp, binary=None):
    require(role in ("meta","base"), "Invalid role")
    meta = role=="meta"
    active = work/step
    inside = Path(MOUNT)/step
    write = active/SKILL.parent if meta else active
    output = inside/SKILL.parent if meta else inside
    args = [str(find_tool("bwrap")),"--die-with-parent","--new-session","--unshare-all",
            "--ro-bind","/usr","/usr","--proc","/proc","--dev","/dev","--tmpfs","/tmp","--tmpfs","/agent-home",
            "--dir",CLI_HOME]
    for part in ("bin","lib","lib64","sbin"):
        path = Path("/")/part
        if path.exists():
            args += ["--ro-bind",str(path),str(path)]
    for src,dst in ((temp/"bridge","/bridge"),(Path(__file__).with_name("worker.py"),"/worker.py")):
        args += ["--ro-bind",str(src),dst]
    if meta:
        args += ["--ro-bind",str(work),MOUNT]
    args += ["--bind",str(write),str(output)]
    if not meta:
        for name in (".claude","data","utils"):
            args += ["--ro-bind",str(active/name),str(inside/name)]
    if binary:
        args += ["--ro-bind",str(binary),"/tools/codex","--ro-bind",str(temp/"catalog.json"),"/catalog.json",
                 "--ro-bind",str(find_tool("uv")),"/tools/uv"]
    else:
        args += ["--dir","/tools"]
    args += ["--symlink","/usr/bin/python3","/tools/python"]
    for k,v in dict(HOME="/agent-home",PATH="/tools:/usr/bin:/bin",LANG="C.UTF-8",TERM="dumb",
                    CODEX_HOME=CLI_HOME,EDITOR_RELAY="local",INTRACUE_SANDBOX="isolated",
                    UV_OFFLINE="1",UV_PYTHON_DOWNLOADS="never",PYTHONDONTWRITEBYTECODE="1").items():
        args += ["--setenv",k,v]
    args += ["--chdir",MOUNT if meta else str(inside),"--","/usr/bin/python3","-I","-B","/worker.py"]
    if binary:
        return args+["edit"]
    protected = inside/"data/train.json" if not meta else Path(MOUNT)/"meta_agent/train.jsonl"
    return args+["probe",str(output/"probe"),str(protected)]


async def launch(args,prompt,folder,timeout):
    with (folder/"codex.jsonl").open("xb") as out,(folder/"stderr.log").open("xb") as err:
        proc = await asyncio.create_subprocess_exec(*args,stdin=asyncio.subprocess.PIPE,
                    stdout=out,stderr=err,env={})
        try:
            await asyncio.wait_for(proc.communicate(prompt.encode()),timeout=timeout)
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
    require(proc.returncode==0, f"Editor process failed. Inspect {folder.name}/stderr.log")


class CodexRunner:
    def __init__(self, catalog, limit, binary=None):
        self.binary = find_tool("codex",binary)
        with self.binary.open("rb") as f:
            require(f.read(4)==b"\x7fELF","Use the standalone Linux Codex binary")
            f.seek(0)
            import hashlib
            binary_hash = hashlib.file_digest(f,"sha256").hexdigest()
        find_tool("uv")
        find_tool("bwrap")
        self.catalog = model_card(catalog)
        self.budget = Budget(limit)
        require(bool(os.environ.get("OPENAI_API_KEY","").strip()),"Missing OPENAI_API_KEY")
        self.identity = dict(model=MODEL,effort="high",api="responses",limit_per_role=LIMIT,
                             output_limit_source="codex_request",request_limit=limit,transport="codex",
                             binary_sha256=binary_hash,catalog_sha256=sha(catalog.read_bytes()))

    async def _run(self,role,step,work,prompt,folder):
        import httpx
        with tempfile.TemporaryDirectory() as tmp:
            temp = Path(tmp)
            (temp/"bridge").mkdir()
            save(temp/"catalog.json",self.catalog)
            async with httpx.AsyncClient(trust_env=False,timeout=TIMEOUT,follow_redirects=False) as client:
                relay = Gateway(client,os.environ["OPENAI_API_KEY"],self.budget,role,step,folder)
                server = await asyncio.start_unix_server(relay.accept,path=temp/"bridge/editor.sock")
                try:
                    async with server:
                        await launch(command(work,role,step,temp,self.binary),prompt,folder,TIMEOUT)
                finally:
                    if relay.tasks:
                        pending = list(relay.tasks)
                        for task in pending:
                            task.cancel()
                        await asyncio.gather(*pending,return_exceptions=True)
                        relay.failed = True
                require(not relay.failed and relay.completed,"Incomplete relay. Inspect requests.jsonl")
        return [json.loads(line) for line in (folder/"codex.jsonl").read_text().splitlines() if line.startswith("{")]

    def run(self,*args):
        return asyncio.run(self._run(*args))
