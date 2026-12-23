import argparse
import hashlib
import json
import struct
from pathlib import Path
from typing import TypedDict
from zipfile import BadZipFile, ZipFile

from ct1_names import decode_name
from text_controls import MESSAGE_CONTROL_OPERANDS


SOURCE_SHA1 = "6ab664136f99766b209a41c0f41413f65e95dbb8"
BANK_SIZE = 0x4000
HEADER_SIZE = 16
PRG_BANK = 5
LINE_TABLE_ADDRESS = 0xFD1C
LINE_COUNT = 5
DIALOGUE_TABLE_ADDRESS = 0xF2B2
DIALOGUE_GROUP_COUNT = 63
MESSAGE_BANK = 6
MESSAGE_TABLE_ADDRESS = 0xE000
MESSAGE_COUNT = 44
MATCH_BANK = 2
SHOT_TABLE_ADDRESS = 0xF3E2
SHOT_COUNT = 18
ROOT = Path(__file__).resolve().parents[1]
REFERENCE_SHA256 = "d6c2ab7321254cee07656cb2e520826394fee75e5a6346e3f60dc4609507deb5"
REFERENCE_ROM_SHA256 = "36ad23826026b8f5fd21914b3dce8df5574a6c37b4f0bb74f1899af93b63d37b"
INTRO_CHARACTERS = {
    0x12: "テ", 0x24: "よ", 0x28: "ル", 0x2A: "ロ", 0x2D: "ン", 0x2F: "ャ",
    0x66: "ベ", 0x67: "ボ", 0x6A: "プ", 0x82: "サ", 0x83: "ッ", 0x84: "ト",
}


class IntroCaption(TypedDict):
    id: str
    bank: int
    block_id: int
    line_index: int
    font_page: int
    table_cpu_address: int
    record_cpu_address: int
    text_cpu_address: int
    ppu_address: int
    file_offset: int
    length: int
    max_bytes: int
    max_lines: int
    raw_hex: str
    raw_jp: str
    controls: list[object]
    unresolved_codes: list[str]
    zh_hk: str
    coverage_status: str
    scene_screenshot_verified: bool


class DialogueLine(TypedDict):
    id: str
    bank: int
    group_id: int
    record_index: int
    group_pointer_cpu_address: int
    table_cpu_address: int
    ppu_address: int
    ppu_flags: int
    text_cpu_address: int
    file_offset: int
    length: int
    raw_hex: str
    raw_jp: str
    unresolved_codes: list[str]
    zh_hk: str
    coverage_status: str
    scene_screenshot_verified: bool


