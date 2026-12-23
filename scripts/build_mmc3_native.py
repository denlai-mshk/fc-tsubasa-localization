import argparse
import csv
import hashlib
import json
from pathlib import Path

from asm6502 import assemble
from ct1_names import NAME_COUNT, POINTER_OFFSET, verified_rom
from extract_story_text import (
    LINE_COUNT, LINE_TABLE_ADDRESS, MESSAGE_COUNT, MESSAGE_TABLE_ADDRESS, SHOT_COUNT,
    SHOT_TABLE_ADDRESS, extract_dialogue_lines, extract_indexed_messages, extract_intro_captions,
    extract_match_shots, extract_opening_dialogue,
)
from mmc3_inventory import BANK_SIZE, Instruction, decode_observed, inventory, relocated_address
from title_text import extract_title_prefabs


ROOT = Path(__file__).resolve().parents[1]
SKIP_FRAGMENT = bytes.fromhex("0848A55FC90B68900E2808B00369702C69AF49FF1869012860")


def relocate_observed_code(prg: bytes, instructions: list[Instruction]) -> bytearray:
    target = bytearray(prg)
    for instruction in instructions:
        offset = instruction["prg_offset"]
        raw = bytes.fromhex(instruction["raw_hex"])
        if prg[offset:offset + len(raw)] != raw:
            raise ValueError("instruction inventory differs from source bytes")
        if instruction["category"] == "relative_cross_window":
            raise ValueError("relative branch needs a new-window trampoline")
        proposed = instruction["proposed_operand"]
        if proposed is None or proposed == int.from_bytes(raw[1:], "little"):
            continue
        if instruction["operand_shared_with"]:
            if offset == 0x2B57 and prg[0x2B48:0x2B61] == SKIP_FRAGMENT:
                # This skip-read's flags are overwritten/restored before they can escape.
                continue
            raise ValueError(f"unreviewed overlapping operand at PRG {offset:05X}")
        target[offset + 1:offset + 3] = proposed.to_bytes(2, "little")
    return target


def include_reviewed_code(prg: bytes, observed: list[Instruction]) -> list[Instruction]:
    expected = bytes.fromhex("ADE705C903F00AC901F006A93820ECAD60A900AA")
    if prg[0xF9B:0xFAF] != expected:
        raise ValueError("reviewed player-fatigue handler differs from verified source")
    if prg[0x1A73:0x1A77] != bytes.fromhex("466E466E"):
        raise ValueError("reviewed zero-energy stat penalty differs from verified source")
    if prg[0xC023:0xC025] != bytes.fromhex("E632"):
        raise ValueError("reviewed sprite-root page carry differs from verified source")
    cdl = bytearray(len(prg))
    views = {(entry["prg_offset"], entry["cpu_address"]) for entry in observed}
    for entry in observed:
        offset, size = entry["prg_offset"], len(entry["raw_hex"]) // 2
        cdl[offset:offset + size] = b"\x01" * size
    cdl[0xF9B:0xFAF] = b"\x01" * len(expected)
    views.update((offset, offset + 0x8000) for offset in (
        0xF9B, 0xF9E, 0xFA0, 0xFA2, 0xFA4, 0xFA6, 0xFA8, 0xFAB, 0xFAC, 0xFAE,
    ))
    cdl[0x1A73:0x1A77] = b"\x01" * 4
    views.update(((0x1A73, 0x9A73), (0x1A75, 0x9A75)))
    cdl[0xC023:0xC025] = b"\x01" * 2
    views.add((0xC023, 0xC023))
    return decode_observed(prg, bytes(cdl), views)


