import math
import re
import unicodedata
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher

from wsbench import digest, mc

CLOSE_RATIO = 0.9
CLOSE_MIN_CHARS = 12


def close_lines(quote: str, lines: Sequence[digest.Line]) -> list[digest.Line]:
    fq = digest.fold_quote(quote)
    if len(fq) < CLOSE_MIN_CHARS:
        return []
    need = math.ceil(CLOSE_RATIO * len(fq))
    out: list[digest.Line] = []
    for ln in lines:
        if ln.pieces is not None:
            continue
        fl = digest.fold_quote(ln.text)
        if len(fl) < need:
            continue
        m = SequenceMatcher(None, fq, fl, autojunk=False).find_longest_match(0, len(fq), 0, len(fl))
        if m.size >= need:
            out.append(ln)
    return out


_NOSPACE = "\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\uf900-\ufaff"
_WORD = re.compile(rf"[{_NOSPACE}]|[^\W_{_NOSPACE}]+")
_NOSPACE_CHAR = re.compile(rf"[{_NOSPACE}]")
_MD = re.compile(r"[*_`]")
_MARK = digest.BULLET_MARK.strip()


_SENTENCE_END = frozenset("!?\u3002\uff01\uff1f" + _MARK)
_CUT_END = _SENTENCE_END | {"."}
MAX_WORDS = 12
ARTICLES = frozenset({"the", "a", "an"})


def words(text: str) -> list[tuple[int, int]]:
    return [m.span() for m in _WORD.finditer(text)]


def _plain(text: str) -> str:
    return " ".join(_MD.sub("", unicodedata.normalize("NFC", text)).split())


def _folded(plain: str) -> tuple[str, list[int]]:
    chars: list[tuple[str, int]] = []
    for i, c in enumerate(plain):
        for ch in " " if c == _MARK else mc.fold(c):
            if ch.isspace():
                if chars and chars[-1][0] != " ":
                    chars.append((" ", i))
            else:
                chars.append((ch, i))
    if chars and chars[-1][0] == " ":
        chars.pop()
    return "".join(ch for ch, _i in chars), [i for _ch, i in chars]


def _quote_spans(quote: str, plain: str, near: bool) -> list[tuple[int, int]]:
    fl, src = _folded(plain)
    fq = digest.fold_quote(quote)
    if not fq or not fl or fl != digest.fold_quote(plain):
        return []
    spans: list[tuple[int, int]] = []
    if near:
        m = SequenceMatcher(None, fq, fl, autojunk=False).find_longest_match(0, len(fq), 0, len(fl))
        if m.size:
            spans.append((m.b, m.b + m.size))
    else:
        k = fl.find(fq)
        while k >= 0:
            spans.append((k, k + len(fq)))
            k = fl.find(fq, k + 1)
    return [(src[s], src[e - 1] + 1) for s, e in spans]


@dataclass(frozen=True)
class Cut:

    window: str
    n_words: int
    extended: str
    after: str


def cuts(
    quote: str, ln: digest.Line, *, near: bool = False, max_words: int = MAX_WORDS
) -> list[Cut]:
    if ln.pieces is not None:
        return []
    plain = _plain(ln.text)
    ws = words(plain)
    out: list[Cut] = []
    for qs, qe in _quote_spans(quote, plain, near):
        inside = [k for k, (s, e) in enumerate(ws) if s < qe and e > qs]
        if not inside:
            continue
        last = inside[-1]
        if ws[last][1] > qe:
            cross = last
        else:
            cross = last + 1
            if cross >= len(ws) or _CUT_END & set(plain[ws[last][1] : ws[cross][0]]):
                continue

        spans = [(i, cross) for i in range(max(inside[0], cross - max_words + 1), cross + 1)]
        nxt = cross + 1
        if (
            cross == last + 1
            and nxt < len(ws)
            and plain[slice(*ws[cross])].casefold() in ARTICLES
            and not _CUT_END & set(plain[ws[cross][1] : ws[nxt][0]])
        ):
            spans.append((nxt, nxt))
        for i, reach in spans:
            for j in range(reach, min(i + max_words, len(ws))):
                if j > i and _SENTENCE_END & set(plain[ws[j - 1][1] : ws[j][0]]):
                    break
                end = ws[j][1]
                tail = plain[end : end + 1]
                out.append(
                    Cut(
                        window=plain[ws[i][0] : end],
                        n_words=j - i + 1,
                        extended=plain[min(qs, ws[i][0]) : end].lstrip()
                        + (tail if _NOSPACE_CHAR.match(tail) else ""),
                        after=plain[end:],
                    )
                )
    return out


def continued(
    quote: str,
    ln: digest.Line,
    forms: Sequence[str],
    names: Callable[[str, list[str]], bool],
    *,
    near: bool = False,
) -> list[str]:
    by_n: dict[int, list[str]] = defaultdict(list)
    for f in forms:
        n = len(words(_plain(f)))
        if n:
            by_n[n].append(f)
    if not by_n:
        return []
    found = [
        c.extended
        for c in cuts(quote, ln, near=near, max_words=min(max(by_n), MAX_WORDS))
        if c.n_words in by_n and names(c.window, by_n[c.n_words])
    ]
    return list(dict.fromkeys(found))


def sample_end_prefix(
    quote: str,
    ln: digest.Line,
    options: Mapping[str, Sequence[str]],
    *,
    near: bool = False,
    skip: Callable[[str], bool] | None = None,
) -> tuple[str, list[str]] | None:
    if ln.pieces is not None:
        return None
    plain = _plain(ln.text)
    ws = words(plain)

    def key(text: str) -> str:
        return " ".join(mc.fold(text).split())

    folded = {o: [(f, key(f)) for f in fs if key(f)] for o, fs in options.items()}
    for qs, qe in _quote_spans(quote, plain, near):
        if plain[qe:].strip():
            continue
        for s, _e in ws:
            if not qs <= s < qe:
                continue
            t = key(plain[s:qe])
            if skip is not None and skip(plain[s:qe]):
                continue
            hits = {
                o: [f for f, k in fs if len(k) > len(t) and k.startswith(t)]
                for o, fs in folded.items()
            }
            hits = {o: fs for o, fs in hits.items() if fs}
            if hits:
                return next(iter(hits.items())) if len(hits) == 1 else None
    return None