def extract_dialogue_lines(rom: bytes) -> list[DialogueLine]:
    if hashlib.sha1(rom, usedforsecurity=False).hexdigest() != SOURCE_SHA1:
        raise ValueError("not the verified Japan ROM (SHA-1 mismatch)")
    bank_start = HEADER_SIZE + PRG_BANK * BANK_SIZE
    reader = bytes.fromhex("85A50AAACACABDB2F285A6BDB3F285A7")
    if rom[bank_start + 0x2515:bank_start + 0x2515 + len(reader)] != reader:
        raise ValueError("unexpected bank-5 dialogue group reader")
    table_offset = bank_start + DIALOGUE_TABLE_ADDRESS - 0xC000
    starts = [
        int.from_bytes(rom[offset:offset + 2], "little")
        for offset in range(table_offset, table_offset + DIALOGUE_GROUP_COUNT * 2, 2)
    ]
    if starts != sorted(set(starts)) or starts[0] != DIALOGUE_TABLE_ADDRESS + DIALOGUE_GROUP_COUNT * 2:
        raise ValueError("unexpected dialogue group table extent")
    if starts[-1] >= 0xFFC0:
        raise ValueError("dialogue group overlaps the native bank footer")
    entries: list[DialogueLine] = []
    for group_index, address in enumerate(starts):
        limit = starts[group_index + 1] if group_index + 1 < len(starts) else 0xFFC0
        record_index = 0
        while True:
            if address + 2 > limit:
                raise ValueError(f"dialogue group {group_index + 1}: missing terminator")
            offset = bank_start + address - 0xC000
            low, high = rom[offset:offset + 2]
            if high & 0x3F == 0:
                break
            if address + 4 > limit:
                raise ValueError(f"dialogue group {group_index + 1}: truncated record")
            ppu_address = low | ((high & 0x3F) << 8)
            text_address = int.from_bytes(rom[offset + 2:offset + 4], "little")
            if not 0x2000 <= ppu_address < 0x3000 or not starts[0] <= text_address < 0xFFC0:
                raise ValueError(f"dialogue group {group_index + 1}: invalid PPU or text address")
            text_offset = bank_start + text_address - 0xC000
            length = rom[text_offset]
            if not 1 <= length <= 0x40 or text_address + 1 + length > 0xFFC0:
                raise ValueError(f"dialogue group {group_index + 1}: invalid text length")
            raw = rom[text_offset + 1:text_offset + 1 + length]
            decoded, unresolved = decode_name(raw)
            entries.append({
                "id": f"dialogue_{group_index + 1:02X}_{record_index:02X}",
                "bank": PRG_BANK, "group_id": group_index + 1, "record_index": record_index,
                "group_pointer_cpu_address": DIALOGUE_TABLE_ADDRESS + group_index * 2,
                "table_cpu_address": address, "ppu_address": ppu_address, "ppu_flags": high & 0xC0,
                "text_cpu_address": text_address, "file_offset": text_offset, "length": length,
                "raw_hex": raw.hex().upper(), "raw_jp": decoded, "unresolved_codes": unresolved,
                "zh_hk": "", "coverage_status": "source_group_and_record_reader_verified",
                "scene_screenshot_verified": False,
            })
            address += 4
            record_index += 1
        if not record_index:
            raise ValueError(f"dialogue group {group_index + 1}: empty group")
    return entries


def extract_intro_captions(rom: bytes) -> list[IntroCaption]:
    if hashlib.sha1(rom, usedforsecurity=False).hexdigest() != SOURCE_SHA1:
        raise ValueError("not the verified Japan ROM (SHA-1 mismatch)")
    bank_start = HEADER_SIZE + BANK_SIZE
    table_address = 0xD05E
    reader = bytes.fromhex("A5 1E 0A AA BD 5E D0 85 1F BD 5F D0 85 20")
    if (
        rom[bank_start + 0x3D5:bank_start + 0x3D5 + len(reader)] != reader
        or rom[bank_start + 0x421:bank_start + 0x424] != bytes.fromhex("20 29 80")
    ):
        raise ValueError("unexpected intro pointer reader or glyph decoder")
    next_address = table_address + 10
    entries: list[IntroCaption] = []
    for block in range(5):
        table_offset = bank_start + table_address - 0xC000 + block * 2
        address = int.from_bytes(rom[table_offset:table_offset + 2], "little")
        if address != next_address:
            raise ValueError(f"intro block {block}: unexpected noncontiguous source pointer")
        line = 0
        while True:
            offset = bank_start + address - 0xC000
            length = rom[offset]
            if not length:
                next_address = address + 1
                break
            if line >= 2 or not 1 <= length <= 32 or address + 3 + length >= 0x10000:
                raise ValueError(f"intro block {block}: invalid line length or count")
            ppu_address = int.from_bytes(rom[offset + 1:offset + 3], "little")
            if not 0x2020 <= ppu_address < 0x23C0 or ppu_address % 32 + length > 32:
                raise ValueError(f"intro block {block}: invalid text position")
            raw = rom[offset + 3:offset + 3 + length]
            decoded = []
            unresolved = []
            for code in raw:
                if code in INTRO_CHARACTERS:
                    decoded.append(INTRO_CHARACTERS[code])
                else:
                    char, unknown = decode_name(bytes((code,)))
                    decoded.append(char)
                    unresolved.extend(unknown)
            entries.append({
                "id": f"intro_caption_{block:02X}_{line}", "bank": 1,
                "block_id": block, "line_index": line, "font_page": 31,
                "table_cpu_address": table_address + block * 2,
                "record_cpu_address": address, "text_cpu_address": address + 3,
                "ppu_address": ppu_address, "file_offset": offset + 3,
                "length": length, "max_bytes": length, "max_lines": 1,
                "raw_hex": raw.hex().upper(), "raw_jp": "".join(decoded),
                "controls": [], "unresolved_codes": unresolved, "zh_hk": "",
                "coverage_status": "source_pointer_and_typewriter_verified",
                "scene_screenshot_verified": False,
            })
            address += 3 + length
            line += 1
        if not line:
            raise ValueError(f"intro block {block}: empty source block")
    return entries