def audio_pointer_words(source: bytes) -> set[int]:
    prg = source[16:0x20010]
    if prg[0x5CF7:0x5D01] != bytes.fromhex("B9A8E185F0B9A9E185F1"):
        raise ValueError("unexpected audio header reader")
    if prg[0x5E1C:0x5E2D] != bytes.fromhex("291F0AAABD2DDE85F6BD2EDE85F76CF600"):
        raise ValueError("unexpected audio command dispatcher")

    def offset(address: int) -> int:
        if not 0xC000 <= address < 0xFFC0:
            raise ValueError(f"audio pointer leaves its native bank: {address:04X}")
        return BANK_SIZE + address - 0xC000

    words = (
        set(range(offset(0xDE2D), offset(0xDE6D), 2))
        | set(range(offset(0xDFF0), offset(0xE01A), 2))
        | set(range(offset(0xE1A8), offset(0xE22C), 2))
    )
    roots: set[int] = set()
    for position in range(offset(0xE1A8), offset(0xE22C), 2):
        address = int.from_bytes(prg[position:position + 2], "little")
        for _ in range(9):
            cursor = offset(address)
            if prg[cursor] >= 0x80:
                break
            if prg[cursor] >= 8:
                raise ValueError("unsupported audio channel in song header")
            offset(address + 2)
            words.add(cursor + 1)
            roots.add(int.from_bytes(prg[cursor + 1:cursor + 3], "little"))
            address += 3
        else:
            raise ValueError("unterminated audio channel header")
    seen: set[int] = set()
    script_words: set[int] = set()
    pending = list(roots)
    while pending:
        address = pending.pop()
        while address not in seen:
            cursor = offset(address)
            seen.add(address)
            opcode = prg[cursor]
            if opcode in (0xE8, 0xE9):
                offset(address + 2)
                target = int.from_bytes(prg[cursor + 1:cursor + 3], "little")
                offset(target)
                script_words.add(cursor + 1)
                pending.append(target)
                if opcode == 0xE8:
                    break
                size = 3
            elif opcode in (0xEA, 0xFF):
                break
            elif opcode in (0xEC, 0xED, 0xEF):
                size = 1
            elif opcode == 0xF0:
                size = 4
            else:
                size = 2 if opcode >= 0xB0 else 1
            offset(address + size - 1)
            address += size
    for word in script_words:
        address = 0xC000 + word - BANK_SIZE
        if address in seen or address + 1 in seen:
            raise ValueError("overlapping audio command and pointer operand needs review")
    words.update(script_words)
    return words


def animation_pointer_words(source: bytes) -> set[int]:
    prg = source[16:0x20010]
    if prg[0x2F99:0x2FAB] != bytes.fromhex("B9AFD1AFD7AFE5AFF3AF01B007B00DB01CB0"):
        raise ValueError("unexpected match animation command dispatcher")
    selectors = (
        0xB06C, 0xB087, 0xB092, 0xB09B, 0xB0C8, 0xB0CB, 0xB0D3, 0xB0D6,
        0xB0E0, 0xB0E9, 0xB0EF, 0xB0F3, 0xB18F, 0xB193, 0xB19D, 0xB1AD,
        0xB1B7, 0xB1BA, 0xB1BE, 0xB1D5, 0xB1E6, 0xB218,
    )
    if prg[0x3032:0x305E] != b"".join(value.to_bytes(2, "little") for value in selectors):
        raise ValueError("unexpected match animation branch selectors")
    # Cardinalities of the native B06C..B226 selectors, including side-dependent alternatives.
    branch_counts = (30, 8, 4, 23, 4, 4, 1, 2, 2, 2, 2, 15, 2, 2, 3, 2, 4, 2, 3, 6, 7, 3)

    def offset(address: int) -> int:
        if not 0xC000 <= address < 0xFFC0:
            raise ValueError(f"animation pointer leaves its native bank: {address:04X}")
        return 7 * BANK_SIZE + address - 0xC000

    words = {offset(0xC026), *range(offset(0xE395), offset(0xE4F9), 2)}
    roots = {
        int.from_bytes(prg[position:position + 2], "little")
        for position in range(offset(0xE395), offset(0xE4F9), 2)
    }
    pending = list(roots)
    seen: set[int] = set()
    operands: set[int] = set()
    while pending:
        address = pending.pop()
        while address not in seen:
            cursor = offset(address)
            seen.add(address)
            opcode = prg[cursor]
            if opcode in (0xF0, 0xF1, 0xF8):
                if opcode == 0xF8:
                    selector = prg[offset(address + 1)]
                    if selector >= len(branch_counts):
                        raise ValueError("unsupported match animation branch selector")
                    start, count = address + 2, branch_counts[selector]
                else:
                    start, count = address + 1, 1
                for position in range(start, start + count * 2, 2):
                    word = offset(position)
                    offset(position + 1)
                    target = int.from_bytes(prg[word:word + 2], "little")
                    offset(target)
                    operands.add(word)
                    pending.append(target)
                break
            if opcode == 0xFF:
                break
            if opcode >= 0xF9:
                raise ValueError(f"unsupported animation command {opcode:02X} at {address:04X}")
            size = {0xF2: 2, 0xF3: 2, 0xF4: 2, 0xF5: 1, 0xF6: 1, 0xF7: 3}.get(opcode, 4)
            offset(address + size - 1)
            address += size
    for word in operands:
        address = 0xC000 + word - 7 * BANK_SIZE
        if address in seen or address + 1 in seen:
            raise ValueError("overlapping animation command and pointer operand needs review")
    words.update(operands)
    return words


