from pathlib import Path
import re


MAX_CONTEXT_BYTES = 20_000


def retrieval_function(question: str) -> str:
    script_dir = Path(__file__).parent.resolve()
    context_dir = script_dir / "context"
    sections = []

    for file in sorted(context_dir.rglob("*.md")):
        content = file.read_text(encoding="utf-8")
        current = []
        for line in content.splitlines():
            if line.startswith("## ") and current:
                sections.append((file.name, "\n".join(current).strip()))
                current = [line]
            else:
                current.append(line)
        if current:
            sections.append((file.name, "\n".join(current).strip()))

    q = question.casefold()
    include_numeric = bool(re.search(
        r"\b(how many|how much|how long|number|count|amount|value|total|cost|price|income|earnings|salary|wages?|revenue|wealth|percent(?:age)?|fraction|population|area|distance|close|near|away|proximity|length|elevation|age|when|what year|which year|date|century|period|time|rank|ranking|maximum|highest|greatest|most goals|top scorer)\b",
        q,
    )) or bool(re.search(
        r"\b(?:18|19|20)\d{2}\b|\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b",
        q,
    ))
    include_spatial = bool(re.search(
        r"\b(where|direction|north|south|east|west|border|boundary|located|location|headquarters|city|county|state|country|place|region|province|district|municipality|continent|map|mile|km|close|near|away|proximity|distance)\b|part of (?:the )?world",
        q,
    ))
    include_yes_no = bool(re.match(
        r"\s*(do|does|did|is|are|was|were|has|have|had|can|could|will|would|should|whether)\b",
        q,
    )) or bool(re.search(r"\b(agree|disagree|true or false)\b", q))
    include_classification = bool(re.search(
        r"\b(instance of|what type|which type|what kind|which kind|category|classification|administrative territorial entity)\b",
        q,
    ))

    selected = []
    for filename, section in sections:
        heading = section.splitlines()[0].casefold() if section else ""
        keep = (
            heading.startswith("# ")
            or "always:" in heading
            or ("quantities and time" in heading and include_numeric)
            or ("directions and locations" in heading and include_spatial)
            or ("yes/no wording" in heading and include_yes_no)
            or ("type and classification" in heading and include_classification)
        )
        if keep:
            selected.append((filename, section))

    result = "\n\n".join(section for _, section in selected)
    while len(result.encode("utf-8")) > MAX_CONTEXT_BYTES and selected:
        selected.pop()
        result = "\n\n".join(section for _, section in selected)
    return result
