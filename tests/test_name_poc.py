import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch as mock_patch

from PIL import Image
from py65.devices.mpu6502 import MPU


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from bps import apply_patch, create_patch
from ct1_names import decode_glyph, extract_names, glossary_matches, verified_rom
import verify_name_poc as verification


class BpsTests(unittest.TestCase):
    def test_roundtrip_disjoint_changes_and_reject_wrong_source_or_corruption(self):
        source = bytes(range(256)) * 1024
        target = bytearray(source)
        target[17:49] = bytes(32)
        target[65536:65700] = b"\xff" * 164
        patch = create_patch(source, bytes(target), "測試")
        self.assertEqual(apply_patch(source, patch), target)
        with self.assertRaisesRegex(ValueError, "source checksum"):
            apply_patch(source[:-1] + b"\x00", patch)
        corrupt = bytearray(patch)
        corrupt[20] ^= 1
        with self.assertRaisesRegex(ValueError, "patch checksum"):
            apply_patch(source, bytes(corrupt))


class GlossaryTests(unittest.TestCase):
    def test_approved_formal_and_nickname_contexts_do_not_collapse(self):
        matches = glossary_matches(ROOT / "ct1_fc_glossary_hk.csv")
        expected = {"たけし": "德仔", "さわだ": "澤田", "さなえ": "早苗", "あねご": "大姐妹",
                    "ろぶそん": "羅拔臣", "びくとりーの": "域多連奴"}
        for kana, translation in expected.items():
            with self.subTest(kana=kana):
                self.assertEqual(len(matches[kana]), 1)
                self.assertEqual(matches[kana][0]["zh_hk_short"], translation)
                self.assertEqual(matches[kana][0]["hk_status"], "confirmed")


