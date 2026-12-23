import argparse
import hashlib
import json
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

from build_story import opening_translations
from ct1_names import decode_glyph, verified_rom
from extract_story_text import extract_meeting_menu, extract_opening_dialogue
from indexed_story import FIELD_PIXELS
from match_labels import match_font_page, pass_font_page
from roster_font import load_glyphs, text_tiles


ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"


def verify_text_field(
    label: str, image: Image.Image, ppu: bytes, font: bytes, text: str, address: int, width: int,
    glyphs: dict[str, tuple[bytes, int]], *, rows: tuple[int, ...] = (0, 1), pixel_y_offset: int = 0,
) -> tuple[int, int, int, int]:
    if not rows or len(set(rows)) != len(rows) or not set(rows) <= {0, 1}:
        raise ValueError(f"{label}: invalid visible text rows")
    column, row = (address - 0x2000) % 32, (address - 0x2000) // 32
    if not 0x2000 <= address < 0x23C0 or column * 8 + width > 256 or row >= 29:
        raise ValueError(f"{label}: translated field is outside the visible nametable")
    if not 0 <= (row + min(rows)) * 8 + pixel_y_offset <= (row + max(rows)) * 8 + 7 + pixel_y_offset < image.height:
        raise ValueError(f"{label}: translated field is outside the screenshot")
    expected = text_tiles(text, glyphs, width=width)
    for x in range(width // 8):
        for y in rows:
            tile = ppu[address + y * 32 + x]
            offset = tile * 16
            bitmap = expected[x * 2 + y]
            if font[offset:offset + 16] != bitmap:
                raise ValueError(f"{label}: wrong translated glyph at PPU {address + y * 32 + x:04X}")
            for dy in range(8):
                for dx in range(8):
                    color = (255, 254, 255) if bitmap[8 + dy] & (0x80 >> dx) else (0, 0, 0)
                    pixel = ((column + x) * 8 + dx, (row + y) * 8 + dy + pixel_y_offset)
                    if image.getpixel(pixel) != color:
                        raise ValueError(f"{label}: wrong translated pixel at {pixel}")
    return (
        column * 8, (row + min(rows)) * 8 + pixel_y_offset,
        column * 8 + width - 1, (row + max(rows)) * 8 + 7 + pixel_y_offset,
    )


def meeting_menu_layout(ppu: bytes, entries: list[dict[str, object]]) -> str:
    matches = []
    for layout in ("3", "4"):
        matched = True
        for entry in entries:
            addresses, raw = entry["layouts"], entry["raw_hex"]
            if not isinstance(addresses, dict) or not isinstance(raw, str):
                raise ValueError("unexpected source meeting-menu record")
            address = addresses.get(layout)
            if address is None:
                continue
            if not isinstance(address, int):
                raise ValueError("unexpected source meeting-menu position")
            for column, code in enumerate(bytes.fromhex(raw)):
                bottom, top = decode_glyph(code)
                if (ppu[address + column], ppu[address + 32 + column]) != (top, bottom):
                    matched = False
                    break
        if matched:
            matches.append(layout)
    if len(matches) != 1:
        raise ValueError("original snapshot does not match exactly one meeting-menu layout")
    return matches[0]


def verify(baseline: Path, translated: Path, independent_rom: Path) -> dict[str, object]:
    source = verified_rom(ROOT / "Captain Tsubasa (Japan).nes")
    target = (BUILD / "Captain_Tsubasa_HK_story.nes").read_bytes()
    report = json.loads((BUILD / "hk_story_report.json").read_text(encoding="utf-8"))
    target_hash = hashlib.sha256(target).hexdigest()
    if report["target_sha256"] != target_hash or independent_rom.read_bytes() != target:
        raise ValueError("build report or independently patched ROM does not match the story ROM")
    manifests = [
        json.loads((folder / "trace_manifest.json").read_text(encoding="utf-8"))
        for folder in (baseline, translated)
    ]
    for manifest, digest in zip(manifests, (hashlib.sha256(source).hexdigest(), target_hash)):
        if not manifest["completed"] or manifest["rom_sha256"] != digest:
            raise ValueError("trace is incomplete or describes a different ROM")
    for key in ("actions", "boot_frames", "press_frames", "emulator_sha256", "script_sha256",
                "all_japan_squad_fixture", "script_timeout_seconds"):
        if manifests[0][key] != manifests[1][key]:
            raise ValueError(f"trace conditions differ: {key}")
    for key in ("wait_for_game_boot", "england_briefing_fixture"):
        if manifests[0].get(key, False) != manifests[1].get(key, False):
            raise ValueError(f"trace conditions differ: {key}")
    for key in ("briefing_message_fixture", "briefing_opponent_name_id"):
        if manifests[0].get(key, -1) != manifests[1].get(key, -1):
            raise ValueError(f"trace conditions differ: {key}")
    if not manifests[1]["dump_chr_ram"]:
        raise ValueError("trace did not dump the complete graphics RAM")
    opening = report["opening"]
    if opening["lines"] != opening_translations(source):
        raise ValueError("opening build report does not match the current translations")
    fields = [
        (text, entry["ppu_address"] - 0x20, opening["columns"] * 8)
        for text, entry in zip(opening["lines"], extract_opening_dialogue(source))
    ]
    fields.append((opening["caption"], opening["caption_ppu_address"], 48))
    glyphs = load_glyphs()
    checked = []
    indexed_checked = []
    menu_checked = []
    menu_sources = extract_meeting_menu(source)
    menu = report["indexed_story"]["meeting_menu"]
    profiles = {profile["source_address"]: profile for profile in report["indexed_story"]["profiles"]}
    other_changes = []
    count = len(manifests[1]["actions"].split(",")) + 1
    final_wram = b""
    for index in range(count):
        label = f"{index:02}"
        wram = (translated / f"{label}.wram").read_bytes()
        if len(wram) != 0x2000:
            raise ValueError(f"{label}: truncated WRAM dump")
        final_wram = wram
        with Image.open(baseline / f"{label}.png") as first, Image.open(translated / f"{label}.png") as second:
            original_image, image = first.convert("RGB"), second.convert("RGB")
        difference = ImageChops.difference(original_image, image)
        if not wram[0xF01] and not wram[0xF02] and not wram[0xF07]:
            if difference.getbbox():
                other_changes.append(label)
            continue
        ppu = (translated / f"{label}.ppu").read_bytes()
        original_ppu = (baseline / f"{label}.ppu").read_bytes()
        if len(ppu) != 0x4000 or len(original_ppu) != 0x4000:
            raise ValueError(f"{label}: truncated PPU dump")
        draw = ImageDraw.Draw(difference)
        if wram[0xF02] or wram[0xF07]:
            # The portrait raster split can leave another CHR page mapped at frame end.
            font = (translated / f"{label}.font-chr").read_bytes()
            if len(font) != 0x1000:
                raise ValueError(f"{label}: truncated physical font-page dump")
        if wram[0xF07]:
            layout = meeting_menu_layout(original_ppu, menu_sources)
            fields_checked = 0
            for entry in menu["entries"]:
                address = entry["layouts"].get(layout)
                if address is not None:
                    draw.rectangle(verify_text_field(
                        label, image, ppu, font, entry["zh_hk"], address, entry["field_pixels"], glyphs,
                    ), fill=0)
                    fields_checked += 1
            menu_checked.append({
                "snapshot": label, "layout": layout, "fields_checked": fields_checked,
                "outside_text_changed_pixels": 0,
            })
            if not wram[0xF01] and not wram[0xF02]:
                if difference.getbbox():
                    raise ValueError(f"{label}: nontext meeting-menu pixels changed: {difference.getbbox()}")
                continue
        if wram[0xF02]:
            ram = (translated / f"{label}.ram").read_bytes()
            if len(ram) != 0x800:
                raise ValueError(f"{label}: truncated internal RAM dump")
            source_address = int.from_bytes(wram[0xF0D:0xF0F], "little")
            profile = profiles.get(source_address)
            if profile is None:
                raise ValueError(f"{label}: unknown indexed font context {source_address:04X}")
            opponent = profile["opponent_name_id"]
            if opponent is not None and ram[0x6DC] + 0x3A != opponent:
                raise ValueError(f"{label}: indexed opponent variant does not match the live team")
            if ram[0xD3:0xD5] != b"\x00\x6E" or ram[0xD5] != profile["main_stream_bytes"]:
                raise ValueError(f"{label}: indexed message has not completely rendered")
            for tile in report["indexed_story"]["protected_tiles"]:
                if wram[0xF07] and tile in menu["tile_ids"]:
                    continue
                offset = tile * 16
                if font[offset:offset + 16] != source[0x20010 + offset:0x20020 + offset]:
                    raise ValueError(f"{label}: indexed protected tile {tile:02X} changed")
            lines = profile["lines"]
            cursor = int.from_bytes(ram[0xDE:0xE0], "little")
            if profile["renderer"] == "queued":
                start = cursor
            elif profile["renderer"] == "typewriter":
                start = cursor - 64 * (len(lines) - 1) - lines[-1]["columns"]
            else:
                raise ValueError(f"{label}: unknown indexed renderer")
            for line_index, line in enumerate(lines):
                rectangle = verify_text_field(
                    label, image, ppu, font, line["text"], start + 64 * line_index, FIELD_PIXELS, glyphs,
                )
                draw.rectangle(rectangle, fill=0)
            if difference.getbbox():
                raise ValueError(f"{label}: nontext indexed pixels changed: {difference.getbbox()}")
            indexed_checked.append({
                "snapshot": label, "ids": profile["ids"], "lines_checked": len(lines),
                "outside_text_changed_pixels": 0,
            })
            continue
        for tile in opening["protected_tiles"]:
            for pattern in (0, 0x1000):
                offset = pattern + tile * 16
                if ppu[offset:offset + 16] != original_ppu[offset:offset + 16]:
                    raise ValueError(f"{label}: opening illustration tile {tile:02X} changed")
        for text, address, width in fields:
            draw.rectangle(
                verify_text_field(label, image, ppu, ppu[0x1000:0x2000], text, address, width, glyphs),
                fill=0,
            )
        # Uploading the font shifts the reporter's blinking animation phase.
        draw.rectangle((120, 72, 143, 111), fill=0)
        if difference.getbbox():
            raise ValueError(f"{label}: nontext opening pixels changed: {difference.getbbox()}")
        checked.append(label)
    if not checked:
        raise ValueError("trace never displayed the translated opening")
    if not indexed_checked:
        raise ValueError("trace never displayed a completed translated indexed message")
    if (
        not final_wram or any(final_wram[0xF00:0xF03])
        or final_wram[0xF07] or final_wram[0xF0F]
    ):
        raise ValueError("trace did not leave all translated font contexts")
    match_flag = final_wram[0xF0C]
    if match_flag not in (0, 1, 2):
        raise ValueError("unknown final match font context")
    expected_graphics = bytearray(source[0x20010:])
    if match_flag:
        expected_graphics[:4096] = match_font_page(source) if match_flag == 1 else pass_font_page(source)
    if (translated / "final.chr-ram").read_bytes() != expected_graphics:
        raise ValueError("complete native graphics or the exact active match overlay was not restored")
    return {
        "scope": "opening and observed indexed dialogue pixels and graphics restoration; NOT full-game validation",
        "target_sha256": target_hash,
        "england_briefing_fixture": manifests[1].get("england_briefing_fixture", False),
        "briefing_message_fixture": manifests[1].get("briefing_message_fixture", -1),
        "briefing_opponent_name_id": manifests[1].get("briefing_opponent_name_id", -1),
        "opening_snapshots_checked": checked,
        "translated_fields_per_snapshot": len(fields),
        "outside_text_and_reporter_animation_changed_pixels": 0,
        "indexed_snapshots_checked": indexed_checked,
        "meeting_menu_snapshots_checked": menu_checked,
        "indexed_profiles_not_exercised_in_this_trace": [
            profile["ids"] for profile in profiles.values()
            if not any(item["ids"] == profile["ids"] for item in indexed_checked)
        ],
        "original_graphics_bytes_restored": sum(
            actual == native for actual, native in zip(expected_graphics, source[0x20010:])
        ),
        "final_graphics_bytes_checked": 0x20000,
        "final_match_font_active": bool(match_flag),
        "independent_bps_application_verified": True,
        "other_screenshot_differences_not_certified_by_this_verifier": other_changes,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify opening/indexed dialogue pixels and font restoration.")
    parser.add_argument("baseline", type=Path)
    parser.add_argument("translated", type=Path)
    parser.add_argument("--independent-rom", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = verify(args.baseline, args.translated, args.independent_rom)
        (args.translated / "verification_report.json").write_text(
            json.dumps(result, indent=2) + "\n", encoding="utf-8"
        )
    except (OSError, KeyError, ValueError) as error:
        parser.exit(1, f"story verification failed: {error}\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
