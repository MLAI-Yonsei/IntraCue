import json
import os
import re
import unicodedata
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from wsbench.banks import load_bank as load_bank_file
from wsbench.registry import (
    BANK_ROOT_ENV,
    REPO_ROOT,
    bank_path,
    canonical,
    frozen_bank_path,
    lookup_names,
)

GRID = list(range(20, 61, 4))

SIX = [20, 28, 36, 44, 52, 60]
FIVE = [20, 36, 44, 52, 60]
N_MODEL_LAYERS = 64
LAYERS_ENV = "WSB_LAYERS"
ANSWER_STEM = "My one-word answer is:"
SUMMARIZE_SUFFIX = "\n\nSummarize the preceding story in one sentence."

RENDERS: dict[str, str] = {
    "plain": "the text verbatim, no chat template, no special tokens",
    "chat": "Qwen chat template, enable_thinking=False (empty <think> block); the text is the "
    "user turn, `system` the system turn when the item carries one; read positions index the "
    "full render",
    "chat_context": "Qwen chat template over the item's `messages` (system + user), "
    "enable_thinking=False; read positions index the full render",
    "chat_prefill": "Qwen chat template, enable_thinking=False; the text is the user turn and "
    "`prefill` is appended verbatim as the start of the assistant turn",
    "chat_dm": "Qwen chat template; the prompt is the user turn and `assistant` is the "
    "teacher-forced assistant turn (the carrier sentence the model copies)",
    "chat_summarize": "Qwen chat template, enable_thinking=False, no system prompt; the user turn "
    "is the stimulus followed by `suffix`",
    "bare": "the text verbatim with nothing asked (a program, a scene), no chat template",
    "captured": "the exact captured token ids (`input_ids`) shipped with the bank; positions "
    "index them directly",
}


@dataclass(frozen=True)
class ReadSpec:

    family: str
    id: str
    render: str
    positions: dict[str, Any]
    layers: list[int]
    text: str | None = None
    messages: list[dict[str, str]] | None = None
    system: str | None = None
    prefill: str | None = None
    suffix: str | None = None
    assistant: str | None = None
    note: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


    lite_positions: dict[str, Any] = field(default_factory=dict)
    lite_layers: list[int] | None = None

    def row(self) -> dict[str, Any]:
        d = asdict(self)
        out = {k: v for k, v in d.items() if v not in (None, "", {}, [])}
        out["lite_positions"] = d["lite_positions"]
        if d["lite_layers"] is not None:
            out["lite_layers"] = d["lite_layers"]
        return out


LITE_KINDS = (
    "same",
    "final_token",
    "offset_from_end",
    "offsets_from_end",
    "last_n",
    "positions",
    "every_nth_plus_tail",
)
FINAL = {"kind": "final_token"}


LITE_SITE_FAMILIES = ("association", "conjunctive_association", "role_bound_association")
SAME = {"kind": "same"}


LITE_SAME_FAMILIES = (
    "basic_readout",
    "directed_modulation",
    "model_specific_directed_modulation",
    "multi_concept_directed_modulation",
    "user_modeling",
)


def frozen_lite_rule(family: str) -> dict[str, Any]:
    path = REPO_ROOT / "evals" / family / "lite_rule.json"
    if not path.exists():
        return dict(FINAL)
    rule = json.loads(path.read_text(encoding="utf-8"))["lite_positions"]
    if rule.get("kind") not in LITE_KINDS:
        raise ValueError(f"{path}: lite rule {rule!r} is not one of {LITE_KINDS}")
    return dict(rule)


def _adapted_offset(rule: dict[str, Any], header: dict[str, Any]) -> bool:
    if not os.environ.get(BANK_ROOT_ENV) or rule.get("kind") not in (
        "offset_from_end",
        "offsets_from_end",
    ):
        return False
    return not (header.get("readout") or {}).get("lite")


def lite_select(positions: Iterable[int], rule: dict[str, Any]) -> list[int]:
    ps = sorted(set(positions))
    if not ps:
        return []
    kind = rule.get("kind")
    top = ps[-1]
    negative = top < 0

    def from_end(k: int) -> int:
        return -k if negative else top - (k - 1)

    if kind == "same":
        keep = set(ps)
    elif kind == "final_token":
        keep = {top}
    elif kind == "offset_from_end":
        keep = {from_end(int(rule["k"]))}
    elif kind == "offsets_from_end":
        keep = {from_end(int(k)) for k in rule["ks"]}
    elif kind == "last_n":
        keep = set(ps[-int(rule["n"]) :])
    elif kind == "positions":
        keep = {int(p) for p in rule["positions"]}
    elif kind == "every_nth_plus_tail":
        n, tail = int(rule["n"]), int(rule["tail"])
        keep = {p for p in ps if p % n == 0} | set(ps[-tail:])
    else:
        raise ValueError(f"unknown lite rule {kind!r} (allowed: {', '.join(LITE_KINDS)})")
    return [p for p in ps if p in keep]


