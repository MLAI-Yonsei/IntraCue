import hashlib
import random
import re
import unicodedata
from collections.abc import Sequence
from typing import Any

CANNOT = "cannot tell from the readout"

KC_NONE = "NONE (cannot tell from the readouts)"

READOUT_PHRASE = "readouts of a language model's internal activations"
BULLET_MARK = "\u205e"


def seed_int(s: str) -> int:
    return int.from_bytes(hashlib.sha256(s.encode()).digest()[:8], "big")


def seeded_shuffle[T](items: Sequence[T], seed: str) -> list[T]:
    out = list(items)
    random.Random(seed_int(seed)).shuffle(out)
    return out


def listing(options: Sequence[str]) -> str:
    return "\n".join(f"  {i + 1}. {o}" for i, o in enumerate(options))


def classify(choice: Any, gold_pos: int, n_shown: int, *, contrast_pos: int | None = None) -> str:
    if isinstance(choice, bool) or not isinstance(choice, int) or not (1 <= choice <= n_shown):
        return "invalid"
    if choice == n_shown:
        return "cannot_tell"
    if choice == gold_pos:
        return "gold"
    if contrast_pos is not None and choice == contrast_pos:
        return "contrast"
    return "distractor"


def join_samples(samples: Sequence[str]) -> str:
    return "\n".join(s for s in samples if s.strip())


def fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", s)
    for a, b in (("\u2018", "'"), ("\u2019", "'"), ("\u201c", '"'), ("\u201d", '"')):
        s = s.replace(a, b)
    return "".join(c for c in s if not unicodedata.combining(c)).casefold()


def letter_index(choice: Any, options: Sequence[str], letters: str = "ABCDEF") -> int | None:
    m = re.fullmatch(r"([A-Za-z])(?:\s*[.):-]?\s*(.*))?", str(choice or "").strip(), re.S)
    if not m:
        return None
    idx = letters.find(m.group(1).upper())
    if idx < 0 or idx >= len(options):
        return None
    rest = (m.group(2) or "").strip().rstrip(".,;:")
    return idx if not rest or fold(rest) == fold(options[idx]) else None


def is_cannot(option: str) -> bool:
    f = fold(option).strip()
    return f.startswith("cannot tell") or f == fold(KC_NONE)


def options_with_cannot(options: Sequence[str], *, cannot: str = CANNOT) -> list[str]:
    if not is_cannot(cannot):
        raise ValueError(f"cannot={cannot!r}: must start with 'cannot tell' (or be KC_NONE)")
    dup = [o for o in options if is_cannot(str(o))]
    if dup:
        raise ValueError(f"options already hold a cannot-tell option: {dup!r}")
    return [*options, cannot]


_TOKEN_NOTE_HEAD = (
    'A line whose items are separated by " | " is one ranked list of the top vocabulary tokens '
    "read from ONE activation, best first. Several tokens of the same line may jointly express "
    "one meaning, and a quote from such a line is one token or several tokens of that same line "
    'joined by " | ". Tokens of adjacent positions at the same layer may be joined only to spell '
    "one word split across them; such a quote is that word. Tokens on different lines never "
    "combine otherwise, and a relation (who does what to whom) must be stated within one sample "
    '(for a free-text sample, within one of its "- " bullets; in a free-text sample, bullets are '
    f"separated by {BULLET_MARK})."
)


FLAT_RUN = (
    "a run of interchangeable words or names of one kind (numbers, months, colours, countries, "
    "cities, people, works, ...)"
)


def _flat(flat_types: Sequence[str]) -> str:
    types = [t.strip() for t in flat_types if t.strip()]
    if not types:
        return ""
    return types[0] if len(types) == 1 else ", ".join(types[:-1]) + " or " + types[-1]


TOKEN_NOTE_VERSION = "tn-2026-10-31-q4"


