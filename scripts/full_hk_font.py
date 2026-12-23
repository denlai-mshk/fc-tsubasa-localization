import gzip
import json
import re
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "text" / "raw"
ZH_OLD = ROOT / "text" / "zh_hk"
ZH_FULL = ROOT / "text" / "zh_hk_full"
BUILD = ROOT / "build"

CTRL_RE = re.compile(r"\[CTRL:([0-9A-F]{2})(?::([0-9A-F]+))?\]")

FUSION_BDF_ORDER_BY_LANG = {
    "zh_hk": (
        "fusion-pixel-12px-monospaced-zh_hk.bdf",
        "fusion-pixel-12px-monospaced-zh_hant.bdf",
        "fusion-pixel-12px-monospaced-zh_tw.bdf",
        "fusion-pixel-12px-monospaced-ja.bdf",
        "fusion-pixel-12px-monospaced-latin.bdf",
    ),
    "zh_tw": (
        "fusion-pixel-12px-monospaced-zh_tw.bdf",
        "fusion-pixel-12px-monospaced-zh_hant.bdf",
        "fusion-pixel-12px-monospaced-zh_hk.bdf",
        "fusion-pixel-12px-monospaced-ja.bdf",
        "fusion-pixel-12px-monospaced-latin.bdf",
    ),
}
FUSION_BDF_ORDER = FUSION_BDF_ORDER_BY_LANG["zh_hk"]

ARK_BDF_ORDER = (
    "ark-pixel-12px-monospaced-zh_hk.bdf",
    "ark-pixel-12px-monospaced-zh_hant.bdf",
    "ark-pixel-12px-monospaced-zh_tw.bdf",
    "ark-pixel-12px-monospaced-ja.bdf",
    "ark-pixel-12px-monospaced-latin.bdf",
)


def bdf_order_for(archive: ZipFile, lang: str = "zh_hk") -> tuple[str, ...]:
    names = set(archive.namelist())
    preferred = FUSION_BDF_ORDER_BY_LANG.get(lang, FUSION_BDF_ORDER)
    fusion = tuple(n for n in preferred if n in names)
    if fusion:
        return fusion
    return tuple(n for n in ARK_BDF_ORDER if n in names)


def catalog_sources_for(zh_old: Path = ZH_OLD, zh_full: Path = ZH_FULL) -> tuple[tuple[str, Path], ...]:
    return (
        ("name_catalog", zh_full / "name_catalog.json"),
        ("match_shots", zh_full / "match_shots.json"),
        ("bank5_misc", zh_full / "bank5_misc.json"),
        ("bank4_credits", zh_full / "bank4_credits.json"),
        ("bank4_ending", zh_full / "bank4_ending.json"),
        ("bank5_dialogue", zh_full / "bank5_dialogue.json"),
        ("bank6_extra", zh_full / "bank6_extra.json"),
        ("bank7_commentary", zh_full / "bank7_commentary.json"),
        ("indexed_messages", zh_old / "indexed_messages.json"),
        ("meeting_dialogue", zh_old / "meeting_dialogue.json"),
        ("meeting_menu", zh_old / "meeting_menu.json"),
        ("match_prompts", zh_old / "match_prompts.json"),
        ("lineup_labels", zh_old / "lineup_labels.json"),
        ("opening_dialogue", zh_old / "opening_dialogue.json"),
    )


FULL_CATALOG_SOURCES = catalog_sources_for(ZH_OLD, ZH_FULL)


def strip_controls(text: str) -> str:
    return CTRL_RE.sub("", text)


SRAM_MENU_STRINGS: tuple[str, ...] = (
    "選擇存檔",
    "讀取存檔",
    "檔案",
    "空檔",
    "第",
    "戰",
    "查看日文密碼",
    "手動輸入密碼",
    "返回",
    "返回標題",
    "已存檔！",
    "無存檔！",
    "A確認 B返回",
)


