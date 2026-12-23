import argparse
import hashlib
import json
import re
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

from ct1_names import decode_glyph, verified_rom
from match_labels import MATCH_SLOTS, match_font_page, match_label_glyphs, match_packet, match_rendering_control, pass_font_page
from intro_text import intro_packets, intro_rendering_control, intro_translations
from roster_font import load_glyphs
from verify_intro import verify_intro_frame
from verify_roster import matching_trace_actions
from verify_story import verify_text_field
from title_text import title_rendering_control
from verify_title import verify_title_frame


ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"


def native_row_visible(image: Image.Image, font: bytes, tiles: bytes, address: int) -> bool:
    x, y = (address - 0x2000) % 32 * 8, (address - 0x2000) // 32 * 8 - 2
    return all(
        image.getpixel((x + column * 8 + dx, y + dy))
        == ((255, 254, 255) if font[tile * 16 + 8 + dy] & (0x80 >> dx) else (0, 0, 0))
        for column, tile in enumerate(tiles) for dy in range(8) for dx in range(8)
    )


def verify_match(
    baseline: Path, translated: Path, baseline_rom: Path, independent_rom: Path,
    *, rendering_control: Path, require_pass: bool = False,
) -> dict[str, object]:
    source = verified_rom(ROOT / "Captain Tsubasa (Japan).nes")
    previous = baseline_rom.read_bytes()
    target = (BUILD / "Captain_Tsubasa_HK_story.nes").read_bytes()
    report = json.loads((BUILD / "hk_story_report.json").read_text(encoding="utf-8"))
    digest = hashlib.sha256(target).hexdigest()
    if report["target_sha256"] != digest or independent_rom.read_bytes() != target:
        raise ValueError("match report or independent patch does not match the current ROM")
    control = (BUILD / "Captain_Tsubasa_HK_match_control.nes").read_bytes()
    if (
        control != title_rendering_control(source, intro_rendering_control(source, match_rendering_control(source, target)))
        or hashlib.sha256(control).hexdigest() != report["match_rendering_control_sha256"]
    ):
        raise ValueError("bitmap-only rendering control does not match the current ROM")
    actions = matching_trace_actions(baseline, translated, previous, target)
    matching_trace_actions(rendering_control, translated, control, target)
    for folder in (baseline, rendering_control, translated):
        manifest = json.loads((folder / "trace_manifest.json").read_text(encoding="utf-8"))
        if not manifest.get("trace_match"):
            raise ValueError("match verification requires the dedicated runtime observer")
        calibration = re.fullmatch(
            r"tile=64 callback_reads=(\d+) counter_reads=(\d+)\n",
            (folder / "match_observer_calibration.txt").read_text(encoding="utf-8"),
        )
        if calibration is None or int(calibration[1]) <= 0 or calibration[1] != calibration[2]:
            raise ValueError("match CHR access-counter calibration failed")
        clears = (folder / "match_screen_clears.txt").read_text(encoding="utf-8")
        if re.fullmatch(r"frame=\d+(?:\nframe=\d+)*", clears) is None:
            raise ValueError("match trace did not observe a genuine native screen clear")
    if (
        (rendering_control / "match_screen_clears.txt").read_bytes()
        != (translated / "match_screen_clears.txt").read_bytes()
    ):
        raise ValueError("native screen-clear timing changed against rendering control")
    if (baseline / "match_padding_access.txt").read_text(encoding="utf-8"):
        raise ValueError("native match accessed the helper's candidate padding")
    observed_slots = {
        int(value, 16) for value in (baseline / "match_observer_slots.txt").read_text(encoding="utf-8").split()
    }
    if observed_slots != set(range(256)):
        raise ValueError("native match observer did not cover the complete physical font page")
    used = {
        int(value, 16) for value in re.findall(
            r"tile=([0-9A-F]{2})", (baseline / "match_glyph_usage.txt").read_text(encoding="utf-8")
        )
    }
    if 0x64 not in used or used & set(MATCH_SLOTS):
        raise ValueError("native match font reads do not support the reserved tile budget")
    words, packet, labels = match_packet(source)
    if labels != report["match_labels"]:
        raise ValueError("match-label report does not match the current translations")
    native_font = source[0x20010:0x21010]
    match_font = match_font_page(source)
    control_font = bytearray(native_font)
    for offset in range(1, len(packet), 17):
        tile = packet[offset]
        start = 16 + 2 * 0x4000 + 0x3E20 + offset + 1
        control_font[tile * 16:tile * 16 + 16] = control[start:start + 16]
    fonts = {1: match_font, 2: pass_font_page(source)}
    pass_control_font = control_font.copy()
    delta = bytes.fromhex(labels["pass_prompt"]["packet_hex"])
    for offset in range(1, len(delta), 17):
        tile = delta[offset]
        start = 16 + 2 * 0x4000 + 0x3D80 + offset + 1
        pass_control_font[tile * 16:tile * 16 + 16] = control[start:start + 16]
    control_fonts = {1: control_font, 2: pass_control_font}
    glyphs = load_glyphs()
    label_glyphs = match_label_glyphs()
    intro_profiles = intro_packets(source, intro_translations(source))
    seen = set()
    checked = []
    checked_prompts = []
    numeric = 0
    active_seen = False
    restored = False
    restored_snapshots = []
    loading_snapshots = []
    last_active_context = 0
    last_flag = 0
    profile_sequence = []
    for index in range(len(actions.split(",")) + 1):
        label = f"{index:02}"
        old_ram = (rendering_control / f"{label}.ram").read_bytes()
        ram = (translated / f"{label}.ram").read_bytes()
        wram = (translated / f"{label}.rendered.wram").read_bytes()
        current_wram = (translated / f"{label}.wram").read_bytes()
        if (
            len(ram) != 0x800 or len(old_ram) != 0x800
            or len(wram) != 0x2000 or len(current_wram) != 0x2000
        ):
            raise ValueError(f"{label}: truncated game-state dump")
        if ram[0x600:0x616] != old_ram[0x600:0x616]:
            raise ValueError(f"{label}: native event/control phases changed")
        if ram[0x300:0x400] != old_ram[0x300:0x400] or ram[0x5BA:0x5BC] != old_ram[0x5BA:0x5BC]:
            raise ValueError(f"{label}: native queue entropy or RNG state changed")
        flag = wram[0xF0C]
        last_flag = current_wram[0xF0C]
        if flag not in (0, 1, 2) or last_flag not in (0, 1, 2):
            raise ValueError(f"{label}: unknown match font context")
        if flag and (not profile_sequence or profile_sequence[-1] != flag):
            profile_sequence.append(flag)
        font = (translated / f"{label}.rendered.font-chr").read_bytes()
        old_font = (rendering_control / f"{label}.rendered.font-chr").read_bytes()
        if len(font) != 4096 or len(old_font) != 4096:
            raise ValueError(f"{label}: truncated physical font page")
        if flag:
            active_seen = True
            last_active_context = flag
            if old_font != control_fonts[flag] or font != fonts[flag]:
                raise ValueError(f"{label}: wrong match font or modified native glyphs")
        with Image.open(rendering_control / f"{label}.png") as first, Image.open(translated / f"{label}.png") as second:
            original, image = first.convert("RGB"), second.convert("RGB")
        if not flag and active_seen:
            if font == old_font == native_font:
                restored = True
                restored_snapshots.append(label)
            else:
                # The cache is invalidated before the ordered native upload finishes.
                if image.getbbox() or original.getbbox():
                    raise ValueError(f"{label}: original font was not restored on native screen clear")
                for folder in (translated, rendering_control):
                    state = dict(
                        line.split("=", 1)
                        for line in (folder / f"{label}.state").read_text(encoding="utf-8").splitlines()
                    )
                    if (
                        state["ppu.mask.backgroundEnabled"] != "false"
                        or state["ppu.mask.spritesEnabled"] != "false"
                        or not 0x6000 <= int(state["cpu.pc"]) < 0x6200
                    ):
                        raise ValueError(f"{label}: incomplete native font outside a blanked graphics reload")
                # Both dumps must share one native-prefix/previous-font-tail boundary.
                lower, upper = 0, len(native_font)
                for actual, previous_font in (
                    (font, fonts[last_active_context]), (old_font, control_fonts[last_active_context]),
                ):
                    lower = max(lower, max(
                        (index + 1 for index, (a, b) in enumerate(zip(actual, previous_font)) if a != b),
                        default=0,
                    ))
                    upper = min(upper, next(
                        (index for index, (a, b) in enumerate(zip(actual, native_font)) if a != b),
                        len(native_font),
                    ))
                if lower > upper:
                    raise ValueError(f"{label}: blanked font is not an exact ordered native reload")
                loading_snapshots.append(label)
        difference = ImageChops.difference(original, image)
        draw = ImageDraw.Draw(difference)
        ppu = (translated / f"{label}.rendered.ppu").read_bytes()
        old_ppu = (rendering_control / f"{label}.rendered.ppu").read_bytes()
        if len(ppu) != 0x4000 or len(old_ppu) != 0x4000:
            raise ValueError(f"{label}: truncated nametable dump")
        intro_flag = wram[0xF1B]
        if intro_flag == 6:
            rectangles = verify_title_frame(source, label, ppu)
            if rectangles != verify_title_frame(source, label, old_ppu, inverted=True):
                raise ValueError(f"{label}: title fields changed against bitmap-only control")
            for rectangle in rectangles:
                draw.rectangle(rectangle, fill=0)
        elif intro_flag:
            if intro_flag not in range(1, 6):
                raise ValueError(f"{label}: unknown intro font context")
            rectangles, fields = verify_intro_frame(source, label, image, ppu, intro_profiles[intro_flag - 1])
            old_rectangles, old_fields = verify_intro_frame(
                source, label, original, old_ppu, intro_profiles[intro_flag - 1], inverted=True,
            )
            if rectangles != old_rectangles or fields != old_fields:
                raise ValueError(f"{label}: intro field visibility changed against bitmap-only control")
            for rectangle in rectangles:
                draw.rectangle(rectangle, fill=0)
        if flag:
            for entry_index, entry in enumerate(labels["entries"]):
                name_id = entry["name_id"]
                queued_top = words[entry_index * 16:entry_index * 16 + 8:2]
                queued_bottom = words[entry_index * 16 + 1:entry_index * 16 + 8:2]
                for upper in (0x2273, 0x22B3, 0x22F3, 0x2333):
                    rows = tuple(
                        row for row, queued in enumerate((queued_top, queued_bottom))
                        if old_ppu[upper + row * 32:upper + row * 32 + 4] == queued
                        and native_row_visible(original, control_fonts[flag], queued, upper + row * 32)
                    )
                    if not rows:
                        continue
                    bounds = verify_text_field(
                        label, image, ppu, font, entry["zh_hk"], upper, 32, label_glyphs,
                        rows=rows, pixel_y_offset=-2,
                    )
                    draw.rectangle(bounds, fill=0)
                    seen.add(name_id)
                    checked.append({
                        "snapshot": label, "name_id": name_id, "ppu_address": upper,
                        "pixel_bounds": list(bounds), "visible_rows": list(rows),
                    })
            prompt = labels["prompt" if flag == 1 else "pass_prompt"]
            prompt_words = bytes.fromhex(prompt["words_hex"])
            top, bottom = prompt_words[::2], prompt_words[1::2]
            for upper in (0x222B, 0x226B):
                rows = tuple(
                    row for row, tiles in enumerate((top, bottom))
                    if old_ppu[upper + row * 32:upper + row * 32 + 6] == tiles
                    and native_row_visible(original, control_fonts[flag], tiles, upper + row * 32)
                )
                if not rows:
                    continue
                bounds = verify_text_field(
                    label, image, ppu, font, prompt["zh_hk"], upper, prompt["body_pixels"], glyphs,
                    rows=rows, pixel_y_offset=-2,
                )
                for row in rows:
                    if not native_row_visible(
                        image, native_font, bytes((decode_glyph(0x37)[1 - row],)),
                        upper + 3 + row * 32,
                    ):
                        raise ValueError(f"{label}: native prompt question mark changed")
                draw.rectangle(bounds, fill=0)
                checked_prompts.append({
                    "snapshot": label, "ppu_address": upper, "visible_rows": list(rows),
                    "pixel_bounds": list(bounds), "font_context": flag,
                })
            for row in (20, 22, 24, 26):
                for column in range(24, 28):
                    address = 0x2000 + row * 32 + column
                    tile = old_ppu[address]
                    if 0x64 <= tile < 0x6E:
                        if ppu[address] != tile:
                            raise ValueError(f"{label}: native HUD digit changed")
                        numeric += 1
        if ppu[0x2000:] != old_ppu[0x2000:]:
            raise ValueError(f"{label}: native nametable or palette changed")
        if difference.getbbox():
            raise ValueError(f"{label}: nonlabel pixels changed: {difference.getbbox()}")
    if (
        seen != {0x51, 0x52}
        or {field["ppu_address"] for field in checked_prompts} != {0x222B, 0x226B}
        or not restored
    ):
        raise ValueError("trace must show both labels, both Chinese prompt layouts and a genuine screen clear")
    if require_pass and (
        not any(
            field["font_context"] == 2 and field["visible_rows"] == [0, 1]
            for field in checked_prompts
        )
        or not any(profile_sequence[index:index + 3] == [1, 2, 1] for index in range(len(profile_sequence) - 2))
    ):
        raise ValueError("trace must show the complete pass-recipient question and a howdo/pass/howdo font transition")
    original_chr = (rendering_control / "final.chr-ram").read_bytes()
    final_chr = (translated / "final.chr-ram").read_bytes()
    if len(original_chr) != 131072 or len(final_chr) != 131072:
        raise ValueError("trace did not dump complete graphics RAM")
    expected_chr = bytearray(source[0x20010:])
    expected_control_chr = bytearray(expected_chr)
    if last_flag:
        expected_chr[:4096] = fonts[last_flag]
        expected_control_chr[:4096] = control_fonts[last_flag]
    if original_chr != expected_control_chr:
        raise ValueError("rendering control did not restore exact native graphics or its active font")
    if final_chr != expected_chr:
        raise ValueError("unexpected graphics changes outside the active match font")
    result = {
        "target_sha256": digest, "baseline_sha256": hashlib.sha256(previous).hexdigest(),
        "rendering_control_sha256": hashlib.sha256(control).hexdigest(),
        "pixel_comparison_reference": "complemented match text, intro and title bitmap-only control; identical code and queue IDs",
        "queue_entropy_and_rng_state_unchanged_vs_rendering_control": True,
        "snapshots_checked": len(actions.split(",")) + 1, "rendered_label_fields_checked": len(checked),
        "native_hud_digit_tiles_checked": numeric, "native_control_phases_unchanged": True,
        "outside_labels_changed_pixels": 0, "native_screen_clear_restoration_verified": restored,
        "native_font_restored_snapshots": restored_snapshots,
        "native_font_loading_snapshots": loading_snapshots,
        "rendered_prompt_fields_checked": len(checked_prompts), "prompt_fields": checked_prompts,
        "match_font_profile_sequence": profile_sequence,
        "pass_recipient_fields_checked": sum(field["font_context"] == 2 for field in checked_prompts),
        "final_chr_bytes_checked": len(final_chr), "final_match_font_active": bool(last_flag),
        "final_native_graphics_equal_bytes": sum(
            actual == native for actual, native in zip(final_chr, source[0x20010:])
        ),
        "fields": checked,
    }
    (translated / "match_verification_report.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify match labels and prompt profiles against bitmap-only control.")
    parser.add_argument("baseline", type=Path)
    parser.add_argument("translated", type=Path)
    parser.add_argument("--baseline-rom", type=Path, required=True)
    parser.add_argument("--independent-rom", type=Path, required=True)
    parser.add_argument("--rendering-control", type=Path, required=True)
    parser.add_argument("--require-pass", action="store_true", help="Require a complete pass question and return to howdo.")
    args = parser.parse_args()
    try:
        result = verify_match(
            args.baseline, args.translated, args.baseline_rom, args.independent_rom,
            rendering_control=args.rendering_control, require_pass=args.require_pass,
        )
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.exit(1, f"match verification failed: {error}\n")
    print(json.dumps({key: value for key, value in result.items() if key not in ("fields", "prompt_fields")}, indent=2))


if __name__ == "__main__":
    main()
