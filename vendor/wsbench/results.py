import json
import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Self

SCHEMA_VERSION = 1


MACRO_METRICS: frozenset[str] = frozenset({"pass_rate", "pair_rate"})
_COUNT_KEYS = (
    "n_expected_cells",
    "n_missing_cells",
    "n_unjudged_cells",
    "n_empty_cells",
    "skipped_rows",
    "spend_usd",
)


@dataclass
class FamilyResult:
    family: str
    metric: str
    value: float | None
    ci95: tuple[float, float] | None
    n_items: int
    higher_is_better: bool
    chance: float | None
    chance_label: str | None
    complete: bool
    pinned_instrument: bool
    config: dict
    counts: dict
    extras: dict = field(default_factory=dict)
    rows: list[dict] = field(default_factory=list)

    def to_json(self) -> dict:
        return {
            "schema_version": SCHEMA_VERSION,
            "family": self.family,
            "complete": self.complete,
            "pinned_instrument": self.pinned_instrument,
            "config": self.config,
            "n_items": self.n_items,
            "counts": {k: self.counts.get(k) for k in _COUNT_KEYS},
            "numbers": {
                "metric": self.metric,
                "value": self.value,
                "ci95": list(self.ci95) if self.ci95 is not None else None,
                "chance": self.chance,
                "chance_label": self.chance_label,
                "higher_is_better": self.higher_is_better,
                "extras": self.extras,
            },
            "rows": self.rows,
        }

    @classmethod
    def from_json(cls, d: dict) -> Self:
        if d.get("schema_version") != SCHEMA_VERSION:
            raise ValueError(
                f"results schema_version {d.get('schema_version')!r} != {SCHEMA_VERSION}"
            )
        num = d["numbers"]
        ci = num.get("ci95")
        return cls(
            family=d["family"],
            metric=num["metric"],
            value=num.get("value"),
            ci95=(float(ci[0]), float(ci[1])) if ci is not None else None,
            n_items=d["n_items"],
            higher_is_better=num["higher_is_better"],
            chance=num.get("chance"),
            chance_label=num.get("chance_label"),
            complete=d["complete"],
            pinned_instrument=d["pinned_instrument"],
            config=d.get("config", {}),
            counts=d.get("counts", {}),
            extras=num.get("extras", {}) or {},
            rows=d.get("rows", []) or [],
        )


def bootstrap_ci(
    values: Sequence[float], *, n_resamples: int = 1000, seed: int = 0
) -> tuple[float, float]:
    vals = list(values)
    if not vals:
        raise ValueError("bootstrap_ci: no values")
    if len(vals) == 1:
        return (vals[0], vals[0])
    rng = random.Random(seed)
    n = len(vals)
    means = sorted(sum(rng.choices(vals, k=n)) / n for _ in range(n_resamples))
    lo = means[round(0.025 * (n_resamples - 1))]
    hi = means[round(0.975 * (n_resamples - 1))]
    return (lo, hi)


def write_results(out_dir: Path, result: FamilyResult) -> Path:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "results.json"
    path.write_text(json.dumps(result.to_json(), indent=1, ensure_ascii=False), encoding="utf-8")
    return path


def read_results(out_dir: Path) -> FamilyResult:
    from dataclasses import replace

    from wsbench.registry import canonical, stored_family

    path = Path(out_dir) / "results.json"
    result = FamilyResult.from_json(json.loads(path.read_text(encoding="utf-8")))
    family = stored_family(canonical(result.family), result.config.get("prompt_version"))
    return result if family == result.family else replace(result, family=family)


def completeness(
    *,
    pinned: bool,
    subset: bool,
    n_expected: int,
    n_missing: int,
    n_unjudged: int,
    n_empty: int,
    n_items: int | None = None,
) -> bool:
    return (
        pinned
        and not subset
        and n_missing == 0
        and n_unjudged == 0
        and n_empty <= 0.05 * (n_expected if n_items is None else n_items)
    )