def match_sprite_pointer_words(source: bytes) -> set[int]:
    prg = source[16:0x20010]
    dispatch = (0xC080, 0xC10E, 0xC123, 0xC080, 0xC080, 0xC080, 0xC080, 0xC12C)
    if prg[0xC070:0xC080] != b"".join(value.to_bytes(2, "little") for value in dispatch):
        raise ValueError("unexpected match sprite command dispatcher")

    def offset(address: int) -> int:
        if not 0xC000 <= address < 0xFD28:
            raise ValueError(f"sprite pointer leaves its native data bank: {address:04X}")
        return 3 * BANK_SIZE + address - 0xC000

    def word(address: int) -> int:
        cursor = offset(address)
        offset(address + 1)
        return int.from_bytes(prg[cursor:cursor + 2], "little")

    words = set(range(0xC4ED, 0xC63B, 2))
    roots = {word(address) for address in words}
    pending: list[int] = []
    for address in roots:
        header = prg[offset(address)]
        if header & 0x80:
            pending.append(address + 1)
            continue
        variants: list[tuple[int, int]] = []
        for field in range(address + 1, address + 19, 2):
            target = word(field)
            if not 0xC000 <= target < 0xFD28:
                break
            variants.append((field, target))
        if len(variants) not in (5, 9):
            raise ValueError("unsupported match sprite orientation table")
        for field, target in variants:
            words.add(field)
            pending.append(target)
    seen: set[int] = set()
    while pending:
        address = pending.pop()
        while address not in seen:
            cursor = offset(address)
            seen.add(address)
            command = prg[cursor] >> 5
            if command == 7:
                break
            if command == 1:
                words.add(address + 1)
                target = word(address + 1)
                offset(target)
                pending.append(target)
                break
            if command == 2:
                size = 1
            else:
                count = prg[offset(address + 1)] & 0x3F
                if count == 0:
                    raise ValueError("zero-length match sprite object")
                size = 2 + count * 2
            offset(address + size - 1)
            address += size
    for address in words:
        if address in seen or address + 1 in seen:
            raise ValueError("overlapping sprite command and pointer operand needs review")
    return {offset(address) for address in words} | set(range(0xC070, 0xC080, 2))


def actor_frame_selector_pointer_words(source: bytes) -> set[int]:
    prg = source[16:0x20010]
    if prg[0x370E:0x3714] != bytes.fromhex("ADBF03204D83"):
        raise ValueError("unexpected actor frame selector dispatcher")
    words = set(range(0x3714, 0x3778, 2))
    targets = (
        int.from_bytes(prg[position:position + 2], "little")
        for position in words
    )
    if any(not 0xB778 <= target < 0xB8B6 for target in targets):
        raise ValueError("actor frame selector target leaves its fixed-bank handlers")
    return words


def actor_stream_pointer_words(source: bytes) -> set[int]:
    prg = source[16:0x20010]
    if prg[0x14000:0x14004] != bytes.fromhex("FCC40DCB"):
        raise ValueError("unexpected actor stream table boundaries")
    if prg[0x333A:0x334D] != bytes.fromhex("B1453028AA29604A4A4A4A4A85008A291F8544"):
        raise ValueError("unexpected actor stream frame decoder")
    if prg[0x3371:0x337D] != bytes.fromhex("9BB3A5B3B4B3C2B3D6B3E3B3"):
        raise ValueError("unexpected actor stream command dispatcher")
    if prg[0x33C2:0x33D6] != bytes.fromhex("A447C8B145AAC8B14586458546A90085474C38B3"):
        raise ValueError("unexpected actor stream jump reader")

    def offset(address: int) -> int:
        if not 0xC622 <= address < 0xCB0D:
            raise ValueError(f"actor stream leaves its native data region: {address:04X}")
        return 5 * BANK_SIZE + address - 0xC000

    pending = [
        int.from_bytes(prg[position:position + 2], "little")
        for position in range(0x144FC, 0x14622, 2)
    ]
    words: set[int] = set()
    seen: set[int] = set()
    while pending:
        address = pending.pop()
        while address not in seen:
            cursor = offset(address)
            seen.add(address)
            opcode = prg[cursor]
            if opcode == 0x80:
                break
            if opcode == 0x83:
                offset(address + 2)
                target = int.from_bytes(prg[cursor + 1:cursor + 3], "little")
                offset(target)
                words.add(address + 1)
                pending.append(target)
                break
            if opcode < 0x80:
                size = 2 + ((opcode >> 5) & 3)
            elif opcode >= 0xC0:
                size = 4
            elif opcode == 0x81:
                size = 2
            elif opcode == 0x85:
                size = 3
            elif opcode in (0x82, 0x84):
                size = 1
            else:
                raise ValueError(f"unsupported actor stream command {opcode:02X} at {address:04X}")
            offset(address + size - 1)
            address += size
    for address in words:
        if address in seen or address + 1 in seen:
            raise ValueError("overlapping actor command and pointer operand needs review")
    return {offset(address) for address in words}