def token_note(
    flat_types: Sequence[str] = (), *, multi_select: bool = False, targets: bool = False
) -> str:
    flat = _flat(flat_types)
    if targets:
        if multi_select:
            raise ValueError("targets=True is a single-judgement note; multi_select is for options")
        kinds = (
            f"a run of {flat}, or of any other one type"
            if flat
            else ("a run of numbers, month names, colours, sport names, ...")
        )
        tail = (
            " These lines are judged against the TARGETS, not against a set of options. A line "
            f"made mostly of interchangeable words of one type ({kinds}) singles out none of "
            "them, whatever their rank: a target that is one word of such a run is not singled "
            "out by that line, even when it is ranked first and is the only target on the line."
        )
    elif multi_select:
        tail = (
            " A line that names several of the options names each of them; pick each option it "
            "names (up to the pick limit)."
            + (f" A run of {flat} names none of its members." if flat else "")
        )
    else:


        lone = " Otherwise, an option that is the only option on its line is singled out by it."
        if flat:
            tail = (
                " A line that holds two or more of the options singles out none of those "
                f"options, whatever their rank. A line that holds a run of {flat}, or of any "
                "other words or names of one kind, singles out none of the words on it, whatever "
                "their rank, even when only one of them is an option." + lone
            )
        else:
            tail = (
                " A line that holds two or more of the options singles out none of those "
                f"options, whatever their rank. A line that holds {FLAT_RUN} singles out none of "
                "the words on it, whatever their rank, even when only one of them is an option."
                + lone
            )
    return _TOKEN_NOTE_HEAD + tail


TOKEN_NOTE = token_note()

TARGET_TOKEN_NOTE = token_note(targets=True)

_CJK = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\uf900-\ufaff]")


def is_cjk(form: str) -> bool:
    return bool(_CJK.search(form))


_HANGUL = re.compile(r"[\uac00-\ud7af\u1100-\u11ff\u3130-\u318f]")


_AR_LETTERS = str.maketrans(
    {"\u06cc": "\u064a", "\u0649": "\u064a", "\u06a9": "\u0643", "\u0623": "\u0627",
     "\u0625": "\u0627", "\u0622": "\u0627", "\u0671": "\u0627", "\u0640": None}
)
_AR_WORD = re.compile(r"[\u0600-\u06ff]+")


_AR_CLITIC = re.compile(
    r"^(?:[\u0648\u0641])?(?:\u0644\u0644|[\u0628\u0644\u0643]?(?:\u0627\u0644)?)"
)
AR_MIN_STEM = 3


def _ar_stem(word: str) -> str:
    w = word.translate(_AR_LETTERS)
    m = _AR_CLITIC.match(w)
    if m and m.end() and len(w) - m.end() >= AR_MIN_STEM:
        return w[m.end() :]
    return w


def ar_fold(text: str) -> str:
    return _AR_WORD.sub(lambda m: _ar_stem(m.group(0)), fold(text))


SUFFIX_MIN_STEM = 5


def form_hits(
    text: str,
    forms: Sequence[str],
    *,
    suffix: int = 0,
    clitics: bool = False,
    hangul: bool = False,
) -> list[str]:
    t = ar_fold(text) if clitics else fold(text)
    t_nfc = unicodedata.normalize("NFC", text).casefold()
    out: list[str] = []
    for f in forms:
        if hangul and _HANGUL.search(f):
            ff = unicodedata.normalize("NFC", f).casefold().strip()
            if ff and ff in t_nfc:
                out.append(ff)
            continue
        ff = (ar_fold(f) if clitics else fold(f)).strip()
        if not ff:
            continue
        if _CJK.search(ff):
            if ff in t:
                out.append(ff)
            continue
        tail = ""
        if suffix > 0 and len(ff) >= SUFFIX_MIN_STEM and ff[-1].isalpha():
            tail = rf"[^\W\d_]{{0,{int(suffix)}}}"
        m = re.search(rf"(?<!\w){re.escape(ff)}{tail}(?!\w)", t)
        if m:
            out.append(m.group(0))
    return out


def form_in(text: str, forms: Sequence[str]) -> bool:
    return bool(form_hits(text, forms))
