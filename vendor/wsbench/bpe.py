def _bytes_to_unicode() -> dict[int, str]:
    bs = list(range(ord("!"), ord("~") + 1)) + list(range(ord("¡"), ord("¬") + 1))
    bs += list(range(ord("®"), ord("ÿ") + 1))
    cs = bs[:]
    n = 0
    for b in range(256):
        if b not in bs:
            bs.append(b)
            cs.append(256 + n)
            n += 1
    return {b: chr(c) for b, c in zip(bs, cs, strict=True)}


_U2B = {c: b for b, c in _bytes_to_unicode().items()}


def to_bytes(tok: str) -> bytes:
    return b"".join(bytes([_U2B[ch]]) if ch in _U2B else ch.encode("utf-8") for ch in tok)


def _control(text: str) -> bool:
    return any(
        (ord(c) < 0x20 and c not in "\n\t\r\x0b\x0c") or 0x7F <= ord(c) <= 0x9F for c in text
    )


def decode_token(tok: str) -> str:
    tok = tok.replace("▁", " ")
    try:
        text = to_bytes(tok).decode("utf-8")
    except UnicodeDecodeError:
        text = None
    if text is None or _control(text):
        return tok.replace("Ġ", " ").replace("Ċ", "\n")
    return text