def extract_opening_dialogue(rom: bytes) -> list[dict[str, object]]:
    if hashlib.sha1(rom, usedforsecurity=False).hexdigest() != SOURCE_SHA1:
        raise ValueError("not the verified Japan ROM (SHA-1 mismatch)")

    bank_start = HEADER_SIZE + PRG_BANK * BANK_SIZE

    def file_offset(cpu_address: int) -> int:
        if not 0xC000 <= cpu_address <= 0xFFFF:
            raise ValueError(f"CPU address outside PRG bank 5: {cpu_address:04X}")
        return bank_start + cpu_address - 0xC000

    table_offset = file_offset(LINE_TABLE_ADDRESS)
    entries = []
    for index in range(LINE_COUNT):
        entry_offset = table_offset + index * 4
        ppu_address = int.from_bytes(rom[entry_offset : entry_offset + 2], "little")
        text_address = int.from_bytes(rom[entry_offset + 2 : entry_offset + 4], "little")
        if not 0x2000 <= ppu_address < 0x2400:
            raise ValueError(f"opening line {index + 1}: invalid PPU address {ppu_address:04X}")

        text_offset = file_offset(text_address)
        length = rom[text_offset]
        if not 1 <= length <= 0x40 or text_offset + 1 + length > bank_start + BANK_SIZE:
            raise ValueError(f"opening line {index + 1}: invalid length {length}")
        raw = rom[text_offset + 1 : text_offset + 1 + length]
        decoded, unresolved = decode_name(raw)
        entries.append({
            "id": f"opening_line_{index + 1}",
            "bank": PRG_BANK,
            "table_cpu_address": LINE_TABLE_ADDRESS + index * 4,
            "ppu_address": ppu_address,
            "text_cpu_address": text_address,
            "file_offset": text_offset,
            "length": length,
            "raw_hex": raw.hex().upper(),
            "raw_jp": decoded,
            "unresolved_codes": unresolved,
            "zh_hk": "",
        })
    return entries


def decode_indexed_message(raw: bytes) -> tuple[str, list[str], list[dict[str, object]]]:
    decoded_parts = []
    unresolved = []
    controls = []
    position = 0
    while position < len(raw):
        offset = position
        code = raw[position]
        position += 1
        if code >= 0xF0:
            size = MESSAGE_CONTROL_OPERANDS.get(code)
            if size is None:
                raise ValueError(f"unverified indexed-message control {code:02X} at {offset:02X}")
            if position + size > len(raw):
                raise ValueError(f"message control {code:02X} at {offset:02X}: missing operand")
            operands = raw[position:position + size]
            position += size
            suffix = ":" + operands.hex().upper() if operands else ""
            decoded_parts.append(f"[CTRL:{code:02X}{suffix}]")
            controls.append({"offset": offset, "opcode": f"{code:02X}", "operands_hex": operands.hex().upper()})
        else:
            decoded, undecoded = decode_name(bytes([code]))
            decoded_parts.append(decoded)
            unresolved.extend(undecoded)
    return "".join(decoded_parts), sorted(set(unresolved)), controls


