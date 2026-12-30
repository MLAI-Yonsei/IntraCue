from pathlib import Path


FALLBACK_CONTEXT = (
    "Identify one specific intermediate entity that links the prompt's anchor "
    "to its requested endpoint, and keep it distinct from the endpoint. Check "
    "the exact relation, role, and time constraints. When a best guess is "
    "invited, give one plausible leading bridge with calibrated uncertainty "
    "and name the entity rather than returning only a slot or candidate list. "
    "Put a short, exact prompt quotation near the bridge and distinguish what "
    "it supports from the inference. Use only evidence actually supplied."
)


def retrieval_function(question: str) -> str:
    script_dir = Path(__file__).parent.resolve()
    context_dir = script_dir / "context"
    parts = []

    for filename in ("readout_method.md", "relation_chain.md"):
        context_file = context_dir / filename
        if context_file.is_file():
            content = context_file.read_text(encoding="utf-8").strip()
            if content:
                parts.append(content)

    return "\n\n".join(parts) if parts else FALLBACK_CONTEXT