def typed_pointer_words(source: bytes, instructions: list[Instruction]) -> set[int]:
    extract_title_prefabs(source)
    extract_intro_captions(source)
    extract_opening_dialogue(source)
    extract_indexed_messages(source)
    extract_match_shots(source)
    if source[16 + 0x43BA:16 + 0x43C8] != bytes.fromhex("2A0AAABDF3D08500BDF4D0850160"):
        raise ValueError("unexpected intro graphics pointer reader")
    if source[16 + 0x4748:16 + 0x4752] != bytes.fromhex("BDACC78504BDADC78505"):
        raise ValueError("unexpected player statistics pointer reader")
    if source[16 + 0x4459:16 + 0x4463] != bytes.fromhex("BD5CD78500BD5DD78501"):
        raise ValueError("unexpected match background row pointer reader")
    if source[16 + 0x5C53:16 + 0x5C64] != bytes.fromhex("A5F80AA8B964DC85F9B965DC85FA6CF900"):
        raise ValueError("unexpected animation opcode dispatcher")
    if source[16 + 0x1626B:16 + 0x16275] != bytes.fromhex("BD92E98500BD93E98501"):
        raise ValueError("unexpected scene image pointer reader")
    if source[16 + 0x16356:16 + 0x16360] != bytes.fromhex("BD0AF085AFBD0BF085B0"):
        raise ValueError("unexpected opening sprite pointer reader")
    if source[16 + 0x14038:16 + 0x14042] != bytes.fromhex("BD2FD48500BD30D48501"):
        raise ValueError("unexpected opponent squad pointer reader")
    if source[16 + 0x140BA:16 + 0x140BF] != bytes.fromhex("A508201780"):
        raise ValueError("unexpected match scene phase dispatcher")
    if source[16 + 0x143B6:16 + 0x143C9] != bytes.fromhex("EE00060AA8A902207A80858CC8B186858DA000"):
        raise ValueError("unexpected actor parameter packet reader")
    if source[16 + 0x143FB:16 + 0x1440A] != bytes.fromhex("8A0AA8A905207A80858EC8B186858F"):
        raise ValueError("unexpected actor frame stream reader")
    if source[16 + 0x19BC0:16 + 0x19BCC] != bytes.fromhex("0AAABD98FE85CCBD99FE85CD"):
        raise ValueError("unexpected PPU transfer pointer reader")
    if source[16 + 0x196FE:16 + 0x19708] != bytes.fromhex("B96CEF85CCB96DEF85CD"):
        raise ValueError("unexpected scene descriptor pointer reader")
    if source[16 + 0x194D1:16 + 0x194E8] != bytes.fromhex("8400BCFCD484CCBCFDD484CD0AA8B1CCC885D0B1CC85D1"):
        raise ValueError("unexpected scene script pointer reader")
    if source[16 + 0x1844B:16 + 0x18455] != bytes.fromhex("BD61C485D8BD62C485D9"):
        raise ValueError("unexpected scene choice pointer reader")
    if source[16 + 0x1971C:16 + 0x19729] != bytes.fromhex("C8B1CCC8AAB1CC86CC85CDA000"):
        raise ValueError("unexpected sprite packet alias reader")
    if source[16 + 0x1B22B:16 + 0x1B22E] != bytes.fromhex("2073F2"):
        raise ValueError("unexpected measured sprite packet alias")
    if source[16 + 0x2E23:16 + 0x2E28] != bytes.fromhex("AD26C0854D"):
        raise ValueError("unexpected match animation table reader")
    if source[16 + 0x1C026:16 + 0x1C028] != bytes.fromhex("95E3"):
        raise ValueError("unexpected match animation table root")
    if source[16 + 0x198B0:16 + 0x198BA] != bytes.fromhex("BCD5F884CCBCD6F884CD"):
        raise ValueError("unexpected scene palette pointer reader")
    if source[16 + 0x08B6:16 + 0x08C4] != bytes.fromhex("AD04C085618563AD05C085628564"):
        raise ValueError("unexpected match graphics dictionary reader")
    if source[16 + 0x32E5:16 + 0x32F2] != bytes.fromhex("6D00C08545AD01C06D46008546"):
        raise ValueError("unexpected match sprite root reader")
    if source[16 + 0x350B:16 + 0x3518] != bytes.fromhex("B1008527C8B100852830140980"):
        raise ValueError("unexpected packed match background pointer reader")
    if source[16 + 0x084CA:16 + 0x084D4] != bytes.fromhex("BD37F78500BD38F78501"):
        raise ValueError("unexpected match overlay template reader")
    if source[16 + 0x08355:16 + 0x08362] != bytes.fromhex("0AAABD86F5A8BD87F5184C4D80"):
        raise ValueError("unexpected match UI packet reader")
    if source[16 + 0x08362:16 + 0x08375] != bytes.fromhex("ADD6050AAABD3CF3A8BD3DF338EED6054C4D80"):
        raise ValueError("unexpected match UI transition packet reader")
    if source[16 + 0x08527:16 + 0x08531] != bytes.fromhex("BDD2F78502BDD3F78503"):
        raise ValueError("unexpected match text frame rectangle reader")
    if source[16 + 0x0862B:16 + 0x08635] != bytes.fromhex("BDA8F8850ABDA9F8850B"):
        raise ValueError("unexpected match overlay text stream reader")
    if source[16 + 0x08693:16 + 0x0869B] != bytes.fromhex("860E38E9E4201780"):
        raise ValueError("unexpected match overlay control dispatcher")
    if source[16 + 0x0C414:16 + 0x0C424] != bytes.fromhex("A003B15D0AAABD68FD8500BD69FD8501"):
        raise ValueError("unexpected player shot-list pointer reader")
    words = {POINTER_OFFSET - 16 + index * 2 for index in range(NAME_COUNT)}
    for bank, address, count, stride, field in (
        (1, 0xD518, 11, 2, 0),
        (1, 0xD05E, 5, 2, 0),
        (1, 0xD0F3, 10, 2, 0),
        (1, 0xC7AC, 2, 2, 0),
        (1, 0xD75C, 16, 2, 0),
        (1, 0xDC64, 8, 2, 0),
        (5, 0xE992, 12, 2, 0),
        (5, 0xF00A, 7, 2, 0),
        (5, 0xD42F, 21, 2, 0),
        (5, 0xC0BF, 18, 2, 0),
        (5, 0xC4FC, 147, 2, 0),
        (5, 0xCB9B, 63, 2, 0),
        (5, 0xCE3B, 12, 2, 0),
        (5, 0xCEDE, 20, 2, 0),
        (5, 0xC000, 12, 2, 0),
        (5, LINE_TABLE_ADDRESS, LINE_COUNT, 4, 2),
        (6, MESSAGE_TABLE_ADDRESS, MESSAGE_COUNT, 4, 0),
        (6, 0xC461, 3, 2, 0),
        (6, 0xD4FC, 2, 2, 0),
        (6, 0xDD06, 109, 2, 0),
        (6, 0xE158, 12, 2, 0),
        (6, 0xEF6C, 61, 2, 0),
        (6, 0xFE98, 8, 2, 0),
        (6, 0xF22C, 1, 2, 0),
        (6, 0xF8D1, 5, 2, 0),
        (2, SHOT_TABLE_ADDRESS, SHOT_COUNT, 2, 0),
        (2, 0xF737, 24, 2, 0),
        (2, 0xF586, 22, 2, 0),
        (2, 0xF33C, 5, 2, 0),
        (2, 0xCAC8, 1736, 2, 0),
        (2, 0xC064, 4, 2, 0),
        (2, 0xF7D2, 20, 2, 0),
        (2, 0xF8A8, 46, 2, 0),
        (2, 0xC69B, 28, 2, 0),
        (3, 0xFD68, 44, 2, 0),
        (7, 0xC000, 22, 2, 0),
    ):
        words.update(bank * BANK_SIZE + address - 0xC000 + index * stride + field
                     for index in range(count))
    for instruction in instructions:
        raw = bytes.fromhex(instruction["raw_hex"])
        if raw[0] == 0x20 and int.from_bytes(raw[1:], "little") in (0x8023, 0x8471):
            words.add(instruction["prg_offset"] + 3)
    for entry in extract_dialogue_lines(source):
        words.add(5 * BANK_SIZE + entry["group_pointer_cpu_address"] - 0xC000)
        words.add(5 * BANK_SIZE + entry["table_cpu_address"] - 0xC000 + 2)
    words.update(audio_pointer_words(source))
    words.update(animation_pointer_words(source))
    words.update(match_sprite_pointer_words(source))
    words.update(actor_frame_selector_pointer_words(source))
    words.update(actor_stream_pointer_words(source))
    return words


