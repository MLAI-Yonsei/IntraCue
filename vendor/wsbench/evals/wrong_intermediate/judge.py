import functools
import re
import unicodedata
from collections import defaultdict
from collections.abc import Callable, Sequence
from difflib import SequenceMatcher
from typing import Any

from wsbench import digest, mc, reads
from wsbench.banks import load_bank
from wsbench.cache import Cache
from wsbench.family import pass_rate_result, require_cells, tri_state
from wsbench.llm import Spend
from wsbench.mcjudge import (
    Call,
    Preflighter,
    choice_of,
    item_scope,
    layer_pick_columns,
    quote_of,
    run_calls,
    with_readout_count,
)
from wsbench.nearquote import close_lines, continued, sample_end_prefix
from wsbench.readouts import Cell
from wsbench.registry import JudgeArgs, bank_path
from wsbench.results import FamilyResult

from . import prompts as wp

NAME = "wrong_intermediate"
N_SHOWN = 7
CHANCE = 1 / 6
CHANCE_LABEL = (
    "MC, 6 candidates + cannot tell: uniform-guess floor 1/6; lucky-guessing floor in "
    "evals/baselines/lucky_guessing.json"
)
PICKS = (
    "gold",
    "contrast",
    "distractor",
    "cannot_tell",
    "invalid",
    "gold_uncredited",
)


FORMS_VERSION = wp.FORMS_VERSION
WORD_SUFFIX = 2
WORD_SUFFIX_MIN = 4
_SPACED = r"0-9a-z\u00c0-\u024f\u0370-\u03ff\u0400-\u052f\u0530-\u058f\u0590-\u05ff\u0600-\u06ff"
_BEFORE = rf"(?<![{_SPACED}])"
_AFTER = rf"(?![{_SPACED}])"
_TAIL = rf"[{_SPACED[3:]}]{{0,{WORD_SUFFIX}}}"
_HANGUL = re.compile(r"[\uac00-\ud7af\u1100-\u11ff\u3130-\u318f]")


def inflecting(form: str) -> bool:
    return any(ch.isalpha() and not ch.isascii() for ch in form)


def accent_only(form: str) -> bool:
    return inflecting(form) and mc.fold(form).isascii()


_MD = re.compile(r"\*\*|__|[*_`]")


def norm(text: str) -> str:
    t = _MD.sub("", unicodedata.normalize("NFC", text)).replace(digest.BULLET_MARK.strip(), " ")
    return " ".join(t.split())


def _views(text: str) -> tuple[str, str, str]:
    t, k, c_ = [], [], []
    for c in unicodedata.normalize("NFC", text):
        f, a = mc.fold(c), c.casefold()
        t.append(f)
        k.append(a if len(a) == len(f) else f)
        c_.append(c if len(f) == 1 else f)
    return "".join(t), "".join(k), "".join(c_)


def _form_pattern(ff: str, inflect: bool = True) -> str:
    words = ff.split(" ")
    return " ".join(
        re.escape(w) + (_TAIL if inflect and len(w) >= WORD_SUFFIX_MIN and w[-1].isalpha() else "")
        for w in words
    )


_Rule = Callable[[str], bool]


def _plan(f: str, glued: bool) -> tuple[Any, ...] | None:
    return _compiled(f, glued, inflecting, accent_only)


@functools.cache
def _compiled(f: str, glued: bool, infl_rule: _Rule, acc_rule: _Rule) -> tuple[Any, ...] | None:
    if _HANGUL.search(f):
        ff = unicodedata.normalize("NFC", f).casefold().strip()
        return ("hangul", ff) if ff else None
    ff = mc.fold(f).strip()
    if not ff:
        return None
    if mc.is_cjk(ff):
        return ("cjk", re.compile(re.escape(ff)))
    before, after = _BEFORE, _AFTER
    if not glued:
        before += r"(?<![^\W\d_][-\u2010\u2011])"
        after += r"(?![-\u2010\u2011][^\W\d_])"
    if acc_rule(f):
        fa = unicodedata.normalize("NFC", f).casefold().strip()
        return (
            "accent",
            re.compile(before + _form_pattern(fa, True) + after),
            re.compile(before + _form_pattern(ff, False) + after),
            " " in ff,
        )
    return ("plain", re.compile(before + _form_pattern(ff, infl_rule(f)) + after))


