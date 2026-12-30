import re
from pathlib import Path

MAX_CONTEXT_BYTES = 20_000
TOKEN_PATTERN = re.compile(r"[a-z0-9]+")

SECTION_TRIGGERS = {
    "entity_links.md": {
        "both", "between", "which", "who", "whom", "whose", "what", "where",
        "when", "how", "from", "founder", "invented", "person", "city",
        "district", "school", "hospital", "actor", "singer", "author",
        "director", "adaptation", "vocalist", "featured", "played", "located",
        "born", "married", "based", "served", "connected", "owns", "album",
        "song", "film", "series", "book", "title", "named", "called", "known",
        "epithet", "alias", "identity", "name", "edition", "season", "round",
        "period", "nationality", "country", "followup", "canonical", "full",
        "formal", "relation", "relationship", "connection",
    },
    "comparisons.md": {
        "both", "common", "same", "either", "or", "which", "versus", "vs", "compare",
        "compared", "differ", "difference", "different", "contrast", "whereas",
        "taller", "shorter", "younger", "older", "earlier",
        "later", "first", "last", "more", "less", "longer", "higher",
        "lower", "highest", "lowest", "largest", "smallest", "than", "private",
        "public", "yes", "no", "between", "diverse", "diversity", "experience",
        "experiences", "job", "jobs", "work", "occupation", "occupations",
        "profession", "professions", "role", "roles", "industry", "artist",
        "category", "edition", "season", "round", "scope", "scopes", "range",
        "breadth", "broader", "widest", "career", "careers", "field", "fields",
        "genre", "genres",
    },
}


def _tokens(text: str) -> set[str]:
    return set(TOKEN_PATTERN.findall(text.casefold()))


def retrieval_function(question: str) -> str:
    script_dir = Path(__file__).resolve().parent
    context_dir = script_dir / "context"
    try:
        context_root = context_dir.resolve(strict=True)
    except OSError:
        return ""
    if context_root != context_dir:
        return ""
    files = [
        path
        for path in context_dir.rglob("*.md")
        if path.is_file() and path.resolve().is_relative_to(context_dir)
    ]
    files.sort(key=lambda path: path.relative_to(context_dir).as_posix())
    if not files:
        return ""

    contents = {path: path.read_text(encoding="utf-8") for path in files}
    core_files = [path for path in files if path.name == "core.md"]
    if not core_files:
        core_files = files[:1]

    question_tokens = _tokens(question or "")
    core_set = set(core_files)
    ranked_sections = []
    for path in files:
        if path in core_set:
            continue
        triggers = SECTION_TRIGGERS.get(path.name, set())
        score = len(question_tokens & triggers)
        if score:
            ranked_sections.append((score, path.relative_to(context_dir).as_posix(), path))
    ranked_sections.sort(key=lambda item: (-item[0], item[1]))

    selected = [(path, contents[path]) for path in core_files]
    selected.extend((path, contents[path]) for _, _, path in ranked_sections)

    result_parts = []
    used_bytes = 0
    for _, content in selected:
        separator = "\n\n" if result_parts else ""
        addition_bytes = len((separator + content).encode("utf-8"))
        if used_bytes + addition_bytes <= MAX_CONTEXT_BYTES:
            result_parts.append(content)
            used_bytes += addition_bytes
    return "\n\n".join(result_parts)
