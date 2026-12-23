import argparse
import hashlib
import json
import re
from pathlib import Path

from asm6502 import assemble
from bps import apply_patch, create_patch
from build_chr_ram import build, pack_graphics, unpack_graphics
from ct1_names import verified_rom
from extract_story_text import extract_opening_dialogue
from indexed_story import install_indexed_story
from intro_text import install_intro_text, intro_rendering_control
from match_labels import install_match_labels, match_rendering_control
from roster_font import load_glyphs, text_tiles
from title_text import install_title_text, title_rendering_control


ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"
# Opening booth, its caption, background and reporter sprite, verified in Mesen.
OPENING_PROTECTED = {
    0x00, 0x02, 0x0C, 0x0D, 0x28, 0x2C, 0x33, 0x34, 0x43, 0x60,
    0xB1, 0xB4, 0xB5, 0xB9, 0xBB, 0xBC, 0xBD, 0xBE, 0xBF, 0xCB,
    0xD3, 0xD4, 0xD5, 0xE4, 0xE5, 0xE6, 0xE7, 0xEC, 0xED, 0xF0,
    0xF4, 0xFF,
}
OPENING_COLUMNS = 26


def opening_translations(source: bytes) -> list[str]:
    entries = json.loads((ROOT / "text" / "zh_hk" / "opening_dialogue.json").read_text(
        encoding="utf-8"
    ))
    raw_ids = [entry["id"] for entry in extract_opening_dialogue(source)]
    if (
        not isinstance(entries, list) or len(entries) != len(raw_ids)
        or any(not isinstance(entry, dict) for entry in entries)
        or [entry.get("id") for entry in entries] != raw_ids
    ):
        raise ValueError("opening translations must match all five source lines in order")
    texts = []
    for entry in entries:
        text = entry.get("zh_hk")
        if not isinstance(text, str) or not text.strip() or not text.isprintable():
            raise ValueError("opening translation is empty or contains nonprintable text")
        if re.search(r"[\u3040-\u30ff]|\[.*?\]", text):
            raise ValueError("opening translation retains Japanese kana or unresolved tokens")
        texts.append(text)
    return texts


def opening_packet(source: bytes, texts: list[str]) -> tuple[bytes, list[int], dict[str, object]]:
    glyphs = load_glyphs()
    font = bytearray(source[0x20010:0x21010])
    slots = iter(sorted(set(range(256)) - OPENING_PROTECTED))
    tiles = {bytes(16): 0}
    tables = bytearray(0x200)
    strings = bytearray()
    pointers = []
    lines = []

    def tile_id(bitmap: bytes) -> int:
        if bitmap not in tiles:
            tile = next(slots, None)
            if tile is None:
                raise ValueError("opening font exceeds its verified nonpicture tile budget")
            tiles[bitmap] = tile
            font[tile * 16:tile * 16 + 16] = bitmap
        return tiles[bitmap]

    for text in texts:
        rendered = text_tiles(text, glyphs, width=OPENING_COLUMNS * 8)
        pointers.append(0x6E00 + len(strings))
        strings.append(OPENING_COLUMNS)
        for column in range(OPENING_COLUMNS):
            code = len(lines) * OPENING_COLUMNS + column
            strings.append(code)
            for plane in range(2):
                bitmap = rendered[column * 2 + plane]
                tables[plane * 256 + code] = tile_id(bitmap)
        lines.append(text)
    if len(strings) > 0xE0 or len(lines) * OPENING_COLUMNS > 256:
        raise ValueError("opening line tables exceed their WRAM allocation")
    caption = (ROOT / "text" / "zh_hk" / "opening_caption.txt").read_text(encoding="utf-8").strip()
    if not caption or not caption.isprintable() or re.search(r"[\u3040-\u30ff]", caption):
        raise ValueError("opening caption is empty, multiline or contains Japanese kana")
    caption_tiles = text_tiles(caption, glyphs, width=48)
    strings = strings.ljust(256, b"\x00")
    queue = bytearray()
    for row, address in enumerate((0x20AD, 0x20CD)):
        queue.extend((6, address & 0xFF, address >> 8))
        queue.extend(tile_id(caption_tiles[column * 2 + row]) for column in range(6))
    strings[0xE0:0xE0 + len(queue)] = queue
    compressed = pack_graphics(bytes(font))
    if unpack_graphics(compressed) != font:
        raise ValueError("opening graphics compression roundtrip failed")
    packet = bytes(tables + strings + compressed)
    return packet, pointers, {
        "lines": lines, "columns": OPENING_COLUMNS, "font_tiles": len(tiles) - 1,
        "protected_tiles": sorted(OPENING_PROTECTED), "packet_bytes": len(packet),
        "caption": caption, "caption_ppu_address": 0x20AD,
    }