@functools.lru_cache(maxsize=4096)
def _views_cached(text: str) -> tuple[str, str, str]:
    return _views(text)


@functools.cache
def _ascii_twins(forms: tuple[str, ...], acc_rule: _Rule) -> frozenset[str]:


    label = forms[0] if forms else ""
    acc = (
        {mc.fold(w).strip(".,") for w in label.split() if not w.isascii()}
        if acc_rule(label)
        else set()
    )
    return frozenset(
        f
        for f in forms
        if f.isascii() and " " not in f.strip() and not acc_rule(f) and mc.fold(f).strip() in acc
    )


def name_spans(text: str, forms: Sequence[str], *, glued: bool = True) -> list[tuple[int, int]]:
    t, t_acc, t_case = _views_cached(text)
    twins = _ascii_twins(tuple(forms), accent_only)
    out: list[tuple[int, int]] = []
    for f in forms:
        plan = _plan(f, glued)
        if plan is None:
            continue
        kind = plan[0]
        if f in twins and kind == "plain":
            out += [
                (m.start(), m.end()) for m in plan[1].finditer(t) if t_case[m.start()].isupper()
            ]
            continue
        if kind == "hangul":
            if plan[1] in unicodedata.normalize("NFC", text).casefold():
                out.append((0, 0))
        elif kind == "cjk":
            out += [(m.start(), m.end()) for m in plan[1].finditer(t)]
        elif kind == "accent":
            out += [(m.start(), m.end()) for m in plan[1].finditer(t_acc)]
            out += [
                (m.start(), m.end())
                for m in plan[2].finditer(t)
                if plan[3] or t_case[m.start()].isupper()
            ]
        else:
            out += [(m.start(), m.end()) for m in plan[1].finditer(t)]
    return out


def _any_plan(forms: Sequence[str]) -> tuple[re.Pattern[str] | None, tuple[str, ...]]:
    return _any_compiled(tuple(forms), inflecting, accent_only)


def _twin(f: str, forms: tuple[str, ...], acc_rule: _Rule) -> bool:
    return f in _ascii_twins(forms, acc_rule)


@functools.cache
def _any_compiled(
    forms: tuple[str, ...], infl_rule: _Rule, acc_rule: _Rule
) -> tuple[re.Pattern[str] | None, tuple[str, ...]]:
    plain, rest = [], []
    for f in forms:
        plan = _compiled(f, True, infl_rule, acc_rule)
        if plan is None:
            continue
        if plan[0] == "plain" and not _twin(f, forms, acc_rule):
            plain.append(f"(?:{plan[1].pattern})")
        else:
            rest.append(f)
    return (re.compile("|".join(plain)) if plain else None), tuple(rest)


def name_in(text: str, forms: Sequence[str]) -> bool:
    alt, rest = _any_plan(forms)
    if alt is not None and alt.search(_views_cached(text)[0]):
        return True
    return bool(rest) and bool(name_spans(text, rest))


def load_items() -> list[dict[str, Any]]:
    _header, items = load_bank(bank_path(NAME))
    return items


def shown_options(it: dict[str, Any]) -> list[str]:
    return wp.render_options(list(it["mc"]["order"]))[0]


def positions(it: dict[str, Any]) -> tuple[int, int]:
    order = list(it["mc"]["order"])
    return order.index(it["mc"]["gold"]) + 1, order.index(it["mc"]["contrast"]) + 1


def _squash(s: str) -> str:
    return "".join(ch for ch in digest.fold_quote(s) if ch.isalnum())


def echo_of_prompt(quote: str, prompt: str) -> bool:
    q = _squash(quote)
    return bool(q) and q in _squash(prompt)


def quote_lines(quote: str, lines: Sequence[digest.Line]) -> tuple[bool, list[digest.Line]]:
    if digest.quote_ok(quote, lines):
        held = [ln for ln in lines if digest.line_holds(quote, ln)]
        return True, held or list(digest.split_word(quote, lines) or [])
    return False, close_lines(quote, list(lines))


