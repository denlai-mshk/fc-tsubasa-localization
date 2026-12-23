import json
import re
from pathlib import Path

from ct1_names import glossary_matches, hiragana
from extract_story_text import extract_intro_captions
from roster_font import load_glyphs, text_tiles


ROOT = Path(__file__).resolve().parents[1]
INTRO_DESCRIPTOR_OFFSET = 0x20BF0
INTRO_SLOTS = range(0x80, 0xFF)
INTRO_TABLE_BYTES = 0x80


def intro_translations(source: bytes) -> list[str]:
    originals = extract_intro_captions(source)
    entries = json.loads((ROOT / "text" / "zh_hk" / "intro_captions.json").read_text(encoding="utf-8"))
    if not isinstance(entries, list) or len(entries) != len(originals):
        raise ValueError("intro translations must cover all seven source lines")
    glossary = glossary_matches(ROOT / "ct1_fc_glossary_hk.csv")
    texts = []
    for raw, entry in zip(originals, entries):
        if not isinstance(entry, dict) or entry.get("id") != raw["id"]:
            raise ValueError("intro translations must preserve source IDs and order")
        text = entry.get("zh_hk")
        if (
            not isinstance(text, str) or not text.strip() or not text.isprintable()
            or re.search(r"[\u3040-\u30FF]|\[.*?\]", text)
        ):
            raise ValueError(f"{raw['id']}: empty or unresolved intro translation")
        for name in ("つばさ", "ろべると"):
            if name not in hiragana(raw["raw_jp"]):
                continue
            matches = glossary.get(name, [])
            if len(matches) != 1 or matches[0]["hk_status"] != "confirmed":
                raise ValueError(f"{raw['id']}: unconfirmed intro name {name}")
            if matches[0]["zh_hk_short"] not in text:
                raise ValueError(f"{raw['id']}: intro translation changes a confirmed Hong Kong name")
        texts.append(text)
    return texts


def intro_packets(
    source: bytes, texts: list[str], *, glyphs: dict[str, tuple[bytes, int]] | None = None
) -> list[tuple[bytes, dict[str, object]]]:
    originals = extract_intro_captions(source)
    if len(texts) != len(originals):
        raise ValueError("intro packets require exactly seven translations")
    if glyphs is None:
        glyphs = load_glyphs()
    packets = []
    for block in range(5):
        tiles = {bytes(8): 0}
        pairs = bytearray()
        uploads = bytearray()
        lines = []
        for raw, text in zip(originals, texts):
            if raw["block_id"] != block:
                continue
            columns = raw["length"]
            rendered = text_tiles(text, glyphs, width=columns * 8)
            code_start = len(pairs) // 2
            for bitmap in rendered:
                # This page's captions use palette color 3, not the match font's color 2.
                if bitmap[:8] != bytes(8):
                    raise ValueError("intro font has an unexpected source bitplane")
                half = bitmap[8:]
                if half not in tiles:
                    slot = INTRO_SLOTS.start + len(tiles) - 1
                    if slot not in INTRO_SLOTS:
                        raise ValueError("intro font exceeds its picture-safe tile budget")
                    tiles[half] = slot
                    uploads.append(slot)
                    uploads.extend(half)
                pairs.append(tiles[half])
            lines.append({
                "id": raw["id"], "zh_hk": text, "pixels": sum(glyphs[char][1] for char in text),
                "columns": columns, "code_start": code_start, "ppu_address": raw["ppu_address"],
            })
        if len(pairs) > INTRO_TABLE_BYTES:
            raise ValueError("intro column pairs exceed their WRAM allocation")
        packet = pairs.ljust(INTRO_TABLE_BYTES, b"\x00") + bytes((len(tiles) - 1,)) + uploads
        packets.append((bytes(packet), {
            "block_id": block, "lines": lines, "font_tiles": len(tiles) - 1,
            "packet_bytes": len(packet), "cleared_tile_ids": list(INTRO_SLOTS),
        }))
    return packets