def extract_indexed_messages(rom: bytes) -> list[dict[str, object]]:
    if hashlib.sha1(rom, usedforsecurity=False).hexdigest() != SOURCE_SHA1:
        raise ValueError("not the verified Japan ROM (SHA-1 mismatch)")

    bank_start = HEADER_SIZE + MESSAGE_BANK * BANK_SIZE
    bank_end = bank_start + BANK_SIZE
    table_offset = bank_start + MESSAGE_TABLE_ADDRESS - 0xC000
    entries = []
    for index in range(MESSAGE_COUNT):
        entry_offset = table_offset + index * 4
        text_address = int.from_bytes(rom[entry_offset : entry_offset + 2], "little")
        flags = rom[entry_offset + 2 : entry_offset + 4]
        if not 0xC000 <= text_address <= 0xFFFF:
            raise ValueError(f"message {index:02X}: invalid text pointer {text_address:04X}")

        text_offset = bank_start + text_address - 0xC000
        terminator_offset = rom.find(b"\xFF", text_offset, min(text_offset + 0x100, bank_end))
        if terminator_offset < 0:
            raise ValueError(f"message {index:02X}: missing FF terminator within PRG bank 6")
        raw = rom[text_offset:terminator_offset]
        decoded, unresolved, controls = decode_indexed_message(raw)
        entries.append({
            "id": f"story_message_{index:02X}",
            "bank": MESSAGE_BANK,
            "renderer": "typewriter",
            "table_cpu_address": MESSAGE_TABLE_ADDRESS + index * 4,
            "table_flags_hex": flags.hex().upper(),
            "text_cpu_address": text_address,
            "file_offset": text_offset,
            "length": len(raw),
            "raw_hex": raw.hex().upper(),
            "terminator": "FF",
            "raw_jp": decoded,
            "controls": controls,
            "unresolved_codes": unresolved,
            "zh_hk": "",
        })
    return entries


def extract_meeting_dialogue(rom: bytes) -> list[dict[str, object]]:
    if hashlib.sha1(rom, usedforsecurity=False).hexdigest() != SOURCE_SHA1:
        raise ValueError("not the verified Japan ROM (SHA-1 mismatch)")
    address = 0xEF08
    offset = HEADER_SIZE + MESSAGE_BANK * BANK_SIZE + address - 0xC000
    expected = bytes.fromhex("25 0B 3A 1F 2D 14 06 08 FF")
    if rom[offset:offset + len(expected)] != expected:
        raise ValueError("unexpected fixed meeting dialogue bytes")
    raw = expected[:-1]
    decoded, unresolved, controls = decode_indexed_message(raw)
    return [{
        "id": "meeting_listen", "bank": MESSAGE_BANK, "renderer": "queued",
        "text_cpu_address": address,
        "file_offset": offset, "length": len(raw), "raw_hex": raw.hex().upper(),
        "terminator": "FF", "raw_jp": decoded, "controls": controls,
        "unresolved_codes": unresolved, "zh_hk": "",
    }]


