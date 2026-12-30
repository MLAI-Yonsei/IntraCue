from typing import Any


def user_span_ids(tok: Any, text: str) -> list[int]:
    strings = sorted((t.content for t in tok.added_tokens_decoder.values()), key=len, reverse=True)
    kw = {"add_special_tokens": False, "split_special_tokens": True}
    ids: list[int] = []
    i = j = 0
    while j < len(text):
        hit = next((s for s in strings if text.startswith(s, j)), None)
        if hit is None:
            j += 1
            continue
        if j > i:
            ids += tok(text[i:j], **kw).input_ids
        ids += tok(hit[0], **kw).input_ids + tok(hit[1:], **kw).input_ids
        i = j = j + len(hit)
    if i < len(text):
        ids += tok(text[i:], **kw).input_ids
    return ids


def thinking_prompt_ids(tok, messages):
    roles = [message["role"] for message in messages]
    if roles not in (["user"], ["system", "user"]):
        raise ValueError("WorkspaceBench requires its frozen user prompt with optional system context")
    markers = [f"\x00WI_CONTEXT_SPAN_{index}\x00" for index in range(len(messages))]
    rendered = tok.apply_chat_template(
        [{"role": role, "content": marker} for role, marker in zip(roles, markers, strict=True)],
        tokenize=False, add_generation_prompt=True, enable_thinking=True,
    )
    if not rendered.endswith("<think>\n"):
        raise ValueError("The pinned template did not open native Thinking")
    ids = []
    for message, marker in zip(messages, markers, strict=True):
        before, rendered = rendered.split(marker, 1)
        ids.extend(tok(before, add_special_tokens=False).input_ids)
        ids.extend(user_span_ids(tok, message["content"].strip()))
    ids.extend(tok(rendered, add_special_tokens=False).input_ids)
    return ids


def partition(generated, opener, closer, eos):
    if opener in generated or generated.count(closer) > 1 or any(t in eos for t in generated[:-1]):
        raise ValueError("Malformed native Thinking delimiters or generation stop token")
    stopped = bool(generated and generated[-1] in eos)
    tokens = generated[:-1] if stopped else generated
    close_index = tokens.index(closer) if closer in tokens else None
    return {
        "thinking_token_ids": tokens if close_index is None else tokens[:close_index],
        "answer_token_ids": [] if close_index is None else tokens[close_index + 1:],
        "thinking_complete": close_index is not None, "thinking_close_index": close_index,
        "finish_reason": "stop" if stopped else "length", "truncated": not stopped,
        "generated_ids": generated,
    }
