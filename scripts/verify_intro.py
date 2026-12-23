import argparse
import hashlib
import json
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

from ct1_names import verified_rom
from extract_story_text import extract_intro_captions
from intro_text import (
    INTRO_SLOTS, intro_control_packet, intro_font_page, intro_packets,
    intro_rendering_control, intro_translations,
)
from match_labels import match_rendering_control
from title_text import (
    extract_title_prefabs, title_font_page, title_nametable, title_packet,
    title_rendering_control, title_translations,
)
from verify_roster import matching_trace_actions
from verify_title import verify_title_frame


ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"


def verify_intro_frame(
    source: bytes, label: str, image: Image.Image, ppu: bytes,
    profile: tuple[bytes, dict[str, object]], *, inverted: bool = False,
) -> tuple[list[tuple[int, int, int, int]], list[dict[str, object]]]:
    packet, metadata = profile
    expected_font = intro_font_page(source, intro_control_packet(packet) if inverted else packet)
    if ppu[0x1000:0x2000] != expected_font:
        raise ValueError(f"{label}: wrong physical intro font or changed protected tiles")
    rectangles = []
    checked = []
    allowed = set()
    for line in metadata["lines"]:
        address, columns = line["ppu_address"] - 32, line["columns"]
        allowed.update(address + row * 32 + column for row in (0, 1) for column in range(columns))
        if not any(
            ppu[address + row * 32 + column] in INTRO_SLOTS
            for row in (0, 1) for column in range(columns)
        ):
            continue
        complete = True
        for column in range(columns):
            for row in (0, 1):
                position = address + row * 32 + column
                tile = ppu[position]
                expected_tile = packet[(line["code_start"] + column) * 2 + row]
                if tile in INTRO_SLOTS:
                    if tile != expected_tile:
                        raise ValueError(f"{label}: wrong intro column at {position:04X}")
                elif tile not in (0, 0xFF):
                    raise ValueError(f"{label}: unexpected native glyph in translated intro")
                elif expected_font[tile * 16:tile * 16 + 16] != bytes(16):
                    raise ValueError(f"{label}: intro blank tile is not empty")
                if tile != expected_tile and expected_tile:
                    complete = False
                x, y = position % 32, (position - 0x2000) // 32
                attribute = ppu[0x23C0 + y // 4 * 8 + x // 4]
                shift = y % 4 // 2 * 4 + x % 4 // 2 * 2
                if (attribute >> shift) & 3 or ppu[0x3F00] != 0x0F or ppu[0x3F03] not in (0x0F, 0x30):
                    raise ValueError(f"{label}: unverified intro caption palette")
                bitmap = expected_font[tile * 16:tile * 16 + 8]
                for dy in range(8):
                    for dx in range(8):
                        ink = bitmap[dy] & (0x80 >> dx) and ppu[0x3F03] == 0x30
                        color = (255, 254, 255) if ink else (0, 0, 0)
                        if image.getpixel((x * 8 + dx, y * 8 + dy)) != color:
                            raise ValueError(f"{label}: wrong intro glyph pixel at {(x * 8 + dx, y * 8 + dy)}")
        rectangle = (
            address % 32 * 8, (address - 0x2000) // 32 * 8,
            address % 32 * 8 + columns * 8 - 1, (address - 0x2000) // 32 * 8 + 15,
        )
        rectangles.append(rectangle)
        checked.append({
            "snapshot": label, "id": line["id"], "complete": complete,
            "visible": ppu[0x3F03] == 0x30, "pixel_bounds": list(rectangle),
        })
    if any(ppu[address] in INTRO_SLOTS and address not in allowed for address in range(0x2000, 0x23C0)):
        raise ValueError(f"{label}: intro font tile is referenced outside its caption fields")
    return rectangles, checked


def verify_intro(
    baseline: Path, translated: Path, rendering_control: Path, independent_rom: Path,
) -> dict[str, object]:
    source = verified_rom(ROOT / "Captain Tsubasa (Japan).nes")
    target = (BUILD / "Captain_Tsubasa_HK_story.nes").read_bytes()
    control = (BUILD / "Captain_Tsubasa_HK_match_control.nes").read_bytes()
    report = json.loads((BUILD / "hk_story_report.json").read_text(encoding="utf-8"))
    digest = hashlib.sha256(target).hexdigest()
    if report["target_sha256"] != digest or independent_rom.read_bytes() != target:
        raise ValueError("intro report or independent patch does not match the current ROM")
    if (
        control != title_rendering_control(source, intro_rendering_control(source, match_rendering_control(source, target)))
        or hashlib.sha256(control).hexdigest() != report["match_rendering_control_sha256"]
    ):
        raise ValueError("intro bitmap control does not match the current ROM")
    actions = matching_trace_actions(baseline, translated, source, target)
    matching_trace_actions(rendering_control, translated, control, target)
    for folder in (baseline, translated, rendering_control):
        manifest = json.loads((folder / "trace_manifest.json").read_text(encoding="utf-8"))
        if not manifest.get("trace_match") or not manifest.get("wait_for_game_boot"):
            raise ValueError("intro verification requires natural, render-aligned boot traces")
    profiles = intro_packets(source, intro_translations(source))
    native_title = title_nametable(source, extract_title_prefabs(source)[8]["raw"], {"replacements": []})
    for (_, expected), actual in zip(profiles, report["intro"]["profiles"]):
        if any(actual.get(key) != value for key, value in expected.items()):
            raise ValueError("intro report does not match the current translations")
    native_caption_addresses = set()
    for entry in extract_intro_captions(source):
        native_caption_addresses.update(
            entry["ppu_address"] - row * 32 + column
            for row in (0, 1) for column in range(entry["length"])
        )
    fields = []
    restored = []
    restarted = False
    last_flag = 0
    for index in range(len(actions.split(",")) + 1):
        label = f"{index:02}"
        ppu, control_ppu, native_ppu = (
            (folder / f"{label}.rendered.ppu").read_bytes()
            for folder in (translated, rendering_control, baseline)
        )
        wram = (translated / f"{label}.rendered.wram").read_bytes()
        if len(wram) != 8192 or any(len(data) != 16384 for data in (ppu, control_ppu, native_ppu)):
            raise ValueError(f"{label}: truncated intro memory dump")
        flag = wram[0xF1B]
        for suffix in (".ram", ".wram", ".rendered.wram", ".oam"):
            if (translated / f"{label}{suffix}").read_bytes() != (rendering_control / f"{label}{suffix}").read_bytes():
                raise ValueError(f"{label}: intro machine state changed against bitmap-only control")
        if ppu[0x2000:] != control_ppu[0x2000:]:
            raise ValueError(f"{label}: intro nametable or palette changed against bitmap-only control")
        if (
            ppu[:0x1000] != source[0x3E010:0x3F010]
            or control_ppu[:0x1000] != source[0x3E010:0x3F010]
            or (translated / f"{label}.rendered.font-chr").read_bytes() != source[0x20010:0x21010]
        ):
            raise ValueError(f"{label}: native intro sprite or unrelated font patterns changed")
        if flag != 6 and (
            ppu[0x23C0:0x2400] != native_ppu[0x23C0:0x2400]
            or any(ppu[address] != native_ppu[address]
                   for address in range(0x2000, 0x23C0) if address not in native_caption_addresses)
        ):
            raise ValueError(f"{label}: original non-caption artwork nametable changed")
        with Image.open(translated / f"{label}.png") as first, Image.open(rendering_control / f"{label}.png") as second:
            image, control_image = first.convert("RGB"), second.convert("RGB")
        difference = ImageChops.difference(image, control_image)
        draw = ImageDraw.Draw(difference)
        if flag not in range(7):
            raise ValueError(f"{label}: unknown intro font context")
        if flag == 6:
            if native_ppu[0x2000:0x2400] != native_title:
                raise ValueError(f"{label}: original title does not match the native prefab reader")
            rectangles = verify_title_frame(source, label, ppu)
            if rectangles != verify_title_frame(source, label, control_ppu, inverted=True):
                raise ValueError(f"{label}: title fields changed against bitmap-only control")
            for rectangle in rectangles:
                draw.rectangle(rectangle, fill=0)
            restored.append(label)
        elif flag:
            rectangles, checked = verify_intro_frame(source, label, image, ppu, profiles[flag - 1])
            control_rectangles, control_fields = verify_intro_frame(
                source, label, control_image, control_ppu, profiles[flag - 1], inverted=True,
            )
            if rectangles != control_rectangles or checked != control_fields:
                raise ValueError(f"{label}: intro field visibility changed against bitmap-only control")
            for rectangle in rectangles:
                draw.rectangle(rectangle, fill=0)
            fields.extend(checked)
            if restored and flag == 1:
                restarted = True
        else:
            if any(data[0x1000:0x2000] != source[0x3F010:0x40010] for data in (ppu, control_ppu)):
                raise ValueError(f"{label}: original title font was not restored")
        if difference.getbbox():
            raise ValueError(f"{label}: non-caption intro pixels changed: {difference.getbbox()}")
        last_flag = (translated / f"{label}.wram").read_bytes()[0xF1B]
    required = {entry["id"] for entry in extract_intro_captions(source)}
    if {field["id"] for field in fields if field["complete"] and field["visible"]} != required:
        raise ValueError("intro trace must visibly render all seven complete Chinese caption lines")
    if not restored or not restarted:
        raise ValueError("intro trace must display the Chinese title and naturally restart the intro")
    for folder, inverted in ((translated, False), (rendering_control, True)):
        expected = bytearray(source[0x20010:])
        if last_flag == 6:
            packet = title_packet(source, title_translations())[0]
            expected[31 * 4096:] = title_font_page(source, packet, inverted=inverted)
        elif last_flag:
            packet = profiles[last_flag - 1][0]
            expected[31 * 4096:] = intro_font_page(source, intro_control_packet(packet) if inverted else packet)
        if (folder / "final.chr-ram").read_bytes() != expected:
            raise ValueError("unexpected graphics changes outside the exact final intro font")
    result = {
        "target_sha256": digest, "snapshots_checked": len(actions.split(",")) + 1,
        "complete_visible_caption_ids": sorted(required), "caption_fields_checked": len(fields),
        "outside_caption_changed_pixels_vs_bitmap_control": 0,
        "native_intro_artwork_nametable_changes": 0, "native_sprite_patterns_unchanged": True,
        "chinese_title_exact_nametable_verified": True,
        "internal_ram_wram_and_oam_equal_to_bitmap_control": True,
        "chinese_title_snapshots": restored, "natural_intro_restart_verified": restarted,
        "final_chr_bytes_checked": 131072, "final_intro_profile": last_flag, "fields": fields,
    }
    (translated / "intro_verification_report.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
    )
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify all seven boot-intro captions, original artwork and title restoration.")
    parser.add_argument("baseline", type=Path)
    parser.add_argument("translated", type=Path)
    parser.add_argument("--rendering-control", type=Path, required=True)
    parser.add_argument("--independent-rom", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = verify_intro(args.baseline, args.translated, args.rendering_control, args.independent_rom)
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.exit(1, f"intro verification failed: {error}\n")
    print(json.dumps({key: value for key, value in result.items() if key != "fields"}, indent=2))


if __name__ == "__main__":
    main()