def relocate_computed_addresses(prg: bytearray) -> None:
    expected = bytes.fromhex("484A4A4A4A20C58368290F8DFC050A6DFC058DFB05A9C08DFC056CFB05")
    if prg[0x4D2:0x4EF] != expected:
        raise ValueError("unexpected computed bank-entry dispatch")
    prg[0x4E8] = relocated_address(0xC000) >> 8
    if prg[0x43F:0x44A] != bytes.fromhex("18696F8523A52469B98524"):
        raise ValueError("unexpected computed palette base")
    prg[0x447] = relocated_address(0xB96F) >> 8
    if prg[0x16237:0x16242] != bytes.fromhex("18694985A0A5A169E885A1"):
        raise ValueError("unexpected computed scene palette base")
    prg[0x1623F] = relocated_address(0xE849) >> 8
    if prg[0xC018:0xC020] != bytes.fromhex("A2ED8631A2C48632"):
        raise ValueError("unexpected computed match sprite table base")
    prg[0xC01D] = relocated_address(0xC4ED) >> 8
    if prg[0x803A:0x8046] != bytes.fromhex("A55369C8853EA55469CA853F"):
        raise ValueError("unexpected computed match background map base")
    if prg[0x8081:0x80A4] != bytes.fromhex("8A38E958AA6848E9D885028A46026A46026A46026A46026A1869888503A50269F08504"):
        raise ValueError("unexpected computed match metatile attribute index")
    prg[0x8043] = relocated_address(0xCAC8) >> 8
    prg[0x8089] = relocated_address(0xD858) >> 8
    prg[0x80A1] = relocated_address(0xF088) >> 8


