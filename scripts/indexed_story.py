import json
import re
from pathlib import Path

from asm6502 import assemble
from ct1_names import decode_glyph, decode_name, extract_names
from extract_story_text import extract_indexed_messages, extract_meeting_dialogue, extract_meeting_menu
from roster_font import load_glyphs, text_tiles
from text_controls import translation_parts


ROOT = Path(__file__).resolve().parents[1]
FIELD_PIXELS = 112
SOURCE_BASE = 0xE780


def font_slots(header_codes: bytes) -> list[int]:
    protected = set(range(0x26)) | set(range(0x58, 0x70)) | set(range(0xC0, 0x100))
    menu = set("じょうほうスコアメモスタメンしあいかいし")
    for code in range(256):
        decoded, unknown = decode_name(bytes((code,)))
        if not unknown and decoded in menu:
            protected.update(decode_glyph(code))
    for code in header_codes:
        protected.update(decode_glyph(code))
    return sorted(set(range(256)) - protected)


def message_packet(
    text: str, names: dict[int, str], glyphs: dict[str, tuple[bytes, int]],
    pool: dict[bytes, int], available_tiles: list[int], opponent_name_id: int | None,
) -> tuple[bytes, dict[str, object]]:
    slots = iter(available_tiles)
    tiles = {bytes(16): 0}
    pairs: dict[tuple[int, int], int] = {}
    uploads = bytearray()
    stream = bytearray()
    name_streams: list[tuple[int, bytes]] = []
    lines: list[dict[str, object]] = []

    def control_name(part: bytes) -> int:
        if part[0] == 0xFA:
            return part[1]
        if part[0] == 0xFB and opponent_name_id is not None:
            return opponent_name_id
        raise ValueError("dynamic opponent name has no verified variant")

    def tile_id(bitmap: bytes) -> int:
        if bitmap not in tiles:
            slot = next(slots, None)
            if slot is None:
                raise ValueError("indexed font exceeds the menu-safe tile budget")
            if bitmap[:8] != bytes(8):
                raise ValueError("indexed font has an unexpected low bitplane")
            if bitmap not in pool:
                pool[bitmap] = len(pool)
            tiles[bitmap] = slot
            uploads.append(slot)
            uploads.extend(pool[bitmap].to_bytes(2, "little"))
        return tiles[bitmap]

    def column_code(rendered: list[bytes], column: int) -> int:
        pair = (tile_id(rendered[column * 2]), tile_id(rendered[column * 2 + 1]))
        if pair not in pairs:
            if len(pairs) >= 0xEF:
                raise ValueError("indexed column codes collide with control dispatch")
            pairs[pair] = len(pairs)
        return pairs[pair]

    def line_packet(parts: list[str | bytes]) -> None:
        full_text = "".join(
            part if isinstance(part, str) else names[control_name(part)] if part[0] in (0xFA, 0xFB) else ""
            for part in parts
        )
        pixels = sum(glyphs[char][1] for char in full_text)
        if pixels > FIELD_PIXELS:
            raise ValueError(f"{full_text}: {pixels} pixels exceed the {FIELD_PIXELS}-pixel field")
        columns = (pixels + 7) // 8
        rendered = text_tiles(full_text, glyphs, width=columns * 8) if columns else []
        cursor = 0
        advance = 0
        for part in parts:
            if isinstance(part, str):
                advance += sum(glyphs[char][1] for char in part)
                end = advance // 8
                stream.extend(column_code(rendered, column) for column in range(cursor, end))
                cursor = end
            elif part[0] in (0xFA, 0xFB):
                stream.extend(part)
                name_id = control_name(part)
                advance += sum(glyphs[char][1] for char in names[name_id])
                end = advance // 8
                name_streams.append((
                    name_id, bytes(column_code(rendered, column) for column in range(cursor, end)) + b"\xFF",
                ))
                cursor = end
            else:
                stream.extend(part)
        stream.extend(column_code(rendered, column) for column in range(cursor, columns))
        lines.append({"text": full_text, "pixels": pixels, "columns": columns})

    pending: list[str | bytes] = []
    for part in translation_parts(text):
        if isinstance(part, bytes) and part[0] == 0xF9:
            line_packet(pending)
            stream.extend(part)
            pending = []
        else:
            pending.append(part)
    line_packet(pending)
    stream.append(0xFF)
    main_length = len(stream)
    name_table = bytearray()
    for name_id, payload in name_streams:
        if len(stream) > 255:
            raise ValueError("indexed name pointer exceeds the stream page")
        name_table.extend((name_id, len(stream)))
        stream.extend(payload)
    if len(stream) > 255 or len(name_table) > 254:
        raise ValueError("indexed text exceeds its WRAM stream allocation")
    tables = bytes(value for pair in pairs for value in pair)
    count = len(tiles) - 1
    if not 1 <= count <= 170:
        raise ValueError("indexed font exceeds its upload buffer")
    packet = (
        bytes((len(pairs),)) + tables + bytes((len(name_table),)) + name_table
        + bytes((len(stream),)) + stream + bytes((count,)) + uploads
    )
    return packet, {
        "lines": lines, "font_tiles": count, "column_pairs": len(pairs),
        "name_occurrences": len(name_streams), "main_stream_bytes": main_length,
        "packet_bytes": len(packet),
    }


