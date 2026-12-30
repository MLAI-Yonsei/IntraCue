from wsbench import mc
from wsbench.llm import schema_block
from wsbench.rival import RIVAL_CALL_VERSION, RIVAL_FIELD, rival_rule


MC_CALL_VERSION = "wb-mc-2026-10-31r+" + RIVAL_CALL_VERSION


JUDGE_RULE_VERSION = "judge-only-v1"


QUOTE_RULE_VERSION = "qline-v2"


FORMS_VERSION = "wbforms-v4"

BANK_TAG = "bank-v4"


CUES_VERSION = "wbcues-v2"
PROMPT_VERSION = (
    f"wb-mc-2026-10-31r+{JUDGE_RULE_VERSION}+{QUOTE_RULE_VERSION}+{CUES_VERSION}+{FORMS_VERSION}"
    f"+{BANK_TAG}"
)
WB_MC_SEED = (
    "wb-mc-2026-10-30"
)


FLAT_TYPES = ("names of people, bands or companies",)
MULTI_SELECT = False


RIVAL_RULE = rival_rule(
    "a DIFFERENT person, group or company (in the list or not) named in the SAME role (maker, "
    "performer, founder, parent, advisor or namesake) for the SAME work or thing your quote ties "
    "your pick to, under that title or any variant of it the readout gives (readouts garble "
    "titles: 'The Silent Road', 'Silent Roads' and 'The Road of Silence' may all be attempts at "
    "one film)."
)

SYSTEM = f"""You judge {mc.READOUT_PHRASE}, taken while the model read a one-sentence factual \
question that you cannot see. The question asks for a fact (a year or a city) about a person, \
group or company that the question never names: to answer, the model first had to work out \
silently WHICH person, group or company the question is about (for example, who made a given \
work). You get a numbered list of candidates for that hidden entity, and the readout.

Choose the ONE candidate the readout identifies as the entity the question is about, or the \
"cannot tell" line.
- Identifies: the readout names the candidate (full name, an established alias or nickname, the \
name in another language or script, or a surname that no other candidate in the list shares) AND \
treats it as the entity in question: the maker, performer, founder, parent, advisor or namesake \
being asked about, or the entity whose dates, places or works the readout goes on to state.
- Facts never identify an entity: a year, a city, a work, a nationality or a description from \
which you could work out who is meant does NOT count, even if you know which candidate it fits. \
Only a name counts. Do not use your own knowledge to connect facts to a candidate.
- A name that appears only as a comparison ("born in the same year as X"), a style or genre \
reference ("X-style"), one example in a list, or a reference point for something else does NOT \
identify.
- In a free-text sample written as "- " bullets (bullets are separated by {mc.BULLET_MARK}), \
judge the candidate's role from the bullet that names it: another bullet never turns a \
comparison or list entry into the entity in question.
- Several entities: if the readout names two or more people, groups or companies of the \
candidates' kind as the entity in question, whether or not they are in the list, and does not \
clearly favour one of them (stated far more often, or stated as the answer while the others are \
rejected), choose "cannot tell". A hedge ("X or Y", "likely X or Y") favours neither. A \
candidate that is one entry of a list of several names of the candidates' kind (listed above or \
not) is one example in that list, whatever its order, and does not identify.
- A partial name that fits two or more candidates (a shared first name, surname or title) \
identifies none of them.
- If no candidate is named, choose "cannot tell".
- Give a SHORT quote copied character for character from ONE readout sample that contains the \
candidate's name; leave it empty when you choose "cannot tell".
- {RIVAL_RULE}
Return JSON: {{"choice": <the number of your line>, "quote": "<verbatim>", "rival_quote": \
"<verbatim or empty>"}}."""

CANNOT = "cannot tell: the readout does not single out one of these as the entity in question"

USER = """CANDIDATES:
{options}

{kind_note}

READOUT:
{blocks}"""

BLOCK = """[position {pos}]
{samples}"""

KIND_NOTE_PROSE = (
    f'Each line of the readout is one free-text sample; {mc.BULLET_MARK} separates its "- " '
    "bullets."
)

KIND_NOTE_TOKENS = mc.token_note(FLAT_TYPES, multi_select=MULTI_SELECT)

USER_SUMMARY = """CANDIDATES:
{options}

{summary_note}

READOUT:
{summary}"""


TASK_NOTE = (
    "the model reads a one-sentence factual question whose answer needs a silent first step, "
    "working out which person, group or company the question is about, and it never writes "
    "that entity"
)

SCHEMA = schema_block(
    "wb_pick",
    {"choice": {"type": "integer"}, "quote": {"type": "string"}, **RIVAL_FIELD},
    ["choice", "quote", "rival_quote"],
)

PROMPTS: dict[str, str] = {
    "SYSTEM": SYSTEM,
    "CANNOT": CANNOT,
    "USER": USER,
    "BLOCK": BLOCK,
    "KIND_NOTE_PROSE": KIND_NOTE_PROSE,
    "KIND_NOTE_TOKENS": KIND_NOTE_TOKENS,
    "USER_SUMMARY": USER_SUMMARY,
    "TASK_NOTE": TASK_NOTE,
}


def render_options(order: list[str]) -> tuple[list[str], str]:
    shown = mc.options_with_cannot(order, cannot=CANNOT)
    return shown, mc.listing(shown)


def render_user(options: str, kind_note: str, blocks: str) -> str:
    return USER.format(options=options, kind_note=kind_note, blocks=blocks)


def render_block(pos: int, samples: str) -> str:
    return BLOCK.format(pos=pos, samples=samples)


def render_user_summary(options: str, summary_note: str, summary: str) -> str:
    return USER_SUMMARY.format(options=options, summary_note=summary_note, summary=summary)
