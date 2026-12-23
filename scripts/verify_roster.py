import argparse
import hashlib
import json
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

from ct1_names import decode_glyph, verified_rom
from roster_font import ROSTER_NAME_PIXELS, lineup_glyphs, load_glyphs, squad_names, text_tiles
from verify_story import verify_text_field


ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"


def cursor_pixels(ram: bytes, ppu: bytes, oam: bytes, *, margin: bool) -> set[tuple[int, int]]:
    selection = ram[0x5DF]
    row, column = selection % 11, selection // 11
    expected_y = (0x35 if margin else 0x3F) + row * 16
    base = column * 0x50
    if margin:
        if oam[3] != base or any(oam[address] != 0xF8 for address in (4, 8, 12)):
            raise ValueError("Chinese squad cursor is not confined to the margin")
        count = 1
    else:
        base += 8
        phase = oam[3] - base
        if not 0 <= phase < 64 or any(
            oam[3 + index * 4] != base + ((phase + index * 8) % 64) for index in range(4)
        ):
            raise ValueError("unexpected original cursor animation")
        count = 4
    pixels = set()
    for index in range(count):
        y, tile, attributes, x = oam[index * 4:index * 4 + 4]
        if y != expected_y or tile != 0xC4 or attributes > 3:
            raise ValueError("unexpected squad cursor sprite")
        for dy in range(8):
            bits = ppu[tile * 16 + dy] | ppu[tile * 16 + dy + 8]
            for dx in range(8):
                if bits & (0x80 >> dx):
                    pixels.add((x + dx, y + 1 + dy))
    return pixels


def matching_trace_actions(baseline: Path, translated: Path, source: bytes, target: bytes) -> str:
    manifests = [
        json.loads((folder / "trace_manifest.json").read_text(encoding="utf-8"))
        for folder in (baseline, translated)
    ]
    for manifest, rom_hash in zip(manifests, (hashlib.sha256(source).hexdigest(), hashlib.sha256(target).hexdigest())):
        if manifest["rom_sha256"] != rom_hash or not manifest["completed"]:
            raise ValueError("trace is incomplete or describes a different ROM")
    for field in (
        "emulator_sha256", "script_sha256", "actions", "boot_frames", "press_frames",
        "all_japan_squad_fixture", "script_timeout_seconds",
    ):
        if manifests[0][field] != manifests[1][field]:
            raise ValueError(f"trace conditions differ: {field}")
    for field in ("wait_for_game_boot", "england_briefing_fixture"):
        if manifests[0].get(field, False) != manifests[1].get(field, False):
            raise ValueError(f"trace conditions differ: {field}")
    for field in ("briefing_message_fixture", "briefing_opponent_name_id"):
        if manifests[0].get(field, -1) != manifests[1].get(field, -1):
            raise ValueError(f"trace conditions differ: {field}")
    if not manifests[1]["dump_chr_ram"]:
        raise ValueError("trace did not request the complete graphics-RAM dump")
    actions = manifests[1]["actions"]
    if not isinstance(actions, str) or not actions:
        raise ValueError("trace has no controller actions")
    return actions


