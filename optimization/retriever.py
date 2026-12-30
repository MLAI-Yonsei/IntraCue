import json
from pathlib import Path


def select_documents(question, documents, rules):
    query = question.casefold()
    active = []
    for name, spec in sorted(rules.items()):
        terms = [word.casefold() for word in spec["terms"]]
        hits = sum(word in query for word in terms)
        if not terms or hits:
            active.append((-spec["priority"], -hits, name))
    return "\n\n".join(documents[name].strip() for _, _, name in sorted(active))


def retrieval_function(question):
    root = Path(__file__).parent
    rules = json.loads((root / "retrieval.json").read_bytes())
    docs = {k: (root / "context" / k).read_text(encoding="utf-8") for k in rules}
    return select_documents(question, docs, rules)
