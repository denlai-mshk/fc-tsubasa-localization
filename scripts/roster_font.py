import json
from pathlib import Path

from asm6502 import assemble
from ct1_names import decode_glyph, extract_names


ROOT = Path(__file__).resolve().parents[1]
ROSTER_NAME_PIXELS = 40
# Additional lineup headings, role labels and cursor, verified against the original scene.
LINEUP_STATIC_TILES = {0x01, 0x2A, 0x31, 0x49, 0x4D, 0x61, 0x79, 0x8A, 0x99, 0x9B, 0xAA, 0xAB}
LINEUP_FIELDS = (
    ("lineup_player", 0x2084, 40, 6, "93 A1 79 9B 6E"),
    ("lineup_starters", 0x208B, 88, None, "84 87 6E 8A AB A5 7F 99 A5 91 6E"),
    ("lineup_bench", 0x2099, 24, 16, "94 A5 88"),
    ("lineup_change", 0x20CF, 32, 47, "88 AA A5 83"),
    ("lineup_reset", 0x210F, 40, 33, "49 4D 3A 2A 31"),
    ("lineup_finish", 0x214F, 24, 41, "2A 51 4D"),
)


def squad_names(source: bytes) -> tuple[dict[int, str], dict[int, bytes]]:
    translations: dict[int, str] = {}
    originals: dict[int, bytes] = {}
    for entry in extract_names(source, ROOT / "ct1_fc_glossary_hk.csv"):
        name_id, text, raw = entry["name_id"], entry["zh_hk"], entry["raw_hex"]
        if not isinstance(name_id, int) or not isinstance(text, str) or not isinstance(raw, str):
            raise ValueError("unexpected extracted name record")
        translations[name_id] = text
        originals[name_id] = bytes.fromhex(raw)
    return translations, originals


def protected_tiles(source: bytes, translations: dict[int, str], originals: dict[int, bytes]) -> set[int]:
    protected = {0, *range(0x64, 0x6E), *range(0xC0, 0x100)} | LINEUP_STATIC_TILES
    labels: set[int] = set()
    for offset in (0x47BC, 0x47BE):
        pointer = int.from_bytes(source[offset:offset + 2], "little")
        if not 0xC7B0 <= pointer < 0xC7D6:
            raise ValueError("unexpected squad label pointer")
        position = pointer - 0xC000 + 0x4010
        while position < 0x47E6:
            name_id = source[position]
            position += 2
            if name_id == 0:
                break
            if name_id != 0xFF:
                if name_id not in originals:
                    raise ValueError("invalid squad label name")
                labels.add(name_id)
        else:
            raise ValueError("unterminated squad label table")
    labels.update(name_id for name_id in range(1, 12) if not translations[name_id])
    for name_id in labels:
        for code in originals[name_id]:
            protected.update(decode_glyph(code))
    return protected


def word_tiles(text: str, glyphs: dict[str, tuple[bytes, int]]) -> list[bytes]:
    return text_tiles(text, glyphs, width=48)


