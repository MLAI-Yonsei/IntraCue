import asyncio
import os
from pathlib import Path
import sys
import tempfile


async def relay(reader, writer):
    remote, peer = await asyncio.open_unix_connection("/bridge/editor.sock")
    async def copy(src,dst):
        while part := await src.read(65536):
            dst.write(part)
            await dst.drain()
        if dst.can_write_eof():
            dst.write_eof()
    try:
        await asyncio.gather(copy(reader,peer),copy(remote,writer))
    finally:
        peer.close()
        writer.close()


def arguments(port):
    config = dict(model_reasoning_effort="high", model_catalog_json="/catalog.json",
                  web_search="disabled", model_provider="editor")
    config.update({"model_providers.editor."+k:v for k,v in {
        "name":"Editor", "base_url":f"http://127.0.0.1:{port}/v1", "wire_api":"responses",
        "env_key":"EDITOR_RELAY", "supports_websockets":False, "request_max_retries":0,
        "stream_max_retries":0}.items()})
    import json
    return ["/tools/codex","-a","never","exec","--ephemeral","--json","--ignore-user-config",
            "--ignore-rules","--skip-git-repo-check","--sandbox","danger-full-access",
            "-m","gpt-6-luna","--disable","multi_agent","--disable","multi_agent_v2",
            *[flag for k,v in config.items() for flag in ("-c",k+"="+json.dumps(v))],"-"]


def verify_home():
    home = os.environ.get("CODEX_HOME")
    if not home or not Path(home).is_dir() or "OPENAI_API_KEY" in os.environ:
        raise RuntimeError("Expected an isolated CODEX_HOME without API credentials")
    with tempfile.TemporaryFile(dir=home) as file:
        file.write(b"check")
        file.flush()


async def main():
    if os.environ.get("INTRACUE_SANDBOX")!="isolated" or not Path("/bridge/editor.sock").is_socket():
        raise RuntimeError("Worker requires the isolated editor runtime")
    verify_home()
    server = await asyncio.start_server(relay,"127.0.0.1",0)
    async with server:
        port = server.sockets[0].getsockname()[1]
        if sys.argv[1]=="probe":
            reader,writer = await asyncio.open_connection("127.0.0.1",port)
            writer.write(b"probe")
            await writer.drain()
            if await reader.readexactly(2)!=b"ok":
                raise RuntimeError("Relay probe failed")
            writer.close()
            scratch = Path("/agent-home")
            if "OPENAI_API_KEY" in os.environ or (Path("/work")/"forbidden").exists():
                raise RuntimeError("Unexpected shared state")
            (scratch/"check").write_text("probe")
            Path(sys.argv[2]).write_text("probe")
            try:
                Path(sys.argv[3]).write_text("unexpected")
            except OSError:
                return 0
            raise RuntimeError("Read-only mount is writable")
        process = await asyncio.create_subprocess_exec(*arguments(port),stdin=asyncio.subprocess.PIPE)
        await process.communicate(sys.stdin.buffer.read())
        return process.returncode


if __name__=="__main__":
    raise SystemExit(asyncio.run(main()))
