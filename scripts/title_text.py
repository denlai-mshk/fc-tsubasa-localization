import hashlib
import json
import re
from pathlib import Path
from typing import TypedDict
from zipfile import ZipFile

from extract_story_text import SOURCE_SHA1
from roster_font import load_glyphs, text_tiles


ROOT = Path(__file__).resolve().parents[1]
TITLE_DESCRIPTOR_OFFSET = 0x20BFF
TITLE_TABLE_BYTES = 128
TITLE_SLOTS = range(0x80, 0xFF)
TITLE_MENU_ADDRESSES = (0x220C, 0x224C)


class TitleRecord(TypedDict):
    ppu_address: int
    file_offset: int
    data: bytes


class TitlePrefab(TypedDict):
    address: int
    file_offset: int
    raw: bytes
    records: list[TitleRecord]


def extract_title_prefabs(source: bytes) -> list[TitlePrefab]:
    if hashlib.sha1(source, usedforsecurity=False).hexdigest() != SOURCE_SHA1:
        raise ValueError("not the verified Japan ROM (SHA-1 mismatch)")
    for offset, expected in (
        (0x43D8, "20 23 80 00 00 60"),
        (0x414B, "BD 18 D5"), (0x4158, "BD 19 D5"),
    ):
        data = bytes.fromhex(expected)
        if source[offset:offset + len(data)] != data:
            raise ValueError("unexpected title inline-pointer reader")
    prefabs: list[TitlePrefab] = []
    for index in range(12):
        offset = 0x5528 + index * 2
        address = int.from_bytes(source[offset:offset + 2], "little")
        if not address:
            if index != 11:
                raise ValueError("unexpected title pointer-list terminator")
            return prefabs
        if not 0xD530 <= address < 0xD800:
            raise ValueError("title prefab outside its verified source range")
        first = position = 0x4010 + address - 0xC000
        records: list[TitleRecord] = []
        while source[position]:
            length = source[position]
            ppu = int.from_bytes(source[position + 1:position + 3], "little")
            if not 1 <= length <= 32 or not 0x2000 <= ppu < ppu + length <= 0x2800:
                raise ValueError("invalid title prefab record")
            records.append({
                "ppu_address": ppu, "file_offset": position,
                "data": source[position + 3:position + 3 + length],
            })
            position += 3 + length
            if position >= 0x5810:
                raise ValueError("unterminated title prefab")
        prefabs.append({
            "address": address, "file_offset": first,
            "raw": source[first:position + 1], "records": records,
        })
    raise ValueError("missing title pointer-list terminator")


def title_translations() -> list[str]:
    entries = json.loads((ROOT / "text" / "zh_hk" / "title.json").read_text(encoding="utf-8"))
    if (
        not isinstance(entries, list) or len(entries) != 3
        or [entry.get("id") for entry in entries if isinstance(entry, dict)]
        != ["title_logo", "title_kickoff", "title_continue"]
    ):
        raise ValueError("title translations must retain all three source IDs in order")
    texts = []
    for entry in entries:
        text = entry.get("zh_hk")
        if (
            not isinstance(text, str) or not text.strip() or not text.isprintable()
            or re.search(r"[\u3040-\u30FF]|\[.*?\]", text)
        ):
            raise ValueError("empty or unresolved title translation")
        texts.append(text)
    return texts