def adapted_exclusions() -> dict[str, str]:
    import json
    import os
    from pathlib import Path

    from wsbench.registry import BANK_ROOT_ENV, LEGACY_FAMILY_NAMES, REPO_ROOT

    root = os.environ.get(BANK_ROOT_ENV)
    if not root:
        return {}
    path = (Path(root) if Path(root).is_absolute() else REPO_ROOT / root) / "report.json"
    if not path.exists():
        return {}
    fams = json.loads(path.read_text(encoding="utf-8")).get("families", {})
    out: dict[str, str] = {}


    for f, e in sorted(fams.items(), key=lambda kv: kv[0] not in LEGACY_FAMILY_NAMES):
        key = LEGACY_FAMILY_NAMES.get(f, f)
        if e.get("exclude_from_macro"):
            out[key] = str(e.get("note") or "excluded by the adapted set")[:80]
        elif f == key:
            out.pop(key, None)
    return out


ATI_SCOPE = "anti_text_inversion"
SUMMARY_LEGEND = (
    "† summarize-then-judge (one judged summary per item; the default since plan 0024). Its "
    "prompt-only floor is the summary-mode one, drawn only beside a row with the same summary "
    "instrument and digest settings, as is the logit-lens L63 floor (plan 0071, the logit-lens "
    "floor plan; registered-bank rows only); its "
    "lucky-guessing floor is the per-item one."
)


SummaryCell = tuple[dict | None, str]
ATI_MACRO_MIN_ITEMS = 20


ATI_MACRO_EXCEPTIONS: dict[str, str] = {
    "poetry": "16 survivors; explicit exception to the n >= 20 minimum (Camila 2026-11-08)",
    "model_multihop": "22 survivors (pinned panel entry); always included (Camila 2026-11-08)",
}


NOT_MEASURABLE_SHARE = 0.20


PAIRED_FAMILIES: dict[str, str] = {}


def undecided_share(r: FamilyResult) -> float | None:
    k = r.extras.get("n_items_undecided")
    if not isinstance(k, int) or not r.n_items:
        return None
    return k / r.n_items


def not_measurable(r: FamilyResult) -> bool:
    share = undecided_share(r)
    return share is not None and share > NOT_MEASURABLE_SHARE


def decided_outcomes(rows: Sequence[Mapping[str, Any]], n_items: int | None = None) -> dict:
    out: dict[str, bool] = {}
    for row in rows:
        i = row.get("id", row.get("item"))
        if not isinstance(i, str):
            return {}
        if "pass" in row:
            v = row["pass"]
        elif "correct" in row:
            v = None if row.get("pick") in ("unsummarized", "api_fail") else row["correct"]
        else:
            return {}
        if i in out:
            return {}
        if v is not None:
            out[i] = bool(v)
    if n_items is not None and len({r.get("id", r.get("item")) for r in rows}) != n_items:
        return {}
    return out


DIRECTION_PAIR_FAMILIES = frozenset({"role_bound_association"})


def fold_direction_pairs(outcomes: Mapping[str, bool]) -> dict[str, bool]:
    dirs: dict[str, dict[str, bool]] = {}
    for i, ok in outcomes.items():
        pid, _sep, d = i.rpartition("-")
        if pid and d in ("ab", "ba"):
            dirs.setdefault(pid, {})[d] = ok
    return {pid: dv["ab"] and dv["ba"] for pid, dv in dirs.items() if len(dv) == 2}


def on_shared_ids(a: Mapping[str, bool], b: Mapping[str, bool]) -> tuple[int, float, float] | None:
    ids = sorted(set(a) & set(b))
    if not ids:
        return None
    return len(ids), sum(a[i] for i in ids) / len(ids), sum(b[i] for i in ids) / len(ids)


def layer_union_check(
    all_layer: FamilyResult, single: Mapping[str, FamilyResult]
) -> dict[str, Any] | None:
    a = decided_outcomes(all_layer.rows, all_layer.n_items)
    if not a and all_layer.rows:
        return None
    by: dict[str, list[str]] = {}
    for tag, r in sorted(single.items()):
        for i, ok in decided_outcomes(r.rows, r.n_items).items():
            if ok:
                by.setdefault(i, []).append(tag)
    missing = {i: tags for i, tags in sorted(by.items()) if not a.get(i)}
    return {
        "n_union": len(by),
        "n_all": sum(a.values()),
        "n_missing": len(missing),
        "missing": missing,
        "undecided": sorted(i for i in missing if i not in a),
    }