def text_tiles(text: str, glyphs: dict[str, tuple[bytes, int]], *, width: int) -> list[bytes]:
    if width <= 0 or width % 8:
        raise ValueError("text field width must be a positive multiple of eight")
    pixels = [[0] * width for _ in range(16)]
    left = 0
    for char in text:
        data, advance = glyphs[char]
        if left + advance > width:
            raise ValueError(f"{text}: text exceeds the {width}-pixel text field")
        crop = (16 - advance) // 2
        for y in range(16):
            for x in range(advance):
                gx = crop + x
                offset = ((y // 8) * 2 + gx // 8) * 16 + y % 8
                pixels[y][left + x] = (data[offset] >> (7 - gx % 8)) & 1
        left += advance
    return [
        bytes(8) + bytes(
            sum(pixels[y][column * 8 + x] << (7 - x) for x in range(8))
            for y in range(top, top + 8)
        )
        for column in range(width // 8) for top in (0, 8)
    ]


def make_profile(
    ids: list[int], translations: dict[int, str], slots: list[int], glyphs: dict[str, tuple[bytes, int]]
) -> tuple[bytes, dict[str, object]]:
    tables = bytearray(0x300)
    tiles = {bytes(16): 0}
    uploads = bytearray()
    cursor = 0
    names: dict[str, str] = {}
    unmapped: list[int] = []
    for name_id in ids:
        text = translations[name_id]
        if not text:
            unmapped.append(name_id)
            continue
        rendered = text_tiles(text, glyphs, width=ROSTER_NAME_PIXELS)
        if cursor + len(rendered) > 0x200 or not 1 <= name_id < 0x80:
            raise ValueError("squad word table exceeds its allocation")
        address = 0x6800 + cursor
        tables[0x200 + name_id] = address & 0xFF
        tables[0x280 + name_id] = address >> 8
        for bitmap in rendered:
            if bitmap not in tiles:
                index = len(tiles) - 1
                if index >= len(slots):
                    raise ValueError(f"{text}: squad font exceeds its safe tile budget")
                tile_id = slots[index]
                tiles[bitmap] = tile_id
                uploads.extend(bytes((tile_id,)) + bitmap)
            tables[cursor] = tiles[bitmap]
            cursor += 1
        names[f"{name_id:02X}"] = text
    count = len(tiles) - 1
    if not 1 <= count <= 255:
        raise ValueError("invalid squad font upload count")
    return bytes(tables + bytes((count,)) + uploads), {
        "names": names, "unmapped_ids": unmapped, "font_tiles": count,
        "packet_bytes": len(tables) + 1 + len(uploads),
    }


def load_glyphs() -> dict[str, tuple[bytes, int]]:
    manifest = json.loads((ROOT / "build" / "font_manifest.json").read_text(encoding="utf-8"))
    font = (ROOT / "build" / "zh_hk.chr").read_bytes()
    glyphs: dict[str, tuple[bytes, int]] = {}
    for entry in manifest["glyphs"]:
        data = font[entry["byte_offset"]:entry["byte_offset"] + 64]
        if len(data) != 64 or any(data[tile + 8:tile + 16] != bytes(8) for tile in range(0, 64, 16)):
            raise ValueError("unexpected input font tile planes")
        glyphs[entry["char"]] = (data, 12 if entry["source"] == "Ark Pixel zh-HK" else 16)
    return glyphs


def lineup_glyphs() -> dict[str, tuple[bytes, int]]:
    return load_glyphs() | {" ": (bytes(64), 1)}


def lineup_packet(
    source: bytes, used: set[int], originals: dict[int, bytes], translations: dict[int, str],
    *, glyphs: dict[str, tuple[bytes, int]] | None = None,
    labels_path: Path | None = None,
) -> tuple[bytes, dict[str, object], bytes]:
    # Background/roles remain live; the six replaced labels do not.
    protected = {0, 1, 0x61, *range(0xC0, 0x100)}
    for name_id in range(1, 12):
        if not translations[name_id]:
            for code in originals[name_id]:
                protected.update(decode_glyph(code))
    slots = sorted(set(range(256)) - protected - used)
    lpath = labels_path or (ROOT / "text" / "zh_hk" / "lineup_labels.json")
    entries = json.loads(lpath.read_text(encoding="utf-8"))
    if (
        not isinstance(entries, list) or any(not isinstance(entry, dict) for entry in entries)
        or [entry.get("id") for entry in entries] != [field[0] for field in LINEUP_FIELDS]
    ):
        raise ValueError("lineup labels must match the six source fields in order")
    if glyphs is None:
        glyphs = lineup_glyphs()
    queue = bytearray(source[0x4FD6:0x5034])
    if len(queue) != 94 or queue[-1] != 0:
        raise ValueError("unexpected original lineup queue")
    queue.pop()
    upper = bytearray()
    uploads = bytearray()
    tiles = {bytes(16): 0}
    reports = []
    label_tiles: dict[int, int] = {}
    for entry, (label, address, width, offset, expected) in zip(entries, LINEUP_FIELDS):
        text = entry.get("zh_hk")
        if not isinstance(text, str) or not text.strip() or not text.isprintable():
            raise ValueError(f"{label}: invalid lineup label")
        advance = sum(glyphs[char][1] for char in text)
        if advance > width or (width - advance) % 2:
            raise ValueError(f"{label}: lineup label cannot be centered in its field")
        rendered_text = " " * ((width - advance) // 2) + text
        rendered = text_tiles(rendered_text, glyphs, width=width)
        codes = []
        for bitmap in rendered:
            if bitmap not in tiles:
                index = len(tiles) - 1
                if index >= len(slots):
                    raise ValueError("lineup labels exceed their scene-only tile budget")
                tiles[bitmap] = slots[index]
                uploads.extend(bytes((slots[index],)) + bitmap)
            codes.append(tiles[bitmap])
        for column in range(width // 8):
            for row in range(2):
                label_tiles[address + row * 32 + column] = codes[column * 2 + row]
        bottom = bytes(codes[1::2])
        expected_bytes = bytes.fromhex(expected)
        if offset is None:
            if source[0x5038:0x5043] != expected_bytes:
                raise ValueError("unexpected starting-lineup heading")
        else:
            if queue[offset:offset + len(expected_bytes)] != expected_bytes:
                raise ValueError(f"{label}: unexpected original lineup label bytes")
            queue[offset:offset + len(expected_bytes)] = bottom
        upper.extend((width // 8, address & 0xFF, address >> 8))
        upper.extend(codes[0::2])
        reports.append({
            "id": label, "zh_hk": text, "rendered_text": rendered_text,
            "ppu_address": address, "field_pixels": width,
        })
    queue.extend(upper)
    queue.append(0)
    if len(queue) > 0xC0:
        raise ValueError("lineup label queue exceeds its WRAM allocation")
    packet = bytes((len(tiles) - 1,)) + uploads + bytes((len(queue),)) + queue
    starter_queue = bytearray()
    position = 0x5034
    while position < 0x8010:
        count = source[position]
        if not count:
            starter_queue.append(0)
            break
        if count > 32 or position + count + 3 > 0x8010:
            raise ValueError("unexpected starting-lineup queue record")
        address = int.from_bytes(source[position + 1:position + 3], "little")
        starter_queue.extend(source[position:position + 3])
        starter_queue.extend(
            label_tiles.get(address + column, source[position + 3 + column])
            for column in range(count)
        )
        position += count + 3
    else:
        raise ValueError("unterminated starting-lineup queue")
    return packet, {
        "entries": reports, "font_tiles": len(tiles) - 1, "available_tiles": len(slots),
        "protected_tiles": sorted(protected), "queue_bytes": len(queue), "packet_bytes": len(packet),
    }, bytes(starter_queue)


def install_roster(source: bytes, prg: bytearray, pages: list[dict[str, int]]) -> dict[str, object]:
    translations, originals = squad_names(source)
    protected = protected_tiles(source, translations, originals)
    slots = sorted(set(range(256)) - protected)
    if source[0x20010:0x20020] != bytes(16):
        raise ValueError("font tile zero is not blank")
    glyphs = load_glyphs()

    segments = assemble(ROOT / "asm" / "roster_names.asm")
    for address, code in segments.items():
        if not 0x6300 <= address < address + len(code) <= 0x6700:
            raise ValueError("squad code exceeds its boot-copy allocation")
        offset = 0x20100 + address - 0x6000
        prg[offset:offset + len(code)] = code

    if source[0x4F57] != 0x60:
        raise ValueError("unexpected All-Japan roster header")
    rosters = [list(range(1, 12)), list(source[0x4F58:0x4F6D])]
    if len(set(rosters[1])) != 21 or any(name_id not in translations for name_id in rosters[1]):
        raise ValueError("unexpected All-Japan roster IDs")
    ends = {
        bank: max(
            (page["address"] + page["size"] for page in pages if page["bank"] == bank),
            default=0xC000,
        )
        for bank in range(8, 16)
    }
    profiles = []
    used: set[int] = set()
    for index, ids in enumerate(rosters):
        packet, report = make_profile(ids, translations, slots, glyphs)
        used.update(slots[:packet[0x300]])
        candidates = [bank for bank, end in ends.items() if end + len(packet) <= 0xFFC0]
        if not candidates:
            raise ValueError("squad font packet exceeds the added PRG capacity")
        bank = min(candidates, key=lambda value: 0xFFC0 - ends[value])
        address = ends[bank]
        offset = bank * 0x4000 + address - 0xC000
        prg[offset:offset + len(packet)] = packet
        ends[bank] += len(packet)
        descriptor = 0x20800 + index * 3
        prg[descriptor:descriptor + 3] = bytes((bank, address & 0xFF, address >> 8))
        profiles.append(report | {"bank": bank, "address": address, "roster_ids": ids})
    overlay, lineup, starter_queue = lineup_packet(source, used, originals, translations)
    candidates = [bank for bank, end in ends.items() if end + len(overlay) <= 0xFFC0]
    if not candidates:
        raise ValueError("lineup label packet exceeds the added PRG capacity")
    bank = min(candidates, key=lambda value: 0xFFC0 - ends[value])
    address = ends[bank]
    offset = bank * 0x4000 + address - 0xC000
    prg[offset:offset + len(overlay)] = overlay
    prg[0x211F4:0x211F7] = bytes((bank, address & 0xFF, address >> 8))
    lineup.update({"bank": bank, "address": address})
    prg[0x5024:0x5024 + len(starter_queue)] = starter_queue
    for offset, expected, replacement in (
        (0x4872, "20 20 80", "4C 00 63"),
        (0x47E0, "68 68 60", "4C 10 63"),
        (0x49B9, "20 56 80", "4C 00 66"),
        (0x481B, "A2 08 AD DF 05", "20 00 65 60 EA"),
        (0x4CA0, "20 C0 CC", "20 10 64"),
        (0x4CC6, "C6 CF", "40 6F"),
        (0x4C51, "68 68 60", "4C 10 63"),
        (0x4E02, "A4 67 B1 65", "4C 80 66 EA"),
    ):
        size = len(bytes.fromhex(expected))
        if source[offset + 16:offset + 16 + size] != bytes.fromhex(expected):
            raise ValueError(f"unexpected squad hook at PRG offset {offset:04X}")
        prg[offset:offset + size] = bytes.fromhex(replacement)
    return {
        "protected_tiles": sorted(protected), "available_tiles": len(slots), "profiles": profiles,
        "lineup": {
            "context_flag": 2, "name_field_pixels": ROSTER_NAME_PIXELS,
            "shared_roster_font": True, "static_headings_translated": True,
            "labels": lineup,
        },
    }