def meeting_menu_packet(
    source: bytes, glyphs: dict[str, tuple[bytes, int]], pool: dict[bytes, int],
) -> tuple[bytes, bytes, dict[str, object]]:
    entries = extract_meeting_menu(source)
    translations = json.loads((ROOT / "text" / "zh_hk" / "meeting_menu.json").read_text(encoding="utf-8"))
    if not isinstance(translations, list) or len(translations) != len(entries):
        raise ValueError("meeting-menu translations must cover every source entry")
    slots = iter(range(0xD5, 0xF0))
    tiles = {bytes(16): 0}
    uploads, streams, top, bottom, pointers = (bytearray() for _ in range(5))
    reports = []
    for index, (raw, translated) in enumerate(zip(entries, translations)):
        if not isinstance(translated, dict) or translated.get("id") != raw["id"]:
            raise ValueError("meeting-menu translations must retain source order and IDs")
        text = translated.get("zh_hk")
        if (
            not isinstance(text, str) or not text.strip() or not text.isprintable()
            or re.search(r"[\u3040-\u30FF]", text)
            or any(isinstance(part, bytes) for part in translation_parts(text))
        ):
            raise ValueError(f"{raw['id']}: invalid meeting-menu translation")
        rendered = text_tiles(text, glyphs, width=48)
        codes = []
        for bitmap in rendered:
            if bitmap not in tiles:
                slot = next(slots, None)
                if slot is None:
                    raise ValueError("meeting-menu font exceeds its isolated high-tile region")
                if bitmap not in pool:
                    pool[bitmap] = len(pool)
                tiles[bitmap] = slot
                uploads.extend(bytes((slot,)) + pool[bitmap].to_bytes(2, "little"))
            codes.append(tiles[bitmap])
        top.extend(codes[::2])
        bottom.extend(codes[1::2])
        streams.extend(bytes(range(index * 6, index * 6 + 6)) + b"\xFF")
        address = raw["text_cpu_address"]
        if not isinstance(address, int):
            raise ValueError("unexpected meeting-menu source address")
        pointers.extend(address.to_bytes(2, "little"))
        reports.append({
            "id": raw["id"], "zh_hk": text, "source_address": address,
            "layouts": raw["layouts"], "field_pixels": 48,
        })
    return bytes((len(tiles) - 1,)) + uploads, bytes(streams + top + bottom + pointers), {
        "entries": reports, "tile_ids": sorted(set(tiles.values()) - {0}),
        "font_tiles": len(tiles) - 1, "stream_address": 0x75A0,
    }


