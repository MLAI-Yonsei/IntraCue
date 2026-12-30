import asyncio
import json
from pathlib import Path
import tempfile

from intracue.memory import require
from ..state import save
from .transport import Budget, Gateway, MODEL, command, launch
from .workspace import SKILL


async def handshake(reader,writer):
    if await reader.readexactly(5)==b"probe":
        writer.write(b"ok")
        await writer.drain()
    writer.close()


def sample_workspace(temp):
    work = temp/"work"
    step = "iter1_sub0"
    active = work/step
    (temp/"bridge").mkdir()
    (work/"meta_agent").mkdir(parents=True)
    (active/SKILL.parent).mkdir(parents=True)
    (active/"data").mkdir()
    (active/"utils").mkdir()
    (active/"data/train.json").write_text("[]")
    (work/"meta_agent/train.jsonl").write_text("")
    return work, step, active


async def probe(role):
    with tempfile.TemporaryDirectory() as tmp:
        temp = Path(tmp)
        work, step, active = sample_workspace(temp)
        server = await asyncio.start_unix_server(handshake,path=temp/"bridge/editor.sock")
        async with server:
            try:
                await launch(command(work,role,step,temp), "", temp, 12)
            except ValueError as err:
                raise RuntimeError("Isolation check failed "+(temp/"stderr.log").read_text()[-512:]) from err
        output = active/SKILL.parent if role=="meta" else active
        require((output/"probe").read_text()=="probe","Probe did not reach the writable mount")
        require((active/"data/train.json").read_text()=="[]" and (work/"meta_agent/train.jsonl").read_text()=="",
                "Protected data modified")


def check_role(role):
    require(role in ("meta", "base"), "Unknown editor role")
    try:
        asyncio.run(probe(role))
    except PermissionError as error:
        raise RuntimeError("The host denied local socket or namespace access. No editor was started.") from error


def offline_response(request):
    import httpx
    body = json.loads(request.content)
    require(body.get("model") == MODEL and body.get("stream") is True, "Unexpected local request")
    require("INTRACUE_STARTUP_CHECK" in json.dumps(body.get("input")), "Missing probe prompt")
    item = dict(id="msg_probe", type="message", role="assistant", status="completed",
                content=[dict(type="output_text", text="LOCAL_PROBE_OK", annotations=[])])
    response = dict(id="resp_probe", object="response", model=MODEL, status="completed", output=[item])
    events = [
        dict(type="response.created", response=dict(response, status="in_progress", output=[])),
        dict(type="response.output_item.added", output_index=0, item=dict(item, status="in_progress", content=[])),
        dict(type="response.output_item.done", output_index=0, item=item),
        dict(type="response.completed", response=response),
    ]
    data = "".join("event: " + e["type"] + "\ndata: " + json.dumps(dict(e, sequence_number=i)) + "\n\n"
                   for i, e in enumerate(events))
    return httpx.Response(200, headers={"content-type":"text/event-stream"}, content=data)


async def cli_probe(role, binary, catalog):
    import httpx
    require(role in ("meta", "base") and binary and catalog, "Missing CLI probe inputs")
    with tempfile.TemporaryDirectory() as tmp:
        temp = Path(tmp)
        work, step, _ = sample_workspace(temp)
        save(temp/"catalog.json", catalog)
        async with httpx.AsyncClient(transport=httpx.MockTransport(offline_response),
                                     trust_env=False, follow_redirects=False) as client:
            gateway = Gateway(client, "offline", Budget(1), role, step, temp)
            server = await asyncio.start_unix_server(gateway.accept, path=temp/"bridge/editor.sock")
            async with server:
                try:
                    await launch(command(work, role, step, temp, binary),
                                 "INTRACUE_STARTUP_CHECK. Reply with LOCAL_PROBE_OK only.", temp, 45)
                except (ValueError, asyncio.TimeoutError) as exc:
                    error = (temp/"stderr.log").read_text(errors="replace")[-600:]
                    raise RuntimeError(f"{role} offline CLI startup failed. {error}") from exc
            require(not gateway.failed and gateway.completed == 1, "Local CLI request did not complete")
        events = [json.loads(line) for line in (temp/"codex.jsonl").read_text().splitlines()
                  if line.startswith("{")]
        require(any(e.get("type") == "turn.completed" for e in events)
                and not any(e.get("type") in ("turn.failed", "error") for e in events),
                "Local CLI turn did not complete")


def check_cli(role, binary, catalog):
    asyncio.run(cli_probe(role, binary, catalog))


def isolation_check(binary, catalog):
    for role in ("meta", "base"):
        check_role(role)
        check_cli(role, binary, catalog)