def build_story(path: Path) -> Path:
    source = verified_rom(path)
    base = build(path, with_names=True)
    target = bytearray(base.read_bytes())
    report = json.loads((BUILD / "hk_roster_report.json").read_text(encoding="utf-8"))
    packet, pointers, opening = opening_packet(source, opening_translations(source))
    ends = {
        bank: max(
            (page["address"] + page["size"] for page in report["pages"] if page["bank"] == bank),
            default=0xC000,
        )
        for bank in range(8, 16)
    }
    for profile in report["roster"]["profiles"] + [report["roster"]["lineup"]["labels"]]:
        ends[profile["bank"]] = max(ends[profile["bank"]], profile["address"] + profile["packet_bytes"])
    candidates = [bank for bank, end in ends.items() if end + len(packet) <= 0xFFC0]
    if not candidates:
        raise ValueError("opening font packet exceeds the added PRG capacity")
    bank = min(candidates, key=lambda value: 0xFFC0 - ends[value])
    address = ends[bank]
    offset = 16 + bank * 0x4000 + address - 0xC000
    target[offset:offset + len(packet)] = packet
    ends[bank] = address + len(packet)
    target[0x20816:0x20819] = bytes((bank, address & 0xFF, address >> 8))
    for cpu_address, code in assemble(ROOT / "asm" / "opening_text.asm").items():
        if not 0x6B00 <= cpu_address < cpu_address + len(code) <= 0x6E00:
            raise ValueError("opening code exceeds its boot-copy allocation")
        offset = 0x20910 + cpu_address - 0x6B00
        target[offset:offset + len(code)] = code
    for cpu_address, expected, replacement in (
        (0xD61F, "20 EE D6", "20 00 6B"),
        (0xD6E5, "20 20 80", "20 80 6B"),
        (0xE579, "20 29 80", "20 C0 6B"),
        (0xE5B2, "20 2F 80", "20 00 6D"),
    ):
        offset = 16 + 5 * 0x4000 + cpu_address - 0xC000
        if source[offset:offset + 3] != bytes.fromhex(expected):
            raise ValueError(f"unexpected opening hook at {cpu_address:04X}")
        target[offset:offset + 3] = bytes.fromhex(replacement)
    for index, pointer in enumerate(pointers):
        offset = 0x17D2C + index * 4 + 2
        target[offset:offset + 2] = pointer.to_bytes(2, "little")
    indexed = install_indexed_story(source, target, ends)
    intro = install_intro_text(source, target, ends)
    title = install_title_text(source, target, ends)
    match = install_match_labels(source, target)
    output = BUILD / "Captain_Tsubasa_HK_story.nes"
    control = title_rendering_control(source, intro_rendering_control(source, match_rendering_control(source, bytes(target))))
    (BUILD / "Captain_Tsubasa_HK_match_control.nes").write_bytes(control)
    output.write_bytes(target)
    patch = create_patch(source, bytes(target), "Experimental zh-HK title, intro/opening, meeting/squad text, two match labels and three prompts; NOT full localization.")
    if apply_patch(source, patch) != target:
        raise ValueError("story patch roundtrip failed")
    (BUILD / "ct1_hk_story.bps").write_bytes(patch)
    report.update({
        "scope": "experimental zh-HK title, intro/opening, indexed/fixed meeting subset/menu, squad/lineup text, two match labels and three prompts; NOT a complete localization or MMC3 port",
        "target_sha256": hashlib.sha256(target).hexdigest(),
        "match_rendering_control_sha256": hashlib.sha256(control).hexdigest(),
        "prg_capacity": {
            "free_bytes": sum(0xFFC0 - end for end in ends.values()),
            "free_by_bank": {str(bank): 0xFFC0 - end for bank, end in ends.items()},
        },
        "opening": opening | {"bank": bank, "address": address, "text_pointers": pointers},
        "intro": intro,
        "title": title,
        "indexed_story": indexed,
        "match_labels": match,
    })
    (BUILD / "hk_story_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    if verified_rom(path) != source:
        raise ValueError("source changed during story build")
    print(
        f"Built {output}; {len(patch)} BPS bytes; {opening['font_tiles']} opening font tiles; "
        f"{len(indexed['inserted_ids'])} indexed/fixed messages, {len(indexed['skipped'])} explicitly skipped; "
        f"{len(indexed['meeting_menu']['entries'])} meeting-menu labels; shared-font lineup text; "
        f"{len(match['entries'])} match-sidebar labels and "
        f"{len(match['prompt']['descriptor_ids']) + len(match['pass_prompt']['descriptor_ids'])} prompts; "
        "seven boot-intro caption lines; Chinese title and both title-menu entries."
    )
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description="Build title, intro/opening, meeting, squad/lineup text, two match labels and three prompts, not the full game.")
    parser.add_argument("rom", type=Path)
    args = parser.parse_args()
    try:
        build_story(args.rom)
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.exit(1, f"story build failed: {error}\n")


if __name__ == "__main__":
    main()