def extract_meeting_menu(rom: bytes) -> list[dict[str, object]]:
    if hashlib.sha1(rom, usedforsecurity=False).hexdigest() != SOURCE_SHA1:
        raise ValueError("not the verified Japan ROM (SHA-1 mismatch)")
    entries = []
    for text_id, address, raw_hex, layouts in (
        ("meeting_info", 0xEEEE, "55 31 02 1D 02 FF", {"3": 0x2076, "4": 0x2076}),
        ("meeting_score_memo", 0xEEF4, "8C 89 80 A1 A2 FF", {"3": 0x20B6, "4": 0x20B6}),
        ("meeting_starting_lineup", 0xEF11, "8C 8F A1 AD FF", {"4": 0x20F6}),
        ("meeting_kickoff", 0xEEFA, "0B 00 01 05 01 0B FF", {"3": 0x20F6, "4": 0x2136}),
    ):
        offset = HEADER_SIZE + MESSAGE_BANK * BANK_SIZE + address - 0xC000
        expected = bytes.fromhex(raw_hex)
        if rom[offset:offset + len(expected)] != expected:
            raise ValueError(f"{text_id}: unexpected meeting-menu bytes")
        raw = expected[:-1]
        decoded, unresolved, controls = decode_indexed_message(raw)
        entries.append({
            "id": text_id, "bank": MESSAGE_BANK, "renderer": "queued",
            "text_cpu_address": address, "file_offset": offset,
            "length": len(raw), "raw_hex": raw.hex().upper(), "terminator": "FF",
            "raw_jp": decoded, "controls": controls, "unresolved_codes": unresolved,
            "layouts": layouts, "field_pixels": 48, "zh_hk": "",
        })
    return entries


def extract_match_shots(rom: bytes) -> list[dict[str, object]]:
    if hashlib.sha1(rom, usedforsecurity=False).hexdigest() != SOURCE_SHA1:
        raise ValueError("not the verified Japan ROM (SHA-1 mismatch)")
    bank_start = HEADER_SIZE + MATCH_BANK * BANK_SIZE
    table_offset = bank_start + SHOT_TABLE_ADDRESS - 0xC000
    next_address = SHOT_TABLE_ADDRESS + SHOT_COUNT * 2
    entries = []
    for index in range(SHOT_COUNT):
        table_entry = table_offset + index * 2
        address = int.from_bytes(rom[table_entry:table_entry + 2], "little")
        if address != next_address:
            raise ValueError(f"shot {index:02X}: unexpected noncontiguous source pointer")
        offset = bank_start + address - 0xC000
        length = rom[offset]
        if not 1 <= length <= 12 or address + 1 + length > 0x10000:
            raise ValueError(f"shot {index:02X}: invalid source length")
        raw = rom[offset + 1:offset + 1 + length]
        decoded, unresolved = decode_name(raw)
        entries.append({
            "id": f"match_shot_{index:02X}", "shot_id": index, "bank": MATCH_BANK,
            "table_cpu_address": SHOT_TABLE_ADDRESS + index * 2,
            "text_cpu_address": address, "file_offset": offset,
            "length": length, "max_bytes": length, "max_lines": 1,
            "raw_hex": raw.hex().upper(), "raw_jp": decoded, "controls": [],
            "unresolved_codes": unresolved, "zh_hk": "",
            "coverage_status": "source_bytes_and_6502_buffer_verified",
            "scene_screenshot_verified": False,
        })
        next_address = address + 1 + length
    return entries


def extract_match_prompts(rom: bytes) -> list[dict[str, object]]:
    if hashlib.sha1(rom, usedforsecurity=False).hexdigest() != SOURCE_SHA1:
        raise ValueError("not the verified Japan ROM (SHA-1 mismatch)")
    bank_start = HEADER_SIZE + MATCH_BANK * BANK_SIZE
    table_address = 0xF8A8
    entries = []
    for index, descriptor, literal in (
        (0x03, 0xF913, "5D020C283A37"),
        (0x09, 0xF941, "592915E88C37"),
        (0x11, 0xF979, "5D020C283A37"),
    ):
        table_offset = bank_start + table_address + index * 2 - 0xC000
        if int.from_bytes(rom[table_offset:table_offset + 2], "little") != descriptor:
            raise ValueError("unexpected match-prompt descriptor pointer")
        offset = bank_start + descriptor + 1 - 0xC000
        raw = bytes.fromhex(literal)
        if rom[offset:offset + 8] != raw + b"\xFF\xFF":
            raise ValueError("unexpected match-prompt literal or terminators")
        decoded, unresolved = decode_name(raw)
        entries.append({
            "id": f"match_prompt_{descriptor:04X}", "bank": MATCH_BANK,
            "table_cpu_address": table_address + index * 2,
            "descriptor_cpu_address": descriptor, "descriptor_prefix": rom[offset - 1],
            "text_cpu_address": descriptor + 1, "file_offset": offset,
            "length": len(raw), "max_bytes": len(raw), "max_lines": 1,
            "raw_hex": raw.hex().upper(), "raw_jp": decoded, "controls": [],
            "unresolved_codes": unresolved, "zh_hk": "",
            "coverage_status": "source_pointer_and_literal_bytes_verified",
            "scene_screenshot_verified": False,
        })
    return entries


