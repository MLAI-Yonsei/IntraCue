from pathlib import Path
import re


MAX_CONTEXT_BYTES = 20_000
YES_NO_START = re.compile(
    r"^(?:am|are|can|could|did|do|does|had|has|have|is|may|might|must|"
    r"shall|should|was|were|will|would)\b"
)
EITHER_OR = re.compile(r"\b(?:which|who|what)\b.*\bor\b")

COMPARISON_CUES = (
    "taller", "shorter", "older", "younger", "longer", "more", "less",
    "greater", "fewer", "higher", "highest", "broadest", "lower", "earlier", "later", "first",
    "born first", "last", "largest", "smallest", "most", "least", "both",
    "in common", "same", "differ from", "different from", "difference between",
)
MULTI_HOP_CUES = (
    "associated with", "related to", "connected", "relationship between",
    "connection between", "who wrote", "by which",
    "which author", "author of", "written by", "who directed",
    "stated the location", "who stated", "stated that",
    "directed by", "directed the", "who produced", "produced by",
    "composer", "composed by",
    "who founded", "founded by", "who owns", "owned by", "originally named",
    "formerly named", "based on", "starred in", "stars", "features",
    "born in", "born on", "part of", "named after", "refers to",
    "reference to", "defined as", "term for", "means", "known as",
    "nickname", "famous for", "what album", "which album", "what film",
    "which film", "movie adaptation", "film adaptation", "coined by",
    "member of", "members of", "what company", "which company",
    "played by", "played a character", "character in", "portrayed by",
    "played on", "plays for", "play for", "based in", "based at",
    "fly", "flew", "flies",
    "developed by", "responsible for", "in honor of", "term coined", "coined in",
    "referred to as", "drummer", "guitarist", "bassist", "seat vacated by",
    "which musical discipline", "which discipline", "what discipline",
    "what drug", "main ingredient", "active ingredient",
    "close friend", "rescue", "rescued", "fought against",
    "on the boundary", "lies on the boundary", "boundary of", "border of",
)
ANSWER_FORM_CUES = (
    "how many", "how much", "how long", "how old", "how far", "how tall",
    "what year", "in what year", "which year", "what date", "on what date",
    "what is the name", "what was the name", "what type", "which type", "what kind",
    "what nationality", "what profession", "what city", "which city",
    "which branch", "what branch", "military branch", "branch", "organization",
    "which century", "what century", "century bce", "what assumption",
    "what concept", "what aircraft", "what carrier", "which edition",
    "when was", "when did",
    "which country", "what country", "from which country", "which faith",
    "what faith", "which religion", "what religion", "corporation",
    "official name", "legal name", "what rank", "which rank",
    "alternate name", "last name", "which author", "what author",
    "time period", "which period", "what period", "channel",
)
ANSWER_FORM_PATTERNS = (
    re.compile(r"^where\b"),
    re.compile(
        r"^(?:what|which)(?:\s+\w+){0,4}\s+"
        r"(?:person|author|writer|politician|general|actor|actress|singer|artist|athlete|director)\b"
    ),
    re.compile(r"\bwhat(?:\s+\w+){0,3}\s+(?:aircraft|carrier)\b"),
    re.compile(r"\b(?:what|which)(?:\s+\w+){0,3}\s+(?:company|corporation|organization)\b"),
)
PRIMARY_ANSWER_FORM_CUES = (
    "how many", "how much", "how long", "how old", "how far",
    "what year", "in what year", "which year", "what date", "on what date",
    "when was", "when did",
)
CAUSAL_CUES = (
    "what caused", "what was the cause", "cause of", "caused by",
    "what led to", "what was responsible for", "what factor caused",
    "reason for",
)


def _matches_any(question: str, cues: tuple[str, ...]) -> int:
    return sum(
        1
        for cue in cues
        if re.search(r"(?<!\w)" + re.escape(cue) + r"(?!\w)", question)
    )


def _matches_patterns(question: str, patterns: tuple[re.Pattern[str], ...]) -> int:
    return sum(1 for pattern in patterns if pattern.search(question))


def _question_only(question: str) -> str:
    text = re.split(r"\n\s*Passages\s*\n", question, maxsplit=1, flags=re.IGNORECASE)[0]
    return re.sub(r"^\s*Question\s*\n", "", text, count=1, flags=re.IGNORECASE).strip()


def _within_byte_limit(parts: list[str]) -> str:
    included: list[str] = []
    for part in parts:
        if not part:
            continue
        candidate = "\n\n".join([*included, part])
        if len(candidate.encode("utf-8")) <= MAX_CONTEXT_BYTES:
            included.append(part)

    result = "\n\n".join(included)
    if len(result.encode("utf-8")) <= MAX_CONTEXT_BYTES:
        return result
    return result.encode("utf-8")[:MAX_CONTEXT_BYTES].decode("utf-8", errors="ignore").rstrip()


def retrieval_function(question: str) -> str:
    script_dir = Path(__file__).parent.resolve()
    context_dir = script_dir / "context"
    core = (context_dir / "core.md").read_text(encoding="utf-8").strip()
    normalized = re.sub(r"\s+", " ", _question_only(question).casefold()).strip()

    if YES_NO_START.search(normalized):
        selected_files = ["yes_no.md"]
    elif _matches_any(normalized, PRIMARY_ANSWER_FORM_CUES):
        selected_files = ["answer_form.md"]
        if _matches_any(normalized, MULTI_HOP_CUES):
            selected_files.append("multi_hop.md")
    else:
        comparison_question = re.sub(r"\blast name\b", "surname", normalized)
        scores = (
            (
                "comparison.md",
                4 if EITHER_OR.search(normalized) else 0,
                _matches_any(comparison_question, COMPARISON_CUES),
            ),
            ("multi_hop.md", 0, _matches_any(normalized, MULTI_HOP_CUES)),
            (
                "answer_form.md",
                0,
                _matches_any(normalized, ANSWER_FORM_CUES)
                + _matches_patterns(normalized, ANSWER_FORM_PATTERNS),
            ),
        )
        selected_files = [
            name
            for name, bonus, cue_score in scores
            if bonus + cue_score > 0
        ]

    if _matches_any(normalized, CAUSAL_CUES) and "causal.md" not in selected_files:
        selected_files.insert(0, "causal.md")

    parts = [core]
    for selected_file in selected_files:
        category = (context_dir / selected_file).read_text(encoding="utf-8").strip()
        if category:
            parts.append(category)
    return _within_byte_limit(parts)