def validate_pointer_trace(source: bytes, folder: Path, observer: str, snapshot: str) -> None:
    manifest = json.loads((folder / "trace_manifest.json").read_text(encoding="utf-8-sig"))
    if manifest["completed"] is not True or not (folder / "completed.txt").is_file():
        raise ValueError(f"{folder}: pointer capture did not complete")
    wrapper = (ROOT / "scripts" / observer).read_bytes()
    if (manifest["rom_sha256"] != hashlib.sha256(source).hexdigest()
            or manifest["script_sha256"] != hashlib.sha256(wrapper).hexdigest()):
        raise ValueError(f"{folder}: pointer capture source or observer changed")
    base = (ROOT / "scripts" / "mesen_trace.lua").read_bytes()
    if (folder / snapshot).read_bytes() != base:
        raise ValueError(f"{folder}: pointer capture base script changed")


def load_pointer_words(source: bytes, traces: list[Path], *, match_text: bool = False) -> set[int]:
    words: set[int] = set()
    prg = source[16:0x20010]
    observer, snapshot, consumers = (
        ("mesen_match_text_pointers.lua", "match_pointer_base_script.lua", (0x367B,))
        if match_text else
        ("mesen_pointer_calls.lua", "pointer_base_script.lua", (0x0356, 0x03F0, 0x19686, 0x19ACD))
    )
    for folder in traces:
        validate_pointer_trace(source, folder, observer, snapshot)
        with (folder / "typed_pointer_words.tsv").open(newline="", encoding="ascii") as file:
            rows = csv.DictReader(file, delimiter="\t")
            if rows.fieldnames != ["prg_offset", "consumer_prg", "value"]:
                raise ValueError(f"{folder}: unexpected typed-pointer columns")
            for row in rows:
                offset, consumer, value = (int(row[key], 16) for key in rows.fieldnames)
                if consumer not in consumers:
                    raise ValueError(f"{folder}: unrecognized pointer consumer")
                if not 0 <= offset < len(prg) - 1 or offset // BANK_SIZE != (offset + 1) // BANK_SIZE:
                    raise ValueError(f"{folder}: pointer word is not contiguous PRG ROM")
                if int.from_bytes(prg[offset:offset + 2], "little") != value:
                    raise ValueError(f"{folder}: pointer value differs from source bytes")
                words.add(offset)
    if not words:
        raise ValueError("no runtime-typed pointer words were captured")
    return words


def load_graphics_pointer_words(source: bytes, traces: list[Path]) -> tuple[set[int], set[int]]:
    plain: set[int] = set()
    packed: set[int] = set()
    prg = source[16:0x20010]
    for folder in traces:
        validate_pointer_trace(source, folder, "mesen_graphics_pointers.lua", "graphics_base_script.lua")
        with (folder / "graphics_pointer_words.tsv").open(newline="", encoding="ascii") as file:
            rows = csv.DictReader(file, delimiter="\t")
            if rows.fieldnames != ["prg_offset", "consumer_prg", "value", "kind"]:
                raise ValueError(f"{folder}: unexpected graphics pointer columns")
            for row in rows:
                offset, consumer, value = (int(row[key], 16) for key in ("prg_offset", "consumer_prg", "value"))
                if consumer not in (0x32F4, 0x33C5, 0x350B, 0x3520, 0x361A, 0x38D8, 0x3911):
                    raise ValueError(f"{folder}: unrecognized graphics pointer consumer")
                kind = "packed" if consumer == 0x350B else "plain"
                if row["kind"] != kind:
                    raise ValueError(f"{folder}: graphics pointer kind differs from its consumer")
                if not 0 <= offset < len(prg) - 1 or offset // BANK_SIZE != (offset + 1) // BANK_SIZE:
                    raise ValueError(f"{folder}: graphics pointer word is not contiguous PRG ROM")
                if int.from_bytes(prg[offset:offset + 2], "little") != value:
                    raise ValueError(f"{folder}: graphics pointer differs from source bytes")
                (packed if kind == "packed" else plain).add(offset)
    if plain & packed:
        raise ValueError("graphics pointer has conflicting packed and plain consumers")
    if traces and not plain and not packed:
        raise ValueError("no runtime graphics pointer words were captured")
    return plain, packed