def extract_match_overlays(rom: bytes) -> list[dict[str, object]]:
    if hashlib.sha1(rom, usedforsecurity=False).hexdigest() != SOURCE_SHA1:
        raise ValueError("not the verified Japan ROM (SHA-1 mismatch)")
    bank_start = HEADER_SIZE + MATCH_BANK * BANK_SIZE
    reader = bytes.fromhex("BDA8F8850ABDA9F8850B")
    operand_reader = bytes.fromhex("E60DA40DB10A4CB6C8")
    if (
        rom[bank_start + 0x62B:bank_start + 0x635] != reader
        or rom[bank_start + 0x84E:bank_start + 0x857] != operand_reader
    ):
        raise ValueError("unexpected match overlay stream or FC operand reader")
    table_address, count, end_address = 0xF8A8, 46, 0xFA36
    table_offset = bank_start + table_address - 0xC000
    starts = [
        int.from_bytes(rom[table_offset + index * 2:table_offset + index * 2 + 2], "little")
        for index in range(count)
    ]
    if starts != sorted(set(starts)) or starts[0] != table_address + count * 2:
        raise ValueError("unexpected match overlay table extent")
    entries = []
    for index, address in enumerate(starts):
        limit = starts[index + 1] if index + 1 < count else end_address
        if not address + 3 <= limit <= end_address:
            raise ValueError(f"overlay {index:02X}: invalid source extent")
        offset = bank_start + address - 0xC000
        packet = rom[offset:offset + limit - address]
        if packet[-2:] != b"\xFF\xFF":
            raise ValueError(f"overlay {index:02X}: missing stream terminator")
        raw = packet[1:-2]
        decoded, unresolved, controls = [], [], []
        cursor = 0
        while cursor < len(raw):
            position, code = cursor, raw[cursor]
            cursor += 1
            if code != 0xFF:
                text, unknown = decode_name(bytes((code,)))
                decoded.append(text)
                unresolved.extend(unknown)
                continue
            if cursor >= len(raw) or not 0xE4 <= raw[cursor] < 0xFF:
                raise ValueError(f"overlay {index:02X}: invalid escaped control")
            opcode = raw[cursor]
            cursor += 1
            size = 1 if opcode == 0xFC else 0
            if cursor + size > len(raw):
                raise ValueError(f"overlay {index:02X}: missing FC operand")
            operands = raw[cursor:cursor + size].hex().upper()
            cursor += size
            suffix = ":" + operands if operands else ""
            decoded.append(f"[CTRL:{opcode:02X}{suffix}]")
            controls.append({"offset": position, "opcode": f"{opcode:02X}", "operands_hex": operands})
        entries.append({
            "id": f"match_overlay_{index:02X}", "bank": MATCH_BANK, "renderer": "match_overlay_escaped",
            "table_cpu_address": table_address + index * 2,
            "descriptor_cpu_address": address, "descriptor_prefix": packet[0],
            "text_cpu_address": address + 1, "file_offset": offset + 1,
            "length": len(raw), "raw_hex": raw.hex().upper(), "terminator": "FFFF",
            "raw_jp": "".join(decoded), "controls": controls,
            "unresolved_codes": sorted(set(unresolved)), "zh_hk": "",
            "coverage_status": "source_stream_and_control_readers_verified",
            "scene_screenshot_verified": False,
        })
    return entries


