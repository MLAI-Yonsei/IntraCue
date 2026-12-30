from pathlib import Path
import re


def retrieval_function(question: str) -> str:
    script_dir = Path(__file__).resolve().parent
    context_dir = script_dir / "context"

    files = [
        context_dir / "core.md",
        context_dir / "answer_selection.md",
        context_dir / "support_selection.md",
    ]
    q = question.casefold()
    comparison_cues = (
        "taller", "shorter", "higher", "highest", "lower", "lowest",
        "older", "oldest", "younger", "earlier", "earliest", "later",
        "latest", "first", "last", "longer", "wider", "broader", "more",
        "less", "most", "least", "largest", "smallest", "greatest",
        "fewest", "scope", "compare", "compared", "which wins", "between",
        "common", "share", "shared", "versus", "same", "both", "either",
        "neither", "differ", "difference", "different", "unlike", "whereas",
        "job", "jobs", "occupation", "occupations", "role", "roles",
        "position", "positions", "credits", "affiliated", "organization",
        "company", "studio",
    )
    has_alternatives = bool(
        re.search(r"\bor\b", q)
        or re.search(r"\band\b", q)
        or re.search(r"\bwhich of\b", q)
        or re.search(r"\bone of\b", q)
        or re.search(r"\bvs\.?\b", q)
        or re.search(r"\bof\b.*\band\b.*\bwhich\b", q)
    )
    if has_alternatives or any(
        re.search(r"\b" + re.escape(cue) + r"\b", q) for cue in comparison_cues
    ):
        files.append(context_dir / "comparison.md")

    sections = []
    for path in files:
        resolved = path.resolve()
        if resolved.parent != context_dir.resolve() or resolved.suffix != ".md":
            continue
        with resolved.open("r", encoding="utf-8") as f:
            sections.append(f.read().strip())
    return "\n\n".join(sections)[:16000]
