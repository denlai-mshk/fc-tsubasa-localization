import json
import runpy
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
inspect_rom = runpy.run_path(str(ROOT / "scripts" / "01_inspect_nes.py"))["inspect_rom"]
font = runpy.run_path(str(ROOT / "scripts" / "03_build_font.py"))


class InspectTests(unittest.TestCase):
    def test_trainer_moves_prg_and_does_not_count_as_padding(self):
        header = b"NES\x1a" + bytes([1, 0, 0x16, 0]) + bytes(8)
        prg = b"\xff" * 16380 + bytes.fromhex("EA 00 00 00")
        rom = header + bytes(512) + prg
        report = inspect_rom(rom)
        self.assertEqual(report["mapper"], 1)
        self.assertEqual(report["chr_type"], "RAM")
        self.assertTrue(report["battery"])
        self.assertEqual(
            report["prg_banks"],
            [{"bank": 0, "file_offset": 528,
              "padding_tail_candidate": {"file_offset": 16909, "byte": "00", "length": 3}}],
        )
        with self.assertRaisesRegex(ValueError, "declares"):
            inspect_rom(rom[:-1])


class FontTests(unittest.TestCase):
    def test_glyph_quadrants_are_row_major_nes_planes(self):
        raster = (0x8040,) + (0,) * 7 + (0x2010,) + (0,) * 7
        payload = font["encode_tiles"](raster)
        self.assertEqual(len(payload), 64)
        self.assertEqual(payload[::16], b"\x80\x40\x20\x10")
        self.assertEqual(payload[:16], b"\x80" + bytes(15))
        self.assertTrue(all(payload[i + 8 : i + 16] == bytes(8) for i in range(0, 64, 16)))

    def test_glossary_respects_short_names_and_preserves_ambiguous_aliases(self):
        names = font["load_names"](ROOT / "ct1_fc_glossary_hk.csv")
        by_kana = {entry["fc_kana_display"]: entry for entry in names}
        self.assertEqual(by_kana["みさき"]["zh_hk_full"], "麥泰來")
        self.assertEqual(by_kana["みさき"]["zh_hk_short"], "泰來")
        self.assertEqual(
            {entry["zh_hk_short"] for entry in names if "たちばな" in entry["fc_kana_alt"]},
            {"立花政", "立花和"},
        )
        self.assertEqual(by_kana["たけし"]["zh_hk_short"], "德仔")
        self.assertEqual(by_kana["さわだ"]["zh_hk_short"], "澤田")
        self.assertEqual(by_kana["さなえ"]["zh_hk_short"], "早苗")
        self.assertEqual(by_kana["あねご"]["zh_hk_short"], "大姐妹")
        with tempfile.TemporaryDirectory() as directory:
            chars = font["glyph_set"](names, Path(directory))
        self.assertTrue(set("戴志偉麥泰來德仔羅拔臣早苗大姐妹") <= chars)

    def test_unconfirmed_names_still_do_not_enter_the_font(self):
        names = font["load_names"](ROOT / "ct1_fc_glossary_hk.csv")
        by_kana = {entry["fc_kana_display"]: entry for entry in names}
        candidates = [by_kana["つばさ"], dict(by_kana["あもろ"], hk_status="review")]
        with tempfile.TemporaryDirectory() as directory:
            chars = font["glyph_set"](candidates, Path(directory))
        self.assertTrue(set("戴志偉") <= chars)
        self.assertNotIn("莫", chars)

    def test_json_translations_enter_the_font_without_keys_or_source_text(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "dialogue.json"
            path.write_text(json.dumps([
                {"id": "ignored", "raw_jp": "あ", "zh_hk": "開波[CTRL:F9:3D]\n喇[CTRL:FA:01]！"},
                {"id": "untranslated", "zh_hk": ""},
            ], ensure_ascii=False), encoding="utf-8")
            self.assertEqual(font["glyph_set"]([], Path(directory)), set("開波喇！"))
            path.write_text('[{"zh_hk": null}]', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "zh_hk string"):
                font["glyph_set"]([], Path(directory))
            path.write_text('[{"zh_hk": "[CTRL:F9]"}]', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "wrong operand length"):
                font["glyph_set"]([], Path(directory))


if __name__ == "__main__":
    unittest.main()