def verify(
    baseline: Path, translated: Path, baseline_rom: Path, profile_index: int,
    independent_rom: Path | None = None, *, story: bool = False,
) -> dict[str, object]:
    source = verified_rom(ROOT / "Captain Tsubasa (Japan).nes")
    variant = "story" if story else "roster"
    target = (BUILD / f"Captain_Tsubasa_HK_{variant}.nes").read_bytes()
    report = json.loads((BUILD / f"hk_{variant}_report.json").read_text(encoding="utf-8"))
    target_hash = hashlib.sha256(target).hexdigest()
    if report["target_sha256"] != target_hash:
        raise ValueError("roster build report describes a different ROM")
    if independent_rom is not None and independent_rom.read_bytes() != target:
        raise ValueError("independently patched ROM differs from the roster build")
    actions = matching_trace_actions(baseline, translated, baseline_rom.read_bytes(), target)
    translations, _ = squad_names(source)
    profile = report["roster"]["profiles"][profile_index]
    font = (BUILD / "zh_hk.chr").read_bytes()
    manifest = json.loads((BUILD / "font_manifest.json").read_text(encoding="utf-8"))
    glyphs = {
        entry["char"]: (
            font[entry["byte_offset"]:entry["byte_offset"] + 64],
            12 if entry["source"] == "Ark Pixel zh-HK" else 16,
        )
        for entry in manifest["glyphs"]
    }
    checked = []
    checked_fields = 0
    four_digit_stamina_fields = 0
    selected = set()
    other_changes = []
    total = len(actions.split(",")) + 1
    for step in range(total):
        label = f"{step:02}"
        ram = (translated / f"{label}.ram").read_bytes()
        wram = (translated / f"{label}.wram").read_bytes()
        ppu = (translated / f"{label}.ppu").read_bytes()
        oam = (translated / f"{label}.oam").read_bytes()
        if (len(ram), len(wram), len(ppu), len(oam)) != (0x800, 0x2000, 0x4000, 0x100):
            raise ValueError(f"{label}: truncated emulator memory dump")
        if wram[0xF00] not in (0, 1, 2):
            raise ValueError(f"{label}: unknown squad/lineup font context")
        with Image.open(baseline / f"{label}.png") as first, Image.open(translated / f"{label}.png") as second:
            difference = ImageChops.difference(first.convert("RGB"), second.convert("RGB"))
        if wram[0xF00] != 1:
            if difference.getbbox():
                other_changes.append(label)
            continue
        if ram[0x1A] != 0:
            raise ValueError(f"{label}: squad background font is not mapped to page zero")
        count = ram[0x61D]
        ids = [name_id & 0x7F for name_id in ram[0x61E:0x61E + count]]
        if ids != profile["roster_ids"] or not 0 <= ram[0x5DF] < count:
            raise ValueError(f"{label}: unexpected on-screen squad order or selection")
        selected_id = ids[ram[0x5DF]]
        selected.add(selected_id)
        original_ram = (baseline / f"{label}.ram").read_bytes()
        if any(bool(memory[0x6DE]) != bool(profile_index) for memory in (original_ram, ram)):
            raise ValueError(f"{label}: live squad does not match the selected font profile")
        original_ppu = (baseline / f"{label}.ppu").read_bytes()
        original_oam = (baseline / f"{label}.oam").read_bytes()
        if ppu[:0x1000] != original_ppu[:0x1000]:
            raise ValueError(f"{label}: original squad sprite graphics changed")
        rendered_original_oam = (baseline / f"{label}.cursor-oam").read_bytes()
        rendered_oam = (translated / f"{label}.cursor-oam").read_bytes()
        if (len(original_oam), len(rendered_original_oam), len(rendered_oam)) != (256, 16, 16):
            raise ValueError(f"{label}: truncated cursor OAM dump")
        allowed_cursor = cursor_pixels(original_ram, original_ppu, rendered_original_oam, margin=False)
        allowed_cursor.update(cursor_pixels(ram, ppu, rendered_oam, margin=True))
        fields = [
            (name_id, 1 + 10 * (index // 11), 6 + 2 * (index % 11))
            for index, name_id in enumerate(ids)
        ]
        fields.append((selected_id, 25, 6))
        for _, column, row in fields[:-1]:
            start = 0x2000 + (row + 1) * 32 + column + 5
            digits = original_ppu[start:start + 4]
            if len(digits) == 4 and 0x65 <= digits[0] <= 0x6D and all(0x64 <= tile <= 0x6D for tile in digits):
                if ppu[start:start + 4] != digits:
                    raise ValueError(f"{label}: four-digit stamina was overwritten by a name")
                four_digit_stamina_fields += 1
        draw = ImageDraw.Draw(difference)
        for position in allowed_cursor:
            draw.point(position, fill=0)
        for name_id, column, row in fields:
            text = translations[name_id]
            if not text:
                continue
            expected = text_tiles(text, glyphs, width=ROSTER_NAME_PIXELS)
            actual = []
            for x in range(ROSTER_NAME_PIXELS // 8):
                for y in range(2):
                    tile = ppu[0x2000 + (row + y) * 32 + column + x]
                    offset = 0x1000 + tile * 16
                    actual.append(ppu[offset:offset + 16])
            if actual != expected:
                raise ValueError(f"{label}: wrong rendered glyphs for name {name_id:02X}")
            checked_fields += 1
            draw.rectangle((column * 8, row * 8, column * 8 + ROSTER_NAME_PIXELS - 1, row * 8 + 15), fill=0)
        if difference.getbbox():
            raise ValueError(f"{label}: pixels outside translated names and cursor changed: {difference.getbbox()}")
        checked.append(label)
    if not checked or (profile_index == 1 and selected != set(profile["roster_ids"])):
        raise ValueError("trace did not exercise the required squad selections")
    if (
        any(wram[0xF00:0xF03]) or wram[0xF07] or wram[0xF0F]
        or (translated / "final.chr-ram").read_bytes() != source[0x20010:]
    ):
        raise ValueError("original graphics RAM was not restored on squad exit")
    result = {
        "scope": "squad-name regression only; not a complete localization or full-game compatibility certification",
        "target_sha256": target_hash,
        "profile": profile_index,
        "names_checked": profile["names"],
        "unmapped_ids_kept_japanese": profile["unmapped_ids"],
        "squad_snapshots_checked": checked,
        "rendered_name_fields_checked": checked_fields,
        "name_field_pixels": ROSTER_NAME_PIXELS,
        "four_digit_stamina_fields_checked": four_digit_stamina_fields,
        "selected_header_ids_checked": sorted(selected),
        "cursor": "squad-only margin marker; original moving underline would obscure full-height Chinese glyphs",
        "outside_names_and_cursor_pixels_changed_in_squad": 0,
        "restored_original_chr_bytes": 0x20000,
        "non_squad_screenshot_differences": other_changes,
        "independent_patch_verified": independent_rom is not None,
    }
    return result


def verify_lineup(
    baseline: Path, translated: Path, baseline_rom: Path, profile_index: int,
    independent_rom: Path | None = None, *, story: bool = False,
) -> dict[str, object]:
    source = verified_rom(baseline_rom)
    variant = "story" if story else "roster"
    target = (BUILD / f"Captain_Tsubasa_HK_{variant}.nes").read_bytes()
    report = json.loads((BUILD / f"hk_{variant}_report.json").read_text(encoding="utf-8"))
    target_hash = hashlib.sha256(target).hexdigest()
    if report["target_sha256"] != target_hash:
        raise ValueError("lineup build report describes a different ROM")
    if independent_rom is not None and independent_rom.read_bytes() != target:
        raise ValueError("independently patched ROM differs from the lineup build")
    actions = matching_trace_actions(baseline, translated, source, target)
    translations, originals = squad_names(source)
    profile = report["roster"]["profiles"][profile_index]
    original_words = {}
    for name_id in profile["roster_ids"]:
        word = []
        for code in originals[name_id]:
            bottom, top = decode_glyph(code)
            word.extend((top, bottom))
        if len(word) > 10 or tuple(word + [0] * (10 - len(word))) in original_words:
            raise ValueError("lineup source names are too long or ambiguous")
        original_words[tuple(word + [0] * (10 - len(word)))] = name_id
    glyphs = load_glyphs()
    label_glyphs = lineup_glyphs()
    labels = report["roster"]["lineup"]["labels"]["entries"]
    checked = []
    initial_ids = None
    substituted = False
    reset_to_initial = False
    saw_status = False
    reentered = False
    fields_checked = 0
    labels_checked = 0
    for step in range(len(actions.split(",")) + 1):
        label = f"{step:02}"
        wram = (translated / f"{label}.wram").read_bytes()
        if len(wram) != 0x2000:
            raise ValueError(f"{label}: truncated lineup WRAM")
        if wram[0xF00] not in (0, 1, 2):
            raise ValueError(f"{label}: unknown squad/lineup font context")
        saw_status |= wram[0xF00] == 1
        if wram[0xF00] != 2:
            continue
        reentered |= saw_status
        original_ram, ram = [(folder / f"{label}.ram").read_bytes() for folder in (baseline, translated)]
        if len(original_ram) != 0x800 or len(ram) != 0x800:
            raise ValueError(f"{label}: truncated lineup RAM")
        if ram[0x1C] != 1 or ram[0x1A:0x1C] != bytes(2):
            raise ValueError(f"{label}: unexpected lineup bank or font pages")
        if (
            ram[0x600:0x615] != original_ram[0x600:0x615]
            or ram[0x615] != original_ram[0x615]
            or any(bool(memory[0x6DE]) != bool(profile_index) for memory in (original_ram, ram))
        ):
            raise ValueError(f"{label}: lineup selection or substitution state changed")
        original_ppu, ppu = [(folder / f"{label}.ppu").read_bytes() for folder in (baseline, translated)]
        if len(original_ppu) != 0x4000 or len(ppu) != 0x4000:
            raise ValueError(f"{label}: truncated lineup PPU")
        with Image.open(baseline / f"{label}.png") as first, Image.open(translated / f"{label}.png") as second:
            image = second.convert("RGB")
            difference = ImageChops.difference(first.convert("RGB"), image)
        draw = ImageDraw.Draw(difference)
        ids = []
        for slot in range(len(profile["roster_ids"])):
            row = 6 + 2 * (slot if slot < 11 else slot - 11 + int(slot >= 19))
            column = 6 if slot < 11 else 25
            address = 0x2000 + row * 32 + column
            word = tuple(original_ppu[address + y * 32 + x] for x in range(5) for y in range(2))
            if word not in original_words:
                raise ValueError(f"{label}: unrecognized original lineup name at slot {slot}")
            name_id = original_words[word]
            ids.append(name_id)
            if translations[name_id]:
                rectangle = verify_text_field(
                    label, image, ppu, ppu[0x1000:0x2000], translations[name_id], address, 40, glyphs,
                )
                draw.rectangle(rectangle, fill=0)
                fields_checked += 1
        if sorted(ids) != sorted(profile["roster_ids"]):
            raise ValueError(f"{label}: lineup does not contain the expected squad")
        if initial_ids is None:
            initial_ids = ids
        reset_to_initial |= substituted and ids == initial_ids
        substituted |= ids != initial_ids
        for entry in labels:
            rectangle = verify_text_field(
                label, image, ppu, ppu[0x1000:0x2000], entry["rendered_text"],
                entry["ppu_address"], entry["field_pixels"], label_glyphs,
            )
            draw.rectangle(rectangle, fill=0)
            labels_checked += 1
        oams = [(folder / f"{label}.oam").read_bytes() for folder in (baseline, translated)]
        if any(len(oam) != 256 for oam in oams):
            raise ValueError(f"{label}: truncated lineup OAM")
        for base in (16, 20, 24):
            if (
                oams[0][base] < 239 and oams[1][base] < 239
                and oams[0][base:base + 4] != oams[1][base:base + 4]
            ):
                raise ValueError(f"{label}: native lineup cursor position changed")
        for oam, memory in zip(oams, (original_ppu, ppu)):
            for base in (16, 20, 24):
                y, tile, attributes, x = oam[base:base + 4]
                if y >= 239:
                    continue
                if tile != 1 or attributes != 2:
                    raise ValueError(f"{label}: unexpected native lineup cursor")
                for dy in range(8):
                    bits = memory[16 + dy] | memory[24 + dy]
                    for dx in range(8):
                        if bits & (0x80 >> dx):
                            draw.point((x + dx, y + 1 + dy), fill=0)
        if difference.getbbox():
            raise ValueError(f"{label}: pixels outside lineup names, labels and native cursor changed: {difference.getbbox()}")
        checked.append(label)
    if not checked or not substituted or not reentered:
        raise ValueError("lineup trace must exercise substitution and status-preview reentry")
    if any(wram[0xF00:0xF03]) or wram[0xF07] or (translated / "final.chr-ram").read_bytes() != source[0x20010:]:
        raise ValueError("original graphics were not restored after leaving lineup")
    return {
        "scope": "lineup names and six labels; NOT global localization",
        "target_sha256": target_hash, "profile": profile_index,
        "lineup_snapshots_checked": checked, "rendered_name_fields_checked": fields_checked,
        "rendered_label_fields_checked": labels_checked,
        "substitution_verified": substituted, "status_preview_reentry_verified": reentered,
        "reset_to_initial_lineup_verified": reset_to_initial,
        "outside_names_labels_and_native_cursor_changed_pixels": 0,
        "restored_original_chr_bytes": 0x20000, "independent_patch_verified": independent_rom is not None,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify the experimental squad names against recorded Mesen output.")
    parser.add_argument("baseline", type=Path)
    parser.add_argument("translated", type=Path)
    parser.add_argument("--baseline-rom", type=Path, required=True)
    parser.add_argument("--profile", type=int, choices=(0, 1), required=True)
    parser.add_argument("--independent-rom", type=Path)
    parser.add_argument("--story", action="store_true", help="Verify the roster in the combined story build.")
    parser.add_argument("--lineup", action="store_true", help="Verify lineup names, substitution, preview reentry and exit.")
    args = parser.parse_args()
    try:
        result = (verify_lineup if args.lineup else verify)(
            args.baseline, args.translated, args.baseline_rom, args.profile,
            args.independent_rom, story=args.story,
        )
        name = "lineup_verification_report.json" if args.lineup else (
            "roster_verification_report.json" if args.story else "verification_report.json"
        )
        (args.translated / name).write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    except (OSError, KeyError, ValueError) as error:
        parser.exit(1, f"roster verification failed: {error}\n")
    print(json.dumps(result, ensure_ascii=True))


if __name__ == "__main__":
    main()
