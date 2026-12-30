import contextlib
import fcntl
import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any, Self

_RESERVED = ("key", "fp", "ts")


def _encoded(row: dict[str, Any]) -> bytes:
    try:
        return json.dumps(row, ensure_ascii=False).encode("utf-8")
    except UnicodeEncodeError:
        return json.dumps(row).encode("ascii")


def fingerprint(*parts: Any) -> str:
    blob = json.dumps(parts, sort_keys=True, ensure_ascii=False)
    try:
        data = blob.encode("utf-8")
    except UnicodeEncodeError:
        data = blob.encode("utf-8", "surrogatepass")
    return hashlib.sha256(data).hexdigest()[:16]


class Cache:

    def __init__(self, path: Path):
        self.path = Path(path)
        self._rows: dict[str, list[dict[str, Any]]] = {}
        self._n = 0
        self.path.parent.mkdir(parents=True, exist_ok=True)
        torn = False
        if self.path.exists() and self.path.stat().st_size:
            data = self.path.read_bytes()
            torn = not data.endswith(b"\n")
            for line in data.decode("utf-8", "replace").split("\n"):
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(row, dict) and isinstance(row.get("key"), str):
                    self._rows.setdefault(row["key"], []).append(row)
                    self._n += 1
        self._fh = self.path.open("a", encoding="utf-8")
        if torn:
            self._fh.write("\n")
            self._fh.flush()

    def get(self, key: str, fp: str, *, include_failed: bool = False) -> dict[str, Any] | None:
        for row in reversed(self._rows.get(key, [])):
            if row.get("fp") != fp:
                continue
            if include_failed or row.get("result") is not None:
                return row
        return None

    def put(self, key: str, fp: str, payload: dict[str, Any]) -> None:
        clash = [k for k in _RESERVED if k in payload]
        if clash:
            raise ValueError(f"payload uses reserved cache keys: {clash}")
        row = {"key": key, "fp": fp, "ts": time.time(), **payload}
        try:
            self._fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        except UnicodeEncodeError:
            self._fh.write(json.dumps(row) + "\n")
        self._fh.flush()
        self._rows.setdefault(key, []).append(row)
        self._n += 1

    def __len__(self) -> int:
        return self._n

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        self._fh.close()


class SharedLog:

    max_age = 10.0

    def __init__(self, path: Path):
        self.path = Path(path)
        self._rows: dict[str, list[dict[str, Any]]] = {}
        self._off = 0
        self._tail = b""
        self._read_at = float("-inf")
        self._ino = -1

    def _lookup(self, key: str, fp: str, include_failed: bool) -> dict[str, Any] | None:
        for row in reversed(self._rows.get(key, [])):
            if row.get("fp") == fp and (include_failed or row.get("result") is not None):
                return row
        return None

    def _refresh(self) -> None:
        self._read_at = time.monotonic()
        try:
            st = self.path.stat()
        except FileNotFoundError:
            return
        size = st.st_size
        if size < self._off or st.st_ino != self._ino:
            self._rows, self._off, self._tail = {}, 0, b""
            self._ino = st.st_ino
        if size == self._off:
            return
        with self.path.open("rb") as fh:
            fh.seek(self._off)
            data = fh.read(size - self._off)
        self._off += len(data)
        lines = (self._tail + data).split(b"\n")
        self._tail = lines.pop()
        for raw in lines:
            if not raw.strip():
                continue
            try:
                row = json.loads(raw.decode("utf-8", "replace"))
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict) and isinstance(row.get("key"), str):
                self._rows.setdefault(row["key"], []).append(row)

    def get(self, key: str, fp: str, *, include_failed: bool = False) -> dict[str, Any] | None:
        row = self._lookup(key, fp, include_failed)
        if row is None or time.monotonic() - self._read_at > self.max_age:
            self._refresh()
            row = self._lookup(key, fp, include_failed)
        return row

    def put(self, key: str, fp: str, payload: dict[str, Any]) -> None:
        clash = [k for k in _RESERVED if k in payload]
        if clash:
            raise ValueError(f"payload uses reserved cache keys: {clash}")
        row = {"key": key, "fp": fp, "ts": time.time(), **payload}

        data = b"\n" + _encoded(row) + b"\n"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
        try:
            with contextlib.suppress(OSError):
                fcntl.flock(fd, fcntl.LOCK_EX)
            view = memoryview(data)
            while view:
                view = view[os.write(fd, view) :]
        finally:
            os.close(fd)
        self._rows.setdefault(key, []).append(row)
