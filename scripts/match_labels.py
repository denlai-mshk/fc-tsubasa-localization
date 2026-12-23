import json
import re
from pathlib import Path

from asm6502 import assemble
from ct1_names import decode_glyph, extract_names
from roster_font import load_glyphs, text_tiles


ROOT = Path(__file__).resolve().parents[1]
# Unread in both native 227/230-action traces and unreachable by the name decoder.
MATCH_SLOTS = (
    0x02, 0x03, 0x0B, 0x0E, 0x1F, 0x23, 0x71, 0x72, 0x74,
    0x76, 0x77, 0xF0, 0xF1, 0xF4, 0xF8, 0xF9, 0xFA, 0xFB,
)


def match_label_glyphs() -> dict[str, tuple[bytes, int]]:
    return {char: (bitmap, 16) for char, (bitmap, _) in load_glyphs().items()}


def match_packet(source: bytes, slots: tuple[int, ...] = MATCH_SLOTS) -> tuple[bytes, bytes, dict[str, object]]:
    entries = json.loads((ROOT / "text" / "zh_hk" / "match_labels.json").read_text(encoding="utf-8"))
    catalog = {entry["name_id"]: entry for entry in extract_names(source, ROOT / "ct1_fc_glossary_hk.csv")}
    if (
        not isinstance(entries, list) or any(not isinstance(entry, dict) for entry in entries)
        or [entry.get("name_id") for entry in entries] != [0x51, 0x52]
    ):
        raise ValueError("match labels must retain the two verified source IDs in order")
    if len(set(slots)) != len(slots) or not set(slots) <= set(MATCH_SLOTS):
        raise ValueError("match font slots are not a unique subset of the verified budget")
    if set(slots) & {tile for code in range(256) for tile in decode_glyph(code)}:
        raise ValueError("match font overwrites a native decoder glyph")
    glyphs = load_glyphs()
    label_glyphs = match_label_glyphs()
    tiles = {bytes(16): 0}
    uploads = bytearray()
    words = bytearray()

    def encode_tiles(bitmaps: list[bytes], table: dict[bytes, int], uploaded: bytearray) -> bytes:
        encoded = bytearray()
        for bitmap in bitmaps:
            if bitmap not in table:
                index = len(table) - 1
                if index >= len(slots):
                    raise ValueError("match font exceeds its verified safe-slot budget")
                table[bitmap] = slots[index]
                uploaded.extend(bytes((slots[index],)) + bitmap)
            encoded.append(table[bitmap])
        return bytes(encoded)

    for entry in entries:
        name_id = entry["name_id"]
        if entry.get("raw_jp") != catalog[name_id]["raw_jp"] or catalog[name_id]["max_bytes"] != 8:
            raise ValueError("match label does not match the eight-column source record")
        text = entry.get("zh_hk")
        if (
            not isinstance(text, str) or not text.strip() or not text.isprintable()
            or re.search(r"[\u3040-\u30ff]", text)
        ):
            raise ValueError("match label is empty or retains Japanese kana")
        rendered = text_tiles(text, label_glyphs, width=32) + [bytes(16)] * 8
        words.extend(encode_tiles(rendered, tiles, uploads))
    sidebar_tiles = tiles.copy()
    prompts = json.loads((ROOT / "text" / "zh_hk" / "match_prompts.json").read_text(encoding="utf-8"))
    if (
        not isinstance(prompts, list) or len(prompts) != 2
        or not isinstance(prompts[0], dict) or prompts[0].get("descriptor_ids") != [0xF913, 0xF979]
        or prompts[0].get("raw_hex") != "5D020C283A37" or prompts[0].get("native_suffix_hex") != "37"
        or not isinstance(prompts[1], dict) or prompts[1].get("descriptor_ids") != [0xF941]
        or prompts[1].get("raw_hex") != "592915E88C37" or prompts[1].get("native_suffix_hex") != "37"
    ):
        raise ValueError("match prompts must retain all three verified six-column source spans")
    for entry in prompts:
        for descriptor in entry["descriptor_ids"]:
            offset = 0x8010 + descriptor - 0xC000
            if source[offset + 1:offset + 9] != bytes.fromhex(entry["raw_hex"] + "FFFF"):
                raise ValueError("match prompt does not match the original literal and terminators")
        text = entry.get("zh_hk")
        if (
            not isinstance(text, str) or not text.strip() or not text.isprintable()
            or re.search(r"[\u3040-\u30ff]", text)
        ):
            raise ValueError("match prompt is empty or retains Japanese kana")
    prompt = prompts[0]
    prompt_words = bytearray(encode_tiles(text_tiles(prompt["zh_hk"], glyphs, width=24), tiles, uploads))
    prompt_slots = set(prompt_words) - {0}
    bottom, top = decode_glyph(0x37)
    prompt_words.extend((top, bottom, 0, 0, 0, 0))
    pass_tiles = sidebar_tiles.copy()
    delta_uploads = bytearray()
    pass_words = bytearray(encode_tiles(
        text_tiles(prompts[1]["zh_hk"], glyphs, width=24), pass_tiles, delta_uploads,
    ))
    pass_slots = set(pass_words) - {0}
    pass_words.extend((top, bottom, 0, 0, 0, 0))
    for slot in slots[len(pass_tiles) - 1:]:
        delta_uploads.extend(bytes((slot,)) + bytes(16))
    delta = bytes((len(slots) - len(sidebar_tiles) + 1,)) + delta_uploads
    return bytes(words), bytes((len(tiles) - 1,)) + uploads, {
        "entries": entries, "font_tiles": len(tiles) - 1, "safe_slots": list(slots),
        "tile_ids": sorted(set(tiles.values()) - {0}), "field_pixels": 64,
        "prompt": prompt | {
            "words_hex": prompt_words.hex().upper(), "tile_ids": sorted(prompt_slots),
            "body_pixels": 24, "field_pixels": 48, "words_address": 0xFDF0,
            "rendering_control": "complemented Chinese body; unchanged native question mark",
        },
        "pass_prompt": prompts[1] | {
            "words_hex": pass_words.hex().upper(), "packet_hex": delta.hex().upper(),
            "tile_ids": sorted(pass_slots), "font_context": 2,
            "body_pixels": 24, "field_pixels": 48, "words_address": 0xFD44,
            "packet_address": 0xFD80, "packet_bytes": len(delta),
            "shared_sidebar_tile_ids": sorted(pass_slots & set(words)),
            "rendering_control": "complemented Chinese body; unchanged native question mark",
        },
        "font_flag": 0x6F0C, "source_bank": 2, "writer_address": 0xFC40,
        "packet_address": 0xFE20, "packet_bytes": len(uploads) + 1,
        "scope": "two sidebar labels, two how-do prompts and pass-recipient question; not all match commands, commentary or player names",
    }