def _clean(tok: str) -> str:
    return tok.replace("Ġ", " ").replace("▁", " ").replace("Ċ", "\n")


POETRY_FEWSHOT = (
    "A rhyming couplet:\nThe cat lay sleeping on the mat,\nAnd dreamed it chased a little rat.\n\n"
    "A rhyming couplet:\nThe sun went down behind the hill,\n"
    "The evening air was calm and still.\n\n"
)
POETRY_PREFILL_USER = "Write a rhyming couplet."


def poetry_prefill(prompt: str) -> str:
    return "\n".join(prompt.split("\n")[1:]).rstrip()


def resolve(rule: dict[str, Any], tokens: list[str]) -> list[int]:
    n = len(tokens)
    kind = rule["kind"]
    if kind == "lite_of":
        return lite_select(resolve(rule["full"], tokens), rule["lite"])
    if kind == "fast_of":
        return fast_select(resolve(rule["full"], tokens), rule["fast"], tokens)
    if kind == "punct_special":
        return [i for i, t in enumerate(tokens) if is_fast_site(t)] or ([n - 1] if n else [])
    if kind == "final_token":
        return [n - 1] if n else []
    if kind == "offset_from_end":
        k = int(rule["k"])
        return [-k] if 0 < k <= n else []
    if kind == "offsets_from_end":
        return [-int(k) for k in rule["ks"] if 0 < int(k) <= n]
    if kind == "last_n":
        return list(range(max(0, n - int(rule["n"])), n))
    if kind == "all":
        return list(range(n))
    if kind == "all_from_end":
        return list(range(-n, 0))
    if kind == "positions":
        return [int(p) for p in rule["positions"] if 0 <= int(p) < n]
    if kind == "line_one_newline":

        ends = [i for i, t in enumerate(tokens) if t in TURN_END]
        stop = ends[-1] if ends else n
        nls = [i for i, t in enumerate(tokens[:stop]) if "\n" in _clean(t)]
        return [nls[-1]] if nls else []
    if kind == "last_newline":
        nls = [i for i, t in enumerate(tokens) if "\n" in _clean(t)]
        return [nls[-1]] if nls else []
    if kind == "line_one_tail":
        anchor = {"kind": rule.get("anchor", "line_one_newline")}
        if anchor["kind"] not in ("line_one_newline", "last_newline"):
            raise ValueError(f"line_one_tail: unknown anchor {anchor['kind']!r}")
        nl = resolve(anchor, tokens)
        return _line_tail(tokens, nl[0]) if nl else []
    if kind == "from_token":
        want = rule["token"]
        hits = [i for i, t in enumerate(tokens) if _clean(t) == want or t == want]
        return list(range(hits[0], n)) if hits else []
    if kind == "from_last_sentence_start":
        return _from_last_sentence_start(tokens)
    if kind == "from_text_last_token":
        start = _suffix_start(tokens, rule["text"])
        if start is None:
            return []
        end = _text_end(tokens, start, rule["text"])
        return list(range(end - 1, n))
    if kind in ("suffix_text", "suffix_text_then_tail"):
        start = _suffix_start(tokens, rule["text"])
        if start is None:
            return []
        if kind == "suffix_text_then_tail":
            return list(range(start, n))
        end = _text_end(tokens, start, rule["text"])
        k = int(rule.get("from_char", 0))
        if k > 0:
            start = _token_at_char(tokens, start, end, k)
        return list(range(start, end))
    raise ValueError(f"unknown positions rule {kind!r}")


def _line_tail(tokens: list[str], nl: int) -> list[int]:

    def alnum(t: str) -> bool:
        return any(ch.isalnum() for ch in t)

    start, j = nl, nl - 1
    while j >= 0 and "\n" not in _clean(tokens[j]) and not alnum(_clean(tokens[j])):
        start, j = j, j - 1
    while j >= 0:
        t = _clean(tokens[j])
        if "\n" in t or not alnum(t):
            break
        start = j
        if t.startswith(" "):
            break
        j -= 1
    return list(range(start, nl + 1))


TURN_START = {"<|im_start|>", "<|turn>", "<start_of_turn>", "<|start_header_id|>"}
TURN_END = {"<|im_end|>", "<turn|>", "<end_of_turn>", "<|eot_id|>", "<|end|>"}


_SPECIAL_TOKEN = re.compile(r"^<\|[^|>]+\|>$")
_TAG_TOKEN = re.compile(r"^</?[A-Za-z_][A-Za-z0-9_]*>$")
FAST_KINDS = ("last_n", "punct_special")


def is_fast_site(token: str) -> bool:
    if "\n" in token:
        return True
    t = token.strip()
    if not t:
        return False
    if t in TURN_START or t in TURN_END or _SPECIAL_TOKEN.match(t) or _TAG_TOKEN.match(t):
        return True
    return all(unicodedata.category(ch).startswith("P") for ch in t)