def install_indexed_story(
    source: bytes, target: bytearray, ends: dict[int, int],
) -> dict[str, object]:
    entries = extract_indexed_messages(source) + extract_meeting_dialogue(source)
    translations = []
    for name in ("indexed_messages", "meeting_dialogue"):
        translated = json.loads((ROOT / "text" / "zh_hk" / f"{name}.json").read_text(encoding="utf-8"))
        if not isinstance(translated, list):
            raise ValueError(f"{name}: translations must be a list")
        translations.extend(translated)
    if (
        len(translations) != len(entries)
        or any(not isinstance(entry, dict) for entry in translations)
        or [entry.get("id") for entry in translations] != [entry["id"] for entry in entries]
    ):
        raise ValueError("indexed translations must cover all source IDs in order")
    catalog = extract_names(source, ROOT / "ct1_fc_glossary_hk.csv")
    names: dict[int, str] = {}
    lengths: dict[int, int] = {}
    header_codes = bytearray()
    header_ids = []
    for entry in catalog:
        name_id, text, length = entry["name_id"], entry["zh_hk"], entry["max_bytes"]
        raw = entry["raw_hex"]
        if (
            not isinstance(name_id, int) or not isinstance(text, str)
            or not isinstance(length, int) or not isinstance(raw, str)
        ):
            raise ValueError("unexpected indexed-name catalog")
        names[name_id], lengths[name_id] = text, length
        if name_id <= 0x1B:
            header_codes.extend(bytes.fromhex(raw))
            header_ids.append(name_id)
    slots = font_slots(bytes(header_codes))
    names[0x43] = (ROOT / "text" / "zh_hk" / "story_team.txt").read_text(encoding="utf-8").strip()
    opponents = json.loads((ROOT / "text" / "zh_hk" / "opponent_teams.json").read_text(encoding="utf-8"))
    if not isinstance(opponents, list):
        raise ValueError("opponent team translations must be a list")
    opponent_ids: set[int] = set()
    for team in opponents:
        if not isinstance(team, dict):
            raise ValueError("invalid opponent team translation")
        name_id, text = team.get("name_id"), team.get("zh_hk")
        if (
            not isinstance(name_id, int) or not 0x3A <= name_id <= 0x4F
            or name_id in opponent_ids or not isinstance(text, str) or not text.strip()
            or not text.isprintable() or re.search(r"[\u3040-\u30FF]", text)
            or not any(entry["name_id"] == name_id and entry["raw_jp"] == team.get("raw_jp") for entry in catalog)
        ):
            raise ValueError("opponent team does not match the verified source catalog")
        opponent_ids.add(name_id)
        names[name_id] = text
    glyphs = load_glyphs()
    pool: dict[bytes, int] = {}
    packets: dict[tuple[int, int | None], tuple[bytes, dict[str, object]]] = {}
    inserted: list[str] = []
    skipped: list[dict[str, object]] = []
    for raw, translated in zip(entries, translations):
        text_id, original, address = raw["id"], raw["raw_jp"], raw["text_cpu_address"]
        text = translated.get("zh_hk")
        if not isinstance(text, str) or not text.strip() or not text.isprintable():
            raise ValueError(f"{text_id}: missing or nonprintable indexed translation")
        if not isinstance(original, str) or not isinstance(address, int) or not isinstance(text_id, str):
            raise ValueError("unexpected indexed source record")
        parts, raw_parts = translation_parts(text), translation_parts(original)
        controls = [part for part in parts if isinstance(part, bytes)]
        if controls != [part for part in raw_parts if isinstance(part, bytes)]:
            raise ValueError(f"{text_id}: changed indexed controls")
        if re.search(r"[\u3040-\u30FF]", text):
            raise ValueError(f"{text_id}: indexed translation retains Japanese kana")
        terms = translated.get("review_terms", [])
        if not isinstance(terms, list):
            raise ValueError(f"{text_id}: review_terms must be a list")
        if terms:
            skipped.append({"id": text_id, "reason": "unconfirmed glossary terms"})
            continue
        opponent_name_id = translated.get("opponent_name_id")
        if any(control[0] == 0xFB for control in controls):
            if opponent_name_id is None:
                skipped.append({"id": text_id, "reason": "dynamic opponent-name context not yet verified"})
                continue
            if not isinstance(opponent_name_id, int) or opponent_name_id not in opponent_ids:
                raise ValueError(f"{text_id}: opponent variant has no verified team translation")
        elif opponent_name_id is not None:
            raise ValueError(f"{text_id}: opponent variant without an FB control")
        advance = 0
        for part in raw_parts:
            if isinstance(part, str):
                advance += len(part)
            elif part[0] == 0xFA:
                advance += lengths[part[1]]
                if not names[part[1]]:
                    raise ValueError(f"{text_id}: unconfirmed inserted dynamic name")
            elif part[0] == 0xFB:
                if opponent_name_id is None:
                    raise ValueError(f"{text_id}: missing opponent-name context")
                advance += lengths[opponent_name_id]
            elif part[0] == 0xF9:
                if advance + part[1] != 64:
                    raise ValueError(f"{text_id}: unverified original line advance")
                advance = 0
        key = (address, opponent_name_id)
        if key not in packets:
            try:
                packet, report = message_packet(text, names, glyphs, pool, slots, opponent_name_id)
            except (KeyError, ValueError) as error:
                raise ValueError(f"{text_id}: {error}") from error
            packets[key] = (
                packet, report | {
                    "source_address": address, "renderer": raw["renderer"],
                    "opponent_name_id": opponent_name_id, "ids": [text_id],
                },
            )
        else:
            _, report = packets[key]
            ids = report["ids"]
            if not isinstance(ids, list):
                raise ValueError("unexpected indexed packet IDs")
            first = next(entry for entry in translations if entry["id"] == ids[0])
            if first["zh_hk"] != text:
                raise ValueError(f"{text_id}: inconsistent translation for a shared source")
            ids.append(text_id)
        inserted.append(text_id)
    if not packets:
        raise ValueError("no indexed messages are eligible for insertion")
    menu_packet, menu_data, menu_report = meeting_menu_packet(source, glyphs, pool)
    pool_data = b"".join(bitmap[8:] for bitmap in pool)

    def allocate(data: bytes) -> tuple[int, int]:
        candidates = [bank for bank, end in ends.items() if end + len(data) <= 0xFFC0]
        if not candidates:
            raise ValueError(f"indexed data needs a contiguous {len(data)}-byte PRG segment")
        bank = min(candidates, key=lambda value: 0xFFC0 - ends[value])
        address = ends[bank]
        offset = 16 + bank * 0x4000 + address - 0xC000
        target[offset:offset + len(data)] = data
        ends[bank] += len(data)
        return bank, address

    pool_bank, pool_address = allocate(pool_data)
    target[0x20900:0x20903] = bytes((pool_bank, pool_address & 0xFF, pool_address >> 8))
    menu_bank, menu_address = allocate(menu_packet)
    target[0x20903:0x20906] = bytes((menu_bank, menu_address & 0xFF, menu_address >> 8))
    descriptors = bytearray()
    reports = []
    for (original, opponent_name_id), (packet, report) in packets.items():
        bank, address = allocate(packet)
        source_offset = original - SOURCE_BASE
        if not 0 <= source_offset < 0x800:
            raise ValueError(f"indexed source {original:04X} exceeds the descriptor range")
        variant = 0x1F if opponent_name_id is None else opponent_name_id - 0x3A
        packed_source = source_offset | (variant << 11)
        if packed_source == 0:
            raise ValueError("indexed source descriptor collides with the terminator")
        descriptors.extend(
            packed_source.to_bytes(2, "little") + bytes((bank,)) + address.to_bytes(2, "little")
        )
        reports.append(report | {"bank": bank, "address": address})
    descriptors.extend(b"\x00\x00")
    if len(descriptors) > 0xE7:
        raise ValueError("indexed descriptors exceed the boot-copy page")
    target[0x20819:0x20819 + len(descriptors)] = descriptors
    for address, code in assemble(ROOT / "asm" / "indexed_story.asm").items():
        if not 0x7000 <= address < address + len(code) <= 0x75A0:
            raise ValueError("indexed code exceeds its boot-copy allocation")
        offset = 0x20C10 + address - 0x7000
        target[offset:offset + len(code)] = code
    if len(menu_data) > 0x60:
        raise ValueError("meeting-menu tables exceed the resident allocation")
    target[0x211B0:0x211B0 + len(menu_data)] = menu_data
    for bank, address, expected, replacement in (
        (0, 0x8020, "4C 8F 83", "4C 00 74"),
        (0, 0x83C9, "20 FD 83", "20 30 75"),
        (6, 0xD568, "20 29 80", "20 00 73"),
        (6, 0xD690, "A2 00 86 D5", "20 00 70 EA"),
        (6, 0xD699, "A4 D5 E6 D5", "4C C0 73 EA"),
        (6, 0xD6A7, "20 99 D6 4C 14 DB", "4C 40 73 EA EA EA"),
        (6, 0xD5DB, "20 AD D6", "4C 80 73"),
        (6, 0xDA53, "20 29 80", "20 00 73"),
    ):
        offset = 16 + bank * 0x4000 + address - (0x8000 if bank == 0 else 0xC000)
        size = len(bytes.fromhex(expected))
        if source[offset:offset + size] != bytes.fromhex(expected):
            raise ValueError(f"unexpected indexed hook at bank {bank}:{address:04X}")
        target[offset:offset + size] = bytes.fromhex(replacement)
    return {
        "inserted_ids": inserted, "skipped": skipped, "profiles": reports,
        "descriptors": {
            "address": 0x6709, "record_bytes": 5, "source_base": SOURCE_BASE,
            "bytes": len(descriptors), "capacity_profiles": (0xE7 - 2) // 5,
        },
        "pool": {"bank": pool_bank, "address": pool_address, "bytes": len(pool_data), "tiles": len(pool)},
        "protected_tiles": sorted(set(range(256)) - set(slots)),
        "preserved_header_name_ids": header_ids,
        "meeting_menu": menu_report,
        "scope": "indexed/fixed-meeting subset and menu; unsupported opponent contexts and unconfirmed names remain Japanese",
    }
