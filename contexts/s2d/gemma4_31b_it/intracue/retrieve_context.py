def retrieval_function(question: str) -> str:
    from pathlib import Path

    script_dir = Path(__file__).parent.resolve()
    context_dir = script_dir / "context"
    context_files = sorted(context_dir.rglob("*.md"))
    return "\n\n".join(file.read_text(encoding="utf-8") for file in context_files)