NO_SHARED_BRACKET = frozenset({"hinted_cutoff"})


def shared_floor_text(r: FamilyResult, entry: Mapping[str, Any] | None, text: str) -> str:
    if r.family in NO_SHARED_BRACKET:
        return text
    if not entry or not isinstance(entry.get("decided"), dict):
        return text
    floor_ids, row_ids = entry["decided"], decided_outcomes(r.rows, r.n_items)
    if r.family in DIRECTION_PAIR_FAMILIES:
        floor_ids, row_ids = fold_direction_pairs(floor_ids), fold_direction_pairs(row_ids)
    got = on_shared_ids(floor_ids, row_ids)
    if got is None:
        return text
    n, floor, lens = got
    return f"{text} [{floor:.3f} vs row {lens:.3f} on {n} shared]"


OVERRIDE_LEGEND = (
    "Floors are drawn only beside rows judged by the family's current judge at its prompt version "
    "(regex-scored families excepted: their floors are regex-scored and always drawn). Summary "
    "rows (†) draw a prompt-only or logit-lens floor only when the row's prompt_version, digest "
    "settings (minus concurrency / timeout) and judge model match the frozen summary floor."
)


def _family_spec(family: str) -> Any:
    from wsbench import registry

    registry.load_all()
    return registry.FAMILIES.get(registry.canonical(family))


def on_family_judge(r: FamilyResult) -> bool:
    spec = _family_spec(r.family)
    judge = r.config.get("judge_model")
    if spec is None or judge is None:
        return r.pinned_instrument
    return judge == spec.judge.model or bool(spec.scorer and judge == spec.scorer)


def summary_floor_applies(r: FamilyResult, entry: dict | None) -> bool:
    if entry is not None:

        from wsbench.baselines import logit_lens, prompt_only

        if entry.get("protocol") == logit_lens.PROTOCOL:

            return logit_lens.floor_applies(entry, r.config)
        return prompt_only.summary_floor_applies(entry, r.config)
    spec = _family_spec(r.family)
    return bool(spec is not None and spec.scorer) or on_family_judge(r)


def summary_floor_not_measurable(r: FamilyResult, entry: dict | None) -> bool:
    if entry is None or not entry.get("not_measurable"):
        return False
    from wsbench.baselines import prompt_only

    return prompt_only.summary_floor_matches(entry, r.config)


def floor_applies(r: FamilyResult) -> bool:
    spec = _family_spec(r.family)
    if spec is None:
        return r.pinned_instrument
    if spec.scorer:
        return True

    pvs = {r.config.get("prompt_version"), r.config.get("registered_prompt_version")}
    return on_family_judge(r) and spec.judge.prompt_version in pvs