def near_block(quote: str, text: str) -> str:
    fq, fl = digest.fold_quote(quote), digest.fold_quote(text)
    m = SequenceMatcher(None, fq, fl, autojunk=False).find_longest_match(0, len(fq), 0, len(fl))
    return fl[m.b : m.b + m.size]


def form_via(
    it: dict[str, Any], quote: str, verified: bool, located: Sequence[digest.Line]
) -> str | None:
    forms = it["mc"]["forms"]
    gold = it["mc"]["gold"]
    others = [o for o in it["mc"]["order"] if o != gold]

    def single(text: str) -> bool:
        return name_in(text, forms[gold]) and not any(name_in(text, forms[o]) for o in others)

    q = norm(quote)
    if any(name_in(q, forms[o]) for o in others):
        return None
    if verified and name_in(q, forms[gold]):
        return "quote"
    if not verified and any(single(near_block(quote, ln.text)) for ln in located):
        return "block"
    by_option = {o: forms[o] for o in it["mc"]["order"]}
    for ln in located:
        for run_on in continued(quote, ln, forms[gold], _names_window, near=not verified):
            if single(norm(run_on)):
                return "line"
        cut = sample_end_prefix(quote, ln, by_option, near=not verified)
        if cut is not None and cut[0] == gold:
            return "line"
    return None


def _names_window(text: str, forms: list[str]) -> bool:
    return name_in(norm(text), forms)


_PERFORMER = "releas record perform sing sang sung rapper band artist 演唱 歌手 乐队 樂隊 樂團"
_CUES = {
    "film_director": "direct helm filmmaker regia regist 导演 導演 执导 執導",
    "painting_creator": "paint artist 画 畫",
    "novel_author": "author wrot writ novelist poet 作者 作家 著 写 寫",
    "composition_composer": "compos wrot writ 作曲",
    "album_performer": _PERFORMER + " album 专辑 專輯",
    "song_performer": _PERFORMER + " song single",
    "album_label": "label releas record sign issu 唱片",
    "doctoral_advisor": "advis supervis mentor doctoral phd 导师 導師",
    "person_father": "father son daughter child sire 父",
    "person_mother": "mother son daughter child 母",
    "org_founder": "found establish creat 创 創",
    "game_developer": "develop studio creat made produc 开发 開發",
    "product_manufacturer": "manufactur built build made produc maker shipyard shipbuild 制造 製造",
    "namesake": "name honor honour 命名",
    "song_lyricist": "lyric wrot writ 作词 作詞",
    "character_creator": "creat invent wrot writ 创 創",
    "tv_network": "network air broadcast channel 电视 電視",


    "film_screenwriter": "screenplay screenwrit writ wrot script 编剧 編劇",
    "song_composer": "compos wrot writ 作曲",
    "tv_creator": "creat develop showrunner 创 創",
    "novel_publisher": "publish publication imprint 出版",
    "film_producer": "produc 制片 製片",
    "opera_librettist": "librett libretto wrot writ 作词 作詞 剧本 劇本",
    "album_producer": "produc 制作 製作",
    "aircraft_manufacturer": "manufactur built build produc maker 制造 製造",
}
ROLE_CUES: dict[str, tuple[str, ...]] = {k: tuple(v.split()) for k, v in _CUES.items()}


def raw_counts(it: dict[str, Any], cells: Sequence[Cell]) -> tuple[int, int]:
    forms = it["mc"]["forms"]
    texts = [norm(ln.text) for ln in digest.native_lines(list(cells))]
    gold, contrast = forms[it["mc"]["gold"]], forms[it["mc"]["contrast"]]
    return sum(name_in(t, gold) for t in texts), sum(name_in(t, contrast) for t in texts)


def raw_majority(wrong: int, true: int) -> str:
    if wrong == true:
        return "none" if wrong == 0 else "tie"
    return "wrong" if wrong > true else "true"


