import re
from pathlib import Path


MAX_CONTEXT_BYTES = 20_000

_ALWAYS_FILES = {"00_core.md", "30_supporting_facts.md"}
_FILE_ORDER = (
    "00_core.md",
    "10_answer_selection.md",
    "20_relations_and_comparisons.md",
    "30_supporting_facts.md",
    "40_dates_and_quantities.md",
)
_ALWAYS_SECTIONS = {
    "10_answer_selection.md": {
        "answer slot and scope",
        "person names and evidence wording",
    }
}

_STOP_WORDS = {
    "a", "about", "after", "all", "also", "am", "an", "and", "are", "as",
    "at", "be", "because", "been", "before", "being", "between", "both",
    "but", "by", "can", "did", "do", "does", "for", "from", "had", "has",
    "have", "he", "her", "here", "him", "his", "how", "i", "if", "in",
    "into", "is", "it", "its", "itself", "me", "more", "most", "much",
    "must", "my", "no", "nor", "not", "of", "on", "one", "or", "our",
    "out", "over", "same", "she", "should", "so", "some", "such", "than",
    "that", "the", "their", "them", "then", "there", "these", "they",
    "this", "those", "through", "to", "too", "under", "until", "up",
    "very", "was", "we", "were", "what", "when", "where", "which", "while",
    "who", "whom", "whose", "why", "will", "with", "would", "you", "your",
}

_SECTION_CUES = {
    "10_answer_selection.md": {
        "comparisons quantities and relations": (
            "both", "between", "compare", "compared", "more", "less", "than",
            "differ", "difference", "different", "unlike", "whereas", "longer",
            "shorter", "taller", "higher", "earlier", "later", "oldest",
            "youngest", "largest", "smallest", "first", "last", "either",
            "versus", "vs", "greater", "fewer", "better", "worse", "most",
            "least", "shared", "common", "in common", "kind", "type",
            "category", "highest", "lowest", "maximum", "minimum",
            "greatest", "profession", "occupation", "job", "role", "how many",
            "how much", "how long", "how far", "how tall", "how high",
            "how wide", "how old", "age", "duration", "height", "weight",
            "population", "distance", "capacity", "price", "cost", "salary",
            "percent", "percentage", "when", "year", "date", "born", "founded",
            "active", "century", "decade", "month", "day", "cause", "reason",
            "famous for", "known for",
        ),
    },
    "20_relations_and_comparisons.md": {
        "multi-hop and entity identity": (
            "who", "whom", "whose", "which", "named after", "based on",
            "known as", "called", "nickname", "epithet", "song", "album",
            "film", "movie", "book", "author", "artist", "singer", "actor",
            "actress", "starring", "starred", "founded", "created", "written",
            "co-authored", "connected", "connection", "relationship", "related",
            "associated with", "linked", "bridge", "same title", "famous for",
            "known for",
        ),
        "credits and roles": (
            "producer", "produced", "production", "credit", "director",
            "written by", "co-authored", "composer",
        ),
        "comparisons": (
            "both", "between", "compare", "compared", "more", "less", "differ",
            "difference", "different", "unlike", "whereas", "longer", "shorter",
            "taller", "higher", "earlier", "later", "oldest", "youngest",
            "largest", "smallest", "first", "last", "same", "either", "each",
            "than", "versus", "vs", "greater", "fewer", "better", "worse",
            "most", "least", "common", "shared", "highest", "lowest",
            "maximum", "minimum", "greatest", "profession", "occupation",
            "job", "role", "edition", "rank",
        ),
    },
    "40_dates_and_quantities.md": {
        "dates and temporal identity": (
            "when", "year", "date", "born", "founded", "active", "century",
            "decade", "month", "day", "before", "after", "earliest", "latest",
        ),
        "counts and measurements": (
            "how many", "how much", "how long", "how far", "how tall",
            "how high", "how wide", "how old", "age", "duration", "height",
            "weight", "weigh", "population", "distance", "capacity", "seating",
            "price", "cost", "salary", "rank", "percent", "percentage",
        ),
    },
}


def _tokens(text: str) -> set[str]:
    return {
        token
        for token in re.findall(r"\w+", text.casefold(), flags=re.UNICODE)
        if token not in _STOP_WORDS and not token.isdecimal()
    }


def _normalized_phrase(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.casefold(), flags=re.UNICODE))


def _has_cue(question_words: str, cue: str) -> bool:
    normalized = _normalized_phrase(cue)
    return bool(normalized) and f" {normalized} " in question_words


def _markdown_sections(text: str) -> list[str]:
    sections = []
    current = []
    for line in text.splitlines():
        if re.match(r"^#{1,6}\s", line):
            section = "\n".join(current).strip()
            if section:
                sections.append(section)
            current = [line]
        else:
            current.append(line)
    section = "\n".join(current).strip()
    if section:
        sections.append(section)
    return sections


def _heading(section: str) -> str:
    first_line = section.splitlines()[0] if section.splitlines() else ""
    match = re.match(r"^#{1,6}\s+(.+)$", first_line)
    return _normalized_phrase(match.group(1)) if match else ""


def _section_is_relevant(
    filename: str,
    section: str,
    question_words: str,
    question_tokens: set[str],
) -> bool:
    if filename in _ALWAYS_FILES:
        return True

    heading = _heading(section)
    if heading in _ALWAYS_SECTIONS.get(filename, set()):
        return True

    cue_groups = _SECTION_CUES.get(filename)
    if cue_groups is None:
        return True

    cues = cue_groups.get(heading, ())
    if any(_has_cue(question_words, cue) for cue in cues):
        return True

    return len(question_tokens.intersection(_tokens(section))) >= 2


def _bounded_join(sections: list[str]) -> str:
    result = ""
    for section in sections:
        section = section.strip()
        if not section:
            continue
        candidate = f"{result}\n\n{section}" if result else section
        if len(candidate.encode("utf-8")) <= MAX_CONTEXT_BYTES:
            result = candidate
            continue
        if not result:
            return section.encode("utf-8")[:MAX_CONTEXT_BYTES].decode(
                "utf-8", errors="ignore"
            )
        break
    return result


def retrieval_function(question: str) -> str:
    script_dir = Path(__file__).resolve().parent
    context_dir = script_dir / "context"
    if not context_dir.is_dir():
        return ""

    context_root = context_dir.resolve()
    if context_root != context_dir:
        return ""

    question_tokens = _tokens(question or "")
    question_words = " " + " ".join(
        re.findall(r"\w+", (question or "").casefold(), flags=re.UNICODE)
    ) + " "
    paths = sorted(
        context_root.rglob("*.md"),
        key=lambda path: (
            _FILE_ORDER.index(path.name)
            if path.name in _FILE_ORDER
            else len(_FILE_ORDER),
            path.relative_to(context_root).as_posix(),
        ),
    )

    selected_sections = []
    for path in paths:
        resolved = path.resolve()
        if context_root not in resolved.parents or not resolved.is_file():
            continue
        text = resolved.read_text(encoding="utf-8")
        selected_sections.extend(
            section
            for section in _markdown_sections(text)
            if _section_is_relevant(
                path.name, section, question_words, question_tokens
            )
        )

    return _bounded_join(selected_sections)
