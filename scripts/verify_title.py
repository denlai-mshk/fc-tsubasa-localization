import argparse
import hashlib
import json
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

from ct1_names import verified_rom
from title_text import title_font_page, title_nametable, title_packet, title_translations
from verify_roster import matching_trace_actions


ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"


def verify_title_frame(
    source: bytes, label: str, ppu: bytes, *, inverted: bool = False,
) -> list[tuple[int, int, int, int]]:
    packet, metadata = title_packet(source, title_translations())
    if ppu[0x1000:0x2000] != title_font_page(source, packet, inverted=inverted):
        raise ValueError(f"{label}: wrong title font or changed protected patterns")
    if ppu[:0x1000] != source[0x3E010:0x3F010]:
        raise ValueError(f"{label}: original title sprite patterns changed")
    if ppu[0x2000:0x2400] != title_nametable(source, packet, metadata):
        raise ValueError(f"{label}: wrong title nametable or copyright/attribute records")
    return [tuple(metadata["logo_rectangle"]), *(tuple(value) for value in metadata["menu_rectangles"])]


def background_color(ppu: bytes, x: int, y: int) -> int:
    row, col = y // 8, x // 8
    tile = ppu[0x2000 + row * 32 + col]
    offset = 0x1000 + tile * 16 + y % 8
    bit = 7 - x % 8
    value = ((ppu[offset] >> bit) & 1) | (((ppu[offset + 8] >> bit) & 1) << 1)
    if not value:
        return ppu[0x3F00]
    attribute = ppu[0x23C0 + row // 4 * 8 + col // 4]
    shift = row % 4 // 2 * 4 + col % 4 // 2 * 2
    return ppu[0x3F00 + ((attribute >> shift) & 3) * 4 + value]


def sprite_pixels(ppu: bytes, oam: bytes) -> set[tuple[int, int]]:
    pixels = set()
    for line in range(240):
        sprites = [index for index in range(0, 256, 4) if oam[index] + 1 <= line < oam[index] + 9][:8]
        for index in sprites:
            top, tile, attributes, left = oam[index:index + 4]
            if attributes & 0x20:
                raise ValueError("unverified behind-background title sprite")
            y = line - top - 1
            sy = 7 - y if attributes & 0x80 else y
            for x in range(8):
                sx = x if attributes & 0x40 else 7 - x
                offset = tile * 16 + sy
                if (ppu[offset] | ppu[offset + 8]) & (1 << sx):
                    if left + x < 256:
                        pixels.add((left + x, line))
    return pixels


def verify_title_pixels(
    label: str, native_image: Image.Image, native_ppu: bytes,
    image: Image.Image, ppu: bytes, oam: bytes,
    rectangles: list[tuple[int, int, int, int]],
) -> int:
    occluded = sprite_pixels(native_ppu, oam)
    colors = {}
    for y in range(240):
        for x in range(256):
            if (x, y) in occluded:
                continue
            color = background_color(native_ppu, x, y)
            rgb = native_image.getpixel((x, y))
            if color in colors and colors[color] != rgb:
                raise ValueError(f"{label}: original title is not a stable unscrolled palette reference")
            colors[color] = rgb
    checked = 0
    for x0, y0, x1, y1 in rectangles:
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                color = background_color(ppu, x, y)
                expected = native_image.getpixel((x, y)) if (x, y) in occluded else colors.get(color)
                if expected is None or image.getpixel((x, y)) != expected:
                    raise ValueError(f"{label}: wrong Chinese title/menu pixel at {(x, y)}")
                checked += 1
    difference = ImageChops.difference(native_image, image)
    draw = ImageDraw.Draw(difference)
    for rectangle in rectangles:
        draw.rectangle(rectangle, fill=0)
    if difference.getbbox():
        raise ValueError(f"{label}: original pixels outside title/menu changed")
    return checked


def verify_title(baseline: Path, translated: Path, control: Path) -> dict[str, object]:
    source = verified_rom(ROOT / "Captain Tsubasa (Japan).nes")
    target = (BUILD / "Captain_Tsubasa_HK_story.nes").read_bytes()
    comparison = (BUILD / "Captain_Tsubasa_HK_match_control.nes").read_bytes()
    actions = matching_trace_actions(baseline, translated, source, target)
    matching_trace_actions(control, translated, comparison, target)
    stable = []
    choices = set()
    exited = False
    checked_pixels = 0
    for index in range(len(actions.split(",")) + 1):
        label = f"{index:02}"
        for suffix in (".ram", ".wram", ".rendered.wram", ".oam"):
            if (translated / f"{label}{suffix}").read_bytes() != (control / f"{label}{suffix}").read_bytes():
                raise ValueError(f"{label}: title machine state changed against bitmap-only control")
        ppu, control_ppu = ((folder / f"{label}.rendered.ppu").read_bytes() for folder in (translated, control))
        wram = (translated / f"{label}.rendered.wram").read_bytes()
        if wram[0xF1B] != 6:
            if stable and wram[0xF1B] == 0:
                exited = True
            continue
        rectangles = verify_title_frame(source, label, ppu)
        if rectangles != verify_title_frame(source, label, control_ppu, inverted=True):
            raise ValueError(f"{label}: title field positions changed against control")
        if ppu[0x2000:] != control_ppu[0x2000:]:
            raise ValueError(f"{label}: title palette/nametable changed against control")
        with Image.open(translated / f"{label}.png") as first, Image.open(control / f"{label}.png") as second:
            image, control_image = first.convert("RGB"), second.convert("RGB")
        difference = ImageChops.difference(image, control_image)
        draw = ImageDraw.Draw(difference)
        for rectangle in rectangles:
            draw.rectangle(rectangle, fill=0)
        if difference.getbbox():
            raise ValueError(f"{label}: non-title pixels changed against bitmap-only control")
        ram = (translated / f"{label}.ram").read_bytes()
        if ram[0x3CB] != 7:
            continue
        native_ppu = (baseline / f"{label}.rendered.ppu").read_bytes()
        oam = (translated / f"{label}.oam").read_bytes()
        if oam != (baseline / f"{label}.oam").read_bytes() or ppu[0x3F00:] != native_ppu[0x3F00:]:
            raise ValueError(f"{label}: original title sprites or palette changed")
        with Image.open(baseline / f"{label}.png") as original:
            checked_pixels += verify_title_pixels(
                label, original.convert("RGB"), native_ppu, image, ppu, oam, rectangles,
            )
        native_ram = (baseline / f"{label}.ram").read_bytes()
        if ram[0x7A] != native_ram[0x7A] or ram[0x2A4:0x2A8] != native_ram[0x2A4:0x2A8]:
            raise ValueError(f"{label}: native title selection or cursor changed")
        choices.add(ram[0x7A])
        stable.append(label)
    if choices != {0, 1} or not exited:
        raise ValueError("title trace must select both entries and genuinely leave the title")
    for folder in (translated, control):
        if (folder / "final.chr-ram").read_bytes()[31 * 4096:] != source[0x3F010:0x40010]:
            raise ValueError("native physical page 31 was not completely restored after title exit")
    result = {
        "target_sha256": hashlib.sha256(target).hexdigest(),
        "snapshots_checked": len(actions.split(",")) + 1,
        "stable_title_snapshots": stable, "title_menu_pixels_checked": checked_pixels,
        "native_selection_values": sorted(choices), "outside_title_changed_pixels": 0,
        "native_sprite_patterns_palette_oam_and_copyright_preserved": True,
        "internal_ram_wram_and_oam_equal_to_bitmap_control": True,
        "native_page31_restored_on_exit": True,
    }
    (translated / "title_verification_report.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8",
    )
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify the Chinese title, both native selections and font restoration.")
    parser.add_argument("baseline", type=Path)
    parser.add_argument("translated", type=Path)
    parser.add_argument("--rendering-control", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = verify_title(args.baseline, args.translated, args.rendering_control)
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.exit(1, f"title verification failed: {error}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