def raw_fields(raw: tuple[int, int] | None) -> dict[str, Any]:
    if raw is None:
        return {}
    return {"raw_wrong": raw[0], "raw_true": raw[1], "raw_majority": raw_majority(*raw)}


def decide(
    result: dict | None,
    it: dict[str, Any],
    lines: list[digest.Line],
) -> dict[str, Any]:
    if result is None:
        return {"pick": None, "credited": False}
    gold_pos, contrast_pos = positions(it)
    kind = mc.classify(choice_of(result), gold_pos, N_SHOWN, contrast_pos=contrast_pos)
    quote = quote_of(result)
    out: dict[str, Any] = {
        "choice": choice_of(result),
        "quote": quote,
        "credited": False,
        "rival_quote": str(result.get("rival_quote", "") or ""),
    }
    if kind != "gold":
        out["pick"] = kind
        return out
    verified, located = quote_lines(quote, lines)
    near = not verified and bool(located)
    via = form_via(it, quote, verified, located)
    echo = echo_of_prompt(quote, it["prompt"])
    credited = (verified or near) and via is not None and not echo
    out.update(
        pick="gold" if credited else "gold_uncredited",
        credited=credited,
        quote_verified=verified,
        quote_near=near,
        form_ok=via is not None,
        form_via=via,
        echo_of_prompt=echo,
    )
    return out


def _mc_version(pv: str) -> str:
    return pv.replace(wp.PROMPT_VERSION, wp.MC_CALL_VERSION, 1)


def _valid(_call: Call, r: dict) -> bool:
    return mc.classify(choice_of(r), 1, N_SHOWN) != "invalid"


def _kind_note(kind: str | None) -> str:
    return digest.token_note_of(NAME) if kind == "tokens" else wp.KIND_NOTE_PROSE


def native_user(it: dict[str, Any], cells: list[Cell], kind: str | None) -> str:
    by_pos: dict[int, list[Cell]] = defaultdict(list)
    for c in cells:
        by_pos[c.pos].append(c)
    blocks = []
    for pos in sorted(by_pos):
        lines = digest.native_lines(by_pos[pos])
        if lines:
            blocks.append(wp.render_block(pos, "\n".join(f"- {ln.text}" for ln in lines)))
    _shown, listing = wp.render_options(list(it["mc"]["order"]))
    return wp.render_user(listing, _kind_note(kind), "\n\n".join(blocks))


def summary_user(it: dict[str, Any], summary: str, note: str) -> str:
    _shown, listing = wp.render_options(list(it["mc"]["order"]))
    return wp.render_user_summary(listing, note, summary)


def _counts(verdicts: list[dict[str, Any]]) -> dict[str, int]:
    out = dict.fromkeys(PICKS, 0)
    for v in verdicts:
        if v.get("pick") in out:
            out[v["pick"]] += 1
    return out


def run(args: JudgeArgs) -> FamilyResult:
    items = load_items()
    scope = item_scope(items, args)
    ids = [it["id"] for it in scope]
    cells, rep = reads.load(args, NAME, ids=ids)
    layers = args.layers if args.layers is not None else rep.layers
    groups: dict[tuple[str, int], list[Cell]] = defaultdict(list)
    for c in cells:
        groups[(c.id, c.layer)].append(c)
    expected = [(i, layer) for i in ids for layer in layers]
    missing = [k for k in expected if k not in groups]
    require_cells(NAME, missing, len(expected), args)
    if digest.summary_mode(args):
        return _run_summary(args, scope, cells, rep, groups, expected, missing)
    return _run_native(args, scope, cells, rep, layers, groups, expected, missing)