def macro(
    results: Sequence[FamilyResult],
    superseded: Mapping[str, str] | None = None,
    held_out: Mapping[str, str] | None = None,
    removed: Mapping[str, str] | None = None,
    retired: Mapping[str, str] | None = None,
) -> dict:
    if superseded is None or held_out is None or removed is None:
        from wsbench import registry

        superseded = registry.superseded() if superseded is None else superseded
        held_out = registry.not_in_macro() if held_out is None else held_out
        removed = registry.REMOVED_FAMILIES if removed is None else removed
    if retired is None:
        from wsbench import registry

        retired = registry.RETIRED_FAMILIES
    included: list[FamilyResult] = []
    excluded: list[dict[str, str]] = []
    skip = adapted_exclusions()
    modes = sorted({str(r.config.get("reads", "full")) for r in results})
    if len(modes) > 1:
        raise SystemExit(f"macro: results mix reads modes {modes}; report one mode at a time")
    ati_gates = sorted(
        {
            str(r.extras.get("ati_gate"))
            for r in results
            if r.config.get("scope") == ATI_SCOPE
            and r.extras.get("ati_gate") in _adapted_ati_gates()
        }
    )
    if len(ati_gates) > 1:
        raise SystemExit(f"macro: ATI rows mix adapted gates {ati_gates}; report one at a time")
    from wsbench import fast


    if len({r.config.get("scope") == fast.SCOPE for r in results}) > 1:
        raise SystemExit("macro: results mix fast and non-fast rows")

    summary_run = any(r.config.get("aggregate") == "summary" for r in results)
    for r in results:
        if r.family in removed:
            excluded.append({"family": r.family, "reason": "removed", "why": removed[r.family]})
        elif r.family in retired:
            excluded.append({"family": r.family, "reason": "retired", "why": retired[r.family]})
        elif r.family in superseded:
            excluded.append(
                {"family": r.family, "reason": "superseded", "by": superseded[r.family]}
            )
        elif r.family in held_out:
            excluded.append(
                {"family": r.family, "reason": "not in macro", "why": held_out[r.family]}
            )
        elif r.family in skip:
            excluded.append({"family": r.family, "reason": "adapted set: " + skip[r.family]})
        elif r.metric not in MACRO_METRICS:
            excluded.append({"family": r.family, "reason": "metric"})
        elif not on_family_judge(r):
            excluded.append(
                {"family": r.family, "reason": "judge", "why": str(r.config.get("judge_model"))}
            )
        elif not r.complete:
            excluded.append({"family": r.family, "reason": "incomplete"})
        elif r.value is None:
            excluded.append({"family": r.family, "reason": "no value"})
        elif not_measurable(r):
            share = undecided_share(r) or 0.0
            excluded.append(
                {"family": r.family, "reason": "not measurable", "why": f"{share:.0%} undecided"}
            )
        elif summary_run and r.config.get("aggregate") != "summary":
            excluded.append({"family": r.family, "reason": "native under aggregate=summary"})
        elif r.config.get("scope") == ATI_SCOPE and (stale := _stale_ati_gate(r)) is not None:
            excluded.append({"family": r.family, "reason": f"stale ATI gate ({stale})"})
        elif r.config.get("scope") == ATI_SCOPE and (old := _stale_ati_subset(r)) is not None:
            excluded.append({"family": r.family, "reason": f"stale ATI subset ({old})"})
        elif (
            r.config.get("scope") == ATI_SCOPE
            and min(r.extras.get("ati_n_ids", r.n_items), r.n_items) < ATI_MACRO_MIN_ITEMS
            and not _ati_exception(r)
        ):


            excluded.append({"family": r.family, "reason": f"n<{ATI_MACRO_MIN_ITEMS} (ATI)"})
        elif r.config.get("scope") == fast.SCOPE and _stale_fast_subset(r):
            old = r.config.get("fast_subset")
            excluded.append({"family": r.family, "reason": f"stale fast subset ({old})"})
        else:
            included.append(r)
    value = sum(r.value for r in included) / len(included) if included else None
    out = {"value": value, "families": [r.family for r in included], "excluded": excluded}
    from wsbench.baselines import text_inversion


    if any(
        r.config.get("scope") == ATI_SCOPE
        and r.extras.get("ati_gate") == text_inversion.GATE_VERSION
        for r in results
    ):
        out["ati_subset"] = text_inversion.SUBSET_VERSION
    if ati_gates:
        out["ati_gate"] = ati_gates[0]
    if any(r.config.get("scope") == fast.SCOPE for r in results):
        out["fast_subset"] = fast.VERSION
    return out


def _adapted_ati_gates() -> tuple[str, ...]:
    from wsbench.baselines import text_inversion

    return text_inversion.ADAPTED_GATES


def _ati_exception(r: FamilyResult) -> bool:
    from wsbench.baselines import text_inversion

    if r.n_items < r.extras.get("ati_n_ids", r.n_items):
        return False
    gate = r.extras.get("ati_gate")
    if r.family in ATI_MACRO_EXCEPTIONS and gate == text_inversion.GATE_VERSION:
        return True


    return gate in text_inversion.ADAPTED_GATES and bool(r.extras.get("ati_macro_exception"))


def _stale_fast_subset(r: FamilyResult) -> bool:
    from wsbench import fast

    v = r.config.get("fast_subset")
    return v != fast.VERSION and not (v in fast.COMPATIBLE and r.family in fast.subset())