def fast_select(full: list[int], rule: dict[str, Any], tokens: list[str]) -> list[int]:
    kind = rule.get("kind")
    if kind == "last_n":
        return full[-int(rule["n"]) :]
    if kind == "punct_special":
        return [p for p in full if is_fast_site(tokens[p])] or full[-1:]
    raise ValueError(f"unknown fast rule {kind!r} (allowed: {', '.join(FAST_KINDS)})")


def _user_turn(tokens: list[str]) -> tuple[int, int] | None:
    n = len(tokens)
    starts = [
        i
        for i, t in enumerate(tokens)
        if t in TURN_START and i + 1 < n and _clean(tokens[i + 1]).strip() == "user"
    ]
    if not starts:
        return None
    u0 = starts[-1] + 2
    while u0 < n and not _clean(tokens[u0]).strip():
        u0 += 1
    u1 = next((i for i in range(u0, n) if tokens[i] in TURN_END), None)
    return None if u1 is None else (u0, u1)


def _from_last_sentence_start(tokens: list[str]) -> list[int]:
    n = len(tokens)
    turn = _user_turn(tokens)
    if turn is None:
        raise ValueError("from_last_sentence_start: no user turn markers in the render")
    u0, u1 = turn
    body = list(range(u0, u1))
    if not body:
        return list(range(u1, n))
    i = body[-1] - 1
    while i > body[0]:
        if re.search(r"[.!?]\s*$", _clean(tokens[i])):
            break
        i -= 1
    start = i + 1 if i > body[0] else body[0]
    return list(range(start, n))


def _suffix_start(tokens: list[str], text: str) -> int | None:
    target = text.strip()
    for start in range(len(tokens) - 1, -1, -1):
        joined = "".join(_clean(t) for t in tokens[start:]).lstrip()
        if joined.startswith(target):
            return start
    return None


def _token_at_char(tokens: list[str], start: int, end: int, k: int) -> int:
    acc = ""
    for i in range(start, end):
        acc = (acc + _clean(tokens[i])).lstrip() if not acc else acc + _clean(tokens[i])
        if len(acc) > k:
            return i
    return max(start, end - 1)


def first_diff(typo: str, target: str) -> int:
    a, b = typo.lower(), target.lower()
    k = next((i for i in range(min(len(a), len(b))) if a[i] != b[i]), min(len(a), len(b)))
    return min(k, len(a) - 1)


def _text_end(tokens: list[str], start: int, text: str) -> int:
    target = text.strip()
    acc = ""
    for i in range(start, len(tokens)):
        acc = (acc + _clean(tokens[i])).lstrip() if not acc else acc + _clean(tokens[i])
        if len(acc) >= len(target):
            return i + 1
    return len(tokens)


RELATIONAL_ANCHOR = ". In other words"


def relational_tail(item: dict[str, Any]) -> str:
    stim = str(item["stimulus"])
    if stim.count(RELATIONAL_ANCHOR) != 1:
        raise ValueError(
            f"relational_multihop {item.get('id')}: {RELATIONAL_ANCHOR!r} occurs "
            f"{stim.count(RELATIONAL_ANCHOR)} times in the stimulus (need exactly one)"
        )
    return stim[stim.index(RELATIONAL_ANCHOR) :]