@unittest.skipUnless((ROOT / "Captain Tsubasa (Japan).nes").exists(), "requires the local, untracked source ROM")
class NameRomTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = verified_rom(ROOT / "Captain Tsubasa (Japan).nes")

    def cpu(self, rom):
        cpu = MPU()
        cpu.memory[0x8000:0x10000] = rom[16:16 + 0x8000]
        return cpu

    def call(self, cpu, pc):
        cpu.stPushWord(0x7FFE)
        cpu.pc = pc
        for _ in range(1000):
            if cpu.pc == 0x7FFF:
                return
            cpu.step()
        self.fail("6502 routine did not return within 1000 instructions")

    def test_python_decoder_matches_real_6502_for_all_256_codes(self):
        cpu = self.cpu(self.source)
        for code in range(256):
            with self.subTest(code=code):
                cpu.a = code
                self.call(cpu, 0xADB2)
                self.assertEqual(decode_glyph(code), (cpu.a, cpu.y))

    def test_catalog_roundtrips_and_matches_hong_kong_glossary(self):
        catalog = extract_names(self.source, ROOT / "ct1_fc_glossary_hk.csv")
        for entry in catalog:
            offset, length = entry["offset"], entry["max_bytes"]
            self.assertEqual(bytes.fromhex(entry["raw_hex"]), self.source[offset + 1:offset + 1 + length])
        names = {entry["raw_jp"]: entry for entry in catalog}
        self.assertEqual(names["つばさ"]["zh_hk"], "戴志偉")
        self.assertEqual(names["みさき"]["zh_hk"], "泰來")
        self.assertEqual(names["シェスター"]["zh_hk"], "舒斯達")
        self.assertEqual(names["まさお"]["zh_hk"], "立花政")
        self.assertEqual(names["かずお"]["zh_hk"], "立花和")
        self.assertEqual(names["さわだ"]["glossary_status"], "confirmed")
        self.assertEqual(names["さわだ"]["zh_hk"], "澤田")

    @unittest.skipUnless((ROOT / "build" / "Captain_Tsubasa_HK_name_poc.nes").exists(), "build the experimental PoC first")
    def test_hook_preserves_all_other_catalog_entries_and_handles_both_name_columns(self):
        patched = (ROOT / "build" / "Captain_Tsubasa_HK_name_poc.nes").read_bytes()
        for name_id in range(2, 0x6D):
            for x in (0, 3):
                with self.subTest(name_id=name_id, x=x):
                    original, translated = self.cpu(self.source), self.cpu(patched)
                    for cpu in (original, translated):
                        cpu.a, cpu.x = name_id, x
                        self.call(cpu, 0xC9B9)
                    self.assertEqual(original.memory[0x33A:0x360], translated.memory[0x33A:0x360])
                    self.assertEqual(
                        (original.a, original.x, original.y, original.p, original.sp),
                        (translated.a, translated.x, translated.y, translated.p, translated.sp),
                    )

    @unittest.skipUnless((ROOT / "build" / "Captain_Tsubasa_HK_name_poc.nes").exists(), "build the experimental PoC first")
    def test_hook_rasterizes_glossary_name_in_game_color_two_without_overwriting_neighbors(self):
        patched = (ROOT / "build" / "Captain_Tsubasa_HK_name_poc.nes").read_bytes()
        entry = extract_names(self.source, ROOT / "ct1_fc_glossary_hk.csv")[0]
        manifest = json.loads((ROOT / "build" / "font_manifest.json").read_text(encoding="utf-8"))
        offsets = {glyph["char"]: glyph["byte_offset"] for glyph in manifest["glyphs"]}
        font = (ROOT / "build" / "zh_hk.chr").read_bytes()
        expected = [[0] * 48 for _ in range(16)]
        for position, char in enumerate(entry["zh_hk"]):
            for y in range(16):
                for x in range(12):
                    gx = x + 2
                    address = offsets[char] + ((y // 8) * 2 + gx // 8) * 16 + y % 8
                    expected[y][position * 12 + x] = 2 if font[address] & (0x80 >> (gx % 8)) else 0
        for start_x in (0, 3):
            with self.subTest(start_x=start_x):
                cpu = self.cpu(patched)
                cpu.memory[0x330:0x360] = [0xAA] * 48
                cpu.a, cpu.x = 1, start_x
                self.call(cpu, 0xC9B9)
                self.assertEqual(cpu.x - start_x, 6)
                self.assertEqual(cpu.sp, 0xFF)
                written = {
                    base + start_x + column
                    for base in (0x33D, 0x349)
                    for column in range(6)
                }
                for address in range(0x330, 0x360):
                    if address not in written:
                        self.assertEqual(cpu.memory[address], 0xAA)
                for y in range(16):
                    for x in range(48):
                        tile = cpu.memory[(0x349 if y < 8 else 0x33D) + start_x + x // 8]
                        address = 0x20010 + tile * 16 + y % 8
                        color = ((patched[address] >> (7 - x % 8)) & 1) | (((patched[address + 8] >> (7 - x % 8)) & 1) << 1)
                        self.assertEqual(color, expected[y][x], (start_x, x, y))

    @unittest.skipUnless((ROOT / "build" / "qa-name-poc-v2" / "trace_manifest.json").exists(), "record the Mesen regression traces first")
    def test_screenshot_verifier_rejects_minimap_tile_collision(self):
        baseline = ROOT / "build" / "qa-original-font-probe"
        modified = ROOT / "build" / "qa-name-poc-v2"
        independent = ROOT / "build" / "flips-verified-name-poc-v2.nes"
        with mock_patch.object(verification, "FONT_SLOTS", (0xE8,)):
            with self.assertRaisesRegex(ValueError, "overlap original graphics"):
                verification.verify(baseline, modified, independent)

    @unittest.skipUnless((ROOT / "build" / "qa-name-poc-v2" / "trace_manifest.json").exists(), "record the Mesen regression traces first")
    def test_screenshot_verifier_rejects_outside_pixels_and_wrong_rom_identity(self):
        baseline = ROOT / "build" / "qa-original-font-probe"
        modified = ROOT / "build" / "qa-name-poc-v2"
        independent = ROOT / "build" / "flips-verified-name-poc-v2.nes"
        with TemporaryDirectory() as directory:
            tampered = Path(directory)
            for path in [modified / "trace_manifest.json", *modified.glob("[0-9][0-9].png")]:
                (tampered / path.name).write_bytes(path.read_bytes())
            with Image.open(tampered / "01.png") as original:
                image = original.convert("RGB")
            image.putpixel((0, 0), (255, 0, 0))
            image.save(tampered / "01.png")
            with self.assertRaisesRegex(ValueError, "unrelated screen changed"):
                verification.verify(baseline, tampered, independent)
            manifest = json.loads((tampered / "trace_manifest.json").read_text(encoding="utf-8"))
            manifest["rom_sha256"] = "0" * 64
            (tampered / "trace_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "different ROM"):
                verification.verify(baseline, tampered, independent)


if __name__ == "__main__":
    unittest.main()
