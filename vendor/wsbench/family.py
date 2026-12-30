import re
import sys
import unicodedata
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from typing import Any, NoReturn

from wsbench import reads
from wsbench.judge_config import ResolvedJudge
from wsbench.llm import Spend
from wsbench.mc import fold
from wsbench.mcjudge import base_config, base_counts, is_subset
from wsbench.readouts import Cell, LoadReport
from wsbench.registry import JudgeArgs
from wsbench.results import FamilyResult, bootstrap_ci, completeness


def render_bag(
    tokens: Sequence[str], scores: Sequence[float] | None = None, *, show_scores: bool = False
) -> str:
    if scores is None:
        return " | ".join(tokens)
    pairs = sorted(zip(tokens, scores, strict=True), key=lambda p: -p[1])
    if show_scores:
        return " | ".join(f"{t} ({s:.2f})" for t, s in pairs)
    return " | ".join(t for t, _s in pairs)


def aux_judge(judge: ResolvedJudge, aux_models: Mapping[str, str], role: str) -> ResolvedJudge:
    import dataclasses

    model = aux_models.get(role, judge.model)
    if model == judge.model:
        return judge
    return dataclasses.replace(judge, model=model)


def fail(msg: str) -> NoReturn:
    print(msg, file=sys.stderr)
    raise SystemExit(2)


_ESCAPE = re.compile(r"\\u([0-9a-fA-F]{4})")


def _fold(s: str) -> str:
    s = _ESCAPE.sub(lambda m: chr(int(m.group(1), 16)), s.lower())
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if c.isalnum() and not unicodedata.combining(c))


def span_in(quote: str, sample: str) -> bool:
    if quote in sample:
        return True
    norm_q = " ".join(quote.lower().split())
    if norm_q and norm_q in " ".join(sample.lower().split()):
        return True
    folded_q = _fold(quote)
    return bool(folded_q) and folded_q in _fold(sample)


def rate(flags: Iterable[bool]) -> float | None:
    xs = list(flags)
    return sum(xs) / len(xs) if xs else None


def mean(xs: Iterable[float]) -> float | None:
    ys = list(xs)
    return sum(ys) / len(ys) if ys else None


def quote_in(quote: str, text: str) -> bool:
    q = fold(quote.strip())
    return bool(q) and q in fold(text)


def cell_text(cell: Cell) -> tuple[str, str]:
    if cell.tokens is not None:
        if not cell.tokens:
            return "", ""
        return render_bag(cell.tokens, cell.scores), " | ".join(cell.tokens)
    text = "\n".join(s for s in (cell.samples or ()) if s.strip())
    return text, text


def last_pos_rows(cells: Sequence[Cell]) -> tuple[dict[tuple[str, int], Cell], int]:
    groups: dict[tuple[str, int], list[Cell]] = defaultdict(list)
    for c in cells:
        groups[(c.id, c.layer)].append(c)
    chosen = {k: max(cs, key=lambda c: c.pos) for k, cs in groups.items()}
    return chosen, sum(len(cs) - 1 for cs in groups.values())


def require_cells(name: str, missing: Sequence[Any], n_expected: int, args: JudgeArgs) -> None:
    if missing and not args.allow_missing and not args.dry_run:
        fail(
            f"{name}: {len(missing)} of {n_expected} expected cells have no readout; "
            "pass allow_missing=True to score the rest"
        )


def tri_state(passed: bool, incomplete: bool) -> bool | None:
    return True if passed else (None if incomplete else False)


def pass_rate_result(
    *,
    name: str,
    args: JudgeArgs,
    prompt_version: str,
    rows: list[dict[str, Any]],
    cells: Sequence[Cell],
    rep: LoadReport,
    n_expected: int,
    n_missing: int,
    n_unjudged: int,
    n_empty: int,
    spend: Spend,
    extras: dict[str, Any],
    chance_label: str,
    skipped_extra: int = 0,
    config_extra: dict[str, Any] | None = None,
    n_items: int | None = None,
    pinned: bool | None = None,
) -> FamilyResult:
    pinned = args.judge.pinned if pinned is None else pinned
    decided = [r for r in rows if r["pass"] is not None]
    passes = [1.0 if r["pass"] else 0.0 for r in decided]
    return FamilyResult(
        family=name,
        metric="pass_rate",
        value=sum(passes) / len(passes) if passes else None,
        ci95=bootstrap_ci(passes) if passes else None,
        n_items=len(rows),
        higher_is_better=True,
        chance=None,
        chance_label=chance_label,
        complete=bool(cells)
        and completeness(
            pinned=pinned,
            subset=is_subset(args),
            n_expected=n_expected,
            n_missing=n_missing,
            n_unjudged=n_unjudged,
            n_empty=n_empty,
            n_items=n_items,
        ),
        pinned_instrument=pinned,
        config=base_config(args, prompt_version, kind=rep.kind or "prose", **(config_extra or {})),
        counts=base_counts(
            n_expected=n_expected,
            n_missing=n_missing,
            n_unjudged=n_unjudged,
            n_empty=n_empty,
            skipped_rows=sum(rep.skipped.values()) + skipped_extra,
            spend=spend,
        ),
        extras={
            **{k: v for k, v in reads.extras_of(args).items() if v},
            **extras,
            "n_items_decided": len(decided),
            "n_items_undecided": len(rows) - len(decided),
        },
        rows=rows,
    )
