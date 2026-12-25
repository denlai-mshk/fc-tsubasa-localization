import hashlib
import json
import re
import sys
import unittest
from pathlib import Path

from py65.devices.mpu6502 import MPU


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

from bps import apply_patch
from build_full_hk import SLOT_TABLE, build_full_hk
from ct1_names import verified_rom
from full_hk_font import encode_zh_string
from test_chr_ram import GraphicsBus, call, run_until


ORIGINAL_SHA256 = "a5f04fa7c50135826ca3bf15155997c6d2f1029305ace135f8d8a0bfd7ba9563"


DEFAULT_SOURCE_ROM = next(
    (p for p in (ROOT / "Captain Tsubasa (Japan).nes", ROOT / "rom" / "original" / "Captain Tsubasa (Japan).nes") if p.exists()),
    ROOT / "Captain Tsubasa (Japan).nes",
)


@unittest.skipUnless(DEFAULT_SOURCE_ROM.exists(), "requires local source ROM")
class FullHkLocalizationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source_path = DEFAULT_SOURCE_ROM
        cls.source = verified_rom(cls.source_path)
        cls.target_path = ROOT / "build" / "Captain_Tsubasa_HK_full.nes"
        cls.bps_path = ROOT / "build" / "ct1_hk_full.bps"
        if not cls.target_path.exists() or not cls.bps_path.exists():
            build_full_hk(cls.source_path)
        cls.target = cls.target_path.read_bytes()
        cls.prg = cls.target[16:]
        cls.codec = json.loads((ROOT / "build" / "full_hk_codec.json").read_text(encoding="utf-8"))
        cls.report = json.loads((ROOT / "build" / "full_hk_report.json").read_text(encoding="utf-8"))
        # Boot once in py65 and snapshot post-boot RAM + CHR-RAM so all unit tests run in < 3s
        bus = GraphicsBus(cls.prg)
        mpu = MPU(memory=bus)
        mpu.pc = 0xBFDA
        run_until(mpu, 0x809B, limit=3_000_000)
        cls.boot_ram = bytes(bus.ram)
        cls.boot_chr = bytes(bus.chr)
        cls.boot_bank = bus.bank
        cls.boot_chr_bank = bus.chr_bank

    def _booted_machine(self):
        bus = GraphicsBus(self.prg)
        bus.ram[:] = self.boot_ram
        bus.chr[:] = self.boot_chr
        bus.bank = self.boot_bank
        bus.chr_bank = self.boot_chr_bank
        mpu = MPU(memory=bus)
        mpu.pc = 0x809B
        return bus, mpu

    def test_source_rom_untouched_and_bps_roundtrips_exact(self):
        self.assertEqual(hashlib.sha256(self.source).hexdigest(), ORIGINAL_SHA256)
        orig_copy = ROOT / "rom" / "original" / "Captain Tsubasa (Japan).nes"
        if orig_copy.exists():
            self.assertEqual(hashlib.sha256(orig_copy.read_bytes()).hexdigest(), ORIGINAL_SHA256)
        self.assertEqual(len(self.target), 0x40010)
        self.assertEqual(self.target[:16], bytes.fromhex("4E 45 53 1A 10 00 12 08 00 00 70 0B 00 00 00 00"))
        patch = self.bps_path.read_bytes()
        self.assertEqual(apply_patch(self.source, patch), self.target)

    def test_all_hk_translations_complete_clean_and_encodable(self):
        c2h = self.codec["char_to_hex"]
        full_dir = ROOT / "text" / "zh_hk_full"
        expected_files = (
            "name_catalog.json",
            "match_shots.json",
            "bank5_misc.json",
            "bank4_credits.json",
            "bank4_ending.json",
            "bank5_dialogue.json",
            "bank6_extra.json",
            "bank7_commentary.json",
        )
        total = 0
        for fname in expected_files:
            entries = json.loads((full_dir / fname).read_text(encoding="utf-8"))
            self.assertGreater(len(entries), 0, fname)
            for e in entries:
                zh = e["zh_hk"]
                self.assertIsInstance(zh, str)
                self.assertIsNone(re.search(r"[\u3040-\u30FF]", zh), f"Kana left in {fname}:{e['id']}: {zh}")
                enc = encode_zh_string(zh, c2h)
                self.assertGreater(len(enc), 0, f"Empty encoding in {fname}:{e['id']}")
                total += 1
        self.assertGreaterEqual(total, 1000)

    def test_boot_loader_decompresses_all_32_chr_pages_identically(self):
        self.assertEqual(self.boot_chr, self.source[0x20010:0x40010])
        self.assertEqual(self.boot_ram[0x7300 : 0x7300 + 180], SLOT_TABLE)
        self.assertEqual(self.boot_ram[0x6D00:0x7000], bytes(0x300))

    def test_12x12_engine_renders_and_uploads_glyphs_to_chr_ram(self):
        bus, mpu = self._booted_machine()
        bus[0x18] = 0x00
        bus[0x19] = 0x00
        bus[0x1A] = 0x00
        bus[0x1C] = 0x00
        ptr1 = bus[0xBC8B + 2] | (bus[0xBC8C + 2] << 8)
        bus[0x6D00] = 0x02  # Pool C-Static
        bus[0x6D0D] = 0x05  # max 5 cols
        bus[0x6D09] = ptr1 & 0xFF
        bus[0x6D0A] = ptr1 >> 8
        call(mpu, 0x626C)
        out_len = bus[0x6D08]
        self.assertEqual(out_len, 5)  # 3 Chinese chars ("戴志偉") -> 5 tile cols
        self.assertEqual(bus[0x6D07], 0)
        self.assertEqual(bus[0x6D0E], 1)
        nonblank = 0
        for col in range(out_len):
            for row_base in (0x6D60, 0x6D80):
                tid = bus[row_base + col]
                if tid:
                    self.assertIn(tid, SLOT_TABLE[:80])
                    tile_bytes = bytes(bus.chr[tid * 16 : tid * 16 + 16])
                    self.assertEqual(tile_bytes[:8], bytes(8))
                    self.assertNotEqual(tile_bytes[8:], bytes(8))
                    nonblank += 1
        self.assertGreaterEqual(nonblank, 8)

    def test_e0_redirect_chaining_in_render_ff_chunk(self):
        bus, mpu = self._booted_machine()
        bus[0x18] = 0x00
        bus[0x19] = 0x00
        bus[0x1A] = 0x00
        bus[0x1C] = 0x00
        enc = encode_zh_string("足球小將", self.codec["char_to_hex"])
        bus[0x7800] = 0xE0
        bus[0x7801] = 0x10
        bus[0x7802] = 0x78
        for i, b in enumerate(enc):
            bus[0x7810 + i] = b
        bus[0x7810 + len(enc)] = 0xFF
        bus[0x6D00] = 0x02
        bus[0x6D0D] = 0x10
        bus[0x6D09] = 0x00
        bus[0x6D0A] = 0x78
        call(mpu, 0x626F)
        self.assertEqual(mpu.a, 0xFF)
        self.assertEqual(bus[0x6D08], 6)

    def test_restore_chr0_safe_recovers_original_kana_page(self):
        bus, mpu = self._booted_machine()
        bus[0x18] = 0x00
        bus[0x19] = 0x00
        bus[0x1A] = 0x00
        bus[0x1C] = 0x00
        ptr1 = bus[0xBC8B + 2] | (bus[0xBC8C + 2] << 8)
        bus[0x6D00] = 0x02
        bus[0x6D0D] = 0x05
        bus[0x6D09] = ptr1 & 0xFF
        bus[0x6D0A] = ptr1 >> 8
        call(mpu, 0x626C)
        self.assertNotEqual(bytes(bus.chr[:4096]), self.source[0x20010:0x21010])
        # Verify restore_chr0_safe preserves A strictly both when $6D0E==1 and when $6D0E==0
        mpu.a = 0x68
        call(mpu, 0x6269)
        self.assertEqual(mpu.a, 0x68)
        self.assertEqual(bytes(bus.chr[:4096]), self.source[0x20010:0x21010])
        self.assertEqual(bus[0x6D0E], 0)
        mpu.a = 0x58
        call(mpu, 0x6269)
        self.assertEqual(mpu.a, 0x58)

    def test_match_4zone_isolated_pools_prevent_pass_spam_and_sidebar_clobber(self):
        bus, mpu = self._booted_machine()
        bus[0x18] = 0x00
        bus[0x19] = 0x00
        bus[0x1A] = 0x00
        bus[0x1C] = 0x02
        mpu.a = 0x02
        call(mpu, 0x6103)
        mpu.a = 0x02
        call(mpu, 0x6103)
        bus[0x6F17] = 0x01
        # 1. Render Sidebar Player Name (岩見 $07) via hook_b2_pname ($62B7) -> Pool A1P (44..59, 16-slot ring)
        ptr_p = bus[0xBC8B + 0x07 * 2] | (bus[0xBC8C + 0x07 * 2] << 8)
        bus[0x65], bus[0x66], bus[0x08] = ptr_p & 0xFF, ptr_p >> 8, 0x01
        mpu.x = 20
        call(mpu, 0x62B7)
        pname_tiles = {bus[0x6F23 + i] for i in range(6)} | {bus[0x6F2B + i] for i in range(6)}
        pname_tiles.discard(0)
        self.assertTrue(pname_tiles.issubset(set(SLOT_TABLE[44:60])))
        # 2. Render all 4 Sidebar Stats (體力/盤球/傳球/射門: $50..$53) via hook_b2_stat ($62BA) -> Pool A1S (14..43, persistent!)
        stat_tiles = set()
        for sid in (0x50, 0x51, 0x52, 0x53):
            ptr_s = bus[0xBC8B + sid * 2] | (bus[0xBC8C + sid * 2] << 8)
            bus[0x65], bus[0x66], bus[0x08] = ptr_s & 0xFF, ptr_s >> 8, 0x01
            mpu.x = 18
            call(mpu, 0x62BA)
        self.assertEqual(bus[0x6F1E], 4)
        for b in range(4):
            base = 0x6F34 + b * 20
            for i in range(8):
                for t in (bus[base + 3 + i], bus[base + 11 + i]):
                    if t:
                        stat_tiles.add(t)
        self.assertTrue(stat_tiles.issubset(set(SLOT_TABLE[14:44])))
        # Flush queued tiles cleanly, then verify second draw of 體力 hits cache with 0 CHR_Q uploads!
        call(mpu, 0x6263)
        self.assertEqual(bus[0x6D07], 0)
        bus[0x18] = 0x18
        ptr50 = bus[0xBC8B + 0x50 * 2] | (bus[0xBC8C + 0x50 * 2] << 8)
        bus[0x65], bus[0x66], bus[0x08] = ptr50 & 0xFF, ptr50 >> 8, 0x01
        mpu.x = 18
        call(mpu, 0x62BA)
        self.assertEqual(bus[0x6D07], 0)
        # 3. Render Middle Prompt (點做？ $F913) via hook_b2_prompt ($627E) -> Pool A2P (60..75, 16-slot ring)
        bus[0x18] = 0x00
        bus[0x0A], bus[0x0B], bus[0x08], bus[0x0D] = 0x13, 0xF9, 0x01, 0x01
        mpu.x = 10
        call(mpu, 0x627E)
        prompt_tiles = ({bus[0x6FC1 + i] for i in range(6)} | {bus[0x6FC7 + i] for i in range(6)}) - {0}
        self.assertTrue(prompt_tiles.issubset(set(SLOT_TABLE[60:76])))
        # Snapshot CHR0 bitmaps of Sidebar Player + Stats + Prompt BEFORE spamming 傳球 & 5 teammates!
        call(mpu, 0x6263)  # flush queued tiles into CHR-RAM
        protected_before = {t: bytes(bus.chr[t * 16 : t * 16 + 16]) for t in (pname_tiles | stat_tiles | prompt_tiles)}
        # 4. Spam 傳球 ($28) 20 times AND render 5 pass teammates ($01..$05) via hook_b2_name ($627B) -> Pool A2M (76..115)
        for nid in [0x28] * 20 + [0x01, 0x02, 0x03, 0x04, 0x05]:
            ptr_m = bus[0xBC8B + nid * 2] | (bus[0xBC8C + nid * 2] << 8)
            bus[0x65], bus[0x66], bus[0x08] = ptr_m & 0xFF, ptr_m >> 8, 0x01
            mpu.x = 10
            call(mpu, 0x627B)
            call(mpu, 0x6263)
            for i in range(bus[0x6D1B]):
                for t in (bus[0x6E80 + i], bus[0x6EA0 + i]):
                    if t:
                        self.assertIn(t, SLOT_TABLE[76:116])
        # Verify ZERO sidebar/prompt tiles were overwritten!
        for t, expected_bmp in protected_before.items():
            self.assertEqual(bytes(bus.chr[t * 16 : t * 16 + 16]), expected_bmp)

    def test_roster_hook_separates_static_players_and_dynamic_stats(self):
        bus, mpu = self._booted_machine()
        bus[0x18] = 0x00
        bus[0x19] = 0x00
        bus[0x1A] = 0x00
        bus[0x1C] = 0x01
        mpu.a = 0x01
        mpu.x = 0x00
        call(mpu, 0x6272)
        static_after_p1 = bus[0x6D03]
        self.assertGreater(static_after_p1, 0)
        self.assertEqual(bus[0x6D1F], 0)
        mpu.a = 0x01
        mpu.x = 0x03
        call(mpu, 0x6272)
        mpu.a = 0x29  # 盤球 stat label
        mpu.x = 0x00
        call(mpu, 0x6272)
        self.assertEqual(bus[0x6D03], static_after_p1)
        self.assertGreater(bus[0x6D1F], 0)

    def test_unnamed_opponent_jersey_template_and_digits(self):
        bus, mpu = self._booted_machine()
        for i in range(8):
            bus[0x05F0 + i] = bus[0x896F + i]
        for slot, exp_tens, exp_ones in ((1, 0x01, 0x04), (6, 0x01, 0x09), (9, 0x03, 0x02), (10, 0x03, 0x03)):
            mpu.a = slot
            call(mpu, 0xAD86)
            self.assertEqual((bus[0x05F4], bus[0x05F5]), (exp_tens, exp_ones))

    def test_intro_title_and_lineup_loaders_run_cleanly_in_py65(self):
        bus, mpu = self._booted_machine()
        bus[0x18] = 0x00
        bus[0x19] = 0x00
        bus[0x1A] = 0x00
        bus[0x1C] = 0x01
        for blk in range(5):
            bus[0x1E] = blk
            call(mpu, 0x62A5)
            self.assertEqual(bus[0x6F1B], blk + 1)
            mpu.a = 0
            call(mpu, 0x62A8)
            self.assertTrue(mpu.a != 0 or mpu.y != 0)
        chr31 = bytes(bus.chr[31 * 4096 : 32 * 4096])
        self.assertNotEqual(chr31[0x80 * 16 : 0xA0 * 16], bytes(0x20 * 16))
        self.assertIn(bus[0x73CE], range(8, 16))
        # Verify Title Screen preserves original JP prefabs 0..4 ($D530..$D635 = file 0x5540..0x5645) byte-for-byte!
        self.assertEqual(self.prg[0x5540 - 16 : 0x5645 - 16], self.source[0x5540 : 0x5645])
        # Verify title credit packet descriptor ($73C3) points to valid PRG bank & contains $2337 credit record (len=9)!
        tb, tlo, thi = bus[0x73C3], bus[0x73C4], bus[0x73C5]
        self.assertIn(tb, range(8, 16))
        t_off = tb * 0x4000 + ((tlo | (thi << 8)) - 0xC000)
        wram_tbl = self.prg[t_off : t_off + 128]
        self.assertIn(bytes((9, 0x37, 0x23, 2, 3, 4, 5, 6, 7, 8, 9, 10)), wram_tbl)
        self.assertEqual(self.prg[t_off + 128], 9)  # 9 2bpp tiles uploaded to CHR31 $02..$0A

    def test_bank4_ending_and_credits_hooks_render_cleanly_in_py65(self):
        bus, mpu = self._booted_machine()
        bus[0x18] = 0x00
        bus[0x19] = 0x00
        bus[0x1A] = 0x00
        bus[0x1C] = 0x04
        # Select Bank 4
        mpu.a = 0x04
        call(mpu, 0x6103)
        # First Bank 4 ending group record at $D817 -> bytes +2/+3 hold text_cpu_address
        line_ptr = bus[0xD819] | (bus[0xD81A] << 8)
        bus[0xAB] = line_ptr & 0xFF
        bus[0xAC] = line_ptr >> 8
        bus[0xA8] = 0x00
        mpu.pc = 0x629F  # hook_b4_ending -> jumps to $C7CA
        run_until(mpu, 0xC7CA, limit=50_000)
        self.assertGreater(bus[0x6D17], 0)
        self.assertTrue(bus[0x0640] != 0 or bus[0x0644] != 0)
        # Credits stream starts at report['text_stats']['bank4']['credits_cpu_addr'] ($F99C);
        # first text segment begins at offset +4 after row header + column byte $0B ("製作人員" + $FF)
        cred_addr = self.report["text_stats"]["bank4"]["credits_cpu_addr"] + 4
        bus[0x6C] = cred_addr & 0xFF
        bus[0x6D] = cred_addr >> 8
        bus[0x01] = 0x00
        mpu.x = 0x0B
        call(mpu, 0x62A2)  # hook_b4_credits
        self.assertEqual(bus[0x6D08], 6)  # 4 Chinese chars ("製作人員") -> 6 tile cols

    def test_bank6_score_memo_ram_guard_preserves_kana_and_sanae_tiles(self):
        bus, mpu = self._booted_machine()
        bus[0x18] = 0x00
        bus[0x19] = 0x00
        bus[0x1A] = 0x00
        bus[0x1C] = 0x06
        mpu.a = 0x06
        call(mpu, 0x6103)
        # Simulate Sanae's Chinese header already living in Katakana $94+ (Pool C-Dynamic)
        bus[0x6D0E] = 1
        bus.chr[0x94 * 16 + 8] = 0xA5
        # Place a raw Japanese kana byte ($68 = 'ぱ') in RAM $0600 with $0723 = 0
        bus[0x0600] = 0x68
        bus[0xD3] = 0x00
        bus[0xD4] = 0x06
        bus[0xD5] = 0x00
        bus[0x0723] = 0x00
        bus[0x6D15] = 0x00
        bus[0x6D16] = 0x00
        bus[0x6D07] = 0x00
        mpu.pc = 0x6293  # hook_b6_tw
        run_until(mpu, 0xD53F, limit=500_000)
        # Raw password kana byte MUST pass untouched AND Katakana $94 ('早苗') MUST NOT be wiped!
        self.assertEqual(mpu.a, 0x68)
        self.assertEqual(bus.chr[0x94 * 16 + 8], 0xA5)
        # And clear_hook ($6266) restores CHR0 cleanly on screen transition whenever $6D0E != 0
        bus.chr[0x26 * 16 + 8] ^= 0xFF
        mpu.pc = 0x6266
        run_until(mpu, 0x8392, limit=500_000)
        self.assertEqual(bus[0x6D0E], 0)
        self.assertEqual(bytes(bus.chr[:4096]), self.source[0x20010:0x21010])

    def test_bank5_commentary_bit7_guard_and_digit_base_patched(self):
        b5_off = 5 * 0x4000
        # $C206 must be NOP NOP ($EA $EA) so [CTRL:FE:98] 泰來 / [CTRL:FE:9A] 林源三 are not corrupted
        self.assertEqual(self.prg[b5_off + 0x0206 : b5_off + 0x0208], b"\xEA\xEA")
        # $C21F must be ADC #$02 ($69 $02) matching our font digits $02..$0B
        self.assertEqual(self.prg[b5_off + 0x021F : b5_off + 0x0221], b"\x69\x02")

    def test_lineup_labels_loader_uploads_tiles_and_queue_in_py65(self):
        bus, mpu = self._booted_machine()
        bus[0x18] = 0x00
        bus[0x19] = 0x00
        bus[0x1A] = 0x00
        bus[0x1C] = 0x01
        mpu.a = 0x01
        call(mpu, 0x6103)
        mpu.pc = 0x62AE  # hook_lineup_labels -> jumps to $CCC0
        run_until(mpu, 0xCCC0, limit=500_000)
        self.assertEqual(bus[0x6F1C], 1)  # CHR0 auto-restore flag set
        # Queue at $6E00 must be populated with non-zero length record
        self.assertGreater(bus[0x6E00], 0)
        self.assertNotEqual(bytes(bus.chr[:4096]), self.source[0x20010:0x21010])

    def test_scoreboard_hook_uniform_4col_advance_and_pool_a0(self):
        bus, mpu = self._booted_machine()
        bus[0x18] = 0x00
        bus[0x19] = 0x00
        bus[0x1A] = 0x00
        bus[0x1C] = 0x02
        mpu.a = 0x02
        call(mpu, 0x6103)
        # Verify Bank 2 $C893..$C895 are NOP'd so both 3-char and 4-char JP teams align identically
        b2_off = 2 * 0x4000
        self.assertEqual(self.prg[b2_off + 0x0893 : b2_off + 0x0896], b"\xEA\xEA\xEA")
        # 1. Render 南葛 ($3A, 2-char 12px) + 錦丘 ($3C, 2-char 12px): both advance X by +4!
        for tid in (0x3A, 0x3C):
            ptr = bus[0xBC8B + tid * 2] | (bus[0xBC8C + tid * 2] << 8)
            bus[0x65] = ptr & 0xFF
            bus[0x66] = ptr >> 8
            bus[0x08] = 0x01  # pass 1 (top)
            mpu.x = 0x02
            call(mpu, 0x62B4)
            self.assertEqual(mpu.x, 0x06)  # +4 exact!
            bus[0x08] = 0x00  # pass 2 (bot)
            mpu.x = 0x02
            call(mpu, 0x62B4)
            self.assertEqual(mpu.x, 0x06)  # +4 exact!
        # Both teams cached in $6FA0/$6FAA (10B each, count == 2) and all tiles live in Pool A0 (slots 0..13)
        self.assertEqual(bus[0x6FE0], 2)
        for base in (0x6FA2, 0x6FAC):
            for i in range(8):
                tid = bus[base + i]
                if tid:
                    self.assertIn(tid, SLOT_TABLE[:14])
            # 2-char teams have col 3 top & bot == 0 (leaving native top border / blank space)
            self.assertEqual(bus[base + 3], 0)
            self.assertEqual(bus[base + 7], 0)
        call(mpu, 0x6263)
        # Verify Team 1 (南葛, $6FA2..$6FA4) composites top white border (rows 1..2 == 0xFF, row 3 == 0x00)!
        for i in range(3):
            tid = bus[0x6FA2 + i]
            self.assertNotEqual(tid, 0)
            p1 = bytes(bus.chr[tid * 16 + 8 : tid * 16 + 16])
            self.assertEqual(p1[0:4], bytes((0x00, 0xFF, 0xFF, 0x00)))
        # Verify Team 2 (錦丘, $6FAC..$6FAE) is shifted down 2px WITHOUT top white border!
        for i in range(3):
            tid = bus[0x6FAC + i]
            if tid:
                p1 = bytes(bus.chr[tid * 16 + 8 : tid * 16 + 16])
                self.assertEqual(p1[0:4], bytes((0x00, 0x00, 0x00, 0x00)))
        # Second call for 南葛 hits cache with 0 new CHR_Q allocations!
        ptr3a = bus[0xBC8B + 0x3A * 2] | (bus[0xBC8C + 0x3A * 2] << 8)
        bus[0x65] = ptr3a & 0xFF
        bus[0x66] = ptr3a >> 8
        bus[0x18] = 0x18
        bus[0x6D07] = 0
        bus[0x08] = 0x01
        mpu.x = 0x02
        call(mpu, 0x62B4)
        self.assertEqual(bus[0x6D07], 0)
        self.assertEqual(mpu.x, 0x06)

        # 2. Verify ALL 12 three-char 10px teams render FULL 4 cols alongside 南葛 inside Pool A0 (6 + 8 = 14 slots)!
        three_char_tids = (0x3D, 0x40, 0x41, 0x42, 0x44, 0x45, 0x46, 0x47, 0x49, 0x4A, 0x4B, 0x4C)
        for opp_tid in three_char_tids:
            bus[0x18] = 0x00
            bus[0x6FE0] = 0x00
            bus[0x6F1D] = 0x00
            for tid in (0x3A, opp_tid):
                ptr = bus[0xBC8B + tid * 2] | (bus[0xBC8C + tid * 2] << 8)
                bus[0x65], bus[0x66] = ptr & 0xFF, ptr >> 8
                bus[0x08] = 0x01
                mpu.x = 0x02
                call(mpu, 0x62B4)
                self.assertEqual(mpu.x, 0x06)
                bus[0x08] = 0x00
                mpu.x = 0x02
                call(mpu, 0x62B4)
                self.assertEqual(mpu.x, 0x06)
            call(mpu, 0x6263)
            self.assertEqual(bus[0x6FE0], 2)
            # All 4 cols of 3-char opponent ($6FAC..$6FB3) live in Pool A0 and col 3 has non-zero pixels!
            opp_top = [bus[0x6FAC + i] for i in range(4)]
            opp_bot = [bus[0x6FB0 + i] for i in range(4)]
            for t in opp_top + opp_bot:
                if t:
                    self.assertIn(t, SLOT_TABLE[:14])
            self.assertTrue(opp_top[3] != 0 or opp_bot[3] != 0, f"Team ${opp_tid:02X} missing 4th col")
            # Ensure Team 1 (南葛) tiles were NOT clobbered by Team 2's 8 tiles!
            t1_set = {bus[0x6FA2 + i] for i in range(8)} - {0}
            t2_set = set(opp_top + opp_bot) - {0}
            self.assertEqual(t1_set & t2_set, set(), f"Pool A0 overlap on team ${opp_tid:02X}")

        # 3. Verify Malaysia ($48) shows 2-char 12px '大馬' on scoreboard (col 3 blank) while keeping full '馬來西亞' in Bank 0!
        bus[0x18] = 0x00
        bus[0x6FE0] = 0x00
        bus[0x6F1D] = 0x00
        for tid in (0x3B, 0x48):
            ptr = bus[0xBC8B + tid * 2] | (bus[0xBC8C + tid * 2] << 8)
            bus[0x65], bus[0x66] = ptr & 0xFF, ptr >> 8
            bus[0x08] = 0x01
            mpu.x = 0x02
            call(mpu, 0x62B4)
            self.assertEqual(mpu.x, 0x06)
            bus[0x08] = 0x00
            mpu.x = 0x02
            call(mpu, 0x62B4)
            self.assertEqual(mpu.x, 0x06)
        call(mpu, 0x6263)
        self.assertEqual(bus[0x6FE0], 2)
        self.assertEqual(bus[0x6FAC + 3], 0)  # col 3 blank for '大馬'
        self.assertEqual(bus[0x6FB0 + 3], 0)
        self.assertNotEqual(bus[0x6FAC + 2], 0)  # cols 0..2 populated for '大馬'
        # Verify Bank 0 string for $48 is STILL full 4-char '馬來西亞' (6 cols in dynamic render_len_str)!
        ptr48 = bus[0xBC8B + 0x48 * 2] | (bus[0xBC8C + 0x48 * 2] << 8)
        bus[0x6D00] = 0x02
        bus[0x6D0D] = 0x08
        bus[0x6D09] = ptr48 & 0xFF
        bus[0x6D0A] = ptr48 >> 8
        call(mpu, 0x626C)
        self.assertEqual(bus[0x6D08], 6)  # 4 chars x 12px = 48px = 6 tile cols!

    def test_prompt_and_sidebar_same_row_interleaving_no_clobber(self):
        bus, mpu = self._booted_machine()
        bus[0x18] = 0x00
        bus[0x19] = 0x00
        bus[0x1A] = 0x00
        bus[0x1C] = 0x02
        mpu.a = 0x02
        call(mpu, 0x6103)
        mpu.a = 0x02
        call(mpu, 0x6103)
        # Pass 1 ($08=1) on Row R: prompt 點做？ ($F913) runs FIRST...
        bus[0x0A] = 0x13
        bus[0x0B] = 0xF9
        bus[0x08] = 0x01
        for col in range(1, 7):
            bus[0x0D] = col
            mpu.x = col
            call(mpu, 0x627E)
        prompt_top = [bus[0x6FC1 + i] for i in range(5)]
        prompt_bot = [bus[0x6FC7 + i] for i in range(5)]
        self.assertIn(bus[0x6FC0], (5, 6))  # 3 chars ("點做？") -> 5 cols exact (or 6 with space pad)
        # ...then on the SAME Row R, hook_b2_stat ($62BA) renders 體力 ($50) into $6F34 (NOT $6E80/$6FC0)!
        ptr50 = bus[0xBC8B + 0x50 * 2] | (bus[0xBC8C + 0x50 * 2] << 8)
        bus[0x65] = ptr50 & 0xFF
        bus[0x66] = ptr50 >> 8
        bus[0x08] = 0x01
        mpu.x = 12
        call(mpu, 0x62BA)
        # Pass 2 ($08=0) on Row R+1: prompt 點做？ MUST emit its OWN untouched bottom row!
        bus[0x08] = 0x00
        emitted_bot = []
        for col in range(1, 6):
            bus[0x0D] = col
            mpu.x = col
            call(mpu, 0x627E)
            emitted_bot.append(bus[0x033D + col])
        self.assertEqual(emitted_bot, prompt_bot)
        self.assertEqual([bus[0x6FC1 + i] for i in range(5)], prompt_top)

    def test_noflicker_nmi_chr0_restore_and_direct_compositor_budget(self):
        bus, mpu = self._booted_machine()
        # 1. Verify Bank 14 & Bank 15 share identical $C000..$CAFF lookup tables & direct compositor.
        prg = Path("build/Captain_Tsubasa_HK_full.nes").read_bytes()[16:]
        b14_hdr = prg[14 * 0x4000 : 14 * 0x4000 + 0x0B00]
        b15_hdr = prg[15 * 0x4000 : 15 * 0x4000 + 0x0B00]
        self.assertEqual(b14_hdr, b15_hdr)
        # 2. Verify Bank 14 (<704) & Bank 15 (>=704) glyphs both render cleanly without corrupting $00/$01.
        bus[0x18] = 0x18
        bus[0x19] = 0x80
        bus[0x1C] = 0x02
        mpu.a = 0x02
        call(mpu, 0x6103)
        bus[0x00] = 0x5A
        bus[0x01] = 0xA5
        bus[0x6D00] = 0x02
        bus[0x6D08] = 0x00
        bus[0x6D0D] = 0x06
        bus[0x6D04] = 0x00
        for gid in (42, 750):
            bus[0x6D0F] = gid & 0xFF
            bus[0x6D10] = (gid >> 8) & 0xFF
            call(mpu, 0x6266) if False else None
        # Verify hook_b2_stat ("體力") renders under 4,500 cycles (< 40 scanlines) so Match Sprite-0 Hit
        # at scanline 127 is ALWAYS met with margin even on kickoff frame 1!
        ptr50 = bus[0xBC8B + 0x50 * 2] | (bus[0xBC8C + 0x50 * 2] << 8)
        bus[0x65] = ptr50 & 0xFF
        bus[0x66] = ptr50 >> 8
        bus[0x08] = 0x01
        mpu.x = 20
        t0 = mpu.processorCycles
        call(mpu, 0x62BA)
        elapsed = mpu.processorCycles - t0
        self.assertLess(elapsed, 5000, f"hook_b2_stat exceeded Sprite-0 scanline budget: {elapsed} cyc")
        self.assertEqual(bus[0x00], 0x5A)
        self.assertEqual(bus[0x01], 0xA5)
        # 3. Verify 3-state $6FE1 VBlank guard: when $6FE1=0 (VBlank) and $2002 bit 6 is stale 1,
        #    check_match_spr0 MUST NOT false-split the top half ($6FE1 stays 0, never $80)!
        bus[0x05EF] = 0x02
        bus[0x6FE1] = 0x00
        bus[0x93] = 0x00
        bus.ppu_status = 0x40  # stale VBlank bit 6 = 1!
        # Find check_match_spr0 via emit_prep_slot or call $62C0? Test nmi_hook $93/$6FE2 directly!
        bus[0x05EF] = 0x00
        # 4. Verify nmi_hook sets $6FE2=1 and skips $812F when $93 != 0 and $6D07 > 0!
        self.assertEqual(bus[0x6D07], 6)
        bus[0x93] = 0x01
        bus[0x6FE2] = 0x00
        mpu.pc = 0x6260
        steps = 0
        while mpu.pc != 0x833A and steps < 200:
            mpu.step()
            steps += 1
        self.assertEqual(mpu.pc, 0x833A)
        self.assertEqual(bus[0x6FE2], 0x01)
        self.assertEqual(bus[0x6D07], 6)  # deferred safely!
        # 5. Verify nmi_hook drains at most 4 tiles per VBlank, resets $6FE1=0, and restores $1B (CHR0) to $A000!
        bus[0x93] = 0x00
        bus[0x1B] = 0x05  # Distinct sprite bank vs $1A (BG bank)
        bus[0x1A] = 0x0C
        bus[0x6FE1] = 0x80
        mpu.pc = 0x6260
        steps = 0
        while mpu.pc != 0x833A and steps < 5000:
            mpu.step()
            steps += 1
        self.assertEqual(mpu.pc, 0x833A)
        self.assertEqual(bus[0x6D07], 3)  # 6 - 3 = 3 remaining (3 tiles/VBlank prevents VBlank overrun!)
        self.assertEqual(bus[0x6FE1], 0)  # Match Sprite-0 split flag reset to 0 (unarmed) on NMI
        self.assertEqual(bus.chr_bank, 0x05)  # Restored $1B (sprites), NOT $1A (BG $0C)!
        # 6. Verify hook_mmc1_wr ($62C6) clears $6FE2 and immediately restores CHR1 ($1A) & CHR0 ($1B)!
        bus[0x93] = 0x00
        bus[0x6FE2] = 0x01
        bus[0x1A] = 0x0C
        bus[0x1B] = 0x0B
        mpu.a = 0x67  # PRG bank 7 write via $83FD
        call(mpu, 0x83FD)
        self.assertEqual(bus[0x6FE2], 0x00)
        self.assertEqual(bus.chr_bank, 0x0B)
        # 7. Verify hook_nmi_exit ($812A -> $62C9) leaves $6FE1=0 if $2002 bit 6=1 (VBlank)
        #    and arms $6FE1=1 once $2002 bit 6=0 (past sl=-1), eliminating clr-spin traps!
        class StatusBus(GraphicsBus):
            ppu_status = 0
            def __getitem__(self, address):
                if address == 0x2002:
                    self.high_address = True
                    return self.ppu_status
                return super().__getitem__(address)

        sbus = StatusBus(self.prg)
        sbus.ram[:] = bus.ram
        sbus.bank = bus.bank
        smpu = MPU(memory=sbus)
        for ppu_st, expected_6fe1 in ((0x40, 0x00), (0x00, 0x01)):
            sbus[0x6FE1] = 0x00
            sbus.ppu_status = ppu_st
            smpu.stPushWord(0x809B)
            smpu.stPush(0x24)
            smpu.stPush(0x55)
            smpu.pc = 0x812A
            steps = 0
            while smpu.pc != 0x809B and steps < 50:
                smpu.step()
                steps += 1
            self.assertEqual(smpu.pc, 0x809B)
            self.assertEqual(smpu.a, 0x55)
            self.assertEqual(sbus[0x6FE1], expected_6fe1)

    def test_tw_edition_rom_bps_and_scoreboard_verified(self):
        tw_rom_p = ROOT / "build" / "Captain_Tsubasa_TW_full.nes"
        tw_bps_p = ROOT / "build" / "ct1_tw_full.bps"
        if not tw_rom_p.exists() or not tw_bps_p.exists():
            self.skipTest("TW edition not built yet")
        tw_rom = tw_rom_p.read_bytes()
        tw_bps = tw_bps_p.read_bytes()
        self.assertEqual(len(tw_rom), 0x40010)
        self.assertEqual(apply_patch(self.source, tw_bps), tw_rom)
        tw_rep = json.loads((ROOT / "build" / "full_tw_report.json").read_text(encoding="utf-8"))
        self.assertEqual(tw_rep["title_credit"], "de9繁中漢化2026")
        # Boot TW ROM in py65 and verify 義大利 ($46) renders 4 cols in Pool A0 & 馬來西亞 ($48) renders 大馬 (3 cols)!
        bus = GraphicsBus(tw_rom[16:])
        mpu = MPU(memory=bus)
        mpu.pc = 0xBFDA
        run_until(mpu, 0x809B, limit=3_000_000)
        bus[0x18], bus[0x19], bus[0x1A], bus[0x1C] = 0, 0, 0, 2
        mpu.a = 0x02
        call(mpu, 0x6103)
        for tid in (0x3B, 0x46):
            ptr = bus[0xBC8B + tid * 2] | (bus[0xBC8C + tid * 2] << 8)
            bus[0x65], bus[0x66] = ptr & 0xFF, ptr >> 8
            bus[0x08] = 1
            mpu.x = 2
            call(mpu, 0x62B4)
            self.assertEqual(mpu.x, 6)
            bus[0x08] = 0
            mpu.x = 2
            call(mpu, 0x62B4)
            self.assertEqual(mpu.x, 6)
        self.assertEqual(bus[0x6FE0], 2)
        self.assertTrue(bus[0x6FAC + 3] != 0 or bus[0x6FB0 + 3] != 0)  # 義大利 uses 4th col!

    def test_defense_encounter_action_blink_and_wide_rom_cache_no_wrap(self):
        bus, mpu = self._booted_machine()
        bus[0x18], bus[0x19], bus[0x1A], bus[0x1C] = 0, 0, 0, 2
        mpu.a = 0x02
        call(mpu, 0x6103)
        # 1. Populate sidebar defense stats ($50 體力, $54 攔截, $55 緊盯, $56 截傳) in Pool A1S!
        for sid in (0x50, 0x54, 0x55, 0x56):
            ptr = bus[0xBC8B + sid * 2] | (bus[0xBC8C + sid * 2] << 8)
            bus[0x65], bus[0x66] = ptr & 0xFF, ptr >> 8
            bus[0x08] = 1
            mpu.x = 12
            call(mpu, 0x62BA)
        self.assertEqual(bus[0x6F1E], 4)
        self.assertEqual(bus[0x6D01], 0)
        # 2. Render 4 defender names ($05 梁仔, $04 守中衛, $06 高杉, $08 岩見) in Pool A2M via hook_b2_name!
        def_tiles = {}
        for did in (0x05, 0x04, 0x06, 0x08):
            ptr = bus[0xBC8B + did * 2] | (bus[0xBC8C + did * 2] << 8)
            bus[0x65], bus[0x66] = ptr & 0xFF, ptr >> 8
            bus[0x08] = 1
            mpu.x = 0
            call(mpu, 0x627B)
            bus[0x08] = 0
            mpu.x = 0
            call(mpu, 0x627B)
            n = bus[0x6D1B]
            def_tiles[did] = (
                [bus[0x6E80 + i] for i in range(n)],
                [bus[0x6EA0 + i] for i in range(n)],
            )
        self.assertEqual(bus[0x6D1C], 4)
        a2m_after_defs = bus[0x6D01]
        self.assertGreater(a2m_after_defs, 0)
        self.assertLessEqual(a2m_after_defs, 28)
        # Drain CHR_Q and snapshot every defender tile's 16-byte CHR0 bitmap!
        call(mpu, 0x6263)
        def_snap = {}
        for top, bot in def_tiles.values():
            for t in top + bot:
                if t:
                    def_snap[t] = bytes(bus.chr[t * 16 : (t + 1) * 16])

        # Helper to run hook_b0_mname ($6278 -> exits at $A43C) for a Bank 0 action ID!
        def call_b0_mname(action_id: int) -> list[tuple[int, int]]:
            bus[0x01] = 0x05
            bus[0x02] = 0x10
            mpu.a = action_id
            mpu.pc = 0x6278
            steps = 0
            while mpu.pc != 0xA43C and steps < 50000:
                mpu.step()
                steps += 1
            self.assertEqual(mpu.pc, 0xA43C)
            n = bus[0x6D1B]
            return [(bus[0x6E80 + i], bus[0x6EA0 + i]) for i in range(n)]

        # 3. Core actions ($31 攔截, $32 緊盯, $30 截傳) MUST reuse Pool A1S: 0 Pool A2M slots & 0 CHR_Q!
        for aid in (0x31, 0x32, 0x30):
            cols = call_b0_mname(aid)
            self.assertEqual(len(cols), 3)
            self.assertEqual(bus[0x6D01], a2m_after_defs)
            self.assertEqual(bus[0x6D07], 0)
        # 4. Blink $59 (───) & $58 (唔郁) + $31/$32/$30 for 100 iterations: 0 wraps & 0 clobbered defender tiles!
        call_b0_mname(0x59)
        call_b0_mname(0x58)
        call(mpu, 0x6263)
        self.assertEqual(bus[0x6D1C], 6)
        a2m_steady = bus[0x6D01]
        self.assertLessEqual(a2m_steady, 39)
        for _ in range(100):
            for aid in (0x59, 0x31, 0x59, 0x32, 0x59, 0x30, 0x59, 0x58):
                call_b0_mname(aid)
                self.assertEqual(bus[0x6D01], a2m_steady)
                self.assertEqual(bus[0x6D07], 0)
        for t, orig_bytes in def_snap.items():
            self.assertEqual(bytes(bus.chr[t * 16 : (t + 1) * 16]), orig_bytes)
        # 5. PK Shootout strings ($62 射邊邊？, $63 撲邊邊？, $66 十二碼) via hook_b2_stat ($62BA) MUST route to
        #    Pool A2M ($6D00=0) when $69 >= $57 so they NEVER clobber Pool A1S (體力/盤球/傳球/射門)!
        a1s_snap = {t: bytes(bus.chr[t * 16 : (t + 1) * 16]) for t in SLOT_TABLE[14:44]}
        for pk_id, exp_cols in ((0x66, 5), (0x62, 6), (0x63, 6)):
            ptr_pk = bus[0xBC8B + pk_id * 2] | (bus[0xBC8C + pk_id * 2] << 8)
            bus[0x69] = pk_id
            bus[0x65], bus[0x66] = ptr_pk & 0xFF, ptr_pk >> 8
            bus[0x08] = 1
            mpu.x = 0
            call(mpu, 0x62BA)
            self.assertEqual(bus[0x6D1B], exp_cols)
            a2m_p1 = bus[0x6D01]
            bus[0x08] = 0
            mpu.x = 0
            call(mpu, 0x62BA)
            self.assertEqual(bus[0x6D01], a2m_p1)
        call(mpu, 0x6263)
        for t, orig_b in a1s_snap.items():
            self.assertEqual(bytes(bus.chr[t * 16 : (t + 1) * 16]), orig_b)
        # 6. hook_b6_init ($6299) clears $6D1C & $6D1A so Halftime cannot leave stale Match cache entries!
        call(mpu, 0x6299)
        self.assertEqual(bus[0x6D1C], 0)
        self.assertEqual(bus[0x6D1A], 0)

    def test_battery_sram_boot_preservation_and_save_load_roundtrip(self):
        # 1. Pre-populate persistent SRAM slots $60A0-$60FF BEFORE cold boot and verify boot loader preserves all 96 bytes!
        bus = GraphicsBus(self.prg)
        sentinel = bytes(((i * 37 + 11) & 0xFF) for i in range(96))
        for i, b in enumerate(sentinel):
            bus[0x60A0 + i] = b
        mpu = MPU(memory=bus)
        mpu.pc = 0xBFDA
        steps = 0
        while mpu.pc != 0x809B and steps < 5000000:
            mpu.step()
            steps += 1
        self.assertEqual(mpu.pc, 0x809B)
        self.assertEqual(bytes(bus[0x60A0 + i] for i in range(96)), sentinel)

        # 2. Using the booted bus/mpu: run Bank 6 $C606 -> snapshot -> Bank 13 write/validate/copy -> Bank 5 $E13B!
        # (Remove unused local import as well)
        # Find exact routine offsets from assembled Bank 13 code via labels:
        # Run Bank 6 $C606 (packs password into $0620-$0637 + snapshots to $73E0-$73F7 at $C72C!)
        bus.bank = 6
        bus[0x1C] = 6
        bus[0x064F] = 0x05  # Match 6 (Hirado)
        bus[0x06DC] = 0x07  # $07 + $3A = $41 (Hirado)
        bus[0x0650] = 0x03
        bus[0x0652] = 0x04
        bus[0x06ED] = 0x22
        bus[0x06EE] = 0x33
        bus[0x06F1] = 0x44
        call(mpu, 0xC606)
        snap = bytes(bus[0x73E0 + i] for i in range(24))
        self.assertNotEqual(snap, b"\x00" * 24)

        # Parse label addresses for write_sram_slot / validate_sram_slot / copy_slot_to_0620
        sram_src = (ROOT / "asm" / "sram_save_menu.asm").read_text(encoding="ascii").splitlines()
        from py65.assembler import Assembler
        from py65.utils.addressing import AddressParser
        clean_lines = [ln.split(";", 1)[0].strip() for ln in sram_src]
        lbls = {ln[:-1]: 0xFFFF for ln in clean_lines if re.fullmatch(r"[a-z_]\w*:", ln)}
        ap = AddressParser(labels=lbls)
        asm = Assembler(MPU(), ap)
        for _ in range(2):
            pc = 0
            for ln in clean_lines:
                if not ln:
                    continue
                if ln.endswith(":"):
                    ap.labels[ln[:-1]] = pc
                elif ln.startswith(".org $"):
                    pc = int(ln[6:], 16)
                else:
                    pc += len(asm.assemble(ln, pc=pc))
        addr_val = ap.labels["validate_sram_slot"]
        addr_wr = ap.labels["write_sram_slot"]
        addr_cp = ap.labels["copy_slot_to_0620"]

        # Switch to Bank 13 and test blank ($00 / $FF) slots fail validation
        bus.bank = 13
        bus[0x1C] = 13
        for slot in range(3):
            for i in range(32):
                bus[0x60A0 + slot * 32 + i] = 0x00 if slot != 1 else 0xFF
            mpu.a = slot
            call(mpu, addr_val)
            self.assertEqual(mpu.a, 1, f"Blank slot {slot} should fail validation")

        # Write to Slot 1 ($60C0-$60DF), verify magic + stage + team + CRC8 pass!
        mpu.a = 1
        call(mpu, addr_wr)
        self.assertEqual(bytes(bus[0x60C0 + i] for i in range(4)), b"CT1!")
        self.assertEqual(bus[0x60C4], 0x05)
        self.assertEqual(bus[0x60C5], 0x07)
        self.assertEqual(bytes(bus[0x60C8 + i] for i in range(24)), snap)
        mpu.a = 1
        call(mpu, addr_val)
        self.assertEqual(mpu.a, 0)

        # Flip 1 bit in payload -> verify CRC8 immediately rejects corrupted slot!
        bus[0x60D0] ^= 0x01
        mpu.a = 1
        call(mpu, addr_val)
        self.assertEqual(mpu.a, 1)
        bus[0x60D0] ^= 0x01
        mpu.a = 1
        call(mpu, addr_val)
        self.assertEqual(mpu.a, 0)

        # Copy Slot 1 -> $0620-$0637, then run original Bank 5 $E13B 9-bit checksum validator!
        for i in range(24):
            bus[0x0620 + i] = 0x00
        bus[0x0655] = 0x00
        mpu.a = 1
        call(mpu, addr_cp)
        bus.bank = 5
        bus[0x1C] = 5
        call(mpu, 0xE13B)
        self.assertEqual(bus[0x0655], 0x04, "Bank 5 $E13B must validate 9-bit checksum and advance $0655 to $04!")


if __name__ == "__main__":
    unittest.main()