def parse_reference_catalog(rom: bytes, catalog: str) -> list[dict[str, object]]:
    if hashlib.sha1(rom, usedforsecurity=False).hexdigest() != SOURCE_SHA1:
        raise ValueError("not the verified Japan ROM (SHA-1 mismatch)")
    lines = catalog.splitlines()
    if not lines or lines[0] != f"BCAN-TEXT-1\t{REFERENCE_ROM_SHA256}":
        raise ValueError("reference catalog has an unexpected source ROM")
    entries = []
    seen = set()
    for line in lines[1:]:
        fields = line.split("\t")
        if fields[0] not in ("TEXT", "LOCAL_TEXT"):
            continue
        if len(fields) != 6:
            raise ValueError("malformed reference text record")
        _, _, offset_text, length_text, raw_hex, _ = fields
        offset, length = int(offset_text), int(length_text)
        if not HEADER_SIZE <= offset < offset + length <= 0x20010:
            raise ValueError(f"reference span {offset:X}: outside the source PRG")
        raw = bytes.fromhex(raw_hex)
        if len(raw) != length or rom[offset:offset + length] != raw:
            raise ValueError(f"reference span {offset:X}: source bytes do not match")
        if offset in seen:
            raise ValueError(f"reference span {offset:X}: duplicate start address")
        seen.add(offset)
        decoded = []
        unresolved = []
        for code in raw:
            if code >= 0xF0:
                token = f"[BYTE:{code:02X}]"
                decoded.append(token)
                unresolved.append(token)
            else:
                char, unknown = decode_name(bytes((code,)))
                decoded.append(char)
                unresolved.extend(unknown)
        entries.append({
            "id": f"span_{offset:05X}",
            "bank": (offset - HEADER_SIZE) // BANK_SIZE,
            "file_offset": offset,
            "length": length,
            "raw_hex": raw.hex().upper(),
            "raw_jp_tentative": "".join(decoded),
            "unresolved_codes": sorted(set(unresolved)),
            "coverage_status": "source_bytes_verified_runtime_unverified",
            "zh_hk": "",
        })
    if not entries:
        raise ValueError("reference catalog has no source-matching text spans")
    return sorted(entries, key=lambda entry: entry["file_offset"])


