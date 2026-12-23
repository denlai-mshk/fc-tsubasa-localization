import re


MESSAGE_CONTROL_OPERANDS = {0xF9: 1, 0xFA: 1, 0xFB: 0, 0xFC: 0, 0xFD: 0}
CONTROL_TOKEN = re.compile(r"\[CTRL:([0-9A-F]{2})(?::([0-9A-F]+))?\]")


def translation_parts(text: str) -> list[str | bytes]:
    parts: list[str | bytes] = []
    position = 0
    for match in re.finditer(r"\[[^\[\]\n]*\]", text):
        literal = text[position:match.start()]
        if "[" in literal or "]" in literal:
            raise ValueError("unbalanced text token")
        if literal:
            parts.append(literal)
        token = CONTROL_TOKEN.fullmatch(match.group())
        if token is None:
            raise ValueError(f"unrecognized text token: {match.group()}")
        opcode = int(token[1], 16)
        operands = token[2] or ""
        length = MESSAGE_CONTROL_OPERANDS.get(opcode)
        if length is None or len(operands) != length * 2:
            raise ValueError(f"unverified control or wrong operand length: {match.group()}")
        parts.append(bytes((opcode,)) + bytes.fromhex(operands))
        position = match.end()
    literal = text[position:]
    if "[" in literal or "]" in literal:
        raise ValueError("unbalanced text token")
    if literal:
        parts.append(literal)
    return parts


def visible_text(text: str) -> str:
    return "".join(part for part in translation_parts(text) if isinstance(part, str))