def title_field_tiles(
    text: str, *, width: int, scale: int = 1, glyphs: dict[str, tuple[bytes, int]] | None = None
) -> list[bytes]:
    if glyphs is None:
        glyphs = load_glyphs()
    text_width = sum(glyphs[char][1] for char in text)
    if scale not in (1, 3) or text_width * scale > width or width <= 0 or width % 8:
        raise ValueError("title text exceeds its verified field")
    rendered = text_tiles(text, glyphs, width=(text_width + 7) // 8 * 8)
    height = 16 * scale
    left = (width - text_width * scale) // 2
    pixels = [[0] * width for _ in range(height)]
    for y in range(height):
        for x in range(text_width * scale):
            sx, sy = x // scale, y // scale
            tile = rendered[sx // 8 * 2 + sy // 8]
            if tile[8 + sy % 8] & (0x80 >> (sx % 8)):
                pixels[y][left + x] = 1 if scale == 3 else 2
    if scale == 3:
        outlined = [row[:] for row in pixels]
        for y in range(height):
            for x in range(width):
                if pixels[y][x]:
                    continue
                if any(
                    pixels[ny][nx]
                    for ny in range(max(0, y - 1), min(height, y + 2))
                    for nx in range(max(0, x - 1), min(width, x + 2))
                ):
                    outlined[y][x] = 2
        pixels = outlined
    return [
        bytes(
            sum(((pixels[row * 8 + y][col * 8 + x] >> plane) & 1) << (7 - x) for x in range(8))
            for plane in range(2) for y in range(8)
        )
        for row in range(height // 8) for col in range(width // 8)
    ]


def title_packet(
    source: bytes, texts: list[str], *, glyphs: dict[str, tuple[bytes, int]] | None = None
) -> tuple[bytes, dict[str, object]]:
    prefabs = extract_title_prefabs(source)
    if len(texts) != 3:
        raise ValueError("title packet requires the logo and both menu translations")
    tiles = {bytes(16): 0}
    uploads = bytearray()

    def tile_id(bitmap: bytes) -> int:
        if bitmap not in tiles:
            slot = TITLE_SLOTS.start + len(tiles) - 1
            if slot not in TITLE_SLOTS:
                raise ValueError("title font exceeds its picture-safe tile budget")
            tiles[bitmap] = slot
            uploads.append(slot)
            uploads.extend(bitmap)
        return tiles[bitmap]

    logo = [tile_id(tile) for tile in title_field_tiles(texts[0], width=144, scale=3, glyphs=glyphs)]
    menus = [[tile_id(tile) for tile in title_field_tiles(text, width=64, glyphs=glyphs)] for text in texts[1:]]
    replacements = []
    for prefab in prefabs[:4]:
        for record in prefab["records"]:
            address = record["ppu_address"]
            data = bytearray(record["data"])
            for index in range(len(data)):
                position = address + index
                if position < 0x23C0:
                    row, col = divmod(position - 0x2000, 32)
                    data[index] = logo[(row - 6) * 18 + col - 7] if 6 <= row < 12 and 7 <= col < 25 else 0
                else:
                    attribute_row, attribute_col = divmod(position - 0x23C0, 8)
                    for quadrant in range(4):
                        row = attribute_row * 4 + quadrant // 2 * 2
                        col = attribute_col * 4 + quadrant % 2 * 2
                        if 6 <= row < 12 and col < 25 and col + 2 > 7:
                            data[index] &= ~(3 << (quadrant * 2))
            replacements.append({"file_offset": record["file_offset"] + 3, "data": bytes(data).hex()})
    for record in prefabs[4]["records"][:2]:
        index = TITLE_MENU_ADDRESSES.index(record["ppu_address"])
        if len(record["data"]) != 8:
            raise ValueError("unexpected native title-menu width")
        replacements.append({"file_offset": record["file_offset"] + 3, "data": bytes(menus[index][:8]).hex()})
    # Native dakuten-only clears leave the full upper halves of Chinese captions behind.
    table = bytearray()
    for record in prefabs[7]["records"]:
        address, data = record["ppu_address"], record["data"]
        if any(data):
            raise ValueError("native title caption-clear prefab contains nonblank tiles")
        if address == 0x224A:
            address, data = 0x2249, bytes(3) + bytes(menus[1][:8]) + bytes(4)
        elif address == 0x2269:
            data = bytes(3) + bytes(menus[1][8:]) + bytes(4)
        elif address == 0x228B:
            address, data = 0x2289, bytes(15)
        elif address == 0x2293:
            continue
        table.extend((len(data), address & 255, address >> 8))
        table.extend(data)
    address = TITLE_MENU_ADDRESSES[0] + 32
    table.extend((8, address & 255, address >> 8, *menus[0][8:]))
    table.append(0)
    if len(table) > TITLE_TABLE_BYTES:
        raise ValueError("title prefab exceeds its shared WRAM allocation")
    packet = bytes(table.ljust(TITLE_TABLE_BYTES, b"\x00") + bytes((len(tiles) - 1,)) + uploads)
    return packet, {
        "texts": texts, "font_tiles": len(tiles) - 1, "packet_bytes": len(packet),
        "table_bytes": len(table), "replacements": replacements,
        "logo_rectangle": [40, 40, 223, 103],
        "menu_rectangles": [[96, 128, 159, 143], [96, 144, 159, 159]],
    }


def title_font_page(source: bytes, packet: bytes, *, inverted: bool = False) -> bytes:
    if (
        len(packet) < TITLE_TABLE_BYTES + 1
        or not 1 <= packet[TITLE_TABLE_BYTES] <= len(TITLE_SLOTS)
        or len(packet) != TITLE_TABLE_BYTES + 1 + packet[TITLE_TABLE_BYTES] * 17
    ):
        raise ValueError("invalid title font packet")
    font = bytearray(source[0x3F010:0x40010])
    if len(font) != 4096:
        raise ValueError("truncated original title font")
    for index in range(packet[TITLE_TABLE_BYTES]):
        offset = TITLE_TABLE_BYTES + 1 + index * 17
        slot = packet[offset]
        if slot != TITLE_SLOTS.start + index:
            raise ValueError("title font tile is outside its ordered allocation")
        data = packet[offset + 1:offset + 17]
        font[slot * 16:slot * 16 + 16] = bytes(value ^ 255 for value in data) if inverted else data
    return bytes(font)


def title_nametable(source: bytes, packet: bytes, metadata: dict[str, object]) -> bytes:
    prefabs = extract_title_prefabs(source)
    replacements = {
        entry["file_offset"]: bytes.fromhex(entry["data"]) for entry in metadata["replacements"]
    }
    nametable = bytearray(1024)
    for prefab in prefabs:
        for record in prefab["records"]:
            address = record["ppu_address"]
            if address < 0x2400:
                data = replacements.get(record["file_offset"] + 3, record["data"])
                nametable[address - 0x2000:address - 0x2000 + len(data)] = data
    position = 0
    while packet[position]:
        length = packet[position]
        address = int.from_bytes(packet[position + 1:position + 3], "little")
        if address < 0x2400:
            nametable[address - 0x2000:address - 0x2000 + length] = packet[position + 3:position + 3 + length]
        position += 3 + length
    return bytes(nametable)


def install_title_text(source: bytes, target: bytearray, ends: dict[int, int]) -> dict[str, object]:
    packet, metadata = title_packet(source, title_translations())
    title_font_page(source, packet)
    candidates = [bank for bank, end in ends.items() if end + len(packet) <= 0xFFC0]
    if not candidates:
        raise ValueError("title font packet exceeds the added PRG capacity")
    bank = min(candidates, key=lambda value: 0xFFC0 - ends[value])
    address = ends[bank]
    offset = 16 + bank * 0x4000 + address - 0xC000
    target[offset:offset + len(packet)] = packet
    ends[bank] += len(packet)
    if target[TITLE_DESCRIPTOR_OFFSET:TITLE_DESCRIPTOR_OFFSET + 3] != b"\xEA" * 3:
        raise ValueError("title descriptor overlaps occupied boot-copy bytes")
    target[TITLE_DESCRIPTOR_OFFSET:TITLE_DESCRIPTOR_OFFSET + 3] = bytes((bank, address & 255, address >> 8))
    for replacement in metadata["replacements"]:
        offset = replacement["file_offset"]
        data = bytes.fromhex(replacement["data"])
        target[offset:offset + len(data)] = data
    if source[0x5536:0x5538] != bytes.fromhex("96 D6"):
        raise ValueError("unexpected title caption-clear prefab pointer")
    target[0x5536:0x5538] = bytes.fromhex("00 6E")
    return metadata | {
        "bank": bank, "address": address, "cache_flag": 0x6F1B,
        "cache_value": 6, "font_page": 31, "descriptor_address": 0x6DEF,
        "table_address": 0x6E00, "native_prefabs": 11,
    }


def title_rendering_control(source: bytes, target: bytes) -> bytes:
    packet, _ = title_packet(source, title_translations())
    descriptor = target[TITLE_DESCRIPTOR_OFFSET:TITLE_DESCRIPTOR_OFFSET + 3]
    bank, address = descriptor[0], int.from_bytes(descriptor[1:], "little")
    if not 8 <= bank < 16 or not 0xC000 <= address <= 0xFFC0 - len(packet):
        raise ValueError("title rendering-control descriptor is outside added PRG")
    offset = 16 + bank * 0x4000 + address - 0xC000
    if target[offset:offset + len(packet)] != packet:
        raise ValueError("title rendering-control source is not the current packet")
    control = bytearray(target)
    for index in range(packet[TITLE_TABLE_BYTES]):
        first = offset + TITLE_TABLE_BYTES + 2 + index * 17
        for byte in range(16):
            control[first + byte] ^= 255
    return bytes(control)


TITLE_CREDIT_SLOTS = range(0x02, 0x20)  # 30 CHR-31 tiles completely unused by all 11 original title prefabs
TITLE_CREDIT_PPU_ADDR = 0x2337  # Row 25, Col 23..31 (same baseline as © TECMO 1988, Palette 0 = white + light blue)
TITLE_VERSION_CREDITS = {
    "zh_hk": "de9港式漢化2026",
    "zh_tw": "de9繁中漢化2026",
}


def _load_bdf_8x8(archive: ZipFile, bdf_name: str, wanted_chars: set[str]) -> dict[str, tuple[list[int], list[str]]]:
    wmap = {ord(c): c for c in wanted_chars}
    out: dict[str, tuple[list[int], list[str]]] = {}
    with archive.open(bdf_name) as stream:
        for raw in stream:
            if not raw.startswith(b"ENCODING "):
                continue
            code = int(raw.split()[1])
            ch = wmap.get(code)
            if ch is None:
                continue
            metrics: list[int] = []
            rows_hex: list[str] = []
            in_bmp = False
            for line in stream:
                line = line.rstrip()
                if line == b"ENDCHAR":
                    break
                if in_bmp:
                    rows_hex.append(line.decode("ascii"))
                elif line.startswith(b"BBX "):
                    metrics = [int(v) for v in line.split()[1:]]
                elif line == b"BITMAP":
                    in_bmp = True
            if len(metrics) == 4:
                out[ch] = (metrics, rows_hex)
    return out


def render_title_credit_tiles(
    credit_text: str, fusion_8_zip: Path, *, bdf_variant: str = "zh_hk", width_tiles: int = 9
) -> list[bytes]:
    """Render an 8px-tall title credit in exact 1988 NES color style (white fg=2, blue 1px down-right shadow=1)."""
    wanted = set(credit_text)
    bdf_name = f"fusion-pixel-8px-monospaced-{bdf_variant}.bdf"
    with ZipFile(fusion_8_zip) as zf:
        gmap = _load_bdf_8x8(zf, bdf_name, wanted)
    missing = wanted - set(gmap)
    if missing:
        raise ValueError(f"Missing 8px title credit glyphs in {bdf_name}: {sorted(missing)}")

    width = width_tiles * 8
    fg = [[0] * width for _ in range(8)]
    is_cjk = [[False] * width for _ in range(8)]
    x = 0
    prev_cjk: bool | None = None
    for ch in credit_text:
        cjk = ord(ch) >= 128
        if prev_cjk is not None and cjk != prev_cjk:
            x += 1  # 1px breathing room between ASCII & CJK
        prev_cjk = cjk
        (w, h, xoff, yoff), rows_hex = gmap[ch]
        top = 0 if cjk else (7 - (h + yoff))
        adv = 8 if cjk else 5
        row_bytes = (w + 7) // 8
        for ry, hx in enumerate(rows_hex):
            yy = top + ry
            if not 0 <= yy < 7:
                continue
            packed = int(hx, 16) >> (row_bytes * 8 - w)
            for rx in range(w):
                if packed & (1 << (w - 1 - rx)):
                    xx = x + xoff + rx
                    if 0 <= xx < width:
                        fg[yy][xx] = 1
                        is_cjk[yy][xx] = cjk
        x += adv

    used_w = min(width, x + 1)
    shift_x = max(0, (width - used_w) // 2)  # center inside cols 23..31 (~1px margin on right edge)
    px = [[0] * width for _ in range(8)]
    cjk_s = [[False] * width for _ in range(8)]
    for y in range(8):
        for cx in range(width):
            if cx - shift_x >= 0 and fg[y][cx - shift_x]:
                px[y][cx] = 2  # white foreground (color 2, matches 1988)
                cjk_s[y][cx] = is_cjk[y][cx - shift_x]

    # Exact 1988 1px down-right light blue shadow (color 1), skipping tight inner white traps inside 7x7 CJK
    for y in range(1, 8):
        for cx in range(1, width):
            if px[y][cx] != 0 or px[y - 1][cx - 1] != 2:
                continue
            if not cjk_s[y - 1][cx - 1]:
                px[y][cx] = 1
            else:
                w_r = cx + 1 < width and px[y][cx + 1] == 2
                w_d = y + 1 < 8 and px[y + 1][cx] == 2
                if not (w_r and w_d):
                    px[y][cx] = 1

    return [
        bytes(
            sum(((px[y][col * 8 + bx] >> plane) & 1) << (7 - bx) for bx in range(8))
            for plane in range(2)
            for y in range(8)
        )
        for col in range(width_tiles)
    ]


def title_credit_packet(
    source: bytes,
    credit_text: str,
    fusion_8_zip: Path,
    *,
    bdf_variant: str = "zh_hk",
    width_tiles: int = 9,
) -> tuple[bytes, dict[str, object]]:
    """Build a minimal CHR-31 title packet keeping the ORIGINAL JP title 100% untouched
    while adding an 8px 1988-style version credit at bottom-right (row 25, col 23..31).
    """
    prefabs = extract_title_prefabs(source)
    tile_bitmaps = render_title_credit_tiles(credit_text, fusion_8_zip, bdf_variant=bdf_variant, width_tiles=width_tiles)
    slots = list(TITLE_CREDIT_SLOTS[:width_tiles])
    uploads = bytearray()
    for slot, bmp in zip(slots, tile_bitmaps):
        uploads.append(slot)
        uploads.extend(bmp)

    # Keep ALL original Prefab 7 caption-clear records intact, then append our 9-tile credit record at $2337!
    table = bytearray()
    for record in prefabs[7]["records"]:
        addr, data = record["ppu_address"], record["data"]
        table.extend((len(data), addr & 0xFF, addr >> 8))
        table.extend(data)
    table.extend((len(slots), TITLE_CREDIT_PPU_ADDR & 0xFF, TITLE_CREDIT_PPU_ADDR >> 8))
    table.extend(slots)
    table.append(0)
    if len(table) > TITLE_TABLE_BYTES:
        raise ValueError("title credit prefab exceeds 128-byte WRAM allocation")

    packet = bytes(table.ljust(TITLE_TABLE_BYTES, b"\x00") + bytes((len(slots),)) + uploads)
    return packet, {
        "credit_text": credit_text,
        "bdf_variant": bdf_variant,
        "ppu_address": TITLE_CREDIT_PPU_ADDR,
        "slots": slots,
        "packet_bytes": len(packet),
        "table_bytes": len(table),
    }
