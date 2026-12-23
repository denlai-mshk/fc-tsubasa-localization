import argparse
import csv
import gzip
import json
from pathlib import Path
from typing import TypedDict
from zipfile import BadZipFile, ZipFile

from PIL import Image

from text_controls import visible_text


ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"
ARK_BDF = "ark-pixel-12px-monospaced-zh_hk.bdf"
CELL_SIZE = 16
TILE_SIZE = 8
GLYPH_BYTES = 64


class NameEntry(TypedDict):
    fc_kana_display: str
    fc_kana_alt: list[str]
    jp_full_kana: str
    zh_hk_full: str
    zh_hk_short: str
    team_or_role: str
    category: str
    hk_status: str
    rom_verify_note: str


def load_names(path: Path) -> list[NameEntry]:
    fields = set(NameEntry.__annotations__)
    names: list[NameEntry] = []
    seen: set[str] = set()
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        columns = reader.fieldnames
        if columns is None or set(columns) != fields or len(columns) != len(fields):
            raise ValueError(f"{path}: unexpected glossary columns")
        for row in reader:
            if None in row or any(row[key] is None for key in fields):
                raise ValueError(f"{path}:{reader.line_num}: malformed glossary row")
            category, status = row["category"], row["hk_status"]
            if category not in ("player_jp", "player_intl", "staff") or status not in ("confirmed", "review"):
                raise ValueError(f"{path}:{reader.line_num}: invalid category or status")
            key = row["fc_kana_display"]
            if not key or key in seen or not row["zh_hk_full"] or not row["zh_hk_short"]:
                raise ValueError(f"{path}:{reader.line_num}: missing name or duplicate display key")
            seen.add(key)
            names.append(
                {
                    "fc_kana_display": key,
                    "fc_kana_alt": [alias for alias in row["fc_kana_alt"].split("|") if alias],
                    "jp_full_kana": row["jp_full_kana"],
                    "zh_hk_full": row["zh_hk_full"],
                    "zh_hk_short": row["zh_hk_short"],
                    "team_or_role": row["team_or_role"],
                    "category": category,
                    "hk_status": status,
                    "rom_verify_note": row["rom_verify_note"],
                }
            )
    if not names:
        raise ValueError(f"{path}: no name entries")
    return names


def glyph_set(names: list[NameEntry], text_dir: Path) -> set[str]:
    characters: set[str] = set()
    for entry in names:
        if entry["hk_status"] == "confirmed":
            characters.update(entry["zh_hk_full"])
            characters.update(entry["zh_hk_short"])
    for path in sorted(text_dir.rglob("*.txt")):
        characters.update(visible_text(path.read_text(encoding="utf-8-sig")).replace("\n", ""))
    for path in sorted(text_dir.rglob("*.json")):
        entries = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(entries, list):
            raise ValueError(f"{path}: expected a list of translated text entries")
        for entry in entries:
            if not isinstance(entry, dict) or not isinstance(entry.get("zh_hk"), str):
                raise ValueError(f"{path}: each translation must contain a zh_hk string")
            characters.update(visible_text(entry["zh_hk"]).replace("\n", ""))
    if not characters or any(not char.isprintable() for char in characters):
        raise ValueError("glyph set is empty or contains non-printable characters")
    return characters


def bdf_bitmap(metrics: list[int], rows: list[str]) -> tuple[int, ...]:
    width, height, x, y = metrics
    left = 2 + x
    top = 12 - (height + y)  # 2px padding plus the Ark Pixel 10px ascent.
    if (
        width < 0 or height < 0 or left < 0 or top < 0
        or left + width > CELL_SIZE or top + height > CELL_SIZE or len(rows) != height
    ):
        raise ValueError(f"BDF bounding box {metrics} does not fit the 16x16 cell")

    bitmap = [0] * CELL_SIZE
    row_bytes = (width + 7) // 8
    for yy, row in enumerate(rows, top):
        packed = bytes.fromhex(row)
        if len(packed) != row_bytes:
            raise ValueError("BDF row does not match the glyph width")
        pixels = int.from_bytes(packed, "big") >> (row_bytes * 8 - width)
        bitmap[yy] = pixels << (CELL_SIZE - left - width)
    return tuple(bitmap)