def extract_reference_candidates(rom: bytes, pack: Path) -> list[dict[str, object]]:
    if hashlib.sha256(pack.read_bytes()).hexdigest() != REFERENCE_SHA256:
        raise ValueError("reference ZIP SHA-256 mismatch; only the documented ROM-free bundle is accepted")
    with ZipFile(pack) as archive:
        info = archive.getinfo("captain-tsubasa-jp.system.bcan")
        if info.file_size != 2224552:
            raise ValueError("unexpected reference system bundle size")
        data = archive.read(info)
    header = b"BCAN-LANGUAGE-SYSTEM-1\n"
    if not data.startswith(header):
        raise ValueError("unexpected reference system bundle header")
    cursor = len(header)

    def number() -> int:
        nonlocal cursor
        if cursor + 4 > len(data):
            raise ValueError("truncated reference system bundle")
        value = struct.unpack_from("<I", data, cursor)[0]
        cursor += 4
        return value

    count = number()
    for _ in range(count):
        name_size = number()
        if cursor + name_size > len(data):
            raise ValueError("truncated reference entry name")
        name = data[cursor:cursor + name_size]
        cursor += name_size
        size = number()
        if cursor + size > len(data):
            raise ValueError("truncated reference entry payload")
        payload = data[cursor:cursor + size]
        cursor += size
        if name == b"analysis/accepted.bcan-text":
            return parse_reference_catalog(rom, payload.decode("utf-8-sig"))
    raise ValueError("reference system bundle has no accepted-span catalog")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Extract verified dialogue, intro/menu text, shooting choices and match overlay streams, not the full game."
    )
    parser.add_argument("rom", type=Path)
    parser.add_argument(
        "--opening-output", type=Path, default=ROOT / "text" / "raw" / "opening_dialogue.json"
    )
    parser.add_argument(
        "--messages-output", type=Path, default=ROOT / "text" / "raw" / "indexed_messages.json"
    )
    parser.add_argument(
        "--meeting-output", type=Path, default=ROOT / "text" / "raw" / "meeting_dialogue.json"
    )
    parser.add_argument(
        "--menu-output", type=Path, default=ROOT / "text" / "raw" / "meeting_menu.json"
    )
    parser.add_argument(
        "--shots-output", type=Path, default=ROOT / "text" / "raw" / "match_shots.json"
    )
    parser.add_argument(
        "--prompts-output", type=Path, default=ROOT / "text" / "raw" / "match_prompts.json"
    )
    parser.add_argument(
        "--overlays-output", type=Path, default=ROOT / "text" / "raw" / "match_overlays.json"
    )
    parser.add_argument(
        "--intro-output", type=Path, default=ROOT / "text" / "raw" / "intro_captions.json"
    )
    parser.add_argument(
        "--dialogue-output", type=Path, default=ROOT / "text" / "raw" / "bank5_dialogue.json"
    )
    parser.add_argument("--reference-pack", type=Path, help="Optional documented, hash-pinned ROM-free reference ZIP.")
    parser.add_argument(
        "--candidates-output", type=Path, default=ROOT / "text" / "raw" / "reference_candidates.json"
    )
    args = parser.parse_args()
    try:
        rom = args.rom.read_bytes()
        opening = extract_opening_dialogue(rom)
        messages = extract_indexed_messages(rom)
        meeting = extract_meeting_dialogue(rom)
        menu = extract_meeting_menu(rom)
        shots = extract_match_shots(rom)
        prompts = extract_match_prompts(rom)
        overlays = extract_match_overlays(rom)
        intro = extract_intro_captions(rom)
        dialogue = extract_dialogue_lines(rom)
        outputs = [
            (args.opening_output, opening),
            (args.messages_output, messages),
            (args.meeting_output, meeting),
            (args.menu_output, menu),
            (args.shots_output, shots),
            (args.prompts_output, prompts),
            (args.overlays_output, overlays),
            (args.intro_output, intro),
            (args.dialogue_output, dialogue),
        ]
        if args.reference_pack is not None:
            outputs.append((args.candidates_output, extract_reference_candidates(rom, args.reference_pack)))
        for destination, catalog in outputs:
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(
                json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
    except (OSError, KeyError, BadZipFile, ValueError) as error:
        parser.exit(1, f"extraction failed: {error}\n")
    print(f"Extracted {len(opening)} opening dialogue lines to {args.opening_output}")
    print(f"Extracted {len(messages)} indexed messages to {args.messages_output}")
    print(f"Extracted {len(meeting)} fixed meeting messages to {args.meeting_output}")
    print(f"Extracted {len(menu)} meeting-menu strings to {args.menu_output}")
    print(f"Extracted {len(shots)} shooting-menu strings to {args.shots_output}")
    print(f"Extracted {len(prompts)} match-prompt strings to {args.prompts_output}")
    print(f"Extracted {len(overlays)} match overlay streams to {args.overlays_output}")
    print(f"Extracted {len(intro)} intro-caption lines to {args.intro_output}")
    print(f"Extracted {len(dialogue)} bank-5 dialogue records to {args.dialogue_output}")
    if args.reference_pack is not None:
        print(f"Extracted {len(outputs[-1][1])} byte-verified, runtime-unverified candidate spans to {args.candidates_output}")


if __name__ == "__main__":
    main()
