import hashlib
import json
import re
import runpy
import shutil
import sys
import unittest
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from extract_story_text import (
    REFERENCE_ROM_SHA256, decode_indexed_message, extract_dialogue_lines, extract_indexed_messages, extract_intro_captions,
    extract_match_overlays, extract_match_prompts, extract_match_shots, extract_meeting_dialogue, extract_meeting_menu,
    extract_opening_dialogue, parse_reference_catalog,
)
from ct1_names import decode_glyph, verified_rom
from build_story import OPENING_COLUMNS, OPENING_PROTECTED, opening_translations
from intro_text import INTRO_SLOTS, intro_font_page, intro_packets, intro_translations
from roster_font import load_glyphs, text_tiles
from match_labels import install_match_labels, match_font_page, match_label_glyphs, match_packet, match_rendering_control, pass_font_page
from test_chr_ram import GraphicsBus, call, run_until
from py65.devices.mpu6502 import MPU
from verify_story import verify
from verify_match import verify_match
from verify_intro import verify_intro
from verify_roster import verify as verify_roster, verify_lineup
from text_controls import translation_parts, visible_text
from title_text import title_font_page, title_packet, title_translations


validate_catalog = runpy.run_path(str(ROOT / "scripts" / "04_validate_text.py"))["validate_catalog"]