def collect_char_frequencies(zh_old: Path = ZH_OLD, zh_full: Path = ZH_FULL) -> Counter[str]:
    freq: Counter[str] = Counter()
    for _, path in catalog_sources_for(zh_old, zh_full):
        for entry in json.loads(path.read_text(encoding="utf-8")):
            for ch in strip_controls(entry["zh_hk"]):
                freq[ch] += 1
    for txt_name in ("opening_caption.txt", "match_menu.txt", "story_team.txt"):
        p = zh_old / txt_name
        if p.exists():
            text = p.read_text(encoding="utf-8").replace("\n", "").replace("\r", "")
            for ch in text:
                freq[ch] += 1
    for s in SRAM_MENU_STRINGS:
        for ch in s:
            freq[ch] += 1
    return freq


def load_bdf_12x12(archive: ZipFile, bdf_name: str, wanted_chars: set[str]) -> dict[str, list[int]]:
    """Extract 12x12 bitmaps (12 integers, each 12-bit MSB-first: bit 11 = x=0, bit 0 = x=11)."""
    wanted = {ord(ch): ch for ch in wanted_chars}
    glyphs: dict[str, list[int]] = {}
    with archive.open(bdf_name) as stream:
        for raw in stream:
            if not raw.startswith(b"ENCODING "):
                continue
            code = int(raw.split()[1])
            ch = wanted.get(code)
            if ch is None:
                continue
            metrics: list[int] = []
            rows_hex: list[str] = []
            in_bitmap = False
            for line in stream:
                line = line.rstrip()
                if line == b"ENDCHAR":
                    break
                if in_bitmap:
                    rows_hex.append(line.decode("ascii"))
                elif line.startswith(b"BBX "):
                    metrics = [int(v) for v in line.split()[1:]]
                elif line == b"BITMAP":
                    in_bitmap = True
            if len(metrics) != 4:
                continue
            w, h, xoff, yoff = metrics
            # Ark Pixel 12px: ascent=10, descent=2 -> baseline at row 10
            # Center narrow ASCII glyphs (< 9px wide) horizontally inside 12px cell
            left = xoff if w >= 9 else max(0, (12 - w) // 2)
            top = 10 - (h + yoff)
            grid = [0] * 12
            row_bytes = (w + 7) // 8
            for ry, hx in enumerate(rows_hex):
                yy = top + ry
                if not 0 <= yy < 12:
                    continue
                packed = int(hx, 16) >> (row_bytes * 8 - w)
                # Shift packed (w bits) so MSB lands at bit (11 - left)
                shift = 12 - left - w
                if shift >= 0:
                    grid[yy] |= (packed << shift) & 0xFFF
                else:
                    grid[yy] |= (packed >> (-shift)) & 0xFFF
            glyphs[ch] = grid
    return glyphs


def load_unifont_12x12(hex_gz: Path, wanted_chars: set[str]) -> dict[str, list[int]]:
    """Fallback: cleanly sample 16x16 Unifont down to 12x12 preserving strokes."""
    glyphs: dict[str, list[int]] = {}
    if not wanted_chars:
        return glyphs
    wanted = {ord(ch): ch for ch in wanted_chars}
    with gzip.open(hex_gz, "rt", encoding="ascii") as stream:
        for line in stream:
            code_hex, bmp_hex = line.strip().split(":")
            ch = wanted.get(int(code_hex, 16))
            if ch is None:
                continue
            data = bytes.fromhex(bmp_hex)
            if len(data) == 16:
                src_w = 8
                src_rows = [b for b in data]
            else:
                src_w = 16
                src_rows = [int.from_bytes(data[i : i + 2], "big") for i in range(0, 32, 2)]
            img = Image.new("L", (src_w, 16), 0)
            for y, bits in enumerate(src_rows):
                for x in range(src_w):
                    if bits & (1 << (src_w - 1 - x)):
                        img.putpixel((x, y), 255)
            # Scale 16x16 Unifont to 11x11 (matching Ark Pixel 12px active glyph box) inside 12x12 cell
            target_w = 11 if src_w == 16 else 7
            resized = img.resize((target_w, 11), Image.Resampling.BOX)
            x_pad = 0 if src_w == 16 else (12 - target_w) // 2
            grid = [0] * 12
            for y in range(11):
                row_val = 0
                for x in range(target_w):
                    if resized.getpixel((x, y)) >= 96:
                        row_val |= 1 << (11 - (x + x_pad))
                grid[y] = row_val
            glyphs[ch] = grid
    return glyphs


def load_unified_12x12_glyphs(
    chars: set[str], ark_zip: Path, unifont_gz: Path, *, lang: str = "zh_hk"
) -> dict[str, tuple[bytes, int]]:
    """Return 100% uniform 12x12 glyphs in roster_font.text_tiles 64-byte quadrant format."""
    wanted = {ch for ch in chars if ch != " "}
    grids: dict[str, list[int]] = {}
    with ZipFile(ark_zip) as archive:
        for bdf_name in bdf_order_for(archive, lang=lang):
            missing = wanted - set(grids)
            if not missing:
                break
            grids.update(load_bdf_12x12(archive, bdf_name, missing))
    missing = wanted - set(grids)
    if missing:
        grids.update(load_unifont_12x12(unifont_gz, missing))
    still = wanted - set(grids)
    if still:
        raise ValueError(f"Missing unified 12x12 glyphs: {sorted(still)}")
    out: dict[str, tuple[bytes, int]] = {" ": (bytes(64), 1)}
    for ch, grid in grids.items():
        # Place 12x12 glyph centered inside 16x16 (x=2..13, y=2..13), advance=12
        buf = bytearray(64)
        for gy in range(12):
            row_bits = grid[gy]
            py = gy + 2
            for gx in range(12):
                if row_bits & (1 << (11 - gx)):
                    px = gx + 2
                    tile_idx = (py // 8) * 2 + (px // 8)
                    buf[tile_idx * 16 + (py % 8)] |= 1 << (7 - (px % 8))
        out[ch] = (bytes(buf), 12)
    return out


def pack_glyph_18(grid: list[int]) -> bytes:
    """Pack 12x12 glyph into 18 bytes:
    bytes 0..11: left 8 bits of rows 0..11 ((row >> 4) & 0xFF)
    bytes 12..17: right 4 bits of pairs (row 2k << 4) | (row 2k+1 & 0x0F)
    """
    out = bytearray(18)
    for r in range(12):
        out[r] = (grid[r] >> 4) & 0xFF
    for k in range(6):
        out[12 + k] = ((grid[2 * k] & 0x0F) << 4) | (grid[2 * k + 1] & 0x0F)
    return bytes(out)


def unpack_glyph_18(packed: bytes) -> list[int]:
    grid = []
    for k in range(6):
        r0 = (packed[2 * k] << 4) | (packed[12 + k] >> 4)
        r1 = (packed[2 * k + 1] << 4) | (packed[12 + k] & 0x0F)
        grid.extend((r0, r1))
    return grid


def collect_short_inplace_chars(zh_full: Path = ZH_FULL) -> list[str]:
    """Characters used in Bank 6/7 strings with orig_len < 3 (cannot $E0-redirect) must stay 1-byte!"""
    pinned: set[str] = set()
    for fname in ("bank6_extra.json", "bank7_commentary.json"):
        raw_p = RAW_DIR / fname
        zh_p = zh_full / fname
        if not raw_p.exists() or not zh_p.exists():
            continue
        zh_map = {e["id"]: e["zh_hk"] for e in json.loads(zh_p.read_text(encoding="utf-8"))}
        for e in json.loads(raw_p.read_text(encoding="utf-8")):
            if e.get("length", 99) < 3 and e["id"] in zh_map:
                for ch in strip_controls(zh_map[e["id"]]):
                    if ch != " " and ord(ch) >= 0x80:
                        pinned.add(ch)
    return sorted(pinned)


def build_full_font(
    ark_zip: Path,
    unifont_gz: Path,
    *,
    lang: str = "zh_hk",
    zh_old: Path = ZH_OLD,
    zh_full: Path = ZH_FULL,
) -> dict[str, object]:
    freq = collect_char_frequencies(zh_old, zh_full)
    # Reserve 1-byte codes:
    # 0x01 = space ' ' (glyph 0)
    # 0x02..0x0B = digits '0'..'9' (glyphs 1..10, fixed so Bank 5 $C21E ADC #$02 works natively!)
    # 0x0C..0xAF = remaining ASCII + pinned orig_len<3 chars + top frequent CJK (1 byte each!)
    # 0xB0..0xB7 + 0x01..0x80 = remaining chars (2 bytes each, never 0x00, never >= 0xE0)
    digits = list("0123456789")
    ascii_other = sorted(c for c in freq if ord(c) < 0x80 and c != " " and c not in digits)
    pinned_cjk = [c for c in collect_short_inplace_chars(zh_full) if c in freq]
    pinned_set = set(pinned_cjk)
    other_ordered = [c for c, _ in freq.most_common() if c != " " and ord(c) >= 0x80 and c not in pinned_set]
    fixed_1b = digits + ascii_other + pinned_cjk
    one_byte_pool = fixed_1b + other_ordered[: max(0, 174 - len(fixed_1b))]
    two_byte_pool = other_ordered[max(0, 174 - len(fixed_1b)) :]
    ordered = [" "] + one_byte_pool + two_byte_pool

    if len(ordered) > 175 + 8 * 128:
        raise ValueError(f"too many unique glyphs for 2-byte range: {len(ordered)}")

    # Load 12x12 bitmaps
    bitmaps: dict[str, list[int]] = {}
    sources: dict[str, str] = {}
    remaining = set(ordered)
    with ZipFile(ark_zip) as archive:
        for bdf_name in bdf_order_for(archive, lang=lang):
            if not remaining:
                break
            found = load_bdf_12x12(archive, bdf_name, remaining)
            for ch, grid in found.items():
                bitmaps[ch] = grid
                sources[ch] = bdf_name
            remaining -= found.keys()
    if remaining:
        fb = load_unifont_12x12(unifont_gz, remaining)
        for ch, grid in fb.items():
            bitmaps[ch] = grid
            sources[ch] = "unifont-17.0.03"
        remaining -= fb.keys()
    if remaining:
        raise ValueError(f"missing glyphs: {sorted(remaining)}")

    # Pack all glyphs (18 bytes each) and verify lossless roundtrip
    font_bin = bytearray()
    char_to_id: dict[str, int] = {}
    char_to_hex: dict[str, str] = {}
    for gid, ch in enumerate(ordered):
        grid = bitmaps[ch]
        packed = pack_glyph_18(grid)
        if unpack_glyph_18(packed) != grid:
            raise ValueError(f"glyph {gid} ({ch}) pack/unpack mismatch")
        font_bin.extend(packed)
        char_to_id[ch] = gid
        if gid < 175:
            char_to_hex[ch] = f"{gid + 1:02X}"
        else:
            rem = gid - 175
            hi = 0xB0 + (rem >> 7)
            lo = 0x01 + (rem & 0x7F)
            char_to_hex[ch] = f"{hi:02X}{lo:02X}"

    # Render preview PNG (32 cols x 14px stride)
    cols = 32
    rows = (len(ordered) + cols - 1) // cols
    preview = Image.new("1", (cols * 14, rows * 14), 0)
    for gid, ch in enumerate(ordered):
        gx = (gid % cols) * 14 + 1
        gy = (gid // cols) * 14 + 1
        grid = bitmaps[ch]
        for y in range(12):
            for x in range(12):
                if grid[y] & (1 << (11 - x)):
                    preview.putpixel((gx + x, gy + y), 1)
    BUILD.mkdir(exist_ok=True)
    prefix = "full_hk" if lang == "zh_hk" else "full_tw"
    (BUILD / f"{prefix}_font.bin").write_bytes(font_bin)
    preview.resize((preview.width * 2, preview.height * 2), Image.Resampling.NEAREST).save(
        BUILD / f"{prefix}_font_preview.png"
    )
    src_counts = Counter(sources.values())
    codec = {
        "lang": lang,
        "glyph_count": len(ordered),
        "font_bytes": len(font_bin),
        "bytes_per_glyph": 18,
        "one_byte_limit": 175,
        "sources": dict(src_counts),
        "ordered": ordered,
        "char_to_id": char_to_id,
        "char_to_hex": char_to_hex,
    }
    (BUILD / f"{prefix}_codec.json").write_text(
        json.dumps(codec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Built {prefix}_font.bin: {len(ordered)} glyphs, {len(font_bin)} bytes, sources={dict(src_counts)}")
    return codec


def encode_zh_string(text: str, char_to_hex: dict[str, str]) -> bytes:
    out = bytearray()
    pos = 0
    for m in CTRL_RE.finditer(text):
        for ch in text[pos : m.start()]:
            out.extend(bytes.fromhex(char_to_hex[ch]))
        op = int(m.group(1), 16)
        out.append(op)
        if m.group(2):
            out.extend(bytes.fromhex(m.group(2)))
        pos = m.end()
    for ch in text[pos:]:
        out.extend(bytes.fromhex(char_to_hex[ch]))
    return bytes(out)


# Match scoreboard special teams:
# - 12 three-char teams rendered with Fusion Pixel 10px Monospaced zh_hk (3 x 10px = 30px in 4 tiles = 32px)
# - 1 four-char team ($48 Malaysia -> 大馬) rendered with Fusion Pixel 12px Monospaced zh_hk (2 x 12px = 24px)
SCOREBOARD_3CHAR_TEAMS: tuple[tuple[int, str], ...] = (
    (0x3D, "南宇和"),
    (0x40, "明和東"),
    (0x41, "比良戶"),
    (0x42, "富良野"),
    (0x44, "阿根廷"),
    (0x45, "烏拉圭"),
    (0x46, "意大利"),
    (0x47, "英格蘭"),
    (0x49, "比利時"),
    (0x4A, "加拿大"),
    (0x4B, "葡萄牙"),
    (0x4C, "西班牙"),
)
SCOREBOARD_ABBREV_TEAMS: tuple[tuple[int, str], ...] = (
    (0x48, "大馬"),
)


def load_bdf_10x10(archive: ZipFile, bdf_name: str, wanted_chars: set[str]) -> dict[str, list[int]]:
    """Extract 10x10 bitmaps (10 ints, each 10-bit MSB-first: bit 9 = x=0, bit 0 = x=9)."""
    wanted = {ord(ch): ch for ch in wanted_chars}
    glyphs: dict[str, list[int]] = {}
    with archive.open(bdf_name) as stream:
        for raw in stream:
            if not raw.startswith(b"ENCODING "):
                continue
            code = int(raw.split()[1])
            ch = wanted.get(code)
            if ch is None:
                continue
            metrics: list[int] = []
            rows_hex: list[str] = []
            in_bitmap = False
            for line in stream:
                line = line.rstrip()
                if line == b"ENDCHAR":
                    break
                if in_bitmap:
                    rows_hex.append(line.decode("ascii"))
                elif line.startswith(b"BBX "):
                    metrics = [int(v) for v in line.split()[1:]]
                elif line == b"BITMAP":
                    in_bitmap = True
            if len(metrics) != 4:
                continue
            w, h, xoff, yoff = metrics
            # Fusion Pixel 10px: FONT_ASCENT 9, FONT_DESCENT 1
            top = 9 - (h + yoff)
            grid = [0] * 10
            row_bytes = (w + 7) // 8
            for ry, hx in enumerate(rows_hex):
                yy = top + ry
                if not 0 <= yy < 10:
                    continue
                packed = int(hx, 16) >> (row_bytes * 8 - w)
                shift = 10 - xoff - w
                if shift >= 0:
                    grid[yy] |= (packed << shift) & 0x3FF
                else:
                    grid[yy] |= (packed >> (-shift)) & 0x3FF
            glyphs[ch] = grid
    return glyphs


def render_scoreboard_special_teams(
    fusion_10_zip: Path,
    fusion_12_zip: Path,
    *,
    lang: str = "zh_hk",
    name_catalog_path: Path | None = None,
) -> list[tuple[int, bytes]]:
    """Pre-render the 13 special scoreboard teams into 64-byte (4 cols x 16 rows) plane-1 bitmaps.
    Layout per team (64 bytes): col0_top[8], col0_bot[8], col1_top[8], col1_bot[8], col2_top[8], col2_bot[8], col3_top[8], col3_bot[8].
    """
    teams_3 = SCOREBOARD_3CHAR_TEAMS
    if name_catalog_path is not None and name_catalog_path.exists():
        cat = {e["id"]: e["zh_hk"] for e in json.loads(name_catalog_path.read_text(encoding="utf-8"))}
        teams_3 = tuple((tid, cat.get(f"name_{tid:02X}", default_txt)) for tid, default_txt in SCOREBOARD_3CHAR_TEAMS)

    bdf_10 = f"fusion-pixel-10px-monospaced-{lang}.bdf"
    bdf_12 = f"fusion-pixel-12px-monospaced-{lang}.bdf"
    chars_10 = {ch for _, txt in teams_3 for ch in txt}
    chars_12 = {ch for _, txt in SCOREBOARD_ABBREV_TEAMS for ch in txt}
    with ZipFile(fusion_10_zip) as z10:
        g10 = load_bdf_10x10(z10, bdf_10, chars_10)
    missing_10 = chars_10 - set(g10)
    if missing_10:
        raise ValueError(f"Missing 10px scoreboard glyphs in {bdf_10}: {sorted(missing_10)}")
    with ZipFile(fusion_12_zip) as z12:
        g12 = load_bdf_12x12(z12, bdf_12, chars_12)
    missing_12 = chars_12 - set(g12)
    if missing_12:
        raise ValueError(f"Missing 12px scoreboard glyphs in {bdf_12}: {sorted(missing_12)}")

    def pack_canvas(rows_32: list[int]) -> bytes:
        # 4 columns x 16 rows (top 8 + bot 8) -> 64 bytes
        out = bytearray(64)
        for col in range(4):
            shift = (3 - col) * 8
            for y in range(16):
                out[col * 16 + y] = (rows_32[y] >> shift) & 0xFF
        return bytes(out)

    results: list[tuple[int, bytes]] = []
    for tid, txt in teams_3:
        rows_32 = [0] * 16
        for ci, ch in enumerate(txt):
            grid = g10[ch]
            x_off = ci * 10
            for gy in range(10):
                # Vertically align 10px chars at y=5..14 (matching 12px shifted-down baseline & score digit '0')
                bits = grid[gy]
                if bits:
                    rows_32[5 + gy] |= bits << (32 - x_off - 10)
        results.append((tid, pack_canvas(rows_32)))

    for tid, txt in SCOREBOARD_ABBREV_TEAMS:
        rows_32 = [0] * 16
        for ci, ch in enumerate(txt):
            grid = g12[ch]
            x_off = ci * 12
            for gy in range(12):
                # Identical 2px-shifted 12px alignment (y=4..15) as dynamic 2-char scoreboard teams
                bits = grid[gy]
                if bits:
                    rows_32[4 + gy] |= bits << (32 - x_off - 12)
        results.append((tid, pack_canvas(rows_32)))

    results.sort(key=lambda item: item[0])
    return results


if __name__ == "__main__":
    fusion = BUILD / "fusion-pixel-font-12px-monospaced-bdf-v2026.11.10.zip"
    font_zip = fusion if fusion.exists() else BUILD / "ark-pixel-font-12px-monospaced-bdf-v2026.11.10.zip"
    build_full_font(
        font_zip,
        BUILD / "unifont-17.0.03.hex.gz",
    )