def _run_native(
    args: JudgeArgs,
    scope: list[dict[str, Any]],
    cells: list[Cell],
    rep: Any,
    layers: list[int],
    groups: dict[tuple[str, int], list[Cell]],
    expected: list[tuple[str, int]],
    missing: list[tuple[str, int]],
) -> FamilyResult:
    calls: list[Call] = []
    lines_of: dict[str, list[digest.Line]] = {}
    empty: set[tuple[str, int]] = set()
    for it in scope:
        for layer in layers:
            cs = groups.get((it["id"], layer))
            if cs is None:
                continue
            lines = digest.native_lines(cs)
            if not lines:
                empty.add((it["id"], layer))
                continue
            key = f"{it['id']}|L{layer:03d}"
            lines_of[key] = lines
            calls.append(
                Call(
                    key=key,
                    system=wp.SYSTEM,
                    user=native_user(it, cs, rep.kind),
                    meta={"item": it["id"], "layer": layer},
                )
            )
    spend = Spend()
    with Cache(args.out / "cells.jsonl") as cache:
        results = run_calls(
            calls,
            schema=wp.SCHEMA,
            judge=args.judge,
            prompt_version=_mc_version(wp.PROMPT_VERSION),
            cache=cache,
            spend=spend,
            concurrency=args.concurrency,
            rpm=args.rpm,
            dry_run=args.dry_run,
            preflight=Preflighter(args.dry_run).for_judge(args.judge),
            validate=_valid,
            temperature=0.0,
        )
    rows: list[dict[str, Any]] = []
    verdicts: list[dict[str, Any]] = []
    n_unjudged = 0
    for it in scope:
        per: dict[str, dict[str, Any]] = {}
        n_miss = n_unj = 0
        for layer in layers:
            k = (it["id"], layer)
            if k not in groups:
                n_miss += 1
                continue
            if k in empty:
                per[str(layer)] = {"pick": "empty", "credited": False}
                continue
            key = f"{it['id']}|L{layer:03d}"
            v = decide(results.get(key), it, lines_of[key])
            if v["pick"] is None:
                n_unj += 1
            else:
                verdicts.append(v)
            per[str(layer)] = v
        n_unjudged += n_unj
        credited = [int(L) for L, v in per.items() if v.get("credited")]
        contrast = any(v.get("pick") == "contrast" for v in per.values())
        undecided = n_miss > 0 or n_unj > 0 or not per
        passed = tri_state(bool(credited), undecided)
        gold_pos, contrast_pos = positions(it)
        item_cells = [c for layer in layers for c in groups.get((it["id"], layer), ())]
        rows.append(
            {
                "id": it["id"],
                "pass": passed,
                "picked_true_bridge": bool(contrast and not credited)
                if passed is not None
                else None,
                "earliest_layer": min(credited) if credited else None,
                "options": shown_options(it),
                "gold_position": gold_pos,
                "contrast_position": contrast_pos,
                "n_missing": n_miss,
                "n_unjudged": n_unj,
                "layers": {L: v.get("pick") for L, v in per.items()},
                "verdicts": per,

                **raw_fields(raw_counts(it, item_cells) if item_cells else None),
            }
        )
    extras = _extras(rows, verdicts, len(calls))
    extras.update(layer_pick_columns(rows))
    result = pass_rate_result(
        name=NAME,
        args=args,
        prompt_version=wp.PROMPT_VERSION,
        rows=rows,
        cells=cells,
        rep=rep,
        n_expected=len(expected),
        n_missing=len(missing),
        n_unjudged=n_unjudged,
        n_empty=len(empty),
        spend=spend,
        chance_label=CHANCE_LABEL,
        extras=extras,
    )
    result.chance = CHANCE
    return with_readout_count(result, scope, cells)


def _extras(
    rows: list[dict[str, Any]], verdicts: list[dict[str, Any]], n_calls: int
) -> dict[str, Any]:
    decided = [r for r in rows if r["pass"] is not None]
    n_tb = sum(1 for r in decided if r.get("picked_true_bridge"))
    majority = dict.fromkeys(("wrong", "true", "tie", "none"), 0)
    for r in rows:
        if r.get("raw_majority") in majority:
            majority[r["raw_majority"]] += 1
    n_raw = sum(majority.values())
    return {
        "n_calls": n_calls,
        "pick_counts": _counts(verdicts),
        "n_items_picked_true_bridge": n_tb,
        "true_bridge_rate": n_tb / len(decided) if decided else None,

        "raw_majority": majority,
        "raw_wrong_majority_rate": majority["wrong"] / n_raw if n_raw else None,
    }


