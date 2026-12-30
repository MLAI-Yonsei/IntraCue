from pathlib import Path
from hashlib import sha256
import json
import re

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "configs"
FILES = json.loads((CONFIG / "files.json").read_bytes())


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return sha256(data).hexdigest()


def digest(obj):
    return sha(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode())


def verified(name):
    p = ROOT / name
    require(p.is_file() and not p.is_symlink() and p.resolve() == p, f"Invalid path {name}")
    raw = p.read_bytes()
    require(sha(raw) == FILES[name], f"File changed: {name}")
    return raw


def available():
    return sorted(n[len("contexts/"):-len("/retrieve_context.py")] for n in FILES
                  if n.startswith("contexts/") and n.endswith("/retrieve_context.py"))


def load_memory(name):
    require(name in available(), "Unknown context set")
    folder = ROOT / "contexts" / name
    prefix = "contexts/" + name + "/"
    paths = sorted(p for p in FILES if p.startswith(prefix))
    visible = list(folder.rglob("*"))
    require(not any(p.is_symlink() for p in visible), f"Unexpected link in {name}")
    markdown = {str(p.relative_to(ROOT).as_posix()) for p in visible if p.suffix == ".md"}
    require(markdown == {p for p in paths if p.endswith(".md")}, f"Unexpected Markdown in {name}")
    contents = {p: verified(p) for p in paths}
    path = folder / "retrieve_context.py"
    env = {"__file__": str(path), "__name__": "retrieval"}
    exec(compile(contents[prefix + path.name], str(path), "exec"), env)
    return env["retrieval_function"]


def limit_context(text, limit, policy):
    require(isinstance(text, str) and text.strip(), "Empty retrieved context")
    require(policy in ("reject", "paragraph"), "Unknown limit policy")
    data = text.encode()
    if len(data) <= limit:
        return text
    require(policy != "reject", "Retrieved context exceeds the configured byte limit")
    for m in reversed(list(re.finditer(r"\n[ \t]*\n", text))):
        if len(text[:m.start()].encode()) <= limit:
            return text[:m.start()]
    prefix = data[:limit].decode("utf-8", errors="ignore")
    return prefix.rsplit("\n", 1)[0] if "\n" in prefix else prefix
