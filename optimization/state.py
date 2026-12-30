import ast
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from intracue.inputs import canonical
from intracue.memory import require, sha
from . import retriever


def save(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2, ensure_ascii=False, allow_nan=False)
        stream.write("\n")


def read(path):
    return json.loads(path.read_bytes())


def empty(mode="rules"):
    return dict(documents={}, skill="", mode=mode, retrieval={} if mode == "rules" else
                'def retrieval_function(question):\n    return ""\n')


def validate(state):
    require(set(state) == {"documents", "skill", "mode", "retrieval"}, "Unexpected state fields")
    docs, r, mode = state["documents"], state["retrieval"], state["mode"]
    require(mode in ("rules", "python") and isinstance(state["skill"], str), "Invalid editor state")
    require(isinstance(docs, dict) and len(docs) <= 128, "Invalid document map")
    for name, value in docs.items():
        require(re.fullmatch(r"[A-Za-z0-9_]{1,80}\.md", name) and isinstance(value, str)
                and value.strip(), "Invalid Markdown document")
    if mode == "rules":
        require(isinstance(r, dict) and set(r) == set(docs), "Rule index must match documents")
        for spec in r.values():
            require(set(spec) == {"terms", "priority"} and type(spec["priority"]) is int
                    and isinstance(spec["terms"], list) and all(isinstance(s, str) and s.strip()
                    for s in spec["terms"]), "Invalid retrieval rule")
    else:
        require(isinstance(r, str) and any(isinstance(x, ast.FunctionDef) and x.name == "retrieval_function"
                for x in ast.parse(r).body), "Missing retrieval_function")
    require(len(json.dumps(state, ensure_ascii=False).encode()) <= 2_000_000, "State too large")
    return state


def materialize(state, root):
    validate(state)
    docs = root / "context"
    docs.mkdir(parents=True, exist_ok=False)
    for key, value in state["documents"].items():
        (docs / key).write_text(value, encoding="utf-8")
    if state["mode"] == "rules":
        save(root / "retrieval.json", state["retrieval"])
        source = Path(retriever.__file__).read_text(encoding="utf-8")
    else:
        source = state["retrieval"]
    (root / "retrieve_context.py").write_text(source, encoding="utf-8")


def commit(folder, state):
    materialize(state, folder)
    (folder / "SKILL.md").write_text(state["skill"], encoding="utf-8")
    save(folder / "state.json", state)
    files = {p.relative_to(folder).as_posix(): sha(p.read_bytes())
             for p in sorted(folder.rglob("*")) if p.is_file()}
    save(folder / "files.json", files)
    return canonical(files)


def load(folder, expected):
    files = read(folder / "files.json")
    require(canonical(files) == expected, "Wrong checkpoint manifest")
    paths = list(folder.rglob("*"))
    require(not any(p.is_symlink() for p in paths), "Unexpected symlink")
    require({p.relative_to(folder).as_posix(): sha(p.read_bytes()) for p in paths
             if p.is_file() and p != folder / "files.json"} == files, "Checkpoint file mismatch")
    return validate(read(folder / "state.json"))


WORKER = """
import sys,json,resource,runpy,contextlib,io
resource.setrlimit(resource.RLIMIT_CPU,(3,3))
resource.setrlimit(resource.RLIMIT_AS,(268435456,268435456))
q=json.load(sys.stdin)
with contextlib.redirect_stdout(io.StringIO()):
    f=runpy.run_path("retrieve_context.py")["retrieval_function"]
    result=f(q)
if not isinstance(result,str) or len(result.encode())>2000000:
    raise ValueError("Invalid retrieval output")
print(json.dumps(result))
"""


def sandbox(state, query):
    tool = shutil.which("bwrap")
    require(tool and Path("/usr/bin/python3").is_file(), "Python retrieval needs bubblewrap and system Python")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        materialize(state, root)
        cmd = [str(Path(tool).resolve()), "--die-with-parent", "--new-session", "--unshare-all",
               "--setenv", "LANG", "C.UTF-8", "--ro-bind", "/usr", "/usr"]
        for lib in ["/lib", "/lib64"]:
            if Path(lib).exists():
                cmd += ["--ro-bind", lib, lib]
        cmd += ["--ro-bind", str(root), "/candidate", "--chdir", "/candidate",
                "--", "/usr/bin/python3", "-I", "-S", "-B", "-c", WORKER]
        result = subprocess.run(cmd, input=json.dumps(query), text=True, capture_output=True,
                                timeout=8, check=False, env={})
        require(result.returncode == 0, "Isolated retrieval failed: " + result.stderr[-500:])
        value = json.loads(result.stdout)
        require(isinstance(value, str), "Retrieval did not return text")
        return value


def retrieve(state, query):
    if not state["documents"]:
        return ""
    if state["mode"] == "python":
        return sandbox(state, query)
    return retriever.select_documents(query, state["documents"], state["retrieval"])
