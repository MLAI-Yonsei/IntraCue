"""Restore the recorded benchmark splits from pinned public sources."""

import argparse
import hashlib
from http.client import IncompleteRead
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

from intracue.inputs import read
from intracue.memory import ROOT, digest, require, sha
from optimization import data as training
import prepare_data as evaluation


DOWNLOADS = read("downloads.json")
DATA = ROOT / "data"


def check_export(raw, spec, name):
    require(sha(raw) == spec["sha256"], f"SHA-256 mismatch for {name}")
    rows = raw.splitlines()
    require(len(rows) == spec["n"], f"Wrong row count for {name}")
    if spec["dataset"] == "s2d":
        part = "evaluation" if spec["split"] == "test" else spec["split"]
        ids = [f"paper-s2d-{part}-{i:03d}" for i in range(len(rows))]
    else:
        ids = [json.loads(row)["id"] for row in rows]
    require(digest(ids) == spec["ids_sha256"], f"Wrong ID order for {name}")


def inspect(data):
    manifest = json.loads((data / "manifest.json").read_bytes())
    files = manifest["files"]
    require(len(files) == manifest["verified_files"], "Incomplete data manifest")
    missing = {}
    for name, spec in files.items():
        path = data / name
        require(path.parent.parent == data and path.parent.name == spec["dataset"]
                and not path.is_symlink() and not path.parent.is_symlink(),
                f"Unexpected path or symbolic link for {name}")
        if path.exists():
            check_export(path.read_bytes(), spec, name)
        else:
            require(spec["dataset"] in DOWNLOADS, f"Restore tracked file data/{name} from Git")
            missing[name] = spec
    return missing


def verify(data=DATA):
    missing = inspect(data)
    require(not missing, "Missing splits. Run python -B -m tools.setup_data first.")


def fetch(url, path, spec, offline):
    require(not path.is_symlink(), f"Refusing linked cache file {path.name}")
    if path.exists():
        with path.open("rb") as stream:
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
        require(actual == spec["sha256"], f"Cache SHA-256 mismatch for {path}. Use a fresh --cache.")
        return path
    require(not offline, f"Missing offline source {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    print(f"Fetching {path.name}", flush=True)
    for attempt in range(3):
        try:
            with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
                temp = Path(tmp) / "download"
                h = hashlib.sha256()
                with urlopen(url, timeout=90) as response, temp.open("xb") as stream:
                    while chunk := response.read(1024 * 1024):
                        stream.write(chunk)
                        h.update(chunk)
                        require(stream.tell() <= spec["size"], f"Unexpected size for {path.name}")
                require(h.hexdigest() == spec["sha256"], f"Source SHA-256 mismatch for {path.name}")
                os.replace(temp, path)
                return path
        except (URLError, TimeoutError, ConnectionError, IncompleteRead) as exc:
            if attempt == 2 or (isinstance(exc, HTTPError) and exc.code not in (408, 429, 500, 502, 503, 504)):
                raise
            time.sleep(2 ** attempt)


def hotpot_files(split):
    prefix = "distractor/validation-" if split == "test" else "distractor/train-"
    return [name for name in DOWNLOADS["hotpotqa"]["files"] if name.startswith(prefix)]


def hotpot_row(row):
    context = row["context"]
    facts = row["supporting_facts"]
    return dict(row, _id=row["id"],
                context=list(zip(context["title"], context["sentences"], strict=True)),
                supporting_facts=list(zip(facts["title"], facts["sent_id"], strict=True)))


def hotpot_exports(parts, source):
    import pyarrow.parquet as pq

    rosters = {part: evaluation.roster("hotpotqa") if part == "test"
               else training.ROSTERS["hotpotqa"][part]["ids"] for part in parts}
    ids = [key for roster in rosters.values() for key in roster]
    wanted = set(ids)
    files = dict.fromkeys(name for part in parts for name in hotpot_files(part))
    rows = {}
    for name in files:
        with pq.ParquetFile(source(name)) as table:
            for batch in table.iter_batches(batch_size=512):
                for i, key in enumerate(batch.column("id").to_pylist()):
                    if key in wanted:
                        require(key not in rows, "Duplicate source ID in HotpotQA")
                        rows[key] = hotpot_row(batch.slice(i, 1).to_pylist()[0])
    require(len(rows) == len(ids), "Incomplete HotpotQA split")
    return {part: evaluation.hotpotqa([rows[k] for k in roster]) for part, roster in rosters.items()}


def rebuild(dataset, parts, cache, offline):
    cfg = DOWNLOADS[dataset]
    revision = evaluation.SOURCES[dataset]["revision"]
    base = cfg["base_url"].format(revision=revision)
    sources = {}

    def source(name):
        if name not in sources:
            path = cache / dataset / revision / name
            sources[name] = fetch(base + name, path, cfg["files"][name], offline)
        return sources[name]

    if dataset == "hotpotqa":
        return hotpot_exports(parts, source)
    outputs = {}
    for part in parts:
        if dataset == "s2d":
            name = "val.jsonl" if part == "validation" else part + ".jsonl"
        elif dataset == "medcalc":
            name = "test_data.csv" if part == "test" else "train_data.csv"
        elif dataset == "musique":
            split = "dev" if part == "test" else "train"
            name = f"musique_ans_v1.0_{split}.jsonl"
        else:
            raise ValueError(f"Unknown dataset {dataset}")
        path = source(name)
        outputs[part] = (evaluation.prepare(dataset, path) if part == "test"
                         else training.project(dataset, part, path, None))
    return outputs


def prepare(data, cache, offline):
    missing = inspect(data)
    if not missing:
        return
    with tempfile.TemporaryDirectory(dir=data) as tmp:
        for dataset in DOWNLOADS:
            needed = {name: spec for name, spec in missing.items() if spec["dataset"] == dataset}
            if not needed:
                continue
            print(f"Preparing {dataset}", flush=True)
            outputs = rebuild(dataset, sorted({s["split"] for s in needed.values()}), cache, offline)
            for name, spec in needed.items():
                content = outputs[spec["split"]][spec["role"]]
                check_export(content, spec, name)
                staged = Path(tmp) / name
                staged.parent.mkdir(exist_ok=True)
                staged.write_bytes(content)
        for name in missing:
            target = data / name
            target.parent.mkdir(exist_ok=True)
            require(not target.parent.is_symlink(), f"Refusing linked directory for {name}")
            os.link(Path(tmp) / name, target)
    verify(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=Path.home() / ".cache" / "intracue" / "sources",
                        help="Directory for verified public source downloads")
    parser.add_argument("--offline", action="store_true", help="Use the local cache only")
    args = parser.parse_args()
    os.umask(0o077)
    from evaluate import verify_release
    try:
        verify_release()
        prepare(DATA, args.cache.expanduser(), args.offline)
    except (OSError, ValueError, ImportError, IncompleteRead) as exc:
        sys.exit(f"Data preparation failed. {exc}")
    print("All benchmark files match the recorded SHA-256, row counts and ordered IDs.")


if __name__ == "__main__":
    main()
