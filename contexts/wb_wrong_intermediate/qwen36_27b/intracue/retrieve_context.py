from pathlib import Path


MAX_CONTEXT_CHARS = 4800

_CUES_BY_FILE = {
    "clue_relations.md": (
        "composer", "author", "painter", "artist", "creator", "developer",
        "founder", "namesake", "work", "painting", "novel", "game",
        "organization", "company", "book", "song",
    ),
    "ambiguity.md": (
        "no.", "number", "title", "catalog", "credited", "credit",
        "shared", "alias", "namesake", "series", "song", "painting",
        "novel", "game", "company", "organization", "alternative",
        "ambiguous",
    ),
}


def retrieval_function(question: str) -> str:
    script_dir = Path(__file__).parent.resolve()
    context_dir = (script_dir / "context").resolve()
    core_file = context_dir / "core.md"
    core = core_file.read_text(encoding="utf-8").strip()

    lowered_question = question.casefold()
    selected = [core]
    for file in sorted(context_dir.glob("*.md"), key=lambda path: path.name):
        if file.name == "core.md":
            continue
        cues = _CUES_BY_FILE.get(file.name, ())
        if cues and any(cue in lowered_question for cue in cues):
            selected.append(file.read_text(encoding="utf-8").strip())

    result = "\n\n".join(section for section in selected if section)
    return result[:MAX_CONTEXT_CHARS]