def intro_font_page(source: bytes, packet: bytes) -> bytes:
    if len(packet) < INTRO_TABLE_BYTES + 1:
        raise ValueError("truncated intro font packet")
    count = packet[INTRO_TABLE_BYTES]
    if not 1 <= count <= len(INTRO_SLOTS) or len(packet) != INTRO_TABLE_BYTES + 1 + count * 9:
        raise ValueError("invalid intro font record count")
    font = bytearray(source[0x3F010:0x40010])
    if len(font) != 4096:
        raise ValueError("truncated source intro font page")
    font[INTRO_SLOTS.start * 16:INTRO_SLOTS.stop * 16] = bytes(len(INTRO_SLOTS) * 16)
    for index in range(count):
        position = INTRO_TABLE_BYTES + 1 + index * 9
        slot = packet[position]
        if slot != INTRO_SLOTS.start + index:
            raise ValueError("intro font tile is outside its ordered picture-safe allocation")
        bitmap = packet[position + 1:position + 9]
        font[slot * 16:slot * 16 + 16] = bitmap * 2
    return bytes(font)


def install_intro_text(
    source: bytes, target: bytearray, ends: dict[int, int],
) -> dict[str, object]:
    packets = intro_packets(source, intro_translations(source))
    originals = {entry["id"]: entry for entry in extract_intro_captions(source)}
    descriptors = bytearray()
    profiles = []
    for packet, report in packets:
        intro_font_page(source, packet)
        candidates = [bank for bank, end in ends.items() if end + len(packet) <= 0xFFC0]
        if not candidates:
            raise ValueError("intro font packets exceed the added PRG capacity")
        bank = min(candidates, key=lambda value: 0xFFC0 - ends[value])
        address = ends[bank]
        offset = 16 + bank * 0x4000 + address - 0xC000
        target[offset:offset + len(packet)] = packet
        ends[bank] += len(packet)
        descriptors.extend((bank, address & 255, address >> 8))
        profiles.append(report | {"bank": bank, "address": address})
    if target[INTRO_DESCRIPTOR_OFFSET:INTRO_DESCRIPTOR_OFFSET + len(descriptors)] != b"\xEA" * len(descriptors):
        raise ValueError("intro descriptors overlap occupied boot-copy bytes")
    target[INTRO_DESCRIPTOR_OFFSET:INTRO_DESCRIPTOR_OFFSET + len(descriptors)] = descriptors
    for profile in profiles:
        for line in profile["lines"]:
            raw = originals[line["id"]]
            offset, length = raw["file_offset"], raw["length"]
            target[offset:offset + length] = bytes(range(line["code_start"], line["code_start"] + length))
    for address, expected, replacement in (
        (0xC3E3, "A2 00 86 21", "20 50 6D EA"),
        (0xC421, "20 29 80", "20 C0 6C"),
        (0xC122, "20 05 80", "20 40 6C"),
    ):
        offset = 0x4010 + address - 0xC000
        size = len(bytes.fromhex(expected))
        if source[offset:offset + size] != bytes.fromhex(expected):
            raise ValueError(f"unexpected intro hook at {address:04X}")
        target[offset:offset + size] = bytes.fromhex(replacement)
    return {
        "profiles": profiles, "cache_flag": 0x6F1B, "font_page": 31,
        "descriptor_address": 0x6DE0, "table_address": 0x6E00,
        "scope": "all seven boot-intro caption lines; title/menu assets use a separate font profile",
    }


def intro_rendering_control(source: bytes, target: bytes) -> bytes:
    control = bytearray(target)
    for block, (packet, _) in enumerate(intro_packets(source, intro_translations(source))):
        descriptor = INTRO_DESCRIPTOR_OFFSET + block * 3
        bank = target[descriptor]
        address = int.from_bytes(target[descriptor + 1:descriptor + 3], "little")
        if not 8 <= bank < 16 or not 0xC000 <= address <= 0xFFC0 - len(packet):
            raise ValueError("intro rendering-control descriptor is outside added PRG")
        offset = 16 + bank * 0x4000 + address - 0xC000
        if target[offset:offset + len(packet)] != packet:
            raise ValueError("intro rendering-control source is not the current caption packet")
        control[offset:offset + len(packet)] = intro_control_packet(packet)
    return bytes(control)


def intro_control_packet(packet: bytes) -> bytes:
    if (
        len(packet) < INTRO_TABLE_BYTES + 1
        or not 1 <= packet[INTRO_TABLE_BYTES] <= len(INTRO_SLOTS)
        or len(packet) != INTRO_TABLE_BYTES + 1 + packet[INTRO_TABLE_BYTES] * 9
    ):
        raise ValueError("invalid intro control packet")
    control = bytearray(packet)
    for index in range(packet[INTRO_TABLE_BYTES]):
        position = INTRO_TABLE_BYTES + 2 + index * 9
        for byte in range(8):
            control[position + byte] ^= 0xFF
    return bytes(control)