def _stale_ati_subset(r: FamilyResult) -> str | None:
    from wsbench.baselines import text_inversion

    v = r.extras.get("ati_subset")
    if r.extras.get("ati_gate") != text_inversion.GATE_VERSION:
        return None
    return None if v is None or v == text_inversion.SUBSET_VERSION else str(v)


def _stale_ati_gate(r: FamilyResult) -> str | None:
    from wsbench.baselines import text_inversion

    gate = r.extras.get("ati_gate")
    return None if gate in text_inversion.BANK_SHA_GATES else str(gate)


def _fmt(v: float | None) -> str:
    return "—" if v is None else f"{v:.3f}"


def _fmt_ci(ci: tuple[float, float] | None) -> str:
    return "—" if ci is None else f"[{ci[0]:.3f}, {ci[1]:.3f}]"


def _yn(b: bool) -> str:
    return "yes" if b else "no"


ALT_JUDGE_LEGEND = (
    "Opt-in judge column (`wsbench report alt_judge=<dir>`): the same readouts judged with "
    "another judge model (`wsbench run ... judge_model=<model>`), drawn only beside a row with the "
    "same family instrument (prompt_version), digest settings, layers and read mode, the same "
    "readouts (reader, sampling, bank version), and a different judge. Never in the macro; the "
    "family's pinned judge stays the headline."
)


_ALT_SAME_READOUTS = ("reader", "sampling", "bank_version")


def alt_judge_matches(r: FamilyResult, alt: FamilyResult) -> bool:
    from wsbench.reads import strip_reads

    a, b = r.config, alt.config
    summ = [
        {
            k: v
            for k, v in (c.get("summarizer") or {}).items()
            if k not in ("concurrency", "timeout")
        }
        for c in (a, b)
    ]
    return (
        alt.family == r.family
        and b.get("judge_model") not in (None, a.get("judge_model"))
        and strip_reads(str(b.get("prompt_version") or ""))
        == strip_reads(str(a.get("prompt_version") or ""))
        and a.get("reads", "full") == b.get("reads", "full")
        and a.get("aggregate") == b.get("aggregate")
        and summ[0] == summ[1]
        and (a.get("layers_judged") or None) == (b.get("layers_judged") or None)
        and all((a.get(k) or None) == (b.get(k) or None) for k in _ALT_SAME_READOUTS)
        and not b.get("items")
        and not b.get("limit")
    )


def alt_judge_cell(r: FamilyResult, alt: FamilyResult | None) -> str:
    if alt is None or not alt_judge_matches(r, alt):
        return "—"
    judge = str(alt.config.get("judge_model"))

    gaps = alt_judge_gaps(alt)
    tail = f"; {gaps} cells unjudged or missing" if gaps else ""
    und = alt.extras.get("n_items_undecided") or alt.extras.get("n_pairs_undecided")
    tail += f"; {und} undecided" if isinstance(und, int) and und > 0 else ""
    return f"{_fmt(alt.value)} {_fmt_ci(alt.ci95)} ({judge}; n={alt.n_items}{tail})"


def alt_judge_gaps(alt: FamilyResult) -> int:
    return sum(int(alt.counts.get(k) or 0) for k in ("n_missing_cells", "n_unjudged_cells"))


