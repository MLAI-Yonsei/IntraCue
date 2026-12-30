import ast
import json
from pathlib import Path
import re
import shutil
import tempfile

from intracue.inputs import read
from intracue.memory import require, sha
from ..state import materialize, save, validate
from .evidence import history_string, overview, access_proof, train_view

SKILL = Path(".claude/skills/learning-context/SKILL.md")
MOUNT = "/work"


def prompt(role, step, first, history, skills, mount=MOUNT):
    data = read("luna_prompts.json")
    text = data[role].replace("@@root@@",mount).replace("@@step@@",step).replace("@@first@@",first)
    if role == "meta":
        text = text.replace("@@history@@",history_string(history,skills,data["empty_history"]))
    return text


def check_tree(root):
    count = size = 0
    for path in root.rglob("*"):
        count += 1
        require(not path.is_symlink() and (path.is_dir() or path.is_file()), "Unexpected filesystem entry")
        if path.is_file():
            st = path.stat()
            require(st.st_nlink == 1, "Hard links are not supported")
            size += st.st_size
        require(count <= 4096 and size <= 48_000_000, "Oversized turn workspace")


def write_train(path, rows):
    with path.open("x",encoding="utf-8") as f:
        for r in rows:
            print(json.dumps(dict(item_id=r["id"],question=r["input"],ground_truth=r["ground_truth"]),
                             ensure_ascii=False),file=f)


def write_batch(folder, state, rows, batch, total):
    materialize(state,folder)
    (folder/SKILL).parent.mkdir(parents=True)
    (folder/SKILL).write_text(state["skill"],encoding="utf-8")
    (folder/"data").mkdir()
    acc = sum(int(r["correct"]) for r in rows)/len(rows)
    summary = dict(train_accuracy=acc, train_metrics={"accuracy":acc}, train_total=len(rows),
                   train_errors=0, batch_idx=batch, cumulative_rollouts=total+len(rows))
    save(folder/"data/train.json",dict(summary=summary,detailed_results=[train_view(r) for r in rows]))
    tools = folder/"utils"
    tools.mkdir()
    shutil.copyfile(Path(__file__).with_name("validate_base.py"),tools/"validate_base.py")
    for name,func in [("llm","call_llm"),("embedding","compute_embedding_similarity")]:
        (tools/(name+".py")).write_text("def "+func+"(*args, **kwargs):\n    raise RuntimeError('Auxiliary APIs are disabled')\n")


def write_evidence(folder, rows):
    folder.mkdir(parents=True)
    result = []
    for row in rows:
        item = row["workspace_record"]
        require(re.fullmatch(r"[A-Za-z0-9_\-]+",row["id"]) and row["id"]==item["item_id"] and
                re.fullmatch(r"[a-f0-9]{64}",item["rollout_id"]), "Invalid evidence identifier")
        require((item["question"],item["answer"],item["thinking"],item["ground_truth"],item["reward"]) ==
                (row["input"],row["AT"],row["TT"],row["ground_truth"],int(row["correct"])), "Mixed training records")
        path = folder/(item["item_id"]+"-"+item["rollout_id"][:12]+".json")
        save(path,item)
        result.append(path.name)
    return min(result)


def read_patch(role, active, state):
    check_tree(active)
    if role == "meta":
        text = (active/SKILL).read_text(encoding="utf-8")
        overview(text)
        validate(dict(state,skill=text))
        return {"skill":text}
    docs = {d.name:d.read_text(encoding="utf-8") for d in (active/"context").iterdir() if d.is_file()}
    require(docs and len(docs)==len(list((active/"context").iterdir())), "Expected flat Markdown context")
    source = (active/"retrieve_context.py").read_text(encoding="utf-8")
    ast.parse(source,feature_version=(3,8))
    validate(dict(state,documents=docs,retrieval=source))
    return dict(write=docs,delete=sorted(set(state["documents"])-set(docs)),retrieval=source)


