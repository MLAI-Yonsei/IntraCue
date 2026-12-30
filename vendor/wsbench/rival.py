

RIVAL_CALL_VERSION = "rv-2026-10-31e"

RIVAL_FIELD = {"rival_quote": {"type": "string"}}

RIVAL_RULE = (
    'Also give "rival_quote": when you pick an option, a SHORT quote copied exactly from the '
    "readout line with the MOST samples that gives a competing answer to the SAME hidden "
    "question: {competing} A line about another work, thing or relation, a line that names "
    "nobody in that role, and a line that also names your pick are NOT rivals. Leave it empty "
    "when there is no such line, and when you choose cannot tell."
)


def rival_rule(competing: str) -> str:
    return RIVAL_RULE.replace("{competing}", competing.strip())
