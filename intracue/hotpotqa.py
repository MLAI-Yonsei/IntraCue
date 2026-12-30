import json


def render_prompt(row, instruction=''):
    passages = '\n\n'.join((f"[{i}] {v['title']}\n{v['text']}" for i, v in enumerate(row['passages'], 1)))
    parts = [f"Question\n{row['question']}", f'Passages\n{passages}']
    if instruction.strip():
        parts.append(instruction.strip())
    parts += ['Sentence IDs in brackets are zero-based within each paragraph. End with exactly two lines. First write Supporting Facts: followed by a JSON array of [document title, sentence ID] pairs using the original titles and numbered sentences. Then write the answer on the last line.', 'End with a line in the form Answer: <short answer>.']
    return '\n\n'.join(parts)


def parse_output(content):
    lines = [line.strip() for line in content.splitlines() if line.strip()]
    if not lines:
        return ('', [], 'empty_content')
    if not lines[-1].startswith('Answer:'):
        return ('', [], 'contract_violation')
    answer = lines[-1].removeprefix('Answer:').strip()
    support = []
    if len(lines) >= 2 and lines[-2].startswith('Supporting Facts:'):
        raw = lines[-2].removeprefix('Supporting Facts:').strip()
        try:
            decoded = json.loads(raw)
        except json.JSONDecodeError:
            decoded = None
        if isinstance(decoded, list) and all((isinstance(x, list) and len(x) == 2 and isinstance(x[0], str) and (type(x[1]) is int) for x in decoded)):
            support = decoded
    return (answer, support, 'ok' if answer else 'empty_answer')