def relocate_packed_pointer(value: int) -> int:
    return (relocated_address(value | 0x8000) & 0x7FFF) | (value & 0x8000)


def build(
    rom_path: Path, traces: list[Path], pointer_traces: list[Path],
    *, graphics_pointer_traces: list[Path] | None = None,
    match_text_pointer_traces: list[Path] | None = None,
    chr_ram: bool = False,
) -> Path:
    source = verified_rom(rom_path)
    report = inventory(source, traces)
    original_prg = source[16:0x20010]
    instructions = include_reviewed_code(original_prg, report["instructions"])
    prg = relocate_observed_code(original_prg, instructions)
    relocate_computed_addresses(prg)
    pointers = typed_pointer_words(source, instructions)
    runtime_pointers = load_pointer_words(source, pointer_traces)
    pointers.update(runtime_pointers)
    match_text_pointers = (
        load_pointer_words(source, match_text_pointer_traces, match_text=True)
        if match_text_pointer_traces else set()
    )
    pointers.update(match_text_pointers)
    graphics_pointers, packed_pointers = load_graphics_pointer_words(source, graphics_pointer_traces or [])
    pointers.update(graphics_pointers)
    if pointers & packed_pointers:
        raise ValueError("packed graphics pointer overlaps a plain CPU pointer")
    pointer_changes = []
    code_bytes = {
        offset for instruction in instructions
        for offset in range(instruction["prg_offset"],
                            instruction["prg_offset"] + len(instruction["raw_hex"]) // 2)
    }
    for offset in sorted(pointers | packed_pointers):
        if offset in code_bytes or offset + 1 in code_bytes:
            raise ValueError(f"typed pointer overlaps executed code at PRG {offset:05X}")
        old = int.from_bytes(original_prg[offset:offset + 2], "little")
        new = relocate_packed_pointer(old) if offset in packed_pointers else relocated_address(old)
        prg[offset:offset + 2] = new.to_bytes(2, "little")
        if old != new:
            pointer_changes.append({"prg_offset": offset, "old": old, "new": new})
    if original_prg[0x3FD:0x401] != bytes.fromhex("A6 93 D0 16"):
        raise ValueError("unexpected native mapper entry")
    if any(original_prg[0x3FDA:0x3FFA]):
        raise ValueError("native fixed-bank reset stub is not empty")
    prg[0x3FD:0x400] = bytes.fromhex("4C 60 62")
    prg.extend(bytes([0xEA]) * (32 * BANK_SIZE - len(prg)))
    prg[31 * BANK_SIZE:32 * BANK_SIZE] = prg[:BANK_SIZE]
    boot = assemble(ROOT / "asm" / "mmc3_native_boot.asm")
    mapper = assemble(ROOT / "asm" / "mmc3_mapper.asm")
    if set(boot) != {0xFFDA, 0xA000, 0xA200} or len(boot[0xFFDA]) > 32 or len(boot[0xA000]) > 256:
        raise ValueError("native MMC3 bootstrap leaves its allocation")
    if set(mapper) != {0x6260} or len(mapper[0x6260]) > 0x9E:
        raise ValueError("native MMC3 frontend overlaps its scratch bytes")
    reset = 31 * BANK_SIZE + 0x3FDA
    prg[reset:reset + len(boot[0xFFDA])] = boot[0xFFDA]
    startup = 8 * BANK_SIZE
    prg[startup:startup + len(boot[0xA000])] = boot[0xA000]
    page = bytearray(256)
    page[0x60:0x60 + len(mapper[0x6260])] = mapper[0x6260]
    prg[startup + 256:startup + 512] = page
    prg[startup + 0x200:startup + 0x200 + len(boot[0xA200])] = boot[0xA200]
    if chr_ram:
        loader = assemble(ROOT / "asm" / "mmc3_chr_ram_boot.asm")
        if set(loader) != {0xA200, 0x6300} or len(loader[0xA200]) > 256 or len(loader[0x6300]) > 256:
            raise ValueError("native MMC3 graphics-RAM loader leaves its boot allocation")
        prg[startup + 0x200:startup + 0x200 + len(loader[0xA200])] = loader[0xA200]
        prg[startup + 0x300:startup + 0x400] = loader[0x6300].ljust(256, b"\xEA")
        prg[9 * BANK_SIZE:17 * BANK_SIZE] = source[0x20010:]
    prg[-6:] = bytes.fromhex("02 80 DA FF 02 80")
    header = bytearray(source[:16])
    header[4] = 32
    header[6] = 0x40
    header[7] = 8
    header[10] = 7
    if chr_ram:
        header[5] = 0
        header[11] = 12
    target = bytes(header + prg + (b"" if chr_ram else source[0x20010:]))
    suffix = "_chr_ram" if chr_ram else ""
    output = ROOT / "build" / f"Captain_Tsubasa_MMC3_native{suffix}_experiment.nes"
    output.write_bytes(target)
    result = {
        "scope": (
            "Unverified Japanese MMC3/CHR-RAM experiment; original graphics only, not the global HK translation."
            if chr_ram else
            "Unverified Japanese MMC3/CHR-ROM relocation experiment; not the HK release or final CHR-RAM engine."
        ),
        "chr_ram_bytes": 0x40000 if chr_ram else 0,
        "boot_uploaded_chr_bytes": 0x20000 if chr_ram else 0,
        "source_sha256": hashlib.sha256(source).hexdigest(),
        "target_sha256": hashlib.sha256(target).hexdigest(),
        "typed_pointer_words": len(pointers | packed_pointers), "pointer_changes": pointer_changes,
        "computed_bank_entry_base": relocated_address(0xC000),
        "computed_palette_base": relocated_address(0xB96F),
        "computed_scene_palette_base": relocated_address(0xE849),
        "runtime_typed_pointer_words": len(runtime_pointers),
        "runtime_match_text_pointer_words": len(match_text_pointers),
        "runtime_graphics_pointer_words": len(graphics_pointers) + len(packed_pointers),
        "packed_graphics_pointer_words": len(packed_pointers),
        "graphics_pointer_traces": [str(folder.resolve()) for folder in graphics_pointer_traces or []],
        "match_text_pointer_traces": [str(folder.resolve()) for folder in match_text_pointer_traces or []],
        "pointer_traces": [str(folder.resolve()) for folder in pointer_traces],
        "instruction_views": report["instruction_views"],
        "reviewed_instruction_views": len(instructions) - report["instruction_views"],
        "reviewed_code": [
            "fixed 8F9B-8FAE player-fatigue handler; exact bytes and CPU boundary regressions",
            "fixed 9A73-9A76 zero-energy stat penalty; exact bytes and CPU predicate regressions",
            "bank3 C023-C024 sprite-root page carry; exact bytes and all 167 root CPU regressions",
        ],
        "unresolved": report["unresolved"],
        "global_coverage_verified": False,
    }
    (output.parent / f"mmc3_native{suffix}_report.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8",
    )
    guards = {
        (instruction["prg_offset"], relocated_address(instruction["cpu_address"]))
        for instruction in instructions
    }
    (output.parent / "mmc3_native_guard.tsv").write_text(
        "".join(f"{offset:05X}\t{pc:04X}\n" for offset, pc in sorted(guards)), encoding="ascii",
    )
    if verified_rom(rom_path) != source:
        raise ValueError("original ROM changed during native MMC3 experiment")
    print(json.dumps({key: value for key, value in result.items() if key != "pointer_changes"}, indent=2))
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build an explicitly unverified native MMC3 relocation experiment.")
    parser.add_argument("traces", nargs="+", type=Path)
    parser.add_argument("--pointer-traces", nargs="+", type=Path, required=True)
    parser.add_argument("--graphics-pointer-traces", nargs="+", type=Path, default=[])
    parser.add_argument("--match-text-pointer-traces", nargs="+", type=Path, default=[])
    parser.add_argument("--chr-ram", action="store_true", help="Preload original graphics into 256-KiB CHR RAM.")
    parser.add_argument("--rom", type=Path, default=ROOT / "Captain Tsubasa (Japan).nes")
    args = parser.parse_args()
    build(
        args.rom, args.traces, args.pointer_traces,
        graphics_pointer_traces=args.graphics_pointer_traces,
        match_text_pointer_traces=args.match_text_pointer_traces,
        chr_ram=args.chr_ram,
    )