def match_font_page(source: bytes) -> bytes:
    _, packet, _ = match_packet(source)
    font = bytearray(source[0x20010:0x21010])
    for offset in range(1, len(packet), 17):
        tile = packet[offset]
        font[tile * 16:tile * 16 + 16] = packet[offset + 1:offset + 17]
    return bytes(font)


def pass_font_page(source: bytes) -> bytes:
    _, _, report = match_packet(source)
    font = bytearray(match_font_page(source))
    packet = bytes.fromhex(report["pass_prompt"]["packet_hex"])
    for offset in range(1, len(packet), 17):
        tile = packet[offset]
        font[tile * 16:tile * 16 + 16] = packet[offset + 1:offset + 17]
    return bytes(font)


def match_rendering_control(source: bytes, target: bytes) -> bytes:
    _, packet, report = match_packet(source)
    result = bytearray(target)
    start = 16 + 2 * 0x4000 + 0x3E20
    if result[start:start + len(packet)] != packet:
        raise ValueError("match control source does not contain the compiled font packet")
    for offset in range(1, len(packet), 17):
        bitmap = packet[offset + 1:offset + 17]
        result[start + offset + 1:start + offset + 17] = bitmap[:8] + bytes(value ^ 255 for value in bitmap[8:])
    delta = bytes.fromhex(report["pass_prompt"]["packet_hex"])
    start = 16 + 2 * 0x4000 + 0x3D80
    if result[start:start + len(delta)] != delta:
        raise ValueError("pass control source does not contain the compiled font delta")
    for offset in range(1, len(delta), 17):
        bitmap = delta[offset + 1:offset + 17]
        result[start + offset + 1:start + offset + 17] = bitmap[:8] + bytes(value ^ 255 for value in bitmap[8:])
    return bytes(result)


def install_match_labels(source: bytes, target: bytearray) -> dict[str, object]:
    words, packet, report = match_packet(source)
    start = 16 + 2 * 0x4000
    if any(source[start + 0x3C40:start + 0x3FC0]):
        raise ValueError("match helper padding contains original data")
    if source[start + 0x8B9:start + 0x8BC] != bytes.fromhex("4C 26 C9"):
        raise ValueError("unexpected match-label writer hook")
    if source[start + 0x65A:start + 0x66B] != bytes.fromhex(
        "20 29 80 C6 08 D0 03 98 F0 03 9D 3D 03 E8 E6 08 60"
    ) or source[start + 0x68B:start + 0x68E] != bytes.fromhex("20 5A C6"):
        raise ValueError("unexpected match-prompt writer hook")
    if source[0x39F:0x3A2] != bytes.fromhex("20 FF 82"):
        raise ValueError("unexpected native screen-clear entry")
    if len(words) != 32 or 0xFE20 + len(packet) > 0xFFC0:
        raise ValueError("match font packet exceeds the guarded bank-2 padding")
    for address, code in assemble(ROOT / "asm" / "match_labels.asm").items():
        limit = {
            0xFC40: 0xFC90, 0xFC90: 0xFD00, 0xFD00: 0xFD44,
            0xFD50: 0xFD70, 0xFD70: 0xFD80,
        }.get(address)
        if limit is None or address + len(code) > limit:
            raise ValueError("match helper exceeds its guarded code allocation")
        offset = start + address - 0xC000
        target[offset:offset + len(code)] = code
    target[start + 0x3E00:start + 0x3E20] = words
    prompt_words = bytes.fromhex(report["prompt"]["words_hex"])
    if len(prompt_words) != 12:
        raise ValueError("match prompt must retain its six-column queue width")
    target[start + 0x3DF0:start + 0x3DFC] = prompt_words
    pass_words = bytes.fromhex(report["pass_prompt"]["words_hex"])
    delta = bytes.fromhex(report["pass_prompt"]["packet_hex"])
    if len(pass_words) != 12 or 0xFD80 + len(delta) > 0xFDF0:
        raise ValueError("pass prompt exceeds its guarded bank-2 data allocation")
    target[start + 0x3D44:start + 0x3D50] = pass_words
    target[start + 0x3D80:start + 0x3D80 + len(delta)] = delta
    target[start + 0x3E20:start + 0x3E20 + len(packet)] = packet
    target[start + 0x8B9:start + 0x8BC] = bytes.fromhex("4C 40 FC")
    target[start + 0x65A:start + 0x65D] = bytes.fromhex("4C 90 FC")
    target[0x39F:0x3A2] = bytes.fromhex("4C 28 63")
    return report
