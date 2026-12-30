import re
from pathlib import Path


_STOP_WORDS = frozenset(
    """
    a about after all also an and any are as at be because before between both
    but by can could did do does for from had has have he her here hers him his
    how i if in into is it its may might more most no nor not of off on once
    one only or other our out over patient patients prior question should since
    so some such than that the their them then there these they this those
    through to under until up use used using very was we were what when where
    which while who why will with would you your
    answer based calculate calculation clinical criteria data met number result
    score scores
    value values age body cm current date day estimated formula height hr kg
    lb lbs m mg ml mm mmol admission initial measurement measured rate time
    today unit units weight admitted additional first health hospital medical
    minimum please set status terms treatment
    """.split()
)

_MAX_TOPIC_FILES = 1
_MAX_RETURN_CHARS = 7000
_MIN_TOPIC_OVERLAP = 1


def _tokens(text: str) -> set[str]:
    return {
        token
        for token in re.findall(r"[a-z0-9]+", text.lower())
        if len(token) > 1 and token not in _STOP_WORDS
    }


def retrieval_function(question: str) -> str:
    script_dir = Path(__file__).parent.resolve()
    context_dir = script_dir / "context"
    files = sorted(context_dir.glob("*.md"), key=lambda path: path.name)
    if not files:
        return ""

    contents = {path.name: path.read_text(encoding="utf-8") for path in files}
    core_name = "00_core.md"
    core = contents.get(core_name, "")
    question_markers = list(re.finditer(r"(?im)^\s*Question:\s*", question))
    if question_markers:
        question = question[question_markers[-1].end() :]
    question_tokens = _tokens(question)

    topics = []
    for name in sorted(contents):
        if name == core_name:
            continue
        score = len(question_tokens & _tokens(contents[name]))
        if score >= _MIN_TOPIC_OVERLAP:
            topics.append((score, name))
    topics.sort(key=lambda item: (-item[0], item[1]))

    selected = [core] if core else []
    for _, name in topics[:_MAX_TOPIC_FILES]:
        candidate = contents[name]
        combined_length = sum(map(len, selected)) + len(candidate)
        if selected:
            combined_length += 2
        if combined_length <= _MAX_RETURN_CHARS:
            selected.append(candidate)

    if not selected:
        return ""
    return "\n\n".join(selected)