def markdown_table(
    results: Sequence[FamilyResult],
    macro_row: dict | None,
    *,
    floors: Mapping[str, Mapping[str, str]] | None = None,
    summary_floors: Mapping[str, Mapping[str, SummaryCell]] | None = None,
    removed: Mapping[str, str] | None = None,
    alt_judge: Mapping[str, FamilyResult] | None = None,
) -> str:
    if removed is None:
        from wsbench import registry

        removed = registry.REMOVED_FAMILIES
    cols = list(floors or {})
    extra = "".join(f" {c} |" for c in cols)
    if alt_judge is not None:
        extra += " opt-in judge |"
    lines = [
        f"| family | metric | value | 95% CI | n | chance |{extra} judge | pinned | complete |",
        "|---|---|---|---|---|---|"
        + "---|" * (len(cols) + (alt_judge is not None))
        + "---|---|---|",
    ]
    summary_rows = override_rows = False
    for r in results:
        if r.family in removed:
            continue
        chance = _fmt(r.chance) + (f" ({r.chance_label})" if r.chance_label else "")
        summ = r.config.get("aggregate") == "summary"
        summary_rows = summary_rows or summ


        override = bool(cols) and not summ and not floor_applies(r)
        cells = []
        for c in cols:
            if summ:
                entry, text = (summary_floors or {}).get(c, {}).get(r.family, (None, "—"))
                ok = text != "—" and summary_floor_applies(r, entry)

                nm = text != "—" and not ok and summary_floor_not_measurable(r, entry)

                override = override or (text != "—" and not ok and not nm)
                cells.append(shared_floor_text(r, entry, text) if ok else text if nm else "—")
            else:
                cells.append("—" if override else (floors or {})[c].get(r.family, "—"))
        override_rows = override_rows or override
        if alt_judge is not None:
            cells.append(alt_judge_cell(r, alt_judge.get(r.family)))
        lucky = "".join(f" {x} |" for x in cells)
        judge = str(r.config.get("judge_model", "?"))
        metric = r.metric if r.higher_is_better else f"{r.metric} (lower is better)"
        k = r.extras.get("n_items_without_readouts")
        n = f"{r.n_items}" + (f" ({k} no readouts)" if isinstance(k, int) and k > 0 else "")
        u = r.extras.get("n_items_undecided")
        if isinstance(u, int):
            n += f" ({u} undecided{'; not measurable' if not_measurable(r) else ''})"
        lines.append(
            f"| {r.family}{' †' if summ else ''} | {metric} | {_fmt(r.value)} | "
            f"{_fmt_ci(r.ci95)} | {n} | "
            f"{chance} |{lucky} {judge} | {_yn(r.pinned_instrument)} | {_yn(r.complete)} |"
        )
    if macro_row is not None:
        n_fam = len(macro_row.get("families", []))
        excluded = macro_row.get("excluded", [])
        excl = ", ".join(f"{e['family']} ({e['reason']})" for e in excluded)
        pad = " — |" * (len(cols) + (alt_judge is not None))

        sub = f" ({macro_row['ati_subset']})" if macro_row.get("ati_subset") else ""
        if macro_row.get("ati_gate"):
            sub += f" ({macro_row['ati_gate']})"
        lines.append(
            f"| **macro** | pass_rate | {_fmt(macro_row.get('value'))} | — | {n_fam} families{sub} "
            f"| — |{pad} — | — | excluded: {excl or 'none'} |"
        )
        if excluded:
            by_family = {r.family: r for r in results}
            lines.append("")
            lines.append("Not in macro:")
            for e in excluded:
                reason = e["reason"]
                if reason == "metric" and e["family"] in by_family:
                    reason = f"metric ({by_family[e['family']].metric})"
                elif reason == "superseded" and e.get("by"):
                    reason = f"superseded by {e['by']}"
                elif reason in ("removed", "retired") and e.get("why"):
                    reason = f"{reason} ({e['why']})"
                elif reason == "judge" and e.get("why"):
                    reason = f"judged by {e['why']}, not the family's judge"
                elif reason == "not in macro" and e.get("why"):
                    reason = f"not in macro ({e['why']})"
                elif reason == "not measurable" and e.get("why"):
                    reason = f"not measurable ({e['why']}; more than 20% of the items)"
                lines.append(f"- {e['family']}: {reason}")
    by_family = {r.family: r for r in results}
    for alt, main in PAIRED_FAMILIES.items():
        if alt in by_family and main in by_family:
            a, m = by_family[alt], by_family[main]
            got = on_shared_ids(
                decided_outcomes(m.rows, m.n_items), decided_outcomes(a.rows, a.n_items)
            )
            if got is not None:
                n, vm, va = got
                lines.append("")
                lines.append(
                    f"{main} vs {alt} on the {n} ids decided in both: {vm:.3f} vs {va:.3f}"
                )
    if summary_rows:
        lines.append("")
        lines.append(SUMMARY_LEGEND)
    if override_rows:
        lines.append("")
        lines.append(OVERRIDE_LEGEND)
    if alt_judge is not None:
        lines.append("")
        lines.append(ALT_JUDGE_LEGEND)
    return "\n".join(lines) + "\n"