def ark_glyphs(path: Path, characters: set[str]) -> dict[str, tuple[int, ...]]:
    wanted = {ord(char): char for char in characters}
    glyphs: dict[str, tuple[int, ...]] = {}
    with ZipFile(path) as archive, archive.open(ARK_BDF) as stream:
        for raw in stream:
            if not raw.startswith(b"ENCODING "):
                continue
            char = wanted.get(int(raw.split()[1]))
            if char is None:
                continue
            metrics: list[int] = []
            rows: list[str] = []
            bitmap = False
            ended = False
            for line in stream:
                line = line.rstrip()
                if line == b"ENDCHAR":
                    ended = True
                    break
                if bitmap:
                    rows.append(line.decode("ascii"))
                elif line.startswith(b"BBX "):
                    metrics = [int(value) for value in line.split()[1:]]
                elif line == b"BITMAP":
                    bitmap = True
            if not ended or not bitmap or len(metrics) != 4 or char in glyphs:
                raise ValueError(f"invalid or duplicate BDF glyph U+{ord(char):04X}")
            glyphs[char] = bdf_bitmap(metrics, rows)
    return glyphs


def unifont_glyphs(path: Path, characters: set[str]) -> dict[str, tuple[int, ...]]:
    wanted = {ord(char): char for char in characters}
    glyphs: dict[str, tuple[int, ...]] = {}
    with gzip.open(path, "rt", encoding="ascii") as stream:
        for line in stream:
            code, bitmap = line.strip().split(":")
            char = wanted.get(int(code, 16))
            if char is None:
                continue
            data = bytes.fromhex(bitmap)
            if len(data) == 16:
                rows = tuple(value << 4 for value in data)
            elif len(data) == 32:
                rows = tuple(int.from_bytes(data[i : i + 2], "big") for i in range(0, 32, 2))
            else:
                raise ValueError(f"invalid Unifont glyph U+{ord(char):04X}")
            glyphs[char] = rows
    return glyphs


def encode_tiles(bitmap: tuple[int, ...]) -> bytes:
    tiles = bytearray()
    for y in (0, TILE_SIZE):
        for shift in (TILE_SIZE, 0):
            tiles.extend((row >> shift) & 0xFF for row in bitmap[y : y + TILE_SIZE])
            tiles.extend(bytes(TILE_SIZE))
    return bytes(tiles)


def build_font(ark: Path, unifont: Path) -> None:
    names = load_names(ROOT / "ct1_fc_glossary_hk.csv")
    players = [entry for entry in names if entry["category"] != "staff"]
    characters = glyph_set(names, ROOT / "text" / "zh_hk")
    hk = ark_glyphs(ark, characters)
    fallback = unifont_glyphs(unifont, characters - hk.keys())
    bitmaps = hk | fallback
    missing = characters - {char for char, rows in bitmaps.items() if any(rows) or char.isspace()}
    if missing:
        details = ", ".join(f"U+{ord(char):04X} {char}" for char in sorted(missing))
        raise ValueError(f"missing or blank glyphs: {details}")

    columns = 16
    stride = CELL_SIZE + 2
    preview = Image.new("1", (columns * stride, ((len(characters) + columns - 1) // columns) * stride))
    tile_data = bytearray()
    glyphs: list[dict[str, int | str]] = []
    for index, char in enumerate(sorted(characters)):
        bitmap = bitmaps[char]
        tile_data.extend(encode_tiles(bitmap))
        glyphs.append(
            {
                "char": char,
                "codepoint": f"U+{ord(char):04X}",
                "byte_offset": index * GLYPH_BYTES,
                "source": "Ark Pixel zh-HK" if char in hk else "GNU Unifont",
            }
        )
        x, y = (index % columns) * stride, (index // columns) * stride
        for row, bits in enumerate(bitmap):
            for column in range(CELL_SIZE):
                if bits & (1 << (CELL_SIZE - 1 - column)):
                    preview.putpixel((x + column, y + row), 1)

    BUILD.mkdir(exist_ok=True)
    (BUILD / "player_names.json").write_text(
        json.dumps(players, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (BUILD / "zh_hk.chr").write_bytes(tile_data)
    manifest = {
        "glyph_count": len(glyphs),
        "tile_count": len(tile_data) // 16,
        "glyphs": glyphs,
    }
    (BUILD / "font_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    preview.resize((preview.width * 4, preview.height * 4), Image.Resampling.NEAREST).save(
        BUILD / "font_preview.png"
    )
    print(
        f"{sum(player['hk_status'] == 'confirmed' for player in players)} confirmed player-name entries, "
        f"{sum(player['hk_status'] == 'review' for player in players)} to review; "
        f"{len(glyphs)} glyphs, {len(tile_data)} CHR bytes, {len(fallback)} Unifont fallbacks."
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Build local zh-HK roster and NES 2bpp font assets.")
    parser.add_argument("ark_zip", type=Path, help="Ark Pixel 12px monospaced BDF release ZIP")
    parser.add_argument("unifont_hex_gz", type=Path, help="GNU Unifont HEX gzip fallback")
    args = parser.parse_args()
    try:
        build_font(args.ark_zip, args.unifont_hex_gz)
    except (OSError, BadZipFile, KeyError, ValueError) as error:
        parser.exit(1, f"font build failed: {error}\n")


if __name__ == "__main__":
    main()