@unittest.skipUnless((ROOT / "Captain Tsubasa (Japan).nes").exists(), "requires the local, untracked source ROM")
class StoryTextTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = verified_rom(ROOT / "Captain Tsubasa (Japan).nes")

    def test_extracts_the_five_lines_cross_checked_against_ppu_nametable(self):
        entries = extract_opening_dialogue(self.source)
        self.assertEqual(len(entries), 5)
        self.assertEqual(
            [entry["ppu_address"] for entry in entries],
            [0x2222, 0x2263, 0x22A3, 0x22E3, 0x2323],
        )
        self.assertEqual(
            [entry["text_cpu_address"] for entry in entries],
            [0xFD32, 0xFD4B, 0xFD65, 0xFD7D, 0xFD96],
        )
        self.assertEqual([entry["length"] for entry in entries], [24, 25, 23, 24, 7])
        self.assertEqual(
            entries[0]["raw_jp"],
            "「ヘーイ！ きょうもげんきに ドリブッてるかい！",
        )
        self.assertTrue(entries[1]["raw_jp"].startswith("ぜんこくちゅうがくせい"))
        self.assertEqual(entries[2]["unresolved_codes"], [])
        self.assertEqual(entries[1]["unresolved_codes"], [])

    def test_rejects_a_modified_or_unverified_rom(self):
        modified = bytearray(self.source)
        modified[0x17D42] ^= 1
        with self.assertRaisesRegex(ValueError, "SHA-1 mismatch"):
            extract_opening_dialogue(bytes(modified))
        with self.assertRaisesRegex(ValueError, "SHA-1 mismatch"):
            extract_match_shots(bytes(modified))
        with self.assertRaisesRegex(ValueError, "SHA-1 mismatch"):
            extract_match_prompts(bytes(modified))
        with self.assertRaisesRegex(ValueError, "SHA-1 mismatch"):
            extract_intro_captions(bytes(modified))
        with self.assertRaisesRegex(ValueError, "SHA-1 mismatch"):
            extract_dialogue_lines(bytes(modified))
        with self.assertRaisesRegex(ValueError, "SHA-1 mismatch"):
            extract_match_overlays(bytes(modified))

    def test_match_overlay_catalog_matches_all_native_controls_operands_and_literal_reads(self):
        for entry in extract_match_overlays(self.source):
            with self.subTest(stream=entry["id"]):
                bus = GraphicsBus(self.source[16:0x20010])
                bus.bank = bus.ram[0x1C] = 2
                bus.ram[2:4] = bytes.fromhex("0007")
                bus.ram[0x0A:0x0C] = entry["descriptor_cpu_address"].to_bytes(2, "little")
                bus.ram[8] = 1
                cpu = MPU(memory=bus, pc=0xC66B)
                cpu.x = entry["descriptor_prefix"]
                cpu.stPushWord(0x7FFE)
                controls, literals = [], []
                for _ in range(50000):
                    if cpu.pc == 0x7FFF:
                        break
                    if cpu.pc == 0xC68B:
                        literals.append((bus.ram[0x0D] - 1, cpu.a))
                    if cpu.pc == 0xC693:
                        operands = ""
                        if cpu.a == 0xFC:
                            operands = f"{bus[entry['descriptor_cpu_address'] + bus.ram[0x0D] + 1]:02X}"
                        controls.append({
                            "offset": bus.ram[0x0D] - 2,
                            "opcode": f"{cpu.a:02X}", "operands_hex": operands,
                        })
                    cpu.step()
                else:
                    self.fail(f"native overlay VM did not return: PC={cpu.pc:04X}")
                self.assertEqual(controls, entry["controls"] + [{
                    "offset": entry["length"], "opcode": "FF", "operands_hex": "",
                }])
                raw = bytes.fromhex(entry["raw_hex"])
                rebuilt = bytearray(len(raw))
                covered = set()
                for offset, code in literals:
                    rebuilt[offset] = code
                    covered.add(offset)
                for control in controls[:-1]:
                    offset = control["offset"]
                    encoded = bytes.fromhex("FF" + control["opcode"] + control["operands_hex"])
                    rebuilt[offset:offset + len(encoded)] = encoded
                    covered.update(range(offset, offset + len(encoded)))
                self.assertEqual(covered, set(range(len(raw))))
                self.assertEqual(bytes(rebuilt), raw)
                offset = entry["file_offset"]
                self.assertEqual(bytes((entry["descriptor_prefix"],)) + raw + b"\xFF\xFF",
                                 self.source[offset - 1:offset + len(raw) + 2])
                self.assertEqual(entry["unresolved_codes"], [])

    def test_all_dialogue_groups_match_native_record_reader_and_both_glyph_rows(self):
        entries = extract_dialogue_lines(self.source)
        for entry in entries:
            with self.subTest(group=entry["group_id"], record=entry["record_index"]):
                bus = GraphicsBus(self.source[16:0x20010])
                bus.bank = 5
                cpu = MPU(memory=bus, pc=0xE515)
                cpu.a = entry["group_id"]
                run_until(cpu, 0xE525, 100)
                group = bus.ram[0xA6] | (bus.ram[0xA7] << 8)
                self.assertEqual(group + entry["record_index"] * 4, entry["table_cpu_address"])
                bus.ram[0xA9] = entry["record_index"]
                cpu.pc = 0xE52E
                run_until(cpu, 0xE575, 100)
                self.assertEqual(bus.ram[0x00] | (bus.ram[0x01] << 8), entry["text_cpu_address"])
                self.assertEqual(bus.ram[0x33B] | (bus.ram[0x33C] << 8), entry["ppu_address"])
                self.assertEqual(bus.ram[0x33A], entry["length"])
                run_until(cpu, 0xE595, 10000)
                glyphs = [decode_glyph(code) for code in bytes.fromhex(entry["raw_hex"])]
                length = entry["length"]
                self.assertEqual(bytes(bus.ram[0x33D:0x33D + length]), bytes(glyph[0] for glyph in glyphs))
                self.assertEqual(bytes(bus.ram[0x340 + length:0x340 + length * 2]), bytes(glyph[1] for glyph in glyphs))

    def test_intro_font_specific_text_matches_the_real_typewriter_and_original_scenes(self):
        entries = extract_intro_captions(self.source)
        self.assertEqual([entry["raw_jp"] for entry in entries], [
            "あいつの ともだちは、サッカーボール。",
            "あいつが すきなのは、サッカー。",
            "あいつは、キャプテンつばさ。",
            "つばさの たたかいは、せかいへ。",
            "「ロベルト、おれ、せかいへいくよ。」",
            "つばさを のせた ひこうきは、",
            "おおぞら たかく とびたった。",
        ])
        for block in range(5):
            bus = GraphicsBus(self.source[16:0x20010])
            bus.bank = 1
            bus.ram[0x1E] = block
            cpu = MPU(memory=bus)
            expected = []
            for entry in entries:
                if entry["block_id"] != block:
                    continue
                for column, code in enumerate(bytes.fromhex(entry["raw_hex"])):
                    bottom, top = decode_glyph(code)
                    address = entry["ppu_address"] + column
                    expected.append(
                        bytes((1, address & 255, address >> 8, bottom,
                               1, (address - 32) & 255, (address - 32) >> 8, top))
                    )
            actual = []
            for frame in range(5 * len(expected)):
                bus.ram[0x339] = 0
                call(cpu, 0xC3D5 if not frame else 0xC3EC)
                if bus.ram[0x339]:
                    self.assertEqual(bus.ram[0x339], 8)
                    actual.append(bytes(bus.ram[0x33A:0x342]))
                if not bus.ram[0x1D]:
                    break
            self.assertEqual(actual, expected)
            self.assertEqual(bus.ram[0x1D], 0)

        scenes = (
            ("qa-intro-title-original", "00"), ("qa-intro-title-original", "01"),
            ("qa-intro-title-original", "02"), ("qa-intro-quote-original", "05"),
            ("qa-intro-quote-original", "05"), ("qa-intro-title-original", "05"),
            ("qa-intro-title-original", "05"),
        )
        for entry, (folder, snapshot) in zip(entries, scenes):
            path = ROOT / "build" / folder
            manifest = json.loads((path / "trace_manifest.json").read_text(encoding="utf-8"))
            self.assertTrue(manifest["completed"] and manifest["wait_for_game_boot"])
            self.assertEqual(manifest["rom_sha256"], hashlib.sha256(self.source).hexdigest())
            ppu = (path / f"{snapshot}.ppu").read_bytes()
            self.assertEqual(ppu[0x1000:0x2000], self.source[0x3F010:0x40010])
            self.assertFalse(set(ppu[0x2000:0x23C0]) & set(INTRO_SLOTS))
            with Image.open(path / f"{snapshot}.png") as source_image:
                image = source_image.convert("RGB")
            for column, code in enumerate(bytes.fromhex(entry["raw_hex"])):
                for row, tile in enumerate(reversed(decode_glyph(code))):
                    address = entry["ppu_address"] - 32 + row * 32 + column
                    self.assertEqual(ppu[address], tile)
                    bitmap = ppu[0x1000 + tile * 16:0x1010 + tile * 16]
                    for y in range(8):
                        for x in range(8):
                            value = (
                                ((bitmap[y] >> (7 - x)) & 1)
                                | (((bitmap[y + 8] >> (7 - x)) & 1) << 1)
                            )
                            self.assertIn(value, (0, 3))
                            self.assertEqual(
                                image.getpixel((address % 32 * 8 + x, (address - 0x2000) // 32 * 8 + y)),
                                (255, 254, 255) if value else (0, 0, 0),
                            )

    def test_shooting_catalog_matches_native_move_buffers_and_both_queue_rows(self):
        entries = extract_match_shots(self.source)
        self.assertEqual({entry["shot_id"] for entry in entries}, set(range(18)))
        for entry in entries:
            for row in (0, 1):
                with self.subTest(shot_id=entry["shot_id"], row=row):
                    bus = GraphicsBus(self.source[16:0x20010])
                    bus.bank = 2
                    bus.ram[0x681:0x69E] = b"\xAA" * 29
                    bus.ram[0x699] = entry["shot_id"]
                    cpu = MPU(memory=bus)
                    call(cpu, 0xC7AA)
                    raw = bytes.fromhex(entry["raw_hex"])
                    self.assertEqual(bytes(bus.ram[0x681:0x682 + len(raw)]), bytes((len(raw),)) + raw)
                    self.assertEqual(bus.ram[0x682 + len(raw)], 0xAA)
                    self.assertEqual(bytes(bus.ram[0x65:0x69]), bytes((0x81, 6, 1, len(raw))))
                    bus.ram[0x08] = row
                    call(cpu, 0xC926)
                    self.assertEqual(
                        bytes(bus.ram[0x33D:0x33D + len(raw)]),
                        bytes(decode_glyph(code)[0 if row == 0 else 1] for code in raw),
                    )

    @unittest.skipUnless(
        all((ROOT / "build" / folder / "match-text-sources.txt").exists() for folder in (
            "qa-match-prompts-full-original", "qa-match-prompt-left-original",
        )),
        "requires original-ROM literal prompt traces",
    )
    def test_literal_prompt_traces_match_original_vm_sources_and_both_rows(self):
        seen = set()
        prompts = {
            entry["descriptor_cpu_address"]: entry for entry in extract_match_prompts(self.source)
        }
        shots = {entry["shot_id"]: entry for entry in extract_match_shots(self.source)}
        for folder in ("qa-match-prompts-full-original", "qa-match-prompt-left-original"):
            path = ROOT / "build" / folder
            manifest = json.loads((path / "trace_manifest.json").read_text(encoding="utf-8"))
            self.assertTrue(manifest["completed"] and manifest["trace_text"])
            self.assertEqual(manifest["rom_sha256"], hashlib.sha256(self.source).hexdigest())
            lines = (path / "match-text-sources.txt").read_text(encoding="utf-8").splitlines()
            self.assertLess(len(lines), 5000)
            for line in lines:
                fields = dict(re.findall(r"(\w+)=([0-9A-F]+)", line))
                if fields["pc"] == "C65A":
                    descriptor = int(fields["descriptor"], 16)
                    index = int(fields["index"], 16)
                    address = int(fields["source"], 16)
                    self.assertIn(descriptor, prompts)
                    self.assertIn(index, range(1, prompts[descriptor]["length"] + 1))
                    self.assertEqual(address, descriptor + index)
                    self.assertEqual(
                        int(fields["byte"], 16), self.source[0x8010 + address - 0xC000],
                    )
                    seen.add((descriptor, int(fields["row"], 16), index))
                else:
                    self.assertEqual(fields["pc"], "C7D7")
                    entry = shots[int(fields["move"], 16)]
                    raw = bytes.fromhex(entry["raw_hex"])
                    buffer = bytes.fromhex(line.split(" buffer=")[1])
                    self.assertEqual(fields["source65"], "0681")
                    self.assertEqual(buffer[:len(raw) + 1], bytes((len(raw),)) + raw)
        self.assertEqual(
            seen, {(descriptor, row, index)
                   for descriptor, entry in prompts.items() for row in (0, 1)
                   for index in range(1, entry["length"] + 1)},
        )

    def test_opening_translation_covers_each_extracted_line(self):
        raw_ids = {entry["id"] for entry in extract_opening_dialogue(self.source)}
        translations = json.loads((ROOT / "text" / "zh_hk" / "opening_dialogue.json").read_text(
            encoding="utf-8"
        ))
        self.assertEqual({entry["id"] for entry in translations}, raw_ids)
        self.assertTrue(all(entry["zh_hk"].strip() for entry in translations))

    def test_intro_packets_fit_every_original_field_and_reject_overflow_or_unsafe_tiles(self):
        texts = intro_translations(self.source)
        glyphs = load_glyphs()
        packets = intro_packets(self.source, texts)
        for packet, report in packets:
            font = intro_font_page(self.source, packet)
            for line in report["lines"]:
                rendered = text_tiles(line["zh_hk"], glyphs, width=line["columns"] * 8)
                for column, bitmap in enumerate(rendered):
                    tile = packet[line["code_start"] * 2 + column]
                    self.assertEqual(font[tile * 16:tile * 16 + 16], bitmap[8:] * 2)
            self.assertEqual(font[:0x800], self.source[0x3F010:0x3F810])
            self.assertEqual(font[0xFF0:], self.source[0x40000:0x40010])
        with self.assertRaisesRegex(ValueError, "152-pixel"):
            intro_packets(self.source, [texts[0] + "足" * 20, *texts[1:]])
        unsafe = bytearray(packets[0][0])
        unsafe[0x81] = 0xFF
        with self.assertRaisesRegex(ValueError, "picture-safe"):
            intro_font_page(self.source, bytes(unsafe))
        with self.assertRaisesRegex(ValueError, "record count"):
            intro_font_page(self.source, packets[0][0][:-1])

    def test_extracts_indexed_message_table_and_preserves_control_bytes(self):
        messages = extract_indexed_messages(self.source)
        self.assertEqual(len(messages), 44)
        first = messages[0]
        self.assertEqual(first["text_cpu_address"], 0xE836)
        self.assertEqual(first["table_flags_hex"], "FF13")
        selected = messages[16]
        self.assertEqual(selected["text_cpu_address"], 0xEB03)
        self.assertEqual(selected["raw_hex"], "1F2D14F93D1E560B310D2D2C051302FD36")
        self.assertIn("[CTRL:F9:3D]", selected["raw_jp"])
        self.assertIn("[CTRL:FD]！", selected["raw_jp"])
        self.assertTrue(all(not message["unresolved_codes"] for message in messages))
        self.assertEqual(messages[-1]["text_cpu_address"], 0xEDDE)

    def test_control_operands_are_not_decoded_as_visible_japanese(self):
        decoded, unknown, controls = decode_indexed_message(bytes.fromhex("1FF93DFA01FD36"))
        self.assertEqual(decoded, "み[CTRL:F9:3D][CTRL:FA:01][CTRL:FD]！")
        self.assertEqual(unknown, [])
        self.assertEqual(
            controls, [
                {"offset": 1, "opcode": "F9", "operands_hex": "3D"},
                {"offset": 3, "opcode": "FA", "operands_hex": "01"},
                {"offset": 5, "opcode": "FD", "operands_hex": ""},
            ]
        )
        for raw in (b"\xf9", b"\xfa"):
            with self.assertRaisesRegex(ValueError, "missing operand"):
                decode_indexed_message(raw)
        with self.assertRaisesRegex(ValueError, "unverified indexed-message control"):
            decode_indexed_message(b"\xf0")
        bus = GraphicsBus(self.source[16:0x20010])
        bus.bank = 6
        cpu = MPU(memory=bus)
        bus.ram[0xD3:0xD6] = bytes.fromhex("03 EB 04")
        bus.ram[0xDE:0xE0] = bytes.fromhex("23 22")
        call(cpu, 0xD6A7)
        self.assertEqual(bus.ram[0xD5], 5)
        self.assertEqual(bus.ram[0xDE:0xE0], bytes.fromhex("60 22"))
        bus.ram[0x700:0x703] = bytes.fromhex("FA 01 36")
        bus.ram[0xD3:0xD6] = bytes.fromhex("00 07 01")
        call(cpu, 0xD5C2)
        self.assertEqual(bus.ram[0xDD], 2)
        self.assertEqual(bus.ram[0x71B], 1)
        self.assertEqual(bus.ram[0x6C8:0x6CC], bytes.fromhex("11 63 0A FF"))

    def test_fixed_meeting_greeting_matches_the_actual_original_nametable(self):
        greeting, = extract_meeting_dialogue(self.source)
        self.assertEqual(greeting["raw_jp"], "よし みんなきけ")
        self.assertEqual(greeting["text_cpu_address"], 0xEF08)
        self.assertEqual(greeting["controls"], [])
        path = ROOT / "build" / "qa-story-original" / "07.ppu"
        if path.exists():
            ppu = path.read_bytes()
            for index, code in enumerate(bytes.fromhex(greeting["raw_hex"])):
                bottom, top = decode_glyph(code)
                self.assertEqual((ppu[0x2084 + index], ppu[0x20A4 + index]), (top, bottom))

    def test_meeting_menu_matches_both_recorded_layouts_and_the_real_queued_writer(self):
        entries = extract_meeting_menu(self.source)
        translated = json.loads((ROOT / "text" / "zh_hk" / "meeting_menu.json").read_text(
            encoding="utf-8"
        ))
        self.assertEqual(validate_catalog(entries, translated, load_glyphs(), 48), [])
        for layout, folder, label in (
            ("3", "qa-meeting-menu-original", "05"),
            ("4", "qa-meeting-menu-all-japan-original", "27"),
        ):
            path = ROOT / "build" / folder / f"{label}.ppu"
            ppu = path.read_bytes() if path.exists() else None
            for entry in entries:
                address = entry["layouts"].get(layout)
                if address is None:
                    continue
                with self.subTest(layout=layout, text_id=entry["id"]):
                    raw = bytes.fromhex(entry["raw_hex"])
                    pairs = [decode_glyph(code) for code in raw]
                    bus = GraphicsBus(self.source[16:0x20010])
                    bus.bank = 6
                    cpu = MPU(memory=bus)
                    bus.ram[0xD3:0xD5] = entry["text_cpu_address"].to_bytes(2, "little")
                    bus.ram[0xDE:0xE0] = address.to_bytes(2, "little")
                    call(cpu, 0xD690)
                    call(cpu, 0xDA0B)
                    queue = bus.ram[0x33A:0x33A + bus.ram[0x339]]
                    self.assertEqual(
                        queue,
                        bytes((len(raw), address & 0xFF, address >> 8))
                        + bytes(top for bottom, top in pairs)
                        + bytes((len(raw), (address + 32) & 0xFF, (address + 32) >> 8))
                        + bytes(bottom for bottom, top in pairs),
                    )
                    if ppu is not None:
                        for column, (bottom, top) in enumerate(pairs):
                            self.assertEqual(
                                (ppu[address + column], ppu[address + 32 + column]), (top, bottom),
                            )

    def test_translation_tokens_preserve_operands_and_reject_malformed_controls(self):
        text = "大家[CTRL:F9:3D][CTRL:FA:01]加油[CTRL:FD]！"
        self.assertEqual(visible_text(text), "大家加油！")
        self.assertEqual(
            [part for part in translation_parts(text) if isinstance(part, bytes)],
            [b"\xF9\x3D", b"\xFA\x01", b"\xFD"],
        )
        for token in ("[CTRL:F9]", "[CTRL:FA:1]", "[CTRL:FC:00]", "[CTRL:F0]", "[BYTE:36]", "[CTRL:FD"):
            with self.subTest(token=token):
                with self.assertRaises(ValueError):
                    translation_parts(token)

    def test_indexed_drafts_keep_all_controls_and_expose_unconfirmed_names(self):
        raw = extract_indexed_messages(self.source)
        translated = json.loads((ROOT / "text" / "zh_hk" / "indexed_messages.json").read_text(
            encoding="utf-8"
        ))
        glyphs = {char: (bytes(64), 12) for entry in translated for char in visible_text(entry["zh_hk"])}
        self.assertEqual(
            validate_catalog(raw, translated, glyphs),
            ["story_message_00: 2 unconfirmed glossary terms"],
        )
        sample = raw[16:17]
        entry = translated[16]
        self.assertEqual(validate_catalog(sample, [entry], glyphs), [])
        for text, error in (
            (entry["zh_hk"].replace("3D", "3C"), "changed control"),
            (entry["zh_hk"].replace("先", "あ"), "Japanese kana remains"),
            (entry["zh_hk"].replace("先", "龘"), "missing font glyphs"),
        ):
            issues = validate_catalog(sample, [dict(entry, zh_hk=text)], glyphs)
            self.assertTrue(any(error in issue for issue in issues), issues)
        self.assertTrue(any("duplicate ID" in issue for issue in validate_catalog(sample, [entry, entry], glyphs)))
        self.assertTrue(any("missing translation" in issue for issue in validate_catalog(sample, [], glyphs)))

    def test_reference_hints_require_matching_bytes_and_do_not_import_translations(self):
        offset, length = 0x17D43, 24
        raw = self.source[offset:offset + length].hex()
        header = f"BCAN-TEXT-1\t{REFERENCE_ROM_SHA256}\n"
        row = f"TEXT\texternal-id\t{offset}\t{length}\t{raw}\tuntrusted note"
        catalog = header + "CHAR\t00\tignored\n" + row
        entries = parse_reference_catalog(self.source, catalog)
        self.assertEqual(len(entries), 1)
        self.assertEqual(bytes.fromhex(entries[0]["raw_hex"]), self.source[offset:offset + length])
        self.assertEqual(entries[0]["zh_hk"], "")
        self.assertEqual(entries[0]["coverage_status"], "source_bytes_verified_runtime_unverified")
        self.assertNotIn("untrusted", json.dumps(entries))
        for changed, error in (
            (row.replace(raw, "00" * length), "source bytes do not match"),
            (row.replace(f"\t{length}\t", "\t1\t"), "source bytes do not match"),
            (row.replace(f"\t{offset}\t", "\t131088\t"), "outside the source PRG"),
            (row + "\n" + row, "duplicate start address"),
        ):
            with self.subTest(error=error):
                with self.assertRaisesRegex(ValueError, error):
                    parse_reference_catalog(self.source, header + changed)


@unittest.skipUnless((ROOT / "build" / "Captain_Tsubasa_HK_story.nes").exists(), "build_story.py first")
class StoryGraphicsRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = verified_rom(ROOT / "Captain Tsubasa (Japan).nes")
        cls.prg = (ROOT / "build" / "Captain_Tsubasa_HK_story.nes").read_bytes()[16:]
        bus = GraphicsBus(cls.prg)
        cpu = MPU(memory=bus, pc=0xBFDA)
        run_until(cpu, 0x809B)
        cls.boot_ram = bytes(bus.ram)
        cls.boot_chr = bytes(bus.chr)

    def cpu(self):
        bus = GraphicsBus(self.prg)
        bus.ram[:] = self.boot_ram
        bus.chr[:] = self.boot_chr
        bus.bank = 5
        bus.ram[0x18:0x1D] = bytes((0x1E, 0x90, 0, 0, 5))
        return MPU(memory=bus)

    def test_intro_typewriter_preserves_native_state_and_bitmap_control_then_restores_title(self):
        target = self.cpu()
        bus = target.memory
        control_bus = GraphicsBus((ROOT / "build" / "Captain_Tsubasa_HK_match_control.nes").read_bytes()[16:])
        control_bus.ram[:] = self.boot_ram
        control_bus.chr[:] = self.boot_chr
        control = MPU(memory=control_bus)
        packets = intro_packets(self.source, intro_translations(self.source))
        originals = extract_intro_captions(self.source)
        for block in (0, 1, 3, 4, 2, 0):
            native_bus = GraphicsBus(self.source[16:0x20010])
            native_bus.ram[:] = bus.ram
            native = MPU(memory=native_bus)
            for cpu in (target, control, native):
                cpu.memory.bank = 1
                cpu.memory.ram[0x18:0x1D] = bytes((0x1E, 0x90, 0x1F, 0x1E, 1))
                cpu.memory.ram[0x1E] = block
                cpu.memory.ram[:11] = bytes(range(0xD0, 0xDB))
                cpu.a, cpu.x, cpu.y, cpu.p = 0x12, 0x34, 0x56, 0x35
            columns = []
            for entry in originals:
                if entry["block_id"] != block:
                    continue
                offset, length = entry["file_offset"], entry["length"]
                self.assertEqual(
                    self.prg[offset - 19:offset - 16], self.source[offset - 3:offset],
                )
                columns.extend(range(length))
            seen = 0
            for frame in range(5 * len(columns)):
                for cpu in (target, control, native):
                    cpu.memory.ram[0x339] = 0
                    call(cpu, 0xC3D5 if not frame else 0xC3EC)
                self.assertEqual(
                    (target.a, target.x, target.y, target.p, target.sp),
                    (native.a, native.x, native.y, native.p, native.sp),
                )
                self.assertEqual(
                    (target.a, target.x, target.y, target.p, target.sp, target.processorCycles),
                    (control.a, control.x, control.y, control.p, control.sp, control.processorCycles),
                )
                self.assertEqual(
                    [bus.ram[index] for index in range(0x800)
                     if not 0x100 <= index < 0x200 and index not in (0x33D, 0x341)],
                    [native_bus.ram[index] for index in range(0x800)
                     if not 0x100 <= index < 0x200 and index not in (0x33D, 0x341)],
                )
                self.assertEqual(bus.ram[:0x2007], control_bus.ram[:0x2007])
                self.assertEqual(bus.ram[0x2008:], control_bus.ram[0x2008:])
                if bus.ram[0x339]:
                    self.assertEqual(bus.ram[0x339], 8)
                    self.assertEqual(
                        (bus.ram[0x341], bus.ram[0x33D]),
                        tuple(packets[block][0][seen * 2:seen * 2 + 2]),
                    )
                    seen += 1
                if not bus.ram[0x1D]:
                    break
            self.assertEqual(seen, len(columns))
            self.assertEqual(bus.ram[0x6F1B], block + 1)
            self.assertEqual(bytes(bus.chr[:31 * 4096]), self.boot_chr[:31 * 4096])
            self.assertEqual(bytes(bus.chr[31 * 4096:]), intro_font_page(self.source, packets[block][0]))
        for cpu, inverted in ((target, False), (control, True)):
            cpu.a, cpu.x, cpu.y, cpu.p = 0xAB, 0xCD, 0xEF, 0x75
            # The normal title hook first waits for NMI; enter its saved-state body here.
            call(cpu, 0x6C43)
            self.assertEqual((cpu.a, cpu.x, cpu.y, cpu.p, cpu.sp), (0xAB, 0xCD, 0xEF, 0x75, 0xFF))
            self.assertEqual(cpu.memory.ram[0x6F1B], 6)
            self.assertEqual(
                bytes(cpu.memory.chr[31 * 4096:]),
                title_font_page(self.source, title_packet(self.source, title_translations())[0], inverted=inverted),
            )
            self.assertEqual((cpu.memory.bank, cpu.memory.chr_bank), (1, 0x1E))

    def test_match_labels_preserve_both_row_passes_and_native_fallbacks(self):
        glyphs = match_label_glyphs()
        entries = json.loads((ROOT / "text" / "zh_hk" / "match_labels.json").read_text(encoding="utf-8"))
        texts = {entry["name_id"]: entry["zh_hk"] for entry in entries}
        for name_id in (1, 0x14, 0x50, 0x51, 0x52, 0x53, 0x54, 0x6C):
            for row in (0, 1):
                for start, cached in ((0, False), (16, False), (0, True), (16, True)):
                    with self.subTest(name_id=name_id, row=row, start=start, cached=cached):
                        cpu = self.cpu()
                        bus = cpu.memory
                        bus.bank = bus.ram[0x1C] = 2
                        if cached:
                            cpu.a = 0x51
                            call(cpu, 0x8056)
                            call(cpu, 0xC8B9)
                        original_bus = GraphicsBus(self.source[16:0x20010])
                        original_bus.ram[:] = bus.ram
                        original_bus.bank = 2
                        original = MPU(memory=original_bus)
                        original.p = cpu.p
                        for item in (cpu, original):
                            item.memory.ram[0x330:0x380] = b"\xAA" * 80
                            item.memory.ram[0x08] = row
                            item.a, item.x = name_id, start
                            call(item, 0x8056)
                            call(item, 0xC8B9)
                        self.assertEqual((cpu.a, cpu.x, cpu.y, cpu.p, cpu.sp),
                                         (original.a, original.x, original.y, original.p, original.sp))
                        self.assertEqual(bus.ram[0x65:0x6A], original_bus.ram[0x65:0x6A])
                        if name_id in texts:
                            rendered = text_tiles(texts[name_id], glyphs, width=64)
                            actual = [
                                bytes(bus.chr[tile * 16:tile * 16 + 16])
                                for tile in bus.ram[0x33D + start:0x345 + start]
                            ]
                            self.assertEqual(actual, rendered[0 if row else 1::2])
                            self.assertEqual(bus.ram[0x6F0C], 1)
                        else:
                            self.assertEqual(bus.ram[0x330:0x380], original_bus.ram[0x330:0x380])
                            self.assertEqual(bus.ram[0x6F0C], int(cached))
                            for tile in bus.ram[0x33D + start:0x345 + start]:
                                self.assertEqual(
                                    bytes(bus.chr[tile * 16:tile * 16 + 16]),
                                    self.boot_chr[tile * 16:tile * 16 + 16],
                                )
                        for address in range(0x330, 0x380):
                            if not 0x33D + start <= address < 0x345 + start:
                                self.assertEqual(bus.ram[address], 0xAA)

    def test_complemented_rendering_control_preserves_execution_and_queue_entropy(self):
        control = match_rendering_control(self.source, (ROOT / "build" / "Captain_Tsubasa_HK_story.nes").read_bytes())
        for name_id in (0x51, 0x52):
            for row in (0, 1):
                with self.subTest(name_id=name_id, row=row):
                    target = self.cpu()
                    control_bus = GraphicsBus(control[16:])
                    control_bus.ram[:] = target.memory.ram
                    control_bus.chr[:] = self.boot_chr
                    original_bus = GraphicsBus(self.source[16:0x20010])
                    original_bus.ram[:] = target.memory.ram
                    diagnostic = MPU(memory=control_bus)
                    original = MPU(memory=original_bus)
                    for cpu in (target, diagnostic, original):
                        bus = cpu.memory
                        bus.bank = bus.ram[0x1C] = 2
                        bus.ram[0x08] = row
                        cpu.a, cpu.x = name_id, 0
                        call(cpu, 0x8056)
                        call(cpu, 0xC8B9)
                    # The bus also records the last bitmap byte in the write-only PPU data latch.
                    self.assertEqual(control_bus.ram[:0x2007], target.memory.ram[:0x2007])
                    self.assertEqual(control_bus.ram[0x2008:], target.memory.ram[0x2008:])
                    self.assertEqual(
                        (diagnostic.a, diagnostic.x, diagnostic.y, diagnostic.p, diagnostic.sp, diagnostic.processorCycles),
                        (target.a, target.x, target.y, target.p, target.sp, target.processorCycles),
                    )
                    self.assertEqual(
                        (target.a, target.x, target.y, target.p, target.sp),
                        (original.a, original.x, original.y, original.p, original.sp),
                    )
                    for actual in control_bus.ram[0x33D:0x345]:
                        bitmap = bytes(target.memory.chr[actual * 16:actual * 16 + 16])
                        self.assertEqual(
                            bytes(control_bus.chr[actual * 16:actual * 16 + 16]),
                            bitmap[:8] + bytes(value ^ 255 for value in bitmap[8:]) if actual else bitmap,
                        )

    def test_match_font_survives_music_banking_and_restores_on_real_screen_clear(self):
        cpu = self.cpu()
        bus = cpu.memory
        bus.bank = bus.ram[0x1C] = 2
        cpu.a = 0x51
        call(cpu, 0x8056)
        call(cpu, 0xC8B9)
        font = bytes(bus.chr)
        self.assertNotEqual(font, self.boot_chr)
        bus.ram[0x1C], cpu.a = 5, 0x65
        call(cpu, 0x83C9)
        self.assertEqual(bytes(bus.chr), font)
        self.assertEqual(bus.ram[0x6F0C], 1)
        call(cpu, 0x838F)
        self.assertEqual(bus.ram[0x6F0C], 0)
        self.assertEqual(bytes(bus.chr), self.boot_chr)

    def test_match_prompts_keep_native_machine_state_fallbacks_and_control_cycles(self):
        target_rom = (ROOT / "build" / "Captain_Tsubasa_HK_story.nes").read_bytes()
        control = match_rendering_control(self.source, target_rom)
        glyphs = load_glyphs()
        expected = {
            1: text_tiles("點做", glyphs, width=24),
            2: text_tiles("傳誰", glyphs, width=24),
        }
        cases = [
            (0xF913, 1, 0), (0xF913, 6, 1), (0xF979, 3, 0), (0xF979, 5, 1),
            (0xF941, 1, 0), (0xF941, 6, 1), (0xF813, 1, 1), (0xF914, 1, 0),
            (0xF913, 0, 0), (0xF913, 7, 1), (0xF913, 1, 2),
        ]
        for descriptor, index, row, caller in (
            [(descriptor, index, row, 0xC68B) for descriptor, index, row in cases]
            + [(0xF913, 1, 0, 0xC92A), (0xF979, 6, 1, 0xC92A), (0xF941, 2, 1, 0xC92A)]
        ):
            for cached in (False, True):
                for start in (0, 16, 255):
                    with self.subTest(descriptor=descriptor, index=index, row=row, caller=caller, cached=cached, start=start):
                        target = self.cpu()
                        original_bus = GraphicsBus(self.source[16:0x20010])
                        control_bus = GraphicsBus(control[16:])
                        for bus in (original_bus, control_bus):
                            bus.ram[:] = target.memory.ram
                            bus.chr[:] = self.boot_chr
                        original, diagnostic = MPU(memory=original_bus), MPU(memory=control_bus)
                        translated = (
                            caller == 0xC68B and descriptor in (0xF913, 0xF941, 0xF979)
                            and 1 <= index <= 6 and row in (0, 1)
                        )
                        for cpu in (target, original, diagnostic):
                            bus = cpu.memory
                            bus.bank = bus.ram[0x1C] = 2
                            bus.ram[0x2000:0x2002] = bytes((bus.ram[0x19], bus.ram[0x18]))
                            if cached and cpu is not original:
                                call(cpu, 0xFD00)
                            bus.ram[0x0A:0x0C] = descriptor.to_bytes(2, "little")
                            bus.ram[0x0D], bus.ram[0x08] = index, row
                            bus.ram[0x33D + start] = 0xAA
                            raw = "592915E88C37" if descriptor == 0xF941 else "5D020C283A37"
                            cpu.a = bytes.fromhex(raw)[max(1, min(index, 6)) - 1]
                            cpu.x, cpu.y, cpu.p = start, 0x49, 0x61
                            cpu.pc = caller
                            run_until(cpu, caller + 3)
                        self.assertEqual(
                            (target.a, target.x, target.y, target.p, target.sp),
                            (original.a, original.x, original.y, original.p, original.sp),
                        )
                        self.assertEqual(control_bus.ram[:0x2007], target.memory.ram[:0x2007])
                        self.assertEqual(control_bus.ram[0x2008:], target.memory.ram[0x2008:])
                        self.assertEqual(diagnostic.processorCycles, target.processorCycles)
                        self.assertEqual(
                            (diagnostic.a, diagnostic.x, diagnostic.y, diagnostic.p, diagnostic.sp),
                            (target.a, target.x, target.y, target.p, target.sp),
                        )
                        self.assertEqual(
                            target.memory.ram[0x2000:0x2002], original_bus.ram[0x2000:0x2002],
                        )
                        context = (2 if descriptor == 0xF941 else 1) if translated else int(cached)
                        self.assertEqual(target.memory.ram[0x6F0C], context)
                        for address in (*range(0x800), *range(0x6000, 0x8000)):
                            if (
                                0x100 <= address < 0x200 or address == 0x33D + start
                                or address == 0x6F0C or 0x6F20 <= address <= 0x6F2A
                            ):
                                continue
                            self.assertEqual(
                                target.memory.ram[address], original_bus.ram[address], hex(address),
                            )
                        tile = target.memory.ram[0x33D + start]
                        if translated:
                            native = (bytes(16), self.boot_chr[0x5D * 16:0x5E * 16], *([bytes(16)] * 4))
                            bitmaps = expected[context] + list(native)
                            self.assertEqual(
                                bytes(target.memory.chr[tile * 16:tile * 16 + 16]),
                                bitmaps[(index - 1) * 2 + (0 if row else 1)],
                            )
                        else:
                            self.assertEqual(tile, original_bus.ram[0x33D + start])

    def test_pass_profiles_preserve_sidebars_across_switches_music_and_screen_clear(self):
        cpu = self.cpu()
        bus = cpu.memory
        bus.bank = bus.ram[0x1C] = 2
        fonts = {1: match_font_page(self.source), 2: pass_font_page(self.source)}
        for context in (2, 1, 2, 1, 2):
            descriptor, raw = (0xF941, 0x59) if context == 2 else (0xF913, 0x5D)
            bus.ram[0x0A:0x0C] = descriptor.to_bytes(2, "little")
            bus.ram[0x0D], bus.ram[0x08] = 1, 0
            cpu.a, cpu.x, cpu.y, cpu.pc = raw, 16, 0x49, 0xC68B
            run_until(cpu, 0xC68E)
            self.assertEqual(bus.ram[0x6F0C], context)
            self.assertEqual(bytes(bus.chr[:4096]), fonts[context])
            self.assertEqual(bytes(bus.chr[4096:]), self.boot_chr[4096:])
            for name_id in (0x51, 0x52):
                cpu.a = name_id
                call(cpu, 0x8056)
                call(cpu, 0xC8B9)
                self.assertEqual(bus.ram[0x6F0C], context)
                self.assertEqual(bytes(bus.chr[:4096]), fonts[context])
        before_music = bytes(bus.chr)
        bus.ram[0x1C], cpu.a = 5, 0x65
        call(cpu, 0x83C9)
        self.assertEqual(bus.ram[0x6F0C], 2)
        self.assertEqual(bytes(bus.chr), before_music)
        call(cpu, 0x838F)
        self.assertEqual(bus.ram[0x6F0C], 0)
        self.assertEqual(bytes(bus.chr), self.boot_chr)

    def test_match_font_rejects_unsafe_capacity_and_original_padding_drift(self):
        with self.assertRaisesRegex(ValueError, "safe-slot budget"):
            match_packet(self.source, ())
        changed = bytearray(self.source)
        changed[0xBC50] = 1
        with self.assertRaisesRegex(ValueError, "padding contains original data"):
            install_match_labels(bytes(changed), bytearray(changed))

    def test_match_font_cache_is_invalidated_only_when_its_physical_page_is_replaced(self):
        cpu = self.cpu()
        bus = cpu.memory
        bus.bank = bus.ram[0x1C] = 2
        cpu.a = 0x51
        call(cpu, 0x8056)
        call(cpu, 0xC8B9)
        custom = bytes(bus.chr[:4096])
        bus.ram[0x6F1B] = 4
        bus.ram[0x04] = 1
        call(cpu, 0x6100)
        self.assertEqual(bus.ram[0x6F0C], 1)
        self.assertEqual(bus.ram[0x6F1B], 4)
        self.assertEqual(bytes(bus.chr[:4096]), custom)
        bus.ram[0x04] = 0
        call(cpu, 0x6100)
        self.assertEqual(bus.ram[0x6F0C], 0)
        self.assertEqual(bus.ram[0x6F1B], 4)
        self.assertEqual(bytes(bus.chr[:4096]), self.boot_chr[:4096])
        bus.ram[0x04] = 31
        call(cpu, 0x6100)
        self.assertEqual(bus.ram[0x6F1B], 0)
        self.assertEqual(bytes(bus.chr[31 * 4096:]), self.boot_chr[31 * 4096:])

    def test_opening_pixels_and_decoder_restore_on_scene_exit(self):
        cpu = self.cpu()
        bus = cpu.memory
        self.assertEqual(bytes(bus.chr), self.source[0x20010:])
        bus.ram[:11] = bytes(range(0xE0, 0xEB))
        call(cpu, 0x6B00)
        self.assertEqual(cpu.sp, 0xFF)
        self.assertEqual(bus.ram[:11], bytes(range(0xE0, 0xEB)))
        self.assertEqual((bus.bank, bus.chr_bank, bus.ram[0x6F01]), (5, 0, 1))
        self.assertEqual(bytes(bus.chr[4096:]), self.source[0x21010:])
        for tile in OPENING_PROTECTED:
            self.assertEqual(
                bytes(bus.chr[tile * 16:tile * 16 + 16]),
                self.source[0x20010 + tile * 16:0x20020 + tile * 16],
            )
        bus.ram[0xA6:0xA8] = bytes.fromhex("1C FD")
        glyphs = load_glyphs()
        for line, text in enumerate(opening_translations(self.source)):
            expected = text_tiles(text, glyphs, width=OPENING_COLUMNS * 8)
            for column in range(OPENING_COLUMNS):
                cpu.a, cpu.x = line * OPENING_COLUMNS + column, 0x73
                call(cpu, 0x6BC0)
                self.assertEqual(cpu.x, 0x73)
                top, bottom = cpu.y, cpu.a
                actual = [bytes(bus.chr[tile * 16:tile * 16 + 16]) for tile in (top, bottom)]
                self.assertEqual(actual, expected[column * 2:column * 2 + 2])
        bus.ram[0xA9] = 0
        bus.ram[0x339] = 0
        cpu.a = OPENING_COLUMNS * 2 + 3
        call(cpu, 0x6D00)
        caption_queue = bytes(bus.ram[0x374:0x386])
        self.assertEqual(caption_queue[:3], bytes.fromhex("06 AD 20"))
        self.assertEqual(caption_queue[9:12], bytes.fromhex("06 CD 20"))
        self.assertEqual((bus.ram[0x339], bus.ram[0x386]), (76, 0))
        caption = (ROOT / "text" / "zh_hk" / "opening_caption.txt").read_text(
            encoding="utf-8"
        ).strip()
        expected_caption = text_tiles(caption, glyphs, width=48)
        actual_caption = [
            bytes(bus.chr[tile * 16:tile * 16 + 16])
            for column in range(6)
            for tile in (caption_queue[3 + column], caption_queue[12 + column])
        ]
        self.assertEqual(actual_caption, expected_caption)
        bus.ram[0xA6:0xA8] = bytes.fromhex("00 FD")
        for code in range(256):
            cpu.a = code
            call(cpu, 0x6BC0)
            self.assertEqual((cpu.a, cpu.y), decode_glyph(code))
        call(cpu, 0x6B80)
        self.assertEqual((bus.bank, bus.chr_bank, cpu.sp, bus.ram[0x6F01]), (5, 0, 0xFF, 0))
        self.assertEqual(bytes(bus.chr), self.source[0x20010:])

    def test_all_inserted_indexed_messages_render_names_and_keep_original_line_origins(self):
        report = json.loads((ROOT / "build" / "hk_story_report.json").read_text(encoding="utf-8"))
        glyphs = load_glyphs()
        for profile in report["indexed_story"]["profiles"]:
            with self.subTest(ids=profile["ids"]):
                cpu = self.cpu()
                bus = cpu.memory
                bus.bank, bus.ram[0x1C], bus.ram[0x1B] = 6, 6, 24
                if profile["opponent_name_id"] is not None:
                    bus.ram[0x6DC] = profile["opponent_name_id"] - 0x3A
                bus.ram[:11] = bytes(range(0xE0, 0xEB))
                bus.ram[0xD3:0xD5] = profile["source_address"].to_bytes(2, "little")
                bus.ram[0xDE:0xE0] = (0x2084).to_bytes(2, "little")
                cpu.a, cpu.x, cpu.y = 0xA7, 0x32, 0xBC
                call(cpu, 0x7000)
                self.assertEqual((cpu.a, cpu.x, cpu.y, cpu.sp), (0xA7, 0, 0xBC, 0xFF))
                self.assertEqual(bytes(bus.ram[:11]), bytes(range(0xE0, 0xEB)))
                self.assertEqual((bus.bank, bus.chr_bank, bus.ram[0x6F02]), (6, 24, 1))
                for tile in report["indexed_story"]["protected_tiles"]:
                    self.assertEqual(
                        bus.chr[tile * 16:tile * 16 + 16],
                        self.boot_chr[tile * 16:tile * 16 + 16],
                    )
                actual = [[]]
                names_seen = 0
                for _ in range(512):
                    call(cpu, 0xD699)
                    code = cpu.a
                    if code == 0xFF:
                        if bus.ram[0x723] & 0x80:
                            call(cpu, 0xD587)
                            continue
                        break
                    if code < 0xEF:
                        call(cpu, 0x7300)
                        actual[-1].extend(
                            bytes(bus.chr[tile * 16:tile * 16 + 16]) for tile in (cpu.y, cpu.a)
                        )
                        cursor = int.from_bytes(bus.ram[0xDE:0xE0], "little") + 1
                        bus.ram[0xDE:0xE0] = cursor.to_bytes(2, "little")
                    elif code == 0xF9:
                        call(cpu, 0xD6A7)
                        cursor = int.from_bytes(bus.ram[0xDE:0xE0], "little")
                        self.assertEqual(cursor, 0x2084 + 64 * len(actual))
                        actual.append([])
                    elif code == 0xFA:
                        call(cpu, 0xD5C2)
                        names_seen += 1
                    elif code == 0xFB:
                        call(cpu, 0xD5B9)
                        names_seen += 1
                    elif code == 0xFC:
                        cpu.pc = 0xD603
                        run_until(cpu, 0xD51F)
                    elif code == 0xFD:
                        call(cpu, 0xD609)
                    else:
                        self.fail(f"unexpected inserted control {code:02X}")
                else:
                    self.fail("indexed message did not terminate")
                self.assertEqual(names_seen, profile["name_occurrences"])
                self.assertEqual(len(actual), len(profile["lines"]))
                for rendered, line in zip(actual, profile["lines"]):
                    expected = text_tiles(line["text"], glyphs, width=line["columns"] * 8)
                    self.assertEqual(rendered, expected)
                call(cpu, 0x8020)
                self.assertEqual((bus.ram[0x6F02], cpu.sp, bus.bank), (0, 0xFF, 6))
                self.assertEqual(bytes(bus.chr), self.boot_chr)

    def test_dynamic_opponent_profile_requires_its_exact_team_and_restores_other_contexts(self):
        report = json.loads((ROOT / "build" / "hk_story_report.json").read_text(encoding="utf-8"))
        profiles = [
            item for item in report["indexed_story"]["profiles"] if item["opponent_name_id"] is not None
        ]
        self.assertTrue(profiles)
        for profile in profiles:
            cpu = self.cpu()
            bus = cpu.memory
            bus.bank, bus.ram[0x1C] = 6, 6
            expected = profile["opponent_name_id"]
            mismatch = 0x3A + (expected - 0x3A + 1) % 22
            for opponent in (expected, mismatch, expected):
                with self.subTest(profile=profile["source_address"], opponent=opponent):
                    bus.ram[0x6DC] = opponent - 0x3A
                    bus.ram[0xD3:0xD5] = profile["source_address"].to_bytes(2, "little")
                    call(cpu, 0x7000)
                    self.assertEqual(bus.ram[0x6F02], int(opponent == expected))
                    if opponent == expected:
                        self.assertEqual(bus.ram[0xD3:0xD5], b"\x00\x6E")
                    else:
                        self.assertEqual(
                            bus.ram[0xD3:0xD5], profile["source_address"].to_bytes(2, "little"),
                        )
                        self.assertEqual(bytes(bus.chr), self.boot_chr)

    def test_dynamic_name_preserves_the_original_lookup_buffer_and_scratch_side_effects(self):
        for pointer, control, entry, opponent in (
            (0xEAD2, 0xFA, 0xD5C2, 0), (0xECBC, 0xFB, 0xD5B9, 0x0D),
        ):
            with self.subTest(control=f"{control:02X}"):
                cpu = self.cpu()
                bus = cpu.memory
                bus.bank, bus.ram[0x1C], bus.ram[0x6DC] = 6, 6, opponent
                bus.ram[0xD3:0xD5] = pointer.to_bytes(2, "little")
                call(cpu, 0x7000)
                for _ in range(32):
                    call(cpu, 0xD699)
                    if cpu.a == control:
                        break
                else:
                    self.fail("the verified message did not reach its first dynamic name")
                name_id = bus.ram[0x6E00 + bus.ram[0xD5]] if control == 0xFA else opponent + 0x3A
                original = GraphicsBus(self.source[16:0x20010])
                original.bank, original.ram[0x6DC] = 6, opponent
                original.ram[0x700:0x703] = bytes((control, name_id, 0xFF))
                original.ram[0xD3:0xD6] = bytes((0, 7, 1))
                original_cpu = MPU(memory=original)
                call(original_cpu, entry)
                call(cpu, entry)
                self.assertEqual(bus.ram[0x65:0x6A], original.ram[0x65:0x6A])
                self.assertEqual(bus.ram[0x6C8:0x6D1], original.ram[0x6C8:0x6D1])
                self.assertEqual(bus.ram[0x71B], original.ram[0x71B])
                self.assertEqual((cpu.a, cpu.x, cpu.y), (original_cpu.a, original_cpu.x, original_cpu.y))

    def test_untranslated_indexed_message_restores_the_japanese_font(self):
        report = json.loads((ROOT / "build" / "hk_story_report.json").read_text(encoding="utf-8"))
        cpu = self.cpu()
        bus = cpu.memory
        bus.bank, bus.ram[0x1C] = 6, 6
        pointer = next(
            profile["source_address"] for profile in report["indexed_story"]["profiles"]
            if profile["opponent_name_id"] is None
        )
        bus.ram[0xD3:0xD5] = pointer.to_bytes(2, "little")
        call(cpu, 0x7000)
        self.assertEqual(bus.ram[0x6F02], 1)
        bus.ram[0xD3:0xD5] = bytes.fromhex("36 E8")
        call(cpu, 0x7000)
        self.assertEqual(bus.ram[0x6F02], 0)
        self.assertEqual(bus.ram[0xD3:0xD5], bytes.fromhex("36 E8"))
        self.assertEqual(bytes(bus.chr), self.boot_chr)

    def test_fixed_greeting_uses_the_real_two_pass_queued_writer(self):
        greeting, = extract_meeting_dialogue(self.source)
        cpu = self.cpu()
        bus = cpu.memory
        bus.bank, bus.ram[0x1C] = 6, 6
        bus.ram[0xD3:0xD5] = greeting["text_cpu_address"].to_bytes(2, "little")
        bus.ram[0xDE:0xE0] = (0x2084).to_bytes(2, "little")
        call(cpu, 0x7000)
        call(cpu, 0xDA0B)
        text = json.loads((ROOT / "text" / "zh_hk" / "meeting_dialogue.json").read_text(
            encoding="utf-8"
        ))[0]["zh_hk"]
        glyphs = load_glyphs()
        columns = (sum(glyphs[char][1] for char in text) + 7) // 8
        self.assertEqual(bus.ram[0x339], (columns + 3) * 2)
        queue = bus.ram[0x33A:0x33A + bus.ram[0x339]]
        self.assertEqual(queue[:3], bytes((columns, 0x84, 0x20)))
        self.assertEqual(queue[columns + 3:columns + 6], bytes((columns, 0xA4, 0x20)))
        actual = [
            bytes(bus.chr[tile * 16:tile * 16 + 16])
            for column in range(columns)
            for tile in (queue[3 + column], queue[columns + 6 + column])
        ]
        self.assertEqual(actual, text_tiles(text, glyphs, width=columns * 8))
        self.assertEqual((bus.ram[0x692], bus.ram[0x693], cpu.sp), (0, 0, 0xFF))

    def test_meeting_menu_survives_dialogue_and_japanese_fallback_then_restores_on_exit(self):
        entries = extract_meeting_menu(self.source)
        translations = {
            entry["id"]: entry["zh_hk"]
            for entry in json.loads((ROOT / "text" / "zh_hk" / "meeting_menu.json").read_text(
                encoding="utf-8"
            ))
        }
        glyphs = load_glyphs()
        for layout in ("3", "4"):
            with self.subTest(layout=layout):
                cpu = self.cpu()
                bus = cpu.memory
                bus.bank, bus.ram[0x1C], bus.ram[0x1B] = 6, 6, 24
                for entry in [entries[-1], *entries[:-1]]:
                    address = entry["layouts"].get(layout)
                    if address is None:
                        continue
                    bus.ram[:11] = bytes(range(0xE0, 0xEB))
                    bus.ram[0xD3:0xD5] = entry["text_cpu_address"].to_bytes(2, "little")
                    bus.ram[0xDE:0xE0] = address.to_bytes(2, "little")
                    bus.ram[0x339] = 0
                    cpu.a, cpu.x, cpu.y = 0x65, 0x23, 0x88
                    call(cpu, 0xD690)
                    self.assertEqual((cpu.a, cpu.x, cpu.y, cpu.sp), (0x65, 1, 0x88, 0xFF))
                    self.assertEqual(bytes(bus.ram[:11]), bytes(range(0xE0, 0xEB)))
                    call(cpu, 0xDA0B)
                    queue = bus.ram[0x33A:0x33A + bus.ram[0x339]]
                    self.assertEqual(queue[:3], bytes((6, address & 0xFF, address >> 8)))
                    self.assertEqual(
                        queue[9:12], bytes((6, (address + 32) & 0xFF, (address + 32) >> 8)),
                    )
                    actual = [
                        bytes(bus.chr[tile * 16:tile * 16 + 16])
                        for column in range(6) for tile in (queue[3 + column], queue[12 + column])
                    ]
                    self.assertEqual(actual, text_tiles(translations[entry["id"]], glyphs, width=48))
                menu_font = bytes(bus.chr[0xD50:0xF00])
                for pointer, active in ((0xEB03, 1), (0xE836, 0)):
                    bus.ram[0xD3:0xD5] = pointer.to_bytes(2, "little")
                    call(cpu, 0xD690)
                    self.assertEqual(bus.ram[0x6F02], active)
                    self.assertEqual(bus.ram[0x6F07], 1)
                    self.assertEqual(bus.ram[0x6F0F], 0)
                    self.assertEqual(bytes(bus.chr[0xD50:0xF00]), menu_font)
                for code in range(0xEF):
                    cpu.a = code
                    call(cpu, 0x7300)
                    self.assertEqual((cpu.a, cpu.y), decode_glyph(code))
                    for tile in (cpu.a, cpu.y):
                        self.assertEqual(
                            bytes(bus.chr[tile * 16:tile * 16 + 16]),
                            self.boot_chr[tile * 16:tile * 16 + 16],
                        )
                bus.ram[0xD3:0xD5] = (0xEB03).to_bytes(2, "little")
                call(cpu, 0xD690)
                bus.ram[0xD3:0xD5] = entries[0]["text_cpu_address"].to_bytes(2, "little")
                call(cpu, 0xD690)
                self.assertEqual((bus.ram[0x6F02], bus.ram[0x6F07]), (0, 1))
                self.assertEqual(bytes(bus.chr[0xD50:0xF00]), menu_font)
                rendered = []
                for _ in range(6):
                    call(cpu, 0xD699)
                    call(cpu, 0x7300)
                    rendered.extend(
                        bytes(bus.chr[tile * 16:tile * 16 + 16]) for tile in (cpu.y, cpu.a)
                    )
                self.assertEqual(rendered, text_tiles(translations[entries[0]["id"]], glyphs, width=48))
                call(cpu, 0x8020)
                self.assertEqual((bus.ram[0x6F02], bus.ram[0x6F07], bus.ram[0x6F0F]), (0, 0, 0))
                self.assertEqual(bytes(bus.chr), self.boot_chr)

    def test_prg_bank_setter_preserves_original_registers_flags_and_busy_behavior_without_menu(self):
        for entrypoint in (0x83C5, 0x83C7, 0x83C9):
            for value in range(256):
                for busy in (0, 1):
                    with self.subTest(entrypoint=f"{entrypoint:04X}", value=value, busy=busy):
                        cpu = self.cpu()
                        cpu.memory.bank = 6
                        cpu.memory.ram[0x1C], cpu.memory.ram[0x93] = 6, busy
                        original = GraphicsBus(self.source[16:0x20010])
                        original.bank = 6
                        original.ram[:0x800] = cpu.memory.ram[:0x800]
                        source_cpu = MPU(memory=original)
                        for machine in (cpu, source_cpu):
                            machine.a, machine.x, machine.y, machine.p = value, 0x9A, 0x4F, 0xBD
                            call(machine, entrypoint)
                        self.assertEqual(
                            (cpu.a, cpu.x, cpu.y, cpu.p, cpu.sp),
                            (source_cpu.a, source_cpu.x, source_cpu.y, source_cpu.p, source_cpu.sp),
                        )
                        self.assertEqual(cpu.memory.ram[0x93:0xA0], original.ram[0x93:0xA0])
                        self.assertEqual(cpu.memory.ram[0x1C], original.ram[0x1C])
                        self.assertEqual(
                            (cpu.memory.bank, cpu.memory.chr_bank), (original.bank, original.chr_bank),
                        )

    def test_menu_font_leaves_only_on_a_nonbusy_logical_scene_bank_change(self):
        cpu = self.cpu()
        bus = cpu.memory
        bus.bank, bus.ram[0x1C] = 6, 6
        bus.ram[0xD3:0xD5] = (0xEEFA).to_bytes(2, "little")
        call(cpu, 0xD690)
        bus.ram[0xD3:0xD5] = (0xEB03).to_bytes(2, "little")
        call(cpu, 0xD690)
        active_font = bytes(bus.chr)
        for bank in (7, 6):
            cpu.a = bank
            call(cpu, 0x83C7)
            self.assertEqual((bus.ram[0x6F02], bus.ram[0x6F07]), (1, 1))
            self.assertEqual(bytes(bus.chr), active_font)
        bus.ram[0x93] = 1
        cpu.a = 7
        call(cpu, 0x83C5)
        self.assertEqual(bytes(bus.chr), active_font)
        self.assertEqual(bus.bank, 6)
        bus.ram[0x93] = 0
        cpu.a = 7
        call(cpu, 0x83C5)
        self.assertEqual((bus.bank, cpu.sp), (7, 0xFF))
        self.assertEqual((bus.ram[0x6F02], bus.ram[0x6F07], bus.ram[0x6F0F]), (0, 0, 0))
        self.assertEqual(bytes(bus.chr), self.boot_chr)


@unittest.skipUnless((ROOT / "build" / "qa-story-caption" / "completed.txt").exists(),
                     "requires the recorded opening regression")
class StoryScreenshotTests(unittest.TestCase):
    @unittest.skipUnless((ROOT / "build" / "qa-intro-full" / "completed.txt").exists(),
                         "requires the recorded complete intro and title loop")
    def test_all_intro_captions_keep_artwork_typewriter_and_title_restore_with_corruption_guards(self):
        baseline = ROOT / "build" / "qa-intro-original"
        translated = ROOT / "build" / "qa-intro-full"
        control = ROOT / "build" / "qa-intro-control"
        independent = ROOT / "build" / "flips-verified-story.nes"
        check = partial(verify_intro, baseline, rendering_control=control, independent_rom=independent)
        result = check(translated)
        self.assertEqual(len(result["complete_visible_caption_ids"]), 7)
        self.assertTrue(result["natural_intro_restart_verified"])
        self.assertTrue(any(
            field["snapshot"] == "04" and field["id"] == "intro_caption_03_1"
            and not field["complete"] and field["visible"] for field in result["fields"]
        ))
        self.assertEqual(
            (ROOT / "build" / "qa-story-caption" / "01.wram").read_bytes()[0xF1B], 6,
        )
        self.assertEqual(
            (ROOT / "build" / "qa-story-caption" / "01.ppu").read_bytes()[0x1000:0x2000],
            title_font_page(
                verified_rom(ROOT / "Captain Tsubasa (Japan).nes"),
                title_packet(verified_rom(ROOT / "Captain Tsubasa (Japan).nes"), title_translations())[0],
            ),
        )
        for pixel, error in (((56, 160), "intro glyph pixel"), ((0, 0), "non-caption intro pixels")):
            with self.subTest(pixel=pixel), TemporaryDirectory() as directory:
                copy = Path(directory) / "target"
                shutil.copytree(translated, copy, ignore=shutil.ignore_patterns("runner"))
                with Image.open(copy / "00.png") as original:
                    image = original.convert("RGB")
                image.putpixel(pixel, (255, 0, 0))
                image.save(copy / "00.png")
                with self.assertRaisesRegex(ValueError, error):
                    check(copy)
        for filename, position, error in (
            ("00.rendered.ppu", 0x20C8, "original non-caption artwork"),
            ("final.chr-ram", -1, "exact final intro font"),
        ):
            with self.subTest(filename=filename), TemporaryDirectory() as directory:
                copy, comparison = Path(directory) / "target", Path(directory) / "control"
                for source_folder, destination in ((translated, copy), (control, comparison)):
                    shutil.copytree(source_folder, destination, ignore=shutil.ignore_patterns("runner"))
                    path = destination / filename
                    damaged = bytearray(path.read_bytes())
                    damaged[position] ^= 1
                    path.write_bytes(damaged)
                with self.assertRaisesRegex(ValueError, error):
                    verify_intro(baseline, copy, comparison, independent)

    @unittest.skipUnless((ROOT / "build" / "qa-howdo-full" / "completed.txt").exists(),
                         "requires the recorded match and native screen-clear route")
    def test_match_labels_keep_hud_and_artwork_and_restore_on_native_clear(self):
        baseline = ROOT / "build" / "qa-howdo-native-half"
        translated = ROOT / "build" / "qa-howdo-full"
        control = ROOT / "build" / "qa-match-menu-baseline" / "baseline.nes"
        independent = ROOT / "build" / "flips-verified-story.nes"
        check = partial(
            verify_match, baseline, baseline_rom=control, independent_rom=independent,
            rendering_control=ROOT / "build" / "qa-howdo-control-full",
        )
        result = check(translated)
        with TemporaryDirectory() as directory:
            copy = Path(directory) / "match"
            shutil.copytree(translated, copy, ignore=shutil.ignore_patterns("runner"))
            for label, position, error in (
                ("13", (154, 168), "wrong translated pixel"),
                ("13", (0, 40), "nonlabel pixels changed"),
                ("15", (88, 150), "wrong translated pixel"),
                ("15", (112, 158), "native prompt question mark changed"),
            ):
                with self.subTest(position=position):
                    shutil.copy2(translated / "15.png", copy / "15.png")
                    with Image.open(translated / f"{label}.png") as original:
                        damaged = original.convert("RGB")
                    damaged.putpixel(position, (255, 0, 0))
                    damaged.save(copy / f"{label}.png")
                    with self.assertRaisesRegex(ValueError, error):
                        check(copy)
                    shutil.copy2(translated / f"{label}.png", copy / f"{label}.png")
            shutil.copy2(translated / "13.png", copy / "13.png")
            ppu_path = copy / "13.rendered.ppu"
            ppu = bytearray(ppu_path.read_bytes())
            ppu[0x229B] ^= 1
            ppu_path.write_bytes(ppu)
            with self.assertRaisesRegex(ValueError, "native HUD digit changed"):
                check(copy)
            shutil.copy2(translated / "13.rendered.ppu", ppu_path)
            wram_path = copy / "13.rendered.wram"
            wram = bytearray(wram_path.read_bytes())
            wram[0xF0C] = 3
            wram_path.write_bytes(wram)
            with self.assertRaisesRegex(ValueError, "unknown match font context"):
                check(copy)
            shutil.copy2(translated / "13.rendered.wram", wram_path)
            font_path = copy / "13.rendered.font-chr"
            font = bytearray(font_path.read_bytes())
            font[ppu[0x22B3] * 16 + 8] ^= 0xFF
            font_path.write_bytes(font)
            with self.assertRaisesRegex(ValueError, "wrong match font or modified native glyphs"):
                check(copy)
            shutil.copy2(translated / "13.rendered.font-chr", font_path)
            diagnostic = Path(directory) / "control"
            shutil.copytree(
                ROOT / "build" / "qa-howdo-control-full", diagnostic,
                ignore=shutil.ignore_patterns("runner"),
            )
            loading = result["native_font_loading_snapshots"][0]
            with Image.open(copy / f"{loading}.png") as original:
                damaged = original.convert("RGB")
            damaged.putpixel((0, 0), (255, 0, 0))
            damaged.save(copy / f"{loading}.png")
            with self.assertRaisesRegex(ValueError, "original font was not restored"):
                check(copy)
            shutil.copy2(translated / f"{loading}.png", copy / f"{loading}.png")
            for folder in (copy, diagnostic):
                path = folder / f"{loading}.rendered.font-chr"
                font = bytearray(path.read_bytes())
                font[0] ^= 0x80
                path.write_bytes(font)
            with self.assertRaisesRegex(ValueError, "not an exact ordered native reload"):
                verify_match(baseline, copy, control, independent, rendering_control=diagnostic)
            for folder, source_folder in (
                (copy, translated), (diagnostic, ROOT / "build" / "qa-howdo-control-full"),
            ):
                shutil.copy2(
                    source_folder / f"{loading}.rendered.font-chr", folder / f"{loading}.rendered.font-chr",
                )
            field = next(
                item for item in result["fields"]
                if item["snapshot"] == "13" and item["visible_rows"] == [0, 1]
            )
            left, top, right, bottom = field["pixel_bounds"]
            address = field["ppu_address"] + 32
            for folder in (copy, diagnostic):
                path = folder / "13.rendered.ppu"
                partial_ppu = bytearray(path.read_bytes())
                partial_ppu[address:address + 4] = bytes(4)
                path.write_bytes(partial_ppu)
                with Image.open(folder / "13.png") as original:
                    image = original.convert("RGB")
                for y in range(top + 8, bottom + 1):
                    for x in range(left, right + 1):
                        image.putpixel((x, y), (0, 0, 0))
                image.save(folder / "13.png")
            partial_result = verify_match(
                baseline, copy, control, independent, rendering_control=diagnostic,
            )
            self.assertTrue(any(
                item["snapshot"] == "13" and item["ppu_address"] == field["ppu_address"]
                and item["name_id"] == field["name_id"] and item["visible_rows"] == [0]
                for item in partial_result["fields"]
            ))
            with Image.open(copy / "13.png") as original:
                damaged = original.convert("RGB")
            damaged.putpixel((left + 2, top + 2), (255, 0, 0))
            damaged.save(copy / "13.png")
            with self.assertRaisesRegex(ValueError, "wrong translated pixel"):
                verify_match(baseline, copy, control, independent, rendering_control=diagnostic)
            for folder, source_folder in (
                (copy, translated), (diagnostic, ROOT / "build" / "qa-howdo-control-full"),
            ):
                for suffix in (".png", ".rendered.ppu"):
                    shutil.copy2(source_folder / f"13{suffix}", folder / f"13{suffix}")
            for folder in (copy, diagnostic):
                final_path = folder / "final.chr-ram"
                graphics = bytearray(final_path.read_bytes())
                graphics[-1] ^= 1
                final_path.write_bytes(graphics)
            with self.assertRaisesRegex(ValueError, "rendering control did not restore exact native graphics"):
                verify_match(
                    baseline, copy, control, independent, rendering_control=diagnostic,
                )

    @unittest.skipUnless((ROOT / "build" / "qa-pass-full" / "completed.txt").exists(),
                         "requires the recorded pass/cancel and native screen-clear route")
    def test_pass_question_cancel_and_independent_font_validation(self):
        baseline = ROOT / "build" / "qa-pass-native-half"
        translated = ROOT / "build" / "qa-pass-full"
        control = ROOT / "build" / "qa-pass-control"
        baseline_rom = ROOT / "build" / "qa-match-menu-baseline" / "baseline.nes"
        independent = ROOT / "build" / "flips-verified-story.nes"
        result = verify_match(
            baseline, translated, baseline_rom, independent,
            rendering_control=control, require_pass=True,
        )
        field = next(
            item for item in result["prompt_fields"]
            if item["font_context"] == 2 and item["visible_rows"] == [0, 1]
        )
        source = verified_rom(ROOT / "Captain Tsubasa (Japan).nes")
        prompt = match_packet(source)[2]["pass_prompt"]
        tile = min(set(prompt["tile_ids"]) - set(prompt["shared_sidebar_tile_ids"]))
        with TemporaryDirectory() as directory:
            copy, diagnostic = Path(directory) / "target", Path(directory) / "control"
            for original, folder in ((translated, copy), (control, diagnostic)):
                shutil.copytree(original, folder, ignore=shutil.ignore_patterns("runner"))
                path = folder / f"{field['snapshot']}.rendered.font-chr"
                font = bytearray(path.read_bytes())
                font[tile * 16 + 8] ^= 0x40
                path.write_bytes(font)
            with self.assertRaisesRegex(ValueError, "wrong match font or modified native glyphs"):
                verify_match(
                    baseline, copy, baseline_rom, independent,
                    rendering_control=diagnostic, require_pass=True,
                )
        with self.assertRaisesRegex(ValueError, "complete pass-recipient question"):
            verify_match(
                ROOT / "build" / "qa-howdo-native-half", ROOT / "build" / "qa-howdo-full",
                baseline_rom, independent, rendering_control=ROOT / "build" / "qa-howdo-control-full",
                require_pass=True,
            )

    def test_verifier_checks_actual_pixels_and_rejects_artwork_damage(self):
        baseline = ROOT / "build" / "qa-story-original"
        translated = ROOT / "build" / "qa-story-caption"
        independent = ROOT / "build" / "flips-verified-story.nes"
        result = verify(baseline, translated, independent)
        self.assertTrue(result["final_match_font_active"])
        self.assertEqual(result["opening_snapshots_checked"], ["03"])
        self.assertEqual(result["translated_fields_per_snapshot"], 6)
        self.assertEqual(
            [(entry["snapshot"], entry["ids"], entry["lines_checked"], entry["outside_text_changed_pixels"])
             for entry in result["indexed_snapshots_checked"]],
            [(label, ["meeting_listen"], 1, 0) for label in ("05", "07", "08", "09")]
            + [("10", ["story_message_10"], 2, 0)],
        )
        self.assertEqual(result["meeting_menu_snapshots_checked"], [
            {"snapshot": label, "layout": "3", "fields_checked": 3, "outside_text_changed_pixels": 0}
            for label in ("05", "07", "08", "09", "10")
        ])
        with TemporaryDirectory() as directory:
            copy = Path(directory)
            for path in translated.iterdir():
                if path.suffix in (".png", ".ppu", ".wram", ".ram", ".font-chr", ".json", ".chr-ram"):
                    shutil.copyfile(path, copy / path.name)
            manifest_path = copy / "trace_manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            for key in ("wait_for_game_boot", "england_briefing_fixture"):
                changed = manifest | {key: not manifest.get(key, False)}
                manifest_path.write_text(json.dumps(changed), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, f"trace conditions differ: {key}"):
                    verify(baseline, copy, independent)
            shutil.copyfile(translated / "trace_manifest.json", manifest_path)
            image_path = copy / "03.png"
            for position, error in (((16, 128), "wrong translated pixel"),
                                    ((8, 80), "nontext opening pixels changed")):
                with self.subTest(position=position):
                    with Image.open(translated / "03.png") as original:
                        damaged = original.convert("RGB")
                    damaged.putpixel(position, (255, 0, 0))
                    damaged.save(image_path)
                    with self.assertRaisesRegex(ValueError, error):
                        verify(baseline, copy, independent)
            shutil.copyfile(translated / "03.png", image_path)
            ppu_path = copy / "03.ppu"
            damaged_ppu = bytearray(ppu_path.read_bytes())
            damaged_ppu[0x20] ^= 0xFF
            ppu_path.write_bytes(damaged_ppu)
            with self.assertRaisesRegex(ValueError, "illustration tile 02 changed"):
                verify(baseline, copy, independent)
            shutil.copyfile(translated / "03.ppu", ppu_path)
            with Image.open(translated / "10.png") as original:
                damaged = original.convert("RGB")
            damaged.putpixel((32, 32), (255, 0, 0))
            damaged.save(copy / "10.png")
            with self.assertRaisesRegex(ValueError, "wrong translated pixel"):
                verify(baseline, copy, independent)
            for position, error in (
                ((48, 24), "nontext indexed pixels changed"),
                ((161, 20), "nontext indexed pixels changed"),
                ((201, 32), "wrong translated pixel"),
            ):
                with self.subTest(position=position):
                    with Image.open(translated / "10.png") as original:
                        damaged = original.convert("RGB")
                    damaged.putpixel(position, (255, 0, 0))
                    damaged.save(copy / "10.png")
                    with self.assertRaisesRegex(ValueError, error):
                        verify(baseline, copy, independent)
            shutil.copyfile(translated / "10.png", copy / "10.png")
            ram_path = copy / "10.ram"
            damaged_ram = bytearray(ram_path.read_bytes())
            damaged_ram[0xD5] -= 1
            ram_path.write_bytes(damaged_ram)
            with self.assertRaisesRegex(ValueError, "indexed message has not completely rendered"):
                verify(baseline, copy, independent)
            shutil.copyfile(translated / "10.ram", ram_path)
            font_path = copy / "10.font-chr"
            font = bytearray(font_path.read_bytes())
            ppu = (copy / "10.ppu").read_bytes()
            font[ppu[0x2076] * 16 + 8] ^= 0xFF
            font_path.write_bytes(font)
            with self.assertRaisesRegex(ValueError, "wrong translated glyph"):
                verify(baseline, copy, independent)
            shutil.copyfile(translated / "10.font-chr", font_path)
            final_chr_path = copy / "final.chr-ram"
            for offset in (0x0B * 16 + 8, 4096):
                with self.subTest(final_chr_offset=offset):
                    damaged_chr = bytearray((translated / "final.chr-ram").read_bytes())
                    damaged_chr[offset] ^= 0xFF
                    final_chr_path.write_bytes(damaged_chr)
                    with self.assertRaisesRegex(ValueError, "exact active match overlay was not restored"):
                        verify(baseline, copy, independent)
            shutil.copyfile(translated / "final.chr-ram", final_chr_path)
            final_wram_path = copy / "13.wram"
            for flag, error in (
                (0, "exact active match overlay was not restored"),
                (3, "unknown final match font context"),
            ):
                damaged_wram = bytearray((translated / "13.wram").read_bytes())
                damaged_wram[0xF0C] = flag
                final_wram_path.write_bytes(damaged_wram)
                with self.assertRaisesRegex(ValueError, error):
                    verify(baseline, copy, independent)

    @unittest.skipUnless((ROOT / "build" / "qa-roster-resumed" / "completed.txt").exists(),
                         "requires the genuine level-32 password resume")
    def test_password_resume_preserves_four_digit_stamina_for_the_full_squad(self):
        result = verify_roster(
            ROOT / "build" / "qa-roster-resumed-original",
            ROOT / "build" / "qa-roster-resumed",
            ROOT / "Captain Tsubasa (Japan).nes", 1,
            ROOT / "build" / "flips-verified-story.nes", story=True,
        )
        self.assertEqual(result["four_digit_stamina_fields_checked"], 441)
        self.assertEqual(result["rendered_name_fields_checked"], 462)
        self.assertEqual(result["outside_names_and_cursor_pixels_changed_in_squad"], 0)

    @unittest.skipUnless((ROOT / "build" / "qa-lineup-flow" / "completed.txt").exists(),
                         "requires the genuine lineup interaction route")
    def test_lineup_pixels_survive_substitution_reset_preview_and_exit(self):
        baseline = ROOT / "build" / "qa-lineup-flow-original"
        target = ROOT / "build" / "qa-lineup-flow"
        source = ROOT / "Captain Tsubasa (Japan).nes"
        independent = ROOT / "build" / "flips-verified-story.nes"
        result = verify_lineup(baseline, target, source, 1, independent, story=True)
        self.assertEqual(result["rendered_name_fields_checked"], 168)
        self.assertEqual(result["rendered_label_fields_checked"], 48)
        self.assertTrue(result["substitution_verified"])
        self.assertTrue(result["reset_to_initial_lineup_verified"])
        self.assertTrue(result["status_preview_reentry_verified"])
        self.assertEqual(result["outside_names_labels_and_native_cursor_changed_pixels"], 0)
        with TemporaryDirectory() as directory:
            copy = Path(directory) / "lineup"
            shutil.copytree(target, copy, ignore=shutil.ignore_patterns("runner", "*.state"))
            with Image.open(copy / "230.png") as original:
                damaged = original.convert("RGB")
            damaged.putpixel((0, 40), (255, 0, 0))
            damaged.save(copy / "230.png")
            with self.assertRaisesRegex(ValueError, "outside lineup names"):
                verify_lineup(baseline, copy, source, 1, independent, story=True)
            shutil.copy2(target / "230.png", copy / "230.png")
            oam_path = copy / "230.oam"
            oam = bytearray(oam_path.read_bytes())
            base = next(base for base in (16, 20, 24) if oam[base] < 239)
            oam[base + 3] ^= 8
            oam_path.write_bytes(oam)
            with self.assertRaisesRegex(ValueError, "native lineup cursor position changed"):
                verify_lineup(baseline, copy, source, 1, independent, story=True)
            shutil.copy2(target / "230.oam", oam_path)
            wram_path = copy / "230.wram"
            wram = bytearray(wram_path.read_bytes())
            wram[0xF00] = 3
            wram_path.write_bytes(wram)
            with self.assertRaisesRegex(ValueError, "unknown squad/lineup font context"):
                verify_lineup(baseline, copy, source, 1, independent, story=True)

    @unittest.skipUnless(all(
        (ROOT / "build" / f"qa-story-{school}" / "completed.txt").exists()
        for school in ("azumaichi", "hirado", "furano")
    ), "requires the recorded school briefings")
    def test_school_briefings_render_all_four_lines_for_their_exact_live_team(self):
        independent = ROOT / "build" / "flips-verified-story.nes"
        for school, message, opponent in (
            ("azumaichi", 1, 0x3E), ("hirado", 4, 0x41), ("furano", 5, 0x42),
        ):
            with self.subTest(school=school):
                result = verify(
                    ROOT / "build" / f"qa-story-{school}-original",
                    ROOT / "build" / f"qa-story-{school}", independent,
                )
                self.assertEqual(result["briefing_opponent_name_id"], opponent)
                self.assertEqual(result["indexed_snapshots_checked"][-1], {
                    "snapshot": "10", "ids": [f"story_message_{message:02X}"],
                    "lines_checked": 4, "outside_text_changed_pixels": 0,
                })

    @unittest.skipUnless((ROOT / "build" / "qa-story-england" / "completed.txt").exists(),
                         "requires the recorded England briefing")
    def test_england_pixels_require_the_same_live_team_and_fixture(self):
        baseline = ROOT / "build" / "qa-story-england-original"
        translated = ROOT / "build" / "qa-story-england"
        independent = ROOT / "build" / "flips-verified-story.nes"
        result = verify(baseline, translated, independent)
        self.assertTrue(result["england_briefing_fixture"])
        self.assertEqual(result["indexed_snapshots_checked"][-1], {
            "snapshot": "10", "ids": ["story_message_26"], "lines_checked": 3,
            "outside_text_changed_pixels": 0,
        })
        with TemporaryDirectory() as directory:
            copy = Path(directory)
            for path in translated.iterdir():
                if path.is_file():
                    shutil.copyfile(path, copy / path.name)
            manifest_path = copy / "trace_manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            for field in ("briefing_message_fixture", "briefing_opponent_name_id"):
                with self.subTest(field=field):
                    modified = manifest | {field: -1}
                    manifest_path.write_text(json.dumps(modified), encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, f"trace conditions differ: {field}"):
                        verify(baseline, copy, independent)
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            ram_path = copy / "10.ram"
            ram = bytearray(ram_path.read_bytes())
            ram[0x6DC] = 0
            ram_path.write_bytes(ram)
            with self.assertRaisesRegex(ValueError, "opponent variant does not match the live team"):
                verify(baseline, copy, independent)

    @unittest.skipUnless((ROOT / "build" / "qa-story-all-japan" / "completed.txt").exists(),
                         "requires the recorded four-option menu")
    def test_four_option_menu_checks_the_starting_lineup_label_pixels(self):
        baseline = ROOT / "build" / "qa-story-all-japan-original"
        translated = ROOT / "build" / "qa-story-all-japan"
        independent = ROOT / "build" / "flips-verified-story.nes"
        result = verify(baseline, translated, independent)
        self.assertEqual(result["meeting_menu_snapshots_checked"], [
            {"snapshot": "05", "layout": "3", "fields_checked": 3, "outside_text_changed_pixels": 0},
            *(
                {"snapshot": label, "layout": "4", "fields_checked": 4, "outside_text_changed_pixels": 0}
                for label in ("27", "28", "29", "30", "31")
            ),
        ])
        with TemporaryDirectory() as directory:
            copy = Path(directory)
            for path in translated.iterdir():
                if path.is_file():
                    shutil.copyfile(path, copy / path.name)
            with Image.open(translated / "27.png") as original:
                image = original.convert("RGB")
            image.putpixel((184, 64), (255, 0, 0))
            image.save(copy / "27.png")
            with self.assertRaisesRegex(ValueError, "wrong translated pixel"):
                verify(baseline, copy, independent)


if __name__ == "__main__":
    unittest.main()