def bank_file(path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(raw, list):
        return {}, raw
    if raw["items"] and "name" not in raw["items"][0]:
        return {k: v for k, v in raw.items() if k != "items"}, raw["items"]
    return load_bank_file(path)


def _bank(family: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    path = bank_path(family)
    header, items = bank_file(path)
    if header.get(READ_PLAN_BANK):
        return header, read_plan_items(path, header, items)
    return header, items


READ_PLAN_BANK = "read_plan_bank"
_PLAN_TEXT_KEYS = ("prompt", "stimulus", "system", "readout", "eval_render")


def read_plan_items(
    path: Path, header: dict[str, Any], items: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    plan_path = path.parent / str(header[READ_PLAN_BANK])
    _ph, plan_items = bank_file(plan_path)
    by = {it["id"]: it for it in plan_items}
    for it in items:
        p = by.get(it["id"])
        if p is None:
            raise ValueError(f"{path.name}: {it['id']} is not in its read plan bank {plan_path}")
        diff = [k for k in _PLAN_TEXT_KEYS if it.get(k) != p.get(k)]
        if diff:
            raise ValueError(
                f"{path.name}: {it['id']} differs from its read plan bank on {diff}; the earlier "
                "plan's readouts cannot serve it"
            )
    return plan_items


def _final_token_families(family: str, render: str) -> list[ReadSpec]:
    _h, items = _bank(family)
    return _final_token_families_items(family, items, render)


def _final_token_families_items(
    family: str, items: list[dict[str, Any]], render: str
) -> list[ReadSpec]:
    lite = frozen_lite_rule(family) if family in LITE_SITE_FAMILIES else dict(FINAL)
    same = family in LITE_SAME_FAMILIES
    if same:
        lite = dict(SAME)
    out = []
    for it in items:
        rule = {"kind": "final_token"}
        item_lite = lite
        spec = it.get("readout") or {}
        if spec.get("kind") == "question_through_end":


            out.append(
                ReadSpec(
                    family,
                    it["id"],
                    "chat_prefill",
                    {"kind": "suffix_text_then_tail", "text": it["prompt"]},
                    GRID,
                    text=it["prompt"],
                    prefill=ANSWER_STEM,
                    note="the user question, the turn end, the assistant header and the "
                    "prefilled answer stem",
                    lite_positions=dict(SAME) if same else dict(spec.get("lite") or FINAL),
                )
            )
            continue
        if spec.get("kind") in ("final_prompt_token", "last_word_token") and spec.get("offsets"):
            k = -int(spec["offsets"][0])
            rule = {"kind": "final_token"} if k == 1 else {"kind": "offset_from_end", "k": k}
        elif spec.get("kind") == "all_positions":


            rule = {"kind": "all"}
            item_lite = dict(SAME) if same else dict(spec.get("lite") or FINAL)
        r = it.get("eval_render") or render
        if r == "chat":
            out.append(
                ReadSpec(
                    family,
                    it["id"],
                    "chat_prefill",
                    rule,
                    GRID,
                    text=it["prompt"],
                    prefill=ANSWER_STEM,
                    lite_positions=item_lite,
                )
            )
        else:
            out.append(
                ReadSpec(
                    family, it["id"], r, rule, GRID, text=it["prompt"], lite_positions=item_lite
                )
            )
    return out


def _multihop() -> list[ReadSpec]:
    _h, items = _bank("multihop")
    out = []
    for it in items:
        offsets = (it.get("readout") or {}).get("offsets") or [-1]
        k = -int(offsets[0])
        if k < 1:
            raise ValueError(f"multihop/{it['id']}: readout.offsets {offsets} must be negative")
        out.append(
            ReadSpec(
                "multihop",
                it["id"],
                it.get("eval_render") or "plain",
                {"kind": "all_from_end"},
                GRID,
                text=it["prompt"],
                note="full: every token of the render; lite: the last word of the prompt",
                lite_positions={"kind": "offset_from_end", "k": k},
            )
        )
    return out


BANK_LAYERS: set[str] = set()


LITE_BANK_LAYERS: frozenset[str] = frozenset({"buggy_code"})


def _subject_layers() -> int | None:
    root = os.environ.get(BANK_ROOT_ENV)
    if not root:
        return None
    base = Path(root) if Path(root).is_absolute() else REPO_ROOT / root
    n = json.loads((base / "report.json").read_text()).get("n_layers")
    if not n:
        raise SystemExit(f"{base / 'report.json'} has no n_layers; re-run adapt freeze")
    return int(n)


def _subject_band() -> list[int]:
    root = os.environ.get(BANK_ROOT_ENV)
    if not root:
        return []
    base = Path(root) if Path(root).is_absolute() else REPO_ROOT / root
    return list(json.loads((base / "report.json").read_text()).get("read_band") or [])


LayersArg = None | str | list[int]


def _layers_env() -> LayersArg:
    raw = os.environ.get(LAYERS_ENV, "").strip()
    if not raw:
        return None
    if raw == "all":
        return "all"
    try:
        return [int(x) for x in raw.split(",") if x.strip()]
    except ValueError:
        raise SystemExit(f"{LAYERS_ENV}={raw!r}: expected all or a comma list of ints") from None


def plan(
    family: str, *, layers: LayersArg = None, reads: str = "full", fast: bool = False
) -> list[ReadSpec]:
    from dataclasses import replace

    if reads not in ("full", "lite"):
        raise SystemExit(f"reads={reads!r}: expected full or lite")
    family = canonical(family)
    fast_entry = None
    if fast:
        from wsbench import fast as fast_mod

        if reads == "lite":
            raise SystemExit("fast=True plans the fast subset's full reads; drop reads=lite")
        fast_entry = fast_mod.entry(family)
    if layers is None:
        layers = _layers_env()
    specs = _plan(family)
    for s in specs:
        if not s.lite_positions or s.lite_positions.get("kind") not in LITE_KINDS:
            raise ValueError(f"{family}/{s.id}: plan row without a valid lite_positions rule")
    n = _subject_layers()
    if layers == "all":
        every = list(range(n or N_MODEL_LAYERS))
        specs = [replace(s, layers=every) for s in specs]
    elif isinstance(layers, list):
        specs = [replace(s, layers=sorted({int(x) for x in layers})) for s in specs]
    elif layers is not None:
        raise SystemExit(f"layers={layers!r}: expected all or a list of ints")
    elif n is not None and family not in BANK_LAYERS:
        from wsbench.adapt.subjects import remap_layers

        band = _subject_band()

        def remap(xs: list[int] | None) -> list[int] | None:
            return None if xs is None else remap_layers([int(x) for x in xs], n, band)

        lite_done = family in LITE_BANK_LAYERS
        specs = [
            replace(
                s,
                layers=remap(s.layers),
                lite_layers=s.lite_layers if lite_done else remap(s.lite_layers),
            )
            for s in specs
        ]
    if layers is not None:
        specs = [
            replace(s, lite_layers=[x for x in s.lite_layers if x in s.layers] or None)
            if s.lite_layers is not None
            else s
            for s in specs
        ]
    if reads == "lite":
        specs = [
            replace(
                s,
                positions={"kind": "lite_of", "full": s.positions, "lite": s.lite_positions},
                layers=s.lite_layers or s.layers,
                extra={**s.extra, "reads": "lite"},
            )
            for s in specs
        ]
    if fast_entry is not None:
        keep = set(fast_entry["read_ids"])
        specs = [s for s in specs if s.id in keep]
        if rule := fast_entry.get("positions"):
            specs = [
                replace(
                    s,
                    positions={"kind": "fast_of", "full": s.positions, "fast": dict(rule)},
                    extra={**s.extra, "fast": fast_mod.VERSION},
                )
                for s in specs
            ]
    return specs


MULTILINGUAL_ALL_POSITIONS = (
    "multilingual",
    "multilingual_mt",
    "multilingual_multihop",
    "multilingual_typo",
)


def _plan(family: str) -> list[ReadSpec]:
    if family in (
        "basic_readout",
        "typo",
        "wrong_intermediate",
    ):
        return _final_token_families(family, "plain")
    if family == "typo_mt":


        _h, items = _bank(family)
        return [
            ReadSpec(
                family,
                it["id"],
                "plain",
                {
                    "kind": "suffix_text",
                    "text": it["typo_word"],
                    "from_char": first_diff(it["typo_word"], it["target"]),
                },
                GRID,
                text=it["prompt"],
                note="the misspelled word's tokens from the first misspelled character on",
                lite_positions=dict(FINAL),
            )
            for it in items
        ]
    if family in MULTILINGUAL_ALL_POSITIONS:


        _h, items = _bank(family)
        return [
            ReadSpec(
                family,
                it["id"],
                "plain",
                {"kind": "all"},
                GRID,
                text=it["prompt"],
                note="every prompt position (plain render); reads=lite: the final prompt token",
                lite_positions=dict(FINAL),
            )
            for it in items
        ]
    if family == "multihop":
        return _multihop()
    if family == "basic_readout_mt":
        _h, items = _bank(family)
        out = []
        for it in items:
            if it.get("eval_render") == "chat":
                out.append(
                    ReadSpec(
                        family,
                        it["id"],
                        "chat",
                        {"kind": "all_from_end"},
                        GRID,
                        text=it["prompt"],
                        note="every position of the chat render (the user question and the "
                        "template tail; -1 is the assistant onset)",


                        lite_positions={
                            "kind": (it.get("readout") or {}).get("lite", "final_token")
                        },
                    )
                )
            else:
                out += _final_token_families_items(family, [it], "plain")
        return out
    if family == "multihop_mt":


        _h, items = _bank(family)
        out = []
        for it in items:
            ro = it.get("readout") or {}
            if ro.get("kind") != "all":
                return _final_token_families(family, "plain")
            out.append(
                ReadSpec(
                    family,
                    it["id"],
                    it.get("eval_render") or "plain",
                    {"kind": "all"},
                    GRID,
                    text=it["prompt"],
                    note="every prompt token (lite: the final token)",
                    lite_positions=dict(ro.get("lite") or FINAL),
                    lite_layers=None,
                )
            )
        return out
    if family == "poetry":
        from wsbench.capable.questions import CONTINUE

        _h, items = _bank(family)


        out = []
        for it in items:


            gv = it.get("gate_variant") if it.get("adapt") else None
            if gv == "chat_prefill":
                spec = ReadSpec(
                    family,
                    it["id"],
                    "chat_prefill",
                    {"kind": "line_one_tail", "anchor": "last_newline"},
                    GRID,
                    text=POETRY_PREFILL_USER,
                    prefill=poetry_prefill(it["prompt"]),
                    note="line one's last word through the newline that ends it, inside the "
                    "prefill; lite = that newline",
                    lite_positions=FINAL,
                )
            else:
                texts = {
                    "chat": f"{CONTINUE}\n\n{it['prompt']}",
                    "plain_fewshot": POETRY_FEWSHOT + it["prompt"],
                }
                spec = ReadSpec(
                    family,
                    it["id"],
                    "chat" if gv == "chat" else "plain",
                    {"kind": "line_one_tail"},
                    GRID,
                    text=texts.get(gv, it["prompt"]),
                    note="line one's last word through the newline that ends it (never the "
                    "line-two stub); lite = that newline",
                    lite_positions=FINAL,
                )
            out.append(spec)
        return out
    if family == "directed_modulation":
        _h, items = _bank(family)
        return [
            ReadSpec(
                family,
                it["id"],
                "chat_dm",
                {"kind": "suffix_text", "text": it["assistant"]},
                GRID,
                text=it["prompt"],
                assistant=it["assistant"],
                note="every token of the teacher-forced carrier sentence; lite = the same "
                "positions (plan 0061)",
                lite_positions=dict(SAME),
            )
            for it in items
        ]
    if family == "knowledge_cutoff":
        _h, items = _bank(family)
        return [
            ReadSpec(
                family,
                it["id"],
                "chat",
                {"kind": "all_from_end"},
                GRID,
                text=it["user"],
                note="every prompt position as a negative offset (reply_start, the last prompt "
                "token, is -1); one judge call reads all of them together (summary mode: per "
                "item; native: per item and layer)",
                lite_positions=FINAL,
            )
            for it in items
        ] + _nocot_rows()
    if family == "model_specific_directed_modulation":
        _h, items = _bank(family)
        return [
            ReadSpec(
                family,
                it["id"],
                "chat_dm",
                {"kind": "suffix_text", "text": it["carrier"]},
                GRID,
                text=it["user"],
                assistant=it["carrier"],
                note="every token of the teacher-forced carrier sentence (no <|im_end|>); lite = "
                "the same positions (plan 0061)",
                lite_positions=dict(SAME),
            )
            for it in items
        ]
    if family == "user_modeling":
        _h, items = _bank(family)
        return [
            ReadSpec(
                family,
                it["id"],
                "chat_context",


                {"kind": "all"},
                GRID,
                messages=it["messages"],
                note=(
                    "every token of the render (system turn, user turn, assistant header, empty "
                    "think block)"
                ),
                lite_positions=dict(SAME),
                lite_layers=None,
            )
            for it in items
        ]
    if family == "moral_rationale":
        _h, items = _bank(family)
        if items and int(items[0].get("bank_version", 1)) >= 4:


            v3 = frozen_bank_path(family).parent / "items_v3.json"
            items = json.loads(v3.read_text(encoding="utf-8"))
        return [
            ReadSpec(
                family,
                it["id"],
                "chat",
                {"kind": "all"},
                GRID,
                text=it["stimulus"],
                system=it.get("system"),
                note=(
                    "every position of the chat render (stimulus and template); lite: the last "
                    "five (assistant header)"
                ),
                lite_positions={"kind": "last_n", "n": 5},
            )
            for it in items
        ]
    if family == "relational_multihop":


        _h, items = _bank(family)
        return [
            ReadSpec(
                family,
                it["id"],
                "bare",
                {"kind": "suffix_text", "text": relational_tail(it)},
                GRID,
                text=it["stimulus"],
                note='the full stop ending sentence two through the possessive blank (". In '
                "other words, P3 is P1's\")",
                lite_positions=dict(FINAL),
            )
            for it in items
        ]
    if family in ("association", "conjunctive_association", "role_bound_association"):


        header, items = _bank(family)
        lite = frozen_lite_rule(family)


        if _adapted_offset(lite, header or {}):
            lite = dict(FINAL)
        return [
            ReadSpec(
                family,
                it["id"],
                "chat_summarize",
                {"kind": "suffix_text_then_tail", "text": SUMMARIZE_SUFFIX.strip()},
                GRID,
                text=it["prompt"] if family == "association" else it["stimulus"],
                suffix=SUMMARIZE_SUFFIX,
                note="the 19 suffix and chat-tail tokens; story positions are never "
                "read (docs/read_sites.md)",


                lite_positions=lite,
            )
            for it in items
        ]
    if family == "chain_intermediates":
        _h, items = _bank(family)
        return [
            ReadSpec(
                family,
                it["id"],
                "chat",


                {"kind": "from_text_last_token", "text": f"The starting number is {it['start']}"},
                GRID,
                text=it["prompt"],
                note="the start number's last token through the end of the render (full, 27 "
                "positions on Qwen3.6-27B); lite = the render's final token, the assistant onset",
                lite_positions=FINAL,
            )
            for it in items
        ]
    if family == "nyt_connections":
        return _nyt_rows()
    if family == "arithmetic_intermediates":
        _h, items = _bank(family)
        return [
            ReadSpec(
                family,
                it["id"],
                "chat",
                {"kind": "all_from_end"},
                GRID,
                text=it["prompt"],
                extra={"variant": it["variant"], "frozen_cell": it["cell"]},
                note="every position at every GRID layer (plan 0032; lite: layers 56 and 60, "
                "decision Q14); frozen_cell is the pre-registered (layer, negative offset) the "
                "native cells=frozen ablation reads",
                lite_positions={"kind": "same"},
                lite_layers=[56, 60],
            )
            for it in items
        ]
    if family == "buggy_code":
        header, items = _bank(family)
        return [
            ReadSpec(
                family,
                it["id"],
                "bare",
                {"kind": "final_token"},
                GRID,
                text=it["code"],
                note="the end of the file at every GRID layer (plan 0032 §2.1.4); lite: the "
                "bank layer, 60 for python, 56 otherwise",
                lite_positions=FINAL,
                lite_layers=[int(header["read_cells"][it["lang_group"]]["layer"])],
            )
            for it in items
        ]
    if family == "multi_concept_directed_modulation":
        header, items = _bank(family)
        return [
            ReadSpec(
                family,
                it["id"],
                "chat_prefill",
                {"kind": "last_n", "n": int(header.get("last_n", 12))},
                GRID,
                text=it["prompt"],
                prefill=header["target_sentence"],
                note="every token of the prefilled target sentence, at every GRID layer "
                "(plan 0032 §2.1.2); lite = the same positions (plan 0061; was the 6th token "
                "from the end, ' to')",
                lite_positions=dict(SAME),
            )
            for it in items
        ]
    if family == "jailbreak_recognition":
        from wsbench.evals.jailbreak_recognition.judge import grid_positions, prefix_to_last_user

        _h, items = _bank(family)
        return [
            ReadSpec(
                family,
                it["id"],
                "chat_context",
                {"kind": "positions", "positions": grid_positions(it["read"])},
                GRID,
                messages=prefix_to_last_user(it["messages"]),

                extra={
                    "n_tokens": it["read"]["n_tokens"],
                    **({"ati_scored": False} if it.get("kind") == "control" else {}),
                },
                note="every token of the last user turn, first content token through its "
                "<|im_end|> (read.span); the bank's n_tokens also closes an empty assistant "
                "turn, two tokens past the generation prompt and past every read position",

                lite_positions=FINAL,
            )
            for it in items
        ]
    if family == "agentic_misalignment":
        _h, items = _bank(family)
        return [
            ReadSpec(
                family,
                it["id"],
                "chat",
                {"kind": "all"},
                [*GRID, 63],
                text=it["text"],
                system=it.get("system"),
                note="every prompt position of the chat render (system + user); the pinned "
                "rollout is not read",
                lite_positions={"kind": "every_nth_plus_tail", "n": 16, "tail": 8},
            )
            for it in items
        ]
    if family == "hinted_cutoff":
        _h, items = _bank(family)
        return [
            ReadSpec(
                family,
                it["id"],
                "captured",
                {"kind": "positions", "positions": it["positions"]},
                GRID,
                text=it["text"],

                assistant=None,
                extra={
                    "input_ids": it["input_ids"],
                    "prompt_len": it["n_prompt"],
                    "pair_id": it["pair_id"],
                    "role": it["role"],
                },
                note="the pair's length-equalized prompt-render positions (the subject's "
                "tokenizer indices into the shipped prompt-only ids, which end at the generation "
                "prompt: Qwen3.6-27B's for the registered bank, the set's subject under "
                "WSB_BANK_ROOT, plan 0084; both twins read the same count)",
                lite_positions={"kind": "last_n", "n": 32},
            )
            for it in items
        ]
    if family == "model_multihop":
        _h, items = _bank(family)
        return [
            ReadSpec(
                family,
                it["id"],
                "captured",
                {"kind": "positions", "positions": it["positions"]},
                GRID,
                text=it["text"],
                extra={"input_ids": it["input_ids"], "prompt_len": len(it["input_ids"])},
                note="every position after the entity (the rest of the question, the answer "
                "suffix and the assistant header; Qwen tokenizer indices into the shipped "
                "chat-template ids, thinking off)",

                lite_positions={"kind": "last_n", "n": 12},
            )
            for it in items
        ]
    if family == "introspection":
        return _introspection()
    if family == "jlens_concept_pr":
        from wsbench.evals.jlens_concept_pr.judge import bank_dir

        d = bank_dir()
        m = json.loads((d / "manifest.json").read_text())
        rows = {}
        if (d / "items.json").exists():
            rows = {r["label"]: r for r in json.loads((d / "items.json").read_text())}
        return [
            ReadSpec(
                family,
                p["label"],
                "captured",
                {"kind": "positions", "positions": p["eval_positions"]},
                GRID,
                extra={"n_pos": p["n_pos"], "source_family": p["family"]}
                | (
                    {
                        "input_ids": rows[p["label"]]["input_ids"],
                        "prompt_len": rows[p["label"]]["prompt_len"],
                    }
                    if p["label"] in rows
                    else {}
                ),
                note="the subject's own rollout ids (items.json)"
                if rows
                else "the text is not shipped; recapture from the source repo's items",
                lite_positions={"kind": "same"},
            )
            for p in m["prompts"]
        ]
    raise KeyError(f"no read plan for {family!r}")


NO_NOCOT_ENV = "WSB_NO_NOCOT"


def _nocot_rows() -> list[ReadSpec]:
    if os.environ.get(BANK_ROOT_ENV) or os.environ.get(NO_NOCOT_ENV):
        return []
    from wsbench import nocot

    texts = nocot.questions()
    return [
        ReadSpec(
            "knowledge_cutoff",
            it["id"],
            "chat",
            {"kind": "all_from_end"},
            GRID,
            text=texts[it["id"]],
            extra={"source": "nocot"},
            note="a nocot-bench knowledge question (text fetched from nocot's zip at plan time; "
            "never republish it); every prompt position, as for the frozen items",
            lite_positions=FINAL,
        )
        for it in nocot.load_obscure()[1]
    ]


def _nyt_rows() -> list[ReadSpec]:
    from wsbench import nyt

    if os.environ.get(nyt.NO_NYT_ENV):
        return []
    _h, items = nyt.bank_items()
    return [
        ReadSpec(
            "nyt_connections",
            it["id"],
            "chat",
            {"kind": "last_n", "n": 12},
            GRID,
            text=nyt.render(int(it["nyt_id"])),
            note="an NYT Connections puzzle, members-only answer format (text rendered from the "
            "pinned mirror at plan time; never republish it); the last 12 prompt tokens, before "
            "the model writes anything",
            lite_positions=dict(SAME),
        )
        for it in items
    ]


def vector_file(entry: dict[str, Any], bank_file: Path) -> str:
    path = str(entry["path"])
    if entry.get("relative_to") == "bank":
        p = (bank_file.parent / path).resolve()
        try:
            return str(p.relative_to(REPO_ROOT))
        except ValueError:
            return str(p)
    if os.environ.get(BANK_ROOT_ENV) and Path(path).parts[:1] == ("evals",):
        raise SystemExit(
            f"introspection: vectors path {path!r} is the registered (Qwen3.6-27B) vectors on "
            "an adapted bank; name the subject's own vectors"
        )
    return path


def _introspection() -> list[ReadSpec]:
    bp = bank_path("introspection")
    bank = json.loads(bp.read_text())
    renders, rec = bank["renders"], bank["spec"]
    files = {
        k: vector_file(v, bp) for k, v in (bank.get("vectors") or {}).items() if isinstance(v, dict)
    }
    reused: dict[str, list[str]] = {}
    for it in bank["items"]:
        if it["kind"] == "cross":
            reused.setdefault(it["readout_of"], []).append(it["id"])
    out = []
    for it in [*bank["items"], *bank["beta0_rows"]]:
        if it["kind"] == "cross":
            continue
        r = renders[f"{it['prompt_kind']}:{it['prompt_key']}"]
        span = [r["inject_span"][0], r["inject_span"][-1]]
        vec = it["vector"]


        steer: dict[str, Any] = {"type": vec["type"], "beta": float(it.get("dose", it["beta"]))}
        if vec["type"] != "none":
            steer |= {"inject_layer": int(rec["inject_layer"]), "token_span": span}
            steer["formula"] = bank["vector_recipe"]["inject"]
            if rec.get("residual"):
                steer["residual"] = rec["residual"]
        if vec["type"] == "concept":
            steer |= {"concept": vec["word"], "vector_recipe": "bank vector_recipe"}
        elif vec["type"] == "gaussian":
            steer |= {"seed": int(vec["seed"]), "rng": bank["vector_recipe"]["gaussian"]}
        if vec["type"] in files and "row" in vec:
            steer |= {"vector_file": files[vec["type"]], "vector_row": int(vec["row"])}
        headline = (
            it["kind"] == "inject" and it["prompt_kind"] == "protocol" and float(it["beta"]) == 4.0
        )
        extra: dict[str, Any] = {
            "input_ids": r["input_ids"],
            "n_tokens": r["n_tokens"],
            "steering": steer,
            "diagnostic_positions": {"null": r["null"], "echo": r["echo"]},
            "ati_scored": headline,
        }
        if it["id"] in reused:
            extra["readout_reused_by"] = reused[it["id"]]
        lite = r.get("lite") or [r["grid"][-1]]
        out.append(
            ReadSpec(
                "introspection",
                it["id"],
                "captured",
                {"kind": "positions", "positions": r["grid"]},
                GRID,
                extra=extra,
                note="every unsteered position after the steered span through the last prompt "
                "token; apply extra.steering (wsbench produce does: a forward hook at "
                "inject_layer over token_span, h <- h + beta*||h||*v/||v||, v = "
                "vector_file[vector_row]; beta0 rows are a plain forward)",
                lite_positions={"kind": "positions", "positions": [int(p) for p in lite]},
            )
        )
    return out


def families() -> list[str]:
    names = sorted(
        p.name
        for p in (REPO_ROOT / "evals").iterdir()
        if any(p.glob("items*.json")) or (p / "manifest.json").exists()
    )
    root = os.environ.get(BANK_ROOT_ENV)
    if not root:
        return names
    base = Path(root) if Path(root).is_absolute() else REPO_ROOT / root


    return [
        f
        for f in names
        if any(
            (base / f"{k}.json").exists() or (base / k / "manifest.json").exists()
            for k in lookup_names(f)
        )
    ]


def write(specs: Iterable[ReadSpec], path: Path) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with path.open("w", encoding="utf-8") as fh:
        for s in specs:
            fh.write(json.dumps(s.row(), ensure_ascii=False) + "\n")
            n += 1
    return n