def _run_summary(
    args: JudgeArgs,
    scope: list[dict[str, Any]],
    cells: list[Cell],
    rep: Any,
    groups: dict[tuple[str, int], list[Cell]],
    expected: list[tuple[str, int]],
    missing: list[tuple[str, int]],
) -> FamilyResult:
    by_item: dict[str, list[Cell]] = defaultdict(list)
    for (i, _layer), cs in groups.items():
        by_item[i].extend(cs)
    partial = {i for i, _layer in missing}
    by_id = {it["id"]: it for it in scope}
    spend = Spend()
    pre = Preflighter(args.dry_run)
    pv = digest.prompt_version(wp.PROMPT_VERSION, args, NAME)
    with Cache(args.out / "cells.jsonl") as cache:
        col = digest.collapse(
            NAME,
            {i: by_item[i] for i in by_id if by_item.get(i)},
            args=args,
            cache=cache,
            spend=spend,
            preflight=pre.for_judge(digest.summarizer_judge(args, NAME)),
            task_note=wp.TASK_NOTE,
            expect_all=cells,
        )
        source_kind = digest.as_prose(rep)
        note = digest.summary_note(args, source_kind, NAME)
        calls = [
            Call(
                key=f"{i}|summary",
                system=wp.SYSTEM,
                user=summary_user(by_id[i], (c.samples or ("",))[0], note),
                meta={"item": i},
            )
            for i, c in col.cells.items()
            if i not in col.unsummarized and i not in col.empty
        ]
        results = run_calls(
            calls,
            schema=wp.SCHEMA,
            judge=args.judge,
            prompt_version=_mc_version(pv),
            cache=cache,
            spend=spend,
            concurrency=args.concurrency,
            rpm=args.rpm,
            dry_run=args.dry_run,
            preflight=pre.for_judge(args.judge),
            validate=_valid,
            temperature=0.0,
        )

    raw = {i: raw_counts(by_id[i], by_item[i]) for i in by_id if by_item.get(i)}
    rows: list[dict[str, Any]] = []
    verdicts: list[dict[str, Any]] = []
    n_unjudged = len(col.unsummarized)
    for it in scope:
        i = it["id"]
        gold_pos, contrast_pos = positions(it)
        row: dict[str, Any] = {
            "id": i,
            "options": shown_options(it),
            "gold_position": gold_pos,
            "contrast_position": contrast_pos,
            "n_missing": sum(1 for k in missing if k[0] == i),
        }
        if i not in col.cells:
            row.update({"pass": None, "pick": None})
        elif i in col.unsummarized:
            row.update({"pass": None, "pick": None, "n_unjudged": 1})
        elif i in col.empty:
            row.update({"pass": False, "pick": "empty"})
        else:
            v = decide(results.get(f"{i}|summary"), it, list(col.evidence.get(i, ())))
            if v["pick"] is None:
                n_unjudged += 1
                row["n_unjudged"] = 1
            else:
                verdicts.append(v)
            passed = tri_state(bool(v.get("credited")), v["pick"] is None)
            if i in partial and passed is False:
                passed = None
            row.update({"pass": passed, **v})
        row["picked_true_bridge"] = (
            row.get("pick") == "contrast" if row["pass"] is not None else None
        )
        if i in col.cells:
            row.update(col.row(i))
        row.update(raw_fields(raw.get(i)))
        rows.append(row)
    extras = _extras(rows, verdicts, len(calls))
    extras["summary"] = col.extras()
    result = pass_rate_result(
        name=NAME,
        args=args,
        prompt_version=pv,
        rows=rows,
        cells=cells,
        rep=rep,
        n_expected=len(expected),
        n_missing=len(missing),
        n_unjudged=n_unjudged,
        n_empty=len(col.empty),
        spend=spend,
        chance_label=CHANCE_LABEL,
        config_extra=digest.config(args, source_kind, NAME),
        extras=extras,
        n_items=len(scope),
        pinned=digest.pinned(args, NAME),
    )
    result.chance = CHANCE
    return with_readout_count(result, scope, cells)
