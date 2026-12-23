import csv
import hashlib
import unicodedata
from pathlib import Path


SOURCE_SHA1 = "6ab664136f99766b209a41c0f41413f65e95dbb8"
POINTER_OFFSET = 0x3C9B
NAME_COUNT = 0x6D
KANA = "あいうえおかきくけこさしすせそたちつてとなにぬねのはひふへほまみむめもやゆよらりるれろわをんっゃゅょ"
BASE_FONT_SYMBOLS = {
    0x04: "─",
    0x5A: "、", 0x5B: "。", 0x5C: "！", 0x5D: "？", 0x5E: "＋",
    0x5F: "…", 0x60: " ", 0x61: "：", 0x62: "「", 0x63: "」",
    **{0x64 + index: str(index) for index in range(10)},
    0x6E: "ー", 0x6F: "…", 0xAA: "ェ", 0xAB: "ィ", 0xAC: "ァ", 0xAD: "ォ",
    **dict(zip(range(0xC0, 0xCF), "ACDEFGHIKMRSTVW")),
    0xCF: "Y", 0xD0: "J", 0xD1: "P", 0xD2: "・", 0xD4: "B",
}


def verified_rom(path: Path) -> bytes:
    rom = path.read_bytes()
    if hashlib.sha1(rom, usedforsecurity=False).hexdigest() != SOURCE_SHA1:
        raise ValueError(f"{path}: not the verified Japan ROM (SHA-1 mismatch)")
    return rom


def decode_glyph(code: int) -> tuple[int, int]:
    if code == 0x4A:
        return 0x04, 0
    if code == 0x4B:
        return 0xD4, 0
    value = code & 0x7F
    if value >= 0x6D:
        return (value + 0x53) & 0xFF, 0
    mark = 0
    if value >= 0x4A:
        value -= 0x4A
        mark = 0x58
        if value >= 0x1E:
            value -= 5
            mark = 0x59
    return value + 0x26 + (0x52 if code & 0x80 else 0), mark


def decode_name(raw: bytes) -> tuple[str, list[str]]:
    result: list[str] = []
    unresolved: list[str] = []
    for code in raw:
        tile, mark = decode_glyph(code)
        if 0x26 <= tile < 0x26 + len(KANA):
            char = KANA[tile - 0x26]
        elif 0x78 <= tile < 0x78 + len(KANA):
            char = chr(ord(KANA[tile - 0x78]) + 0x60)
        elif tile in BASE_FONT_SYMBOLS:
            char = BASE_FONT_SYMBOLS[tile]
        else:
            char = f"[BYTE:{code:02X}]"
            unresolved.append(char)
        if mark:
            char += "\u3099" if mark == 0x58 else "\u309a"
        result.append(unicodedata.normalize("NFC", char))
    return "".join(result), unresolved


def hiragana(text: str) -> str:
    return unicodedata.normalize(
        "NFC", "".join(chr(ord(char) - 0x60) if "ァ" <= char <= "ヶ" else char for char in text)
    ).strip()


def glossary_matches(path: Path) -> dict[str, list[dict[str, str]]]:
    matches: dict[str, list[dict[str, str]]] = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        for row in reader:
            for name in {row["fc_kana_display"], *row["fc_kana_alt"].split("|")} - {""}:
                matches.setdefault(hiragana(name), []).append(row)
    return matches


def extract_names(rom: bytes, glossary: Path) -> list[dict[str, object]]:
    matches = glossary_matches(glossary)
    entries: list[dict[str, object]] = []
    first_string = POINTER_OFFSET + 2 * NAME_COUNT
    for name_id in range(1, NAME_COUNT):
        pointer = int.from_bytes(rom[POINTER_OFFSET + 2 * name_id : POINTER_OFFSET + 2 * name_id + 2], "little")
        offset = pointer - 0x8000 + 16
        if not first_string <= offset < 0x3FEA:
            raise ValueError(f"name {name_id:02X}: pointer outside the verified catalog")
        length = rom[offset]
        if not 1 <= length <= 8 or offset + 1 + length > 0x3FEA:
            raise ValueError(f"name {name_id:02X}: invalid name length")
        raw = rom[offset + 1 : offset + 1 + length]
        decoded, unresolved = decode_name(raw)
        candidates = matches.get(hiragana(decoded), [])
        status = "unmapped" if not candidates else "ambiguous" if len(candidates) != 1 else candidates[0]["hk_status"]
        row = candidates[0] if len(candidates) == 1 else None
        entries.append({
            "id": f"name_{name_id:02X}",
            "name_id": name_id,
            "bank": 0,
            "offset": offset,
            "max_bytes": length,
            "max_lines": 1,
            "raw_hex": raw.hex().upper(),
            "raw_jp": decoded,
            "zh_hk": row["zh_hk_short"] if row is not None and status == "confirmed" else "",
            "zh_hk_full": row["zh_hk_full"] if row is not None and status == "confirmed" else "",
            "glossary_status": status,
            "unresolved_codes": unresolved,
            "note": row["rom_verify_note"] if row is not None else "TODO_VERIFY",
        })
    return entries
