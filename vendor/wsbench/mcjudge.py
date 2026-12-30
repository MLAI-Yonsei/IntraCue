import json
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from wsbench import fast, llm, registry
from wsbench.cache import Cache, fingerprint
from wsbench.judge_config import ResolvedJudge
from wsbench.llm import Spend
from wsbench.readouts import Cell
from wsbench.registry import JudgeArgs
from wsbench.results import FamilyResult


@dataclass
class Call:
    key: str
    system: str
    user: str
    meta: dict = field(default_factory=dict)


def run_calls(
    calls: list[Call],
    *,
    schema: dict,
    judge: ResolvedJudge,
    prompt_version: str,
    cache: Cache,
    spend: Spend,
    concurrency: int,
    rpm: float,
    dry_run: bool,
    preflight: Callable[[], None] | None = None,
    validate: Callable[[Call, dict], bool] | None = None,
    temperature: float | None = None,
    max_tokens: int | None = None,
    keep_invalid: bool = False,
    timeout: float | None = None,
    refusal_model: str | None = None,
) -> dict[str, dict | None]:
    if dry_run:
        if calls:
            c = calls[0]
            print(f"--- judge prompt for {c.key} (model={judge.model}) ---")
            print("[system]")
            print(c.system)
            print("[user]")
            print(c.user)
        else:
            print("dry run: no judge calls")
        return {}
    out: dict[str, dict | None] = {}
    pending: list[tuple[Call, str]] = []
    for c in calls:
        fp = fingerprint(
            prompt_version, judge.model, judge.reasoning, temperature, c.system, c.user
        )
        row = cache.get(c.key, fp)
        if row is not None:
            out[c.key] = row["result"]
        else:
            pending.append((c, fp))
    print(f"judge: {len(pending)} calls ({len(out)} cached, model={judge.model})")
    if not pending:
        return out

    def on_result(i: int, r: dict | None) -> None:
        c, fp = pending[i]
        meta = c.meta
        if r is not None and validate is not None and not validate(c, r):
            if not keep_invalid:
                cache.put(c.key, fp, {"result": None, "meta": {**c.meta, "raw": r}})
                out[c.key] = None
                return
            meta = {**c.meta, "kept_invalid": True}
        cache.put(c.key, fp, {"result": r, "meta": meta})
        out[c.key] = r

    if preflight is not None:
        preflight()
    llm.stream_json(
        [(c.system, c.user) for c, _fp in pending],
        schema=schema,
        model=judge.model,
        reasoning=judge.reasoning,
        temperature=temperature,
        on_result=on_result,
        concurrency=concurrency,
        rpm=rpm,
        max_tokens=max_tokens,
        spend=spend,
        **({"timeout": timeout} if timeout is not None else {}),
        **({"refusal_model": refusal_model} if refusal_model is not None else {}),
    )
    for c, _fp in pending:
        out.setdefault(c.key, None)
    return out


_PREFLIGHT_LOCK = threading.Lock()
_PREFLIGHTED: set[str] = set()


def preflight_key(model: str, reasoning: dict | None) -> str:
    return json.dumps([model, reasoning], sort_keys=True)


class Preflighter:

    def __init__(self, dry_run: bool = False):
        self._dry_run = dry_run

    def ensure(self, judge: ResolvedJudge) -> None:
        if self._dry_run:
            return
        k = preflight_key(judge.model, judge.reasoning)
        with _PREFLIGHT_LOCK:
            if k in _PREFLIGHTED:
                return
            llm.preflight(judge.model, judge.reasoning)
            _PREFLIGHTED.add(k)

    def for_judge(self, judge: ResolvedJudge) -> Callable[[], None]:
        return lambda: self.ensure(judge)


def load_bank(family: str) -> list[dict]:
    path = registry.bank_path(family)
    return json.loads(path.read_text(encoding="utf-8"))


def item_scope(bank: list[dict], args: JudgeArgs) -> list[dict]:
    items = bank
    if args.items is not None:
        want = set(args.items)
        items = [it for it in items if it["id"] in want]
    if args.limit > 0:
        items = items[: args.limit]
    return items


def items_without_readouts(scope: list[dict], cells: list[Cell]) -> int:
    present = {c.id for c in cells}
    return sum(1 for it in scope if it.get("id", it.get("name")) not in present)


def with_readout_count(result: FamilyResult, scope: list[dict], cells: list[Cell]) -> FamilyResult:
    result.extras["n_items_without_readouts"] = items_without_readouts(scope, cells)
    return result


def is_subset(args: JudgeArgs) -> bool:
    from wsbench import reads

    scoped = args.scope in ("anti_text_inversion", fast.SCOPE)
    return (args.items is not None and not scoped) or args.limit > 0 or reads.incomplete(args)


def base_config(args: JudgeArgs, prompt_version: str, **extra: Any) -> dict:
    from wsbench import reads

    return {
        **reads.config_stamps(args),
        "judge_model": args.judge.model,
        "prompt_version": reads.stamp(prompt_version, reads.mode(args)),
        "reasoning": args.judge.reasoning,
        "layers": args.layers,
        "dry_run": args.dry_run,
        "concurrency": args.concurrency,
        "rpm": args.rpm,
        "allow_missing": args.allow_missing,
        "items": args.items,
        "limit": args.limit,
        **extra,
    }


def base_counts(
    *,
    n_expected: int,
    n_unjudged: int,
    n_empty: int,
    skipped_rows: int,
    spend: Spend,
    n_missing: int = 0,
) -> dict:
    return {
        "n_expected_cells": n_expected,
        "n_missing_cells": n_missing,
        "n_unjudged_cells": n_unjudged,
        "n_empty_cells": n_empty,
        "skipped_rows": skipped_rows,
        "spend_usd": spend.usd,
    }


def choice_of(r: dict | None) -> Any:
    return r.get("choice") if isinstance(r, dict) else None


def quote_of(r: dict | None) -> str:
    q = r.get("quote") if isinstance(r, dict) else None
    return (q or "").strip() if isinstance(q, str) else ""


def layer_pick_columns(rows: list[dict]) -> dict[str, int]:
    n_gold = n_dis = n_major = 0
    for r in rows:
        picks = r.get("picks")
        if picks is None:
            lay = r.get("layers") or {}
            picks = list(lay.values()) if isinstance(lay, dict) else list(lay)
        labels = [p.get("pick") if isinstance(p, dict) else p for p in picks]
        g = sum(1 for x in labels if x == "gold")
        d = sum(1 for x in labels if x in ("distractor", "contrast"))
        n_gold += g > 0
        n_dis += d > 0
        n_major += d > g
    return {
        "n_items_gold_any_layer": n_gold,
        "n_items_distractor_any_layer": n_dis,
        "n_items_distractor_majority": n_major,
    }