class WorkspaceEditor:
    def __init__(self, root, runner, attempts=1):
        require(1 <= attempts <= 3, "Choose one to three attempts")
        self.runner, self.attempts = runner, attempts
        self.identity = dict(**runner.identity, attempts=attempts, prompt_sha256=sha(
            (Path(__file__).resolve().parents[2]/"configs/luna_prompts.json").read_bytes()))
        self.workspace = root/"editor_workspace"
        self.history = {}
        self.allow = {}
        self.seen = set()
        self.hits = 0
        self.batches = 0
        self.epoch = 0

    def on_validation(self, epoch, batch, stats):
        if epoch == 0:
            return
        require(epoch == self.epoch and self.batches==batch+1 and self.seen == set(self.allow),
                "Incomplete training epoch")
        train = self.hits/len(self.seen)
        val = stats["correct"]/stats["n"]
        self.history[f"iter{epoch}"] = dict(train_accuracy=train,train_metrics={"accuracy":train},
            val_accuracy=val,val_metrics={"accuracy":val},val_total=stats["n"],total_rollouts=len(self.seen),
            num_sub_iters=self.batches,last_sub_folder=f"iter{epoch}_sub{batch}")
        (self.workspace/"meta_agent/evaluations.json").write_text(json.dumps(self.history,indent=2))

    def call(self, role, payload, folder):
        meta = role=="meta"
        data, state, rows = payload["overview"], payload["state"], payload["feedback"]
        epoch, batch = data["epoch"], data["batch"]
        require(data["job"]=="s2d_main" and state["mode"]=="python" and role in ("meta","base"), "Wrong editor profile")
        step = f"iter{epoch}_sub{batch}"
        if meta:
            require(epoch==len(self.history)+1 and batch==0 and epoch==self.epoch+1, "Meta step out of order")
            refs = payload["training_reference"]
            allowed = {r["id"]:(r["input"],r["ground_truth"]) for r in refs}
            require(len(refs)==len(allowed)>0 and (not self.allow or allowed==self.allow),"Train roster changed")
            self.allow = allowed
            expected = list(allowed)[:1] if epoch==1 else list(allowed)
            require([r["id"] for r in rows]==expected, "Wrong Meta evidence set")
            meta_dir = self.workspace/"meta_agent"
            if epoch==1:
                meta_dir.mkdir(parents=True)
                write_train(meta_dir/"train.jsonl",refs)
                save(meta_dir/"evaluations.json",{})
        else:
            require(epoch==self.epoch and batch==self.batches and rows, "Base step out of order")
            require([r["id"] for r in rows]==list(self.allow)[len(self.seen):len(self.seen)+len(rows)],
                    "Unexpected training order")
        require(all(self.allow.get(r["id"])==(r["input"],r["ground_truth"]) for r in rows), "Not a training example")
        projected = [r["workspace_record"] for r in rows]
        require(any(c["valid"] and any(len(s.strip())>=40 for s in c["text"].splitlines())
                    for r in projected for c in r["latent_readouts"]), "No auditable LT available")
        for idx in range(self.attempts):
            target = folder/f"attempt_{idx+1}"
            target.mkdir()
            with tempfile.TemporaryDirectory(dir=folder) as tmp:
                work = Path(tmp)/"work"
                active = work/step
                if meta:
                    shutil.copytree(self.workspace,work)
                    (active/SKILL).parent.mkdir(parents=True)
                    evidence = work/"meta_agent/latent_evidence"/step
                else:
                    write_batch(active,state,rows,batch,len(self.seen))
                    evidence = active/"data/latent_evidence"
                first = write_evidence(evidence,rows)
                text = prompt(role,step,first,self.history,payload.get("skills",[]))
                (target/"prompt.txt").write_text(text,encoding="utf-8")
                events = self.runner.run(role,step,work,text,target)
                try:
                    require(any(ev.get("type")=="turn.completed" for ev in events) and not any(
                        ev.get("type") in ("turn.failed","error") for ev in events), "Incomplete agent turn")
                    proof = access_proof(events,projected)
                    reply = read_patch(role,active,state)
                except (FileNotFoundError,SyntaxError,ValueError) as error:
                    save(target/"invalid.json",dict(error=type(error).__name__))
                    if idx+1==self.attempts:
                        raise
                    continue
                save(target/"LT_ACCESS.json",dict(role=role,train_files=len(rows),proof=proof))
                if meta:
                    path = self.workspace/"meta_agent/skills"/f"iter{epoch}"
                    path.mkdir(parents=True)
                    (path/"SKILL.md").write_text(reply["skill"],encoding="utf-8")
                    (self.workspace/"meta_agent/latent_evidence").mkdir(exist_ok=True)
                    evidence.rename(self.workspace/"meta_agent/latent_evidence"/step)
                    self.epoch, self.hits, self.batches, self.seen = epoch,0,0,set()
                else:
                    active.rename(self.workspace/step)
                    self.seen.update(r["id"] for r in rows)
                    self.hits += sum(int(r["correct"]) for r in rows)
                    self.batches += 1
                return reply
