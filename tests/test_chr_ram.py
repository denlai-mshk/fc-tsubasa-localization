import hashlib
import json
import random
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from py65.devices.mpu6502 import MPU


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from asm6502 import assemble
from build_chr_ram import pack_graphics, unpack_graphics
from build_mmc3_native import (
    animation_pointer_words, audio_pointer_words, load_graphics_pointer_words, load_pointer_words,
    include_reviewed_code, match_sprite_pointer_words, relocate_computed_addresses, relocate_observed_code,
    relocate_packed_pointer, typed_pointer_words,
)
from ct1_names import verified_rom
from mmc3_inventory import decode_observed, inventory, relocated_address
from roster_font import (
    ROSTER_NAME_PIXELS, lineup_packet, load_glyphs, make_profile, squad_names, text_tiles, word_tiles,
)


class GraphicsEncodingTests(unittest.TestCase):
    def test_lzss_overlap_window_wrap_long_runs_and_truncation(self):
        for data in (
            b"", b"A", b"AA", b"AAA", bytes(range(256)),
            b"A" * 129 + bytes(range(128)) + b"B" * 257,
            bytes(range(256)) * 16,
            bytes(range(251)) * 8 + b"abc" * 696,
        ):
            with self.subTest(length=len(data)):
                self.assertEqual(unpack_graphics(pack_graphics(data)), data)
        for data in (b"\x01", b"\x01\x00", b"\x02A", b"\x02A\x00\xF8"):
            with self.subTest(payload=data):
                with self.assertRaisesRegex(ValueError, "truncated"):
                    unpack_graphics(data)
        with self.assertRaisesRegex(ValueError, "precedes the output"):
            unpack_graphics(b"\x01\x00\x00")
        with self.assertRaisesRegex(ValueError, "6502 counter"):
            unpack_graphics(b"\x02A\x00\xF8\xFF")
        with self.assertRaisesRegex(ValueError, "4096-byte"):
            pack_graphics(bytes(4097))

    def test_assembler_resolves_forward_labels_and_rejects_bad_layout(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "test.asm"
            path.write_text(".org $6000\nBNE later\nLDA #$01\nlater:\nRTS\n", encoding="ascii")
            self.assertEqual(assemble(path)[0x6000], bytes.fromhex("D0 02 A9 01 60"))
            path.write_text(".org $6000\nBNE later\n.org $6100\nlater:\nRTS\n", encoding="ascii")
            with self.assertRaisesRegex(ValueError, "branch out of range"):
                assemble(path)
            path.write_text(".org $6000\nLDA #$00\n.org $6001\nRTS\n", encoding="ascii")
            with self.assertRaisesRegex(ValueError, "overlapping"):
                assemble(path)

    def test_word_width_and_profile_budget_fail_explicitly(self):
        glyphs = {"A": ((b"\xFF" * 8 + bytes(8)) * 4, 16)}
        with self.assertRaisesRegex(ValueError, "48-pixel"):
            word_tiles("AAAA", glyphs)
        with self.assertRaisesRegex(ValueError, "40-pixel"):
            make_profile([1], {1: "AAA"}, list(range(1, 256)), glyphs)
        with self.assertRaisesRegex(ValueError, "safe tile budget"):
            make_profile([1], {1: "A"}, [], glyphs)


class Mmc3InventoryTests(unittest.TestCase):
    @unittest.skipUnless((ROOT / "Captain Tsubasa (Japan).nes").exists(), "requires local source ROM")
    def test_explicit_rng_fixture_requires_exact_producer_and_branch_log(self):
        source = verified_rom(ROOT / "Captain Tsubasa (Japan).nes")
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder / "trace_manifest.json").write_text(json.dumps({
                "completed": True,
                "rom_sha256": hashlib.sha256(source).hexdigest(),
                "script_sha256": hashlib.sha256(
                    (ROOT / "scripts" / "mesen_cdl_rng_fixture.lua").read_bytes()
                ).hexdigest(),
            }), encoding="utf-8")
            (folder / "cdl_base_script.lua").write_bytes((ROOT / "scripts" / "mesen_trace.lua").read_bytes())
            producer = folder / "rng_fixture_cdl.lua"
            producer.write_bytes((ROOT / "scripts" / "mesen_cdl.lua").read_bytes())
            event = folder / "rng_fixture.tsv"
            header = "prg_offset\tcpu_address\tprevious\tfixture\n"
            event.write_text(header + "01A96\t9A96\t81\t06\n", encoding="ascii")
            cdl = bytearray(0x20000)
            cdl[0x1A9D:0x1AA4] = b"\x01" * 7
            (folder / "prg.cdl").write_bytes(cdl)
            (folder / "prg_opcodes.tsv").write_text(
                "prg_offset\tcpu_address\n01A9D\t9A9D\n01AA0\t9AA0\n01AA2\t9AA2\n", encoding="ascii",
            )
            report = inventory(source, [folder])
            self.assertEqual(report["instruction_views"], 3)
            self.assertTrue(report["traces"][0]["rng_branch_fixture"])
            event.write_text(header + "01A96\t9A96\t81\t07\n", encoding="ascii")
            with self.assertRaisesRegex(ValueError, "unexpected original-game RNG"):
                inventory(source, [folder])
            event.write_text(header + "01A96\t9A96\t81\t06\n", encoding="ascii")
            producer.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "CDL wrapper does not match"):
                inventory(source, [folder])

    def test_overlapping_opcodes_preserve_shared_operands_for_manual_review(self):
        prg = bytearray(0x4000)
        prg[0x100:0x104] = bytes.fromhex("2C A0 C0 60")
        cdl = bytearray(0x4000)
        cdl[0x100:0x104] = bytes((1, 9, 1, 1))
        before = bytes(prg)
        rows = decode_observed(before, bytes(cdl), [(0x100, 0x8100), (0x101, 0x8101), (0x103, 0x8103)])
        self.assertEqual(rows[0]["proposed_operand"], 0xA0A0)
        self.assertEqual(rows[0]["operand_shared_with"], [0x101])
        self.assertEqual(rows[1]["category"], "high_immediate_untyped")
        self.assertIsNone(rows[1]["proposed_operand"])
        self.assertEqual(bytes(prg), before)

    def test_rom_reads_vectors_and_mapper_writes_are_not_interchangeable(self):
        prg = bytearray(0x4000)
        code = bytes.fromhex("AD 00 C0 8D 00 80 6C 00 80 A9 80 60")
        prg[0x100:0x100 + len(code)] = code
        cdl = bytearray(0x4000)
        cdl[0x100:0x100 + len(code)] = bytes([1]) * len(code)
        rows = decode_observed(bytes(prg), bytes(cdl), [
            (0x100, 0x8100), (0x103, 0x8103), (0x106, 0x8106),
            (0x109, 0x8109), (0x10B, 0x810B),
        ])
        self.assertEqual([row["category"] for row in rows[:4]], [
            "rom_read", "mapper_write", "rom_indirect_vector", "high_immediate_untyped",
        ])
        self.assertEqual([row["proposed_operand"] for row in rows[:4]], [0xA000, None, 0x8000, None])

    def test_relative_branch_across_the_new_fixed_bank_boundary_requires_review(self):
        prg = bytearray(0x4000)
        prg[0x1FFE:0x2000] = bytes.fromhex("D0 00")
        cdl = bytearray(0x4000)
        cdl[0x1FFE:0x2000] = bytes([1, 1])
        rows = decode_observed(bytes(prg), bytes(cdl), [(0x1FFE, 0x9FFE)])
        self.assertEqual(rows[0]["category"], "relative_cross_window")

    def test_incomplete_or_inconsistent_execution_evidence_is_rejected(self):
        prg = bytearray(0x4000)
        prg[0x100:0x104] = bytes.fromhex("AD 00 C0 60")
        cdl = bytearray(0x4000)
        cdl[0x100:0x102] = bytes([1, 1])
        with self.assertRaisesRegex(ValueError, "incomplete executed code"):
            decode_observed(bytes(prg), bytes(cdl), [(0x100, 0x8100)])
        cdl[0x102:0x104] = bytes([1, 1])
        with self.assertRaisesRegex(ValueError, "not covered"):
            decode_observed(bytes(prg), bytes(cdl), [(0x100, 0x8100)])
        with self.assertRaisesRegex(ValueError, "inconsistent physical/CPU"):
            decode_observed(bytes(prg), bytes(cdl), [(0x100, 0x8101)])
        with self.assertRaisesRegex(ValueError, "same nonzero"):
            decode_observed(bytes(prg), bytes(cdl[:-1]), [(0x100, 0x8100)])
        prg[-1] = 0xAD
        cdl[-1] = 1
        with self.assertRaisesRegex(ValueError, "crosses a 16-KiB"):
            decode_observed(bytes(prg), bytes(cdl), [(0x3FFF, 0xFFFF)])


class GraphicsBus:
    def __init__(self, prg: bytes):
        self.prg = prg
        self.ram = bytearray(0x10000)
        self.chr = bytearray(0x20000)
        self.bank = 1
        self.chr_bank = 0
        self.serial = []
        self.ppu_address = 0
        self.high_address = True

    def __getitem__(self, address):
        if address >= 0xC000:
            return self.prg[self.bank * 0x4000 + address - 0xC000]
        if address >= 0x8000:
            return self.prg[address - 0x8000]
        if address == 0x2002:
            self.high_address = True
            return 0
        return self.ram[address]

    def __setitem__(self, address, value):
        if address >= 0x8000:
            self.serial.append(value & 1)
            if len(self.serial) == 5:
                register = sum(bit << index for index, bit in enumerate(self.serial))
                self.serial.clear()
                if 0xA000 <= address < 0xC000:
                    self.chr_bank = register
                elif address >= 0xE000:
                    self.bank = register & 15
            return
        if address == 0x2006:
            if self.high_address:
                self.ppu_address = value << 8
            else:
                self.ppu_address |= value
            self.high_address = not self.high_address
        elif address == 0x2007:
            if self.ppu_address < 0x1000:
                self.chr[self.chr_bank * 0x1000 + self.ppu_address] = value
            self.ppu_address = (self.ppu_address + 1) & 0x3FFF
        self.ram[address] = value


class Mmc3Bus(GraphicsBus):
    def __init__(self):
        super().__init__(b"".join(bytes([bank]) * 8192 for bank in range(32)))
        self.registers = [0] * 8
        self.select = 0x40
        self.mirroring = 0

    def __getitem__(self, address):
        if address < 0x8000:
            return super().__getitem__(address)
        window = (address - 0x8000) // 8192
        last_page = len(self.prg) // 8192 - 1
        pages = [last_page - 1, self.registers[7], self.registers[6], last_page]
        if not self.select & 0x40:
            pages[0], pages[2] = pages[2], pages[0]
        return self.prg[pages[window] * 8192 + address % 8192]

    def __setitem__(self, address, value):
        if address == 0x2007 and self.ppu_address < 0x2000:
            page = self.chr_pages()[self.ppu_address // 1024]
            self.chr[page * 1024 + self.ppu_address % 1024] = value
            self.ppu_address = (self.ppu_address + 1) & 0x3FFF
            self.ram[address] = value
        elif address < 0x8000:
            super().__setitem__(address, value)
        elif address < 0xA000:
            if address & 1:
                self.registers[self.select & 7] = value
            else:
                self.select = value
        elif address == 0xA000:
            self.mirroring = value & 1
        else:
            raise AssertionError(f"unexpected MMC3 register write: {address:04X}")

    def chr_pages(self):
        r = self.registers
        return [r[0] & 0xFE, r[0] | 1, r[1] & 0xFE, r[1] | 1, *r[2:6]]


def run_until(cpu, stop, limit=3_000_000):
    for _ in range(limit):
        if cpu.pc == stop:
            return
        cpu.step()
    raise AssertionError(f"6502 did not reach {stop:04X}; PC={cpu.pc:04X}")


def call(cpu, address):
    cpu.stPushWord(0x7FFE)
    cpu.pc = address
    run_until(cpu, 0x7FFF)


class Mmc3MapperTests(unittest.TestCase):
    entry = 0x6260
    scratch = 0x62FE
    status = 0x62FF

    @classmethod
    def setUpClass(cls):
        cls.source = verified_rom(ROOT / "Captain Tsubasa (Japan).nes")[16:0x20010]
        cls.code = assemble(ROOT / "asm" / "mmc3_mapper.asm")[cls.entry]
        if cls.entry + len(cls.code) > cls.scratch:
            raise AssertionError("MMC3 adapter overlaps its own scratch bytes")

    def cpu(self):
        bus = Mmc3Bus()
        bus.ram[self.entry:self.entry + len(self.code)] = self.code
        return MPU(memory=bus)

    def test_native_register_flags_scratch_and_busy_behavior_are_preserved(self):
        for value in (0x1A, 0x1B, *range(0x20, 0x60), *range(0x60, 0x68)):
            for flags in (0x20, 0x21, 0x60, 0x69):
                with self.subTest(value=value, flags=flags):
                    native = MPU(memory=GraphicsBus(self.source))
                    target = self.cpu()
                    for cpu in (native, target):
                        cpu.a, cpu.x, cpu.y, cpu.p = value, 0xA6, 0xC5, flags
                    call(native, 0x83FD)
                    call(target, self.entry)
                    self.assertEqual((target.a, target.x, target.y, target.p, target.sp),
                                     (native.a, native.x, native.y, native.p, native.sp))
                    self.assertEqual(target.memory.ram[:0x800], native.memory.ram[:0x800])
        for busy in (1, 5, 0xFF):
            target = self.cpu()
            target.memory.ram[0x93] = busy
            target.memory.ram[self.scratch] = 0xAA
            target.a, target.x, target.y = 0x65, 0x11, 0x22
            call(target, self.entry)
            self.assertEqual((target.a, target.x, target.y), (0x65, busy, 0x22))
            self.assertEqual(target.memory.ram[self.scratch], 0xAA)
            self.assertEqual(target.memory.registers, [0] * 8)

    def test_native_banks_select_actual_prg_windows_chr_halves_and_mirroring(self):
        cpu = self.cpu()
        bus = cpu.memory
        for bank in range(8):
            cpu.a = 0x60 | bank
            call(cpu, self.entry)
            self.assertEqual([bus[pc] for pc in (0x8000, 0xA000, 0xC000, 0xE000)],
                             [30, bank * 2, bank * 2 + 1, 31])
        previous = bus.chr_pages()
        for page in range(32):
            cpu.a = 0x20 | page
            call(cpu, self.entry)
            self.assertEqual(bus.chr_pages(), [page * 4 + i for i in range(4)] + previous[4:])
            previous = bus.chr_pages()
            cpu.a = 0x40 | (31 - page)
            call(cpu, self.entry)
            self.assertEqual(bus.chr_pages(), previous[:4] + [(31 - page) * 4 + i for i in range(4)])
            previous = bus.chr_pages()
        for control in (0x1A, 0x1B, 0x1A):
            cpu.a = control
            call(cpu, self.entry)
            self.assertEqual(bus.mirroring, control & 1)

    def test_unsupported_control_or_wram_disable_stops_with_explicit_status(self):
        for value in (0x00, 0x19, 0x1C, 0x70):
            with self.subTest(value=value):
                cpu = self.cpu()
                cpu.a = value
                cpu.pc = self.entry
                for _ in range(200):
                    cpu.step()
                    if cpu.memory.ram[self.status]:
                        break
                self.assertEqual(cpu.memory.ram[self.status], 0xE1)
                self.assertNotEqual(cpu.memory.ram[0x93], 0)

    def test_graphics_ram_boot_copies_every_original_byte_and_restores_boot_bank(self):
        class BootBus(Mmc3Bus):
            status_reads = 0

            def __getitem__(self, address):
                if address == 0x2002:
                    self.high_address = True
                    self.status_reads += 1
                    return 0x80 if self.status_reads % 2 else 0
                return super().__getitem__(address)

        source = verified_rom(ROOT / "Captain Tsubasa (Japan).nes")
        loader = assemble(ROOT / "asm" / "mmc3_chr_ram_boot.asm")
        bus = BootBus()
        prg = bytearray(32 * 0x4000)
        prg[9 * 0x4000:17 * 0x4000] = source[0x20010:]
        prg[8 * 0x4000 + 0x200:8 * 0x4000 + 0x200 + len(loader[0xA200])] = loader[0xA200]
        prg[8 * 0x4000 + 0x300:8 * 0x4000 + 0x400] = loader[0x6300].ljust(256, b"\xEA")
        bus.prg = bytes(prg)
        bus.chr = bytearray(b"\xA5" * 0x40000)
        bus.registers[7] = 16
        cpu = MPU(memory=bus)
        call(cpu, 0xA200)
        self.assertEqual(bus.chr[:0x20000], source[0x20010:])
        self.assertEqual(bus.chr[0x20000:], b"\xA5" * 0x20000)
        self.assertEqual(bus.registers[7], 16)
        self.assertGreaterEqual(bus.status_reads, 5)
        self.assertEqual(bus.ram[0x6300:0x6300 + len(loader[0x6300])], loader[0x6300])

    def test_native_shared_bit_operand_can_remain_without_changing_function_results(self):
        cdl = bytearray(len(self.source))
        cdl[0x2B57:0x2B5A] = bytes([1, 9, 1])
        instructions = decode_observed(self.source, bytes(cdl), [(0x2B57, 0xAB57), (0x2B58, 0xAB58)])
        relocated = relocate_observed_code(self.source, instructions)
        self.assertEqual(relocated, self.source)
        native_memory = bytearray(0x10000)
        native_memory[0x8000:0xC000] = self.source[:0x4000]
        port_memory = bytearray(0x10000)
        port_memory[0xE000:] = relocated[0x2000:0x4000]
        for flags in (0x20, 0x21, 0x60, 0x61):
            for value in (0x00, 0x01, 0x6F, 0x70, 0x80, 0xAF, 0xFF):
                for context in (0x0A, 0x0B, 0xFF):
                    for read in (0x00, 0x40, 0x80, 0xC0):
                        native = MPU(memory=bytearray(native_memory))
                        target = MPU(memory=bytearray(port_memory))
                        target.memory[0xAF69] = read
                        for cpu in (native, target):
                            cpu.a, cpu.p = value, flags
                            cpu.memory[0x5F] = context
                        call(native, 0xAB48)
                        call(target, 0xEB48)
                        self.assertEqual((target.a, target.x, target.y, target.p, target.sp),
                                         (native.a, native.x, native.y, native.p, native.sp))
                        self.assertEqual(target.memory[:0x800], native.memory[:0x800])

    def test_changed_native_skip_fragment_does_not_receive_a_blind_exception(self):
        cdl = bytearray(len(self.source))
        cdl[0x2B57:0x2B5A] = bytes([1, 9, 1])
        altered = bytearray(self.source)
        altered[0x2B48] = 0xEA
        instructions = decode_observed(bytes(altered), bytes(cdl), [(0x2B57, 0xAB57), (0x2B58, 0xAB58)])
        with self.assertRaisesRegex(ValueError, "unreviewed overlapping"):
            relocate_observed_code(bytes(altered), instructions)

    def test_computed_bank_entry_preserves_dispatch_state_for_every_bank_and_entry(self):
        prg = bytearray(self.source)
        relocate_computed_addresses(prg)
        prg[0x3FD:0x400] = bytes.fromhex("4C 60 62")
        for value in range(0x80):
            with self.subTest(value=value):
                native = MPU(memory=GraphicsBus(self.source), pc=0x84D2)
                target = self.cpu()
                target.memory.prg = bytes(30 * 8192) + bytes(prg[:0x4000])
                target.pc = 0x84D2
                native.a = target.a = value
                run_until(native, 0xC000 + (value & 15) * 3, 1000)
                run_until(target, 0xA000 + (value & 15) * 3, 1000)
                self.assertEqual((target.a, target.x, target.y, target.p, target.sp),
                                 (0xA0, native.x, native.y, native.p, native.sp))
                expected_ram = native.memory.ram[:0x800]
                expected_ram[0x5FC] = 0xA0
                self.assertEqual(target.memory.ram[:0x800], expected_ram)
                self.assertEqual(target.memory.registers[7], (value >> 4) * 2)
                self.assertEqual(target.memory.registers[6], (value >> 4) * 2 + 1)

    def test_computed_bank_entry_rejects_an_unrecognized_dispatcher(self):
        prg = bytearray(self.source)
        prg[0x4DB] = 0xEA
        with self.assertRaisesRegex(ValueError, "unexpected computed bank-entry dispatch"):
            relocate_computed_addresses(prg)

    def test_computed_palette_base_preserves_all_palette_writes_and_machine_state(self):
        prg = bytearray(self.source)
        relocate_computed_addresses(prg)
        for index in range(25):
            with self.subTest(index=index):
                native = MPU(memory=GraphicsBus(self.source))
                target = self.cpu()
                target.memory.prg = bytes(30 * 8192) + bytes(prg[:0x4000])
                native.a = target.a = index
                call(native, 0x841F)
                call(target, 0x841F)
                self.assertEqual((target.a, target.x, target.y, target.p, target.sp),
                                 (native.a, native.x, native.y, native.p, native.sp))
                expected_ram = native.memory.ram[:0x800]
                expected_ram[0x24] = (expected_ram[0x24] + 0x40) & 0xFF
                self.assertEqual(target.memory.ram[:0x800], expected_ram)

    def test_audio_vm_jump_and_call_words_keep_the_same_stream_and_return_state(self):
        words = audio_pointer_words(verified_rom(ROOT / "Captain Tsubasa (Japan).nes"))
        relocated = bytearray(self.source)
        for offset in words:
            value = int.from_bytes(self.source[offset:offset + 2], "little")
            relocated[offset:offset + 2] = relocated_address(value).to_bytes(2, "little")
        native_memory = bytearray(0x10000)
        native_memory[0x8000:0xC000] = self.source[:0x4000]
        native_memory[0xC000:] = self.source[0x4000:0x8000]
        port_memory = bytearray(0x10000)
        port_memory[0xA000:0xE000] = relocated[0x4000:0x8000]
        for offset in sorted(words):
            opcode = self.source[offset - 1]
            if offset < 0x622C or opcode not in (0xE8, 0xE9):
                continue
            with self.subTest(offset=f"{offset:05X}", opcode=f"{opcode:02X}"):
                native = MPU(memory=bytearray(native_memory))
                target = MPU(memory=bytearray(port_memory))
                address = 0xC000 + offset - 0x4000 - 1
                for cpu, stream in ((native, address), (target, relocated_address(address))):
                    cpu.memory[0xF0:0xF2] = bytes.fromhex("59 07")
                    cpu.memory[0xF4:0xF6] = stream.to_bytes(2, "little")
                    cpu.memory[0x762] = 15
                    cpu.y = 1
                handler = 0xDE9C if opcode == 0xE8 else 0xDEA9
                call(native, handler)
                call(target, relocated_address(handler))
                self.assertEqual((target.a, target.x, target.y, target.p, target.sp),
                                 ((native.a - 0x20) & 0xFF, native.x, native.y, native.p, native.sp))
                expected = native.memory[:0x800]
                expected[0xF5] -= 0x20
                if opcode == 0xE9:
                    expected[0x767] -= 0x20
                    expected[0x1FD] -= 0x20
                self.assertEqual(target.memory[:0x800], expected)

    def test_computed_scene_palette_preserves_both_original_rows_and_registers(self):
        prg = bytearray(self.source)
        relocate_computed_addresses(prg)
        mapped = bytes(prg) + bytes(30 * 8192 - len(prg)) + bytes(prg[:0x4000])
        for index in range(13):
            with self.subTest(index=index):
                native = MPU(memory=GraphicsBus(self.source))
                native.memory.bank = 5
                target = self.cpu()
                target.memory.prg = mapped
                target.memory.registers[7] = 10
                target.memory.registers[6] = 11
                native.a = target.a = index
                call(native, 0xE220)
                call(target, 0xC220)
                self.assertEqual((target.a, target.x, target.y, target.p, target.sp),
                                 (native.a, native.x, native.y, native.p, native.sp))
                expected_ram = native.memory.ram[:0x800]
                expected_ram[0xA1] -= 0x20
                self.assertEqual(target.memory.ram[:0x800], expected_ram)

    def test_scene_script_reader_preserves_both_pointer_levels_for_every_script(self):
        source = verified_rom(ROOT / "Captain Tsubasa (Japan).nes")
        views = [(0x194D3, 0xD4D3), (0x194D8, 0xD4D8)]
        cdl = bytearray(len(self.source))
        for offset, _ in views:
            cdl[offset:offset + 3] = bytes([1, 1, 1])
        instructions = decode_observed(self.source, bytes(cdl), views)
        relocated = relocate_observed_code(self.source, instructions)
        for offset in typed_pointer_words(source, instructions):
            value = int.from_bytes(self.source[offset:offset + 2], "little")
            relocated[offset:offset + 2] = relocated_address(value).to_bytes(2, "little")
        native_memory = bytearray(0x10000)
        native_memory[0xC000:] = self.source[0x18000:0x1C000]
        port_memory = bytearray(0x10000)
        port_memory[0xA000:0xE000] = relocated[0x18000:0x1C000]
        for table, count in ((0, 109), (2, 12)):
            for index in range(count):
                native = MPU(memory=bytearray(native_memory), pc=0xD4D1)
                target = MPU(memory=bytearray(port_memory), pc=0xB4D1)
                for cpu in (native, target):
                    cpu.a, cpu.x, cpu.y = index, table, 0x37
                run_until(native, 0xD4E8, 100)
                run_until(target, 0xB4E8, 100)
                expected = native.memory[:0x800]
                for pointer in (0xCC, 0xD0):
                    value = int.from_bytes(expected[pointer:pointer + 2], "little")
                    expected[pointer:pointer + 2] = relocated_address(value).to_bytes(2, "little")
                self.assertEqual(target.memory[:0x800], expected, f"table={table} script={index}")
                self.assertEqual((target.a, target.x, target.y, target.p, target.sp),
                                 (expected[0xD1], native.x, native.y, native.p, native.sp))

    def test_statistics_packet_reader_preserves_name_and_stat_fields(self):
        source = verified_rom(ROOT / "Captain Tsubasa (Japan).nes")
        views = [(0x4748, 0xC748), (0x474D, 0xC74D)]
        cdl = bytearray(len(self.source))
        for offset, _ in views:
            cdl[offset:offset + 3] = bytes([1, 1, 1])
        instructions = decode_observed(self.source, bytes(cdl), views)
        relocated = relocate_observed_code(self.source, instructions)
        for offset in typed_pointer_words(source, instructions):
            value = int.from_bytes(self.source[offset:offset + 2], "little")
            relocated[offset:offset + 2] = relocated_address(value).to_bytes(2, "little")
        native_memory = bytearray(0x10000)
        native_memory[0xC000:] = self.source[0x4000:0x8000]
        port_memory = bytearray(0x10000)
        port_memory[0xA000:0xE000] = relocated[0x4000:0x8000]
        for table in (0, 2):
            native = MPU(memory=bytearray(native_memory), pc=0xC748)
            target = MPU(memory=bytearray(port_memory), pc=0xA748)
            native.x = target.x = table
            run_until(native, 0xC752, 100)
            run_until(target, 0xA752, 100)
            expected = native.memory[:0x800]
            expected[0x05] -= 0x20
            self.assertEqual(target.memory[:0x800], expected)
            address = int.from_bytes(native.memory[0x04:0x06], "little")
            pointer = int.from_bytes(target.memory[0x04:0x06], "little")
            for index in range(0, 32, 2):
                name = native.memory[address + index]
                self.assertEqual(target.memory[pointer + index], name)
                if name == 0:
                    break
                self.assertEqual(target.memory[pointer + index + 1], native.memory[address + index + 1])
            else:
                self.fail("unterminated original statistics packet")

    def test_scene_choice_reader_preserves_packet_counts_and_dispatch_bytes(self):
        source = verified_rom(ROOT / "Captain Tsubasa (Japan).nes")
        views = [(0x1844B, 0xC44B), (0x18450, 0xC450)]
        cdl = bytearray(len(self.source))
        for offset, _ in views:
            cdl[offset:offset + 3] = bytes([1, 1, 1])
        instructions = decode_observed(self.source, bytes(cdl), views)
        relocated = relocate_observed_code(self.source, instructions)
        for offset in typed_pointer_words(source, instructions):
            value = int.from_bytes(self.source[offset:offset + 2], "little")
            relocated[offset:offset + 2] = relocated_address(value).to_bytes(2, "little")
        native_memory = bytearray(0x10000)
        native_memory[0xC000:] = self.source[0x18000:0x1C000]
        port_memory = bytearray(0x10000)
        port_memory[0xA000:0xE000] = relocated[0x18000:0x1C000]
        for choice in range(3):
            native = MPU(memory=bytearray(native_memory), pc=0xC43D)
            target = MPU(memory=bytearray(port_memory), pc=0xA43D)
            for cpu in (native, target):
                cpu.memory[0x6C1] = choice
            run_until(native, 0xC45C, 100)
            run_until(target, 0xA45C, 100)
            expected = native.memory[:0x800]
            expected[0xD9] -= 0x20
            self.assertEqual(target.memory[:0x800], expected)
            address = int.from_bytes(native.memory[0xD8:0xDA], "little")
            pointer = int.from_bytes(target.memory[0xD8:0xDA], "little")
            count = native.memory[0x6C2]
            self.assertEqual(target.memory[pointer:pointer + count + 1],
                             native.memory[address:address + count + 1])
            self.assertEqual((target.a, target.x, target.y, target.p, target.sp),
                             (native.a, native.x, native.y, native.p, native.sp))

    def test_opening_sprite_reader_preserves_every_packets_chr_bank(self):
        source = verified_rom(ROOT / "Captain Tsubasa (Japan).nes")
        views = [(0x16356, 0xE356), (0x1635B, 0xE35B)]
        cdl = bytearray(len(self.source))
        for offset, _ in views:
            cdl[offset:offset + 3] = bytes([1, 1, 1])
        instructions = decode_observed(self.source, bytes(cdl), views)
        relocated = relocate_observed_code(self.source, instructions)
        for offset in typed_pointer_words(source, instructions):
            value = int.from_bytes(self.source[offset:offset + 2], "little")
            relocated[offset:offset + 2] = relocated_address(value).to_bytes(2, "little")
        native_memory = bytearray(0x10000)
        native_memory[0xC000:] = self.source[0x14000:0x18000]
        port_memory = bytearray(0x10000)
        port_memory[0xA000:0xE000] = relocated[0x14000:0x18000]
        for sprite in range(1, 8):
            native = MPU(memory=bytearray(native_memory), pc=0xE342)
            target = MPU(memory=bytearray(port_memory), pc=0xC342)
            native.a = target.a = sprite
            run_until(native, 0xE366, 100)
            run_until(target, 0xC366, 100)
            expected = native.memory[:0x800]
            expected[0xB0] -= 0x20
            self.assertEqual(target.memory[:0x800], expected)
            self.assertEqual((target.a, target.x, target.y, target.p, target.sp),
                             (native.a, native.x, native.y, native.p, native.sp))

    def test_sprite_packet_alias_uses_its_current_cursor_not_the_root_header(self):
        source = verified_rom(ROOT / "Captain Tsubasa (Japan).nes")
        relocated = bytearray(self.source)
        for offset in typed_pointer_words(source, []):
            value = int.from_bytes(self.source[offset:offset + 2], "little")
            relocated[offset:offset + 2] = relocated_address(value).to_bytes(2, "little")
        native_memory = bytearray(0x10000)
        native_memory[0xC000:] = self.source[0x18000:0x1C000]
        port_memory = bytearray(0x10000)
        port_memory[0xA000:0xE000] = relocated[0x18000:0x1C000]
        native = MPU(memory=native_memory, pc=0xD71C)
        target = MPU(memory=port_memory, pc=0xB71C)
        for cpu, pointer in ((native, 0xF1E8), (target, 0xD1E8)):
            cpu.memory[0xCC:0xCE] = pointer.to_bytes(2, "little")
            cpu.y = 0x43
        run_until(native, 0xD729, 100)
        run_until(target, 0xB729, 100)
        expected = native.memory[:0x800]
        expected[0xCD] -= 0x20
        self.assertEqual(target.memory[:0x800], expected)
        self.assertEqual((target.a, target.x, target.y, target.p, target.sp),
                         (native.a - 0x20, native.x, native.y, native.p, native.sp))
        pointer = int.from_bytes(native.memory[0xCC:0xCE], "little")
        self.assertEqual(target.memory[relocated_address(pointer):relocated_address(pointer) + 32],
                         native.memory[pointer:pointer + 32])

    def test_opponent_squad_reader_keeps_every_native_roster_packet(self):
        source = verified_rom(ROOT / "Captain Tsubasa (Japan).nes")
        views = [(0x14038, 0xC038), (0x1403D, 0xC03D)]
        cdl = bytearray(len(self.source))
        for offset, _ in views:
            cdl[offset:offset + 3] = bytes([1, 1, 1])
        instructions = decode_observed(self.source, bytes(cdl), views)
        relocated = relocate_observed_code(self.source, instructions)
        for offset in typed_pointer_words(source, instructions):
            value = int.from_bytes(self.source[offset:offset + 2], "little")
            relocated[offset:offset + 2] = relocated_address(value).to_bytes(2, "little")
        native_memory = bytearray(0x10000)
        native_memory[0xC000:] = self.source[0x14000:0x18000]
        port_memory = bytearray(0x10000)
        port_memory[0xA000:0xE000] = relocated[0x14000:0x18000]
        for opponent in range(2, 23):
            native = MPU(memory=bytearray(native_memory), pc=0xC030)
            target = MPU(memory=bytearray(port_memory), pc=0xA030)
            for cpu in (native, target):
                cpu.memory[0x6DC] = opponent
            run_until(native, 0xC042, 100)
            run_until(target, 0xA042, 100)
            expected = native.memory[:0x800]
            expected[0x01] -= 0x20
            self.assertEqual(target.memory[:0x800], expected)
            address = int.from_bytes(native.memory[:2], "little")
            pointer = int.from_bytes(target.memory[:2], "little")
            length = 8 + 3 * native.memory[address + 7]
            self.assertEqual(target.memory[pointer:pointer + length],
                             native.memory[address:address + length])

    def test_match_animation_root_reader_keeps_all_178_scripts_and_page_carry(self):
        source = verified_rom(ROOT / "Captain Tsubasa (Japan).nes")
        views = [(0x2E23, 0xAE23), (0x2E30, 0xAE30), (0x2E2C, 0xAE2C),
                 (0x2E28, 0xAE28), (0x2E33, 0xAE33)]
        cdl = bytearray(len(self.source))
        for offset, _ in views:
            cdl[offset:offset + 3] = bytes([1, 1, 1])
        instructions = decode_observed(self.source, bytes(cdl), views)
        relocated = relocate_observed_code(self.source, instructions)
        for offset in typed_pointer_words(source, instructions):
            value = int.from_bytes(self.source[offset:offset + 2], "little")
            relocated[offset:offset + 2] = relocated_address(value).to_bytes(2, "little")
        native_memory = bytearray(0x10000)
        native_memory[0x8000:0xC000] = self.source[:0x4000]
        native_memory[0xC000:] = self.source[0x1C000:0x20000]
        port_memory = bytearray(0x10000)
        port_memory[0xE000:] = relocated[0x2000:0x4000]
        port_memory[0xA000:0xE000] = relocated[0x1C000:0x20000]
        for script in range(178):
            native = MPU(memory=bytearray(native_memory), pc=0xAE23)
            target = MPU(memory=bytearray(port_memory), pc=0xEE23)
            for cpu in (native, target):
                cpu.memory[0x3E1] = script
            run_until(native, 0xAE42, 100)
            run_until(target, 0xEE42, 100)
            expected = native.memory[:0x800]
            expected[0x4E] -= 0x20
            self.assertEqual(target.memory[:0x800], expected, f"script={script}")
            self.assertEqual((target.a, target.x, target.y, target.p, target.sp),
                             (native.a - 0x20, native.x, native.y, native.p, native.sp))

    def test_animation_vm_embedded_jumps_preserve_the_native_stream_and_ram(self):
        source = verified_rom(ROOT / "Captain Tsubasa (Japan).nes")
        words = animation_pointer_words(source)
        relocated = bytearray(self.source)
        for offset in words:
            value = int.from_bytes(self.source[offset:offset + 2], "little")
            relocated[offset:offset + 2] = relocated_address(value).to_bytes(2, "little")
        native_memory = bytearray(0x10000)
        native_memory[0x8000:0xC000] = self.source[:0x4000]
        native_memory[0xC000:] = self.source[0x1C000:0x20000]
        port_memory = bytearray(0x10000)
        port_memory[0xE000:] = relocated[0x2000:0x4000]
        port_memory[0xA000:0xE000] = relocated[0x1C000:0x20000]
        for offset in sorted(words):
            address = 0xC000 + offset - 0x1C000
            native = MPU(memory=bytearray(native_memory))
            target = MPU(memory=bytearray(port_memory))
            for cpu, pointer in ((native, address), (target, relocated_address(address))):
                cpu.memory[0x4D:0x4F] = pointer.to_bytes(2, "little")
            call(native, 0xB22A)
            call(target, 0xF22A)
            expected = native.memory[:0x800]
            expected[0x4E] -= 0x20
            self.assertEqual(target.memory[:0x800], expected, f"word={offset:05X}")
            self.assertEqual((target.a, target.x, target.y, target.p, target.sp),
                             (native.a, native.x, native.y, native.p, native.sp))

    def test_scene_palette_table_preserves_background_and_sprite_colours(self):
        source = verified_rom(ROOT / "Captain Tsubasa (Japan).nes")
        views = [(0x198B0, 0xD8B0), (0x198B5, 0xD8B5)]
        cdl = bytearray(len(self.source))
        for offset, _ in views:
            cdl[offset:offset + 3] = bytes([1, 1, 1])
        instructions = decode_observed(self.source, bytes(cdl), views)
        relocated = relocate_observed_code(self.source, instructions)
        for offset in typed_pointer_words(source, instructions):
            value = int.from_bytes(self.source[offset:offset + 2], "little")
            relocated[offset:offset + 2] = relocated_address(value).to_bytes(2, "little")
        native_memory = bytearray(0x10000)
        native_memory[0xC000:] = self.source[0x18000:0x1C000]
        port_memory = bytearray(0x10000)
        port_memory[0xA000:0xE000] = relocated[0x18000:0x1C000]
        for palette in (*range(12), *range(0x80, 0x97)):
            native = MPU(memory=bytearray(native_memory))
            target = MPU(memory=bytearray(port_memory))
            native.a = target.a = palette
            call(native, 0xD8A7)
            call(target, 0xB8A7)
            expected = native.memory[:0x800]
            expected[0xCD] -= 0x20
            self.assertEqual(target.memory[:0x800], expected, f"palette={palette:02X}")
            self.assertEqual((target.a, target.x, target.y, target.p, target.sp),
                             (native.a, native.x, native.y, native.p, native.sp))

    def test_packed_graphics_pointer_preserves_the_native_indirection_flag(self):
        native_memory = bytearray(0x10000)
        native_memory[0x8000:0xC000] = self.source[:0x4000]
        native_memory[0xC000:] = self.source[0x1C000:0x20000]
        port_memory = bytearray(0x10000)
        port_memory[0xE000:] = self.source[0x2000:0x4000]
        port_memory[0xA000:0xE000] = self.source[0x1C000:0x20000]
        for field in (0xC072, 0xC0D8, 0xC17E):
            native = MPU(memory=bytearray(native_memory), pc=0xB50B)
            target = MPU(memory=bytearray(port_memory), pc=0xF50B)
            value = int.from_bytes(native.memory[field:field + 2], "little")
            position = relocated_address(field)
            target.memory[position:position + 2] = relocate_packed_pointer(value).to_bytes(2, "little")
            native.memory[:2] = field.to_bytes(2, "little")
            target.memory[:2] = position.to_bytes(2, "little")
            direct = bool(value & 0x8000)
            run_until(native, 0xB514 if direct else 0xB51B, 100)
            run_until(target, 0xF514 if direct else 0xF51B, 100)
            expected = native.memory[:0x800]
            expected[0x01] -= 0x20
            expected[0x28] -= 0x20
            self.assertEqual(target.memory[:0x800], expected, f"field={field:04X}")
            self.assertEqual((target.a, target.x, target.y, target.p, target.sp),
                             (native.a - 0x20, native.x, native.y, native.p, native.sp))
            self.assertEqual(target.memory[0x28] & 0x80, native.memory[0x28] & 0x80)

    def test_graphics_pointer_evidence_rejects_kind_and_source_substitution(self):
        source = verified_rom(ROOT / "Captain Tsubasa (Japan).nes")
        observer = ROOT / "scripts" / "mesen_graphics_pointers.lua"
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            manifest = {
                "completed": True,
                "rom_sha256": hashlib.sha256(source).hexdigest(),
                "script_sha256": hashlib.sha256(observer.read_bytes()).hexdigest(),
            }
            manifest_path = folder / "trace_manifest.json"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            (folder / "completed.txt").write_text("completed", encoding="ascii")
            (folder / "graphics_base_script.lua").write_bytes((ROOT / "scripts" / "mesen_trace.lua").read_bytes())
            table = folder / "graphics_pointer_words.tsv"
            header = "prg_offset\tconsumer_prg\tvalue\tkind\n"
            table.write_text(header + "03A9A\t038D8\tBAAC\tplain\n1C072\t0350B\t429C\tpacked\n", encoding="ascii")
            self.assertEqual(load_graphics_pointer_words(source, [folder]), ({0x3A9A}, {0x1C072}))
            table.write_text(header + "1C072\t0350B\t429C\tplain\n", encoding="ascii")
            with self.assertRaisesRegex(ValueError, "kind differs"):
                load_graphics_pointer_words(source, [folder])
            table.write_text(header + "1C072\t0350B\t429D\tpacked\n", encoding="ascii")
            with self.assertRaisesRegex(ValueError, "differs from source bytes"):
                load_graphics_pointer_words(source, [folder])
            manifest["script_sha256"] = "0" * 64
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "source or observer changed"):
                load_graphics_pointer_words(source, [folder])

    def test_match_overlay_templates_do_not_overwrite_adjacent_actor_records(self):
        source = verified_rom(ROOT / "Captain Tsubasa (Japan).nes")
        views = [(0x84CA, 0xC4CA), (0x84CF, 0xC4CF)]
        cdl = bytearray(len(self.source))
        for offset, _ in views:
            cdl[offset:offset + 3] = bytes([1, 1, 1])
        instructions = decode_observed(self.source, bytes(cdl), views)
        relocated = relocate_observed_code(self.source, instructions)
        for offset in typed_pointer_words(source, instructions):
            value = int.from_bytes(self.source[offset:offset + 2], "little")
            relocated[offset:offset + 2] = relocated_address(value).to_bytes(2, "little")
        native_memory = bytearray(0x10000)
        native_memory[0xC000:] = self.source[0x8000:0xC000]
        port_memory = bytearray(0x10000)
        port_memory[0xA000:0xE000] = relocated[0x8000:0xC000]
        for template in range(24):
            native = MPU(memory=bytearray(native_memory))
            target = MPU(memory=bytearray(port_memory))
            for cpu in (native, target):
                cpu.memory[0x3EC] = template
                cpu.memory[0x3F9:0x500] = bytes([0x5A]) * (0x500 - 0x3F9)
            call(native, 0xC4C5)
            call(target, 0xA4C5)
            expected = native.memory[:0x800]
            expected[0x01] -= 0x20
            self.assertEqual(target.memory[:0x800], expected, f"template={template}")
            self.assertEqual(target.memory[0x3F9:0x500], bytes([0x5A]) * (0x500 - 0x3F9))
            self.assertEqual((target.a, target.x, target.y, target.p, target.sp),
                             (native.a, native.x, native.y, native.p, native.sp))

    def test_match_sprite_roots_preserve_every_sprite_and_table_page_carry(self):
        source = verified_rom(ROOT / "Captain Tsubasa (Japan).nes")
        instructions = include_reviewed_code(self.source, [])
        relocated = relocate_observed_code(self.source, instructions)
        relocate_computed_addresses(relocated)
        for offset in typed_pointer_words(source, []):
            value = int.from_bytes(self.source[offset:offset + 2], "little")
            relocated[offset:offset + 2] = relocated_address(value).to_bytes(2, "little")
        native_memory = bytearray(0x10000)
        native_memory[0xC000:] = self.source[0xC000:0x10000]
        port_memory = bytearray(0x10000)
        port_memory[0xA000:0xE000] = relocated[0xC000:0x10000]
        for sprite in range(167):
            native = MPU(memory=bytearray(native_memory), pc=0xC018)
            target = MPU(memory=bytearray(port_memory), pc=0xA018)
            native.a = target.a = sprite
            run_until(native, 0xC030, 100)
            run_until(target, 0xA030, 100)
            expected = native.memory[:0x800]
            expected[0x32] -= 0x20
            self.assertEqual(target.memory[:0x800], expected, f"sprite={sprite}")
            self.assertEqual((target.a, target.x, target.y, target.p, target.sp),
                             (native.a - 0x20, native.x, native.y, native.p, native.sp))

    def test_match_sprite_jumps_keep_tile_bytes_and_frame_variants_intact(self):
        source = verified_rom(ROOT / "Captain Tsubasa (Japan).nes")
        words = match_sprite_pointer_words(source)
        cdl = bytearray(len(self.source))
        cdl[0xC120:0xC123] = bytes([1, 1, 1])
        instructions = decode_observed(self.source, bytes(cdl), [(0xC120, 0xC120)])
        relocated = relocate_observed_code(self.source, instructions)
        for offset in words:
            value = int.from_bytes(self.source[offset:offset + 2], "little")
            relocated[offset:offset + 2] = relocated_address(value).to_bytes(2, "little")
        native_memory = bytearray(0x10000)
        native_memory[0xC000:] = self.source[0xC000:0x10000]
        port_memory = bytearray(0x10000)
        port_memory[0xA000:0xE000] = relocated[0xC000:0x10000]
        for field in sorted(words - set(range(0xC070, 0xC080, 2))):
            native = MPU(memory=bytearray(native_memory), pc=0xC10E)
            target = MPU(memory=bytearray(port_memory), pc=0xA10E)
            native.memory[0x31:0x33] = (field - 1).to_bytes(2, "little")
            target.memory[0x31:0x33] = (relocated_address(field) - 1).to_bytes(2, "little")
            run_until(native, 0xC061, 100)
            run_until(target, 0xA061, 100)
            expected = native.memory[:0x800]
            expected[0x32] -= 0x20
            self.assertEqual(target.memory[:0x800], expected, f"field={field:04X}")
            self.assertEqual((target.a, target.x, target.y, target.p, target.sp),
                             (native.a, native.x, native.y, native.p, native.sp))

    def test_match_background_rows_never_spill_into_actor_ram(self):
        source = verified_rom(ROOT / "Captain Tsubasa (Japan).nes")
        cdl = bytearray(len(self.source))
        sites = (0x4459, 0x445E, 0x44FE, 0x4513)
        for offset in sites:
            cdl[offset:offset + 3] = bytes([1, 1, 1])
        instructions = decode_observed(
            self.source, bytes(cdl), [(offset, offset + 0x8000) for offset in sites],
        )
        relocated = relocate_observed_code(self.source, instructions)
        for offset in typed_pointer_words(source, []):
            value = int.from_bytes(self.source[offset:offset + 2], "little")
            relocated[offset:offset + 2] = relocated_address(value).to_bytes(2, "little")
        native_memory = bytearray(0x10000)
        native_memory[0xC000:] = self.source[0x4000:0x8000]
        port_memory = bytearray(0x10000)
        port_memory[0xA000:0xE000] = relocated[0x4000:0x8000]
        for background in range(16):
            native = MPU(memory=bytearray(native_memory))
            target = MPU(memory=bytearray(port_memory))
            native.memory[0x03C2] = target.memory[0x03C2] = background
            native.memory[0x03F7:0x500] = target.memory[0x03F7:0x500] = b"\x5A" * 0x109
            for row in range(0, 12, 2):
                native.pc, target.pc = 0xC454, 0xA454
                run_until(native, 0xC519, 10000)
                run_until(target, 0xA519, 10000)
                expected = native.memory[:0x800]
                expected[1] -= 0x20
                self.assertEqual(target.memory[:0x800], expected, f"background={background} row={row}")
                self.assertEqual(bytes(target.memory[0x03F7:0x500]), b"\x5A" * 0x109)
                self.assertEqual((target.a, target.x, target.y, target.p, target.sp),
                                 (native.a, native.x, native.y, native.p, native.sp))

    def test_match_scene_dispatch_preserves_all_phases_not_only_observed_indices(self):
        source = verified_rom(ROOT / "Captain Tsubasa (Japan).nes")
        relocated = bytearray(self.source)
        for offset in typed_pointer_words(source, []):
            value = int.from_bytes(self.source[offset:offset + 2], "little")
            relocated[offset:offset + 2] = relocated_address(value).to_bytes(2, "little")
        native_memory = bytearray(0x10000)
        native_memory[0x8000:0xC000] = self.source[:0x4000]
        native_memory[0xC000:] = self.source[0x14000:0x18000]
        port_memory = bytearray(0x10000)
        port_memory[0x8000:0xA000] = self.source[:0x2000]
        port_memory[0xA000:0xE000] = relocated[0x14000:0x18000]
        for phase in range(18):
            native = MPU(memory=bytearray(native_memory), pc=0xC0BA)
            target = MPU(memory=bytearray(port_memory), pc=0xA0BA)
            native.memory[8] = target.memory[8] = phase
            destination = int.from_bytes(self.source[0x140BF + phase * 2:0x140C1 + phase * 2], "little")
            run_until(native, destination, 100)
            run_until(target, relocated_address(destination), 100)
            expected = native.memory[:0x800]
            expected[0x15] -= 0x20
            self.assertEqual(target.memory[:0x800], expected, f"phase={phase}")
            self.assertEqual((target.a, target.x, target.y, target.p, target.sp),
                             (native.a, native.x, native.y, native.p, native.sp))

    def test_match_ui_packets_upload_tiles_instead_of_fixed_bank_code(self):
        source = verified_rom(ROOT / "Captain Tsubasa (Japan).nes")
        cdl = bytearray(len(self.source))
        sites = (0x8357, 0x835B, 0x8367, 0x836B)
        for offset in sites:
            cdl[offset:offset + 3] = bytes([1, 1, 1])
        instructions = decode_observed(
            self.source, bytes(cdl), [(offset, offset + 0x4000) for offset in sites],
        )
        relocated = relocate_observed_code(self.source, instructions)
        for offset in typed_pointer_words(source, []):
            value = int.from_bytes(self.source[offset:offset + 2], "little")
            relocated[offset:offset + 2] = relocated_address(value).to_bytes(2, "little")
        native_memory = bytearray(0x10000)
        native_memory[0x8000:0xC000] = self.source[:0x4000]
        native_memory[0xC000:] = self.source[0x8000:0xC000]
        port_memory = bytearray(0x10000)
        port_memory[0x8000:0xA000] = self.source[:0x2000]
        port_memory[0xA000:0xE000] = relocated[0x8000:0xC000]
        port_memory[0xE000:] = self.source[0x2000:0x4000]
        for table, entry, count in ((0xF586, 0xC355, 22), (0xF33C, 0xC362, 5)):
            for index in range(count):
                native = MPU(memory=bytearray(native_memory), pc=entry)
                target = MPU(memory=bytearray(port_memory), pc=relocated_address(entry))
                native.a = target.a = index
                native.memory[0x05D6] = target.memory[0x05D6] = index
                run_until(native, 0x804D, 100)
                run_until(target, 0x804D, 100)
                self.assertEqual((target.a, target.x, target.y, target.p, target.sp),
                                 (native.a - 0x20, native.x, native.y, native.p, native.sp))
                native.pc, target.pc = 0xB402, 0xF402
                address = int.from_bytes(self.source[0x8000 + table - 0xC000 + index * 2:
                                                     0x8002 + table - 0xC000 + index * 2], "little")
                stop = 0xB430 if self.source[0x8000 + address - 0xC000] else 0xB410
                run_until(native, stop, 1000)
                run_until(target, relocated_address(stop), 1000)
                expected = native.memory[:0x800]
                expected[1] -= 0x20
                self.assertEqual(target.memory[:0x800], expected, f"table={table:04X} index={index}")
                self.assertEqual((target.a, target.x, target.y, target.p, target.sp),
                                 (native.a, native.x, native.y, native.p, native.sp))

    def test_match_background_map_base_keeps_every_native_scene(self):
        relocated = bytearray(self.source)
        relocate_computed_addresses(relocated)
        native_memory = bytearray(0x10000)
        native_memory[0x8000:0xC000] = self.source[:0x4000]
        native_memory[0xC000:] = self.source[0x8000:0xC000]
        port_memory = bytearray(0x10000)
        port_memory[0x8000:0xA000] = self.source[:0x2000]
        port_memory[0xA000:0xE000] = relocated[0x8000:0xC000]
        for scene in range(62):
            native = MPU(memory=bytearray(native_memory), pc=0xC022)
            target = MPU(memory=bytearray(port_memory), pc=0xA022)
            native.memory[0x40] = target.memory[0x40] = scene
            run_until(native, 0xC046, 1000)
            run_until(target, 0xA046, 1000)
            expected = native.memory[:0x800]
            expected[0x3F] -= 0x20
            expected[0x1FF] -= 0x20
            self.assertEqual(target.memory[:0x800], expected, f"scene={scene}")
            self.assertEqual((target.a, target.x, target.y, target.p, target.sp),
                             (native.a - 0x20, native.x, native.y, native.p, native.sp))

    def test_match_background_metatiles_keep_tile_and_attribute_offsets_together(self):
        source = verified_rom(ROOT / "Captain Tsubasa (Japan).nes")
        relocated = bytearray(self.source)
        relocate_computed_addresses(relocated)
        for offset in typed_pointer_words(source, []):
            value = int.from_bytes(self.source[offset:offset + 2], "little")
            relocated[offset:offset + 2] = relocated_address(value).to_bytes(2, "little")
        native_memory = bytearray(0x10000)
        native_memory[0xC000:] = self.source[0x8000:0xC000]
        port_memory = bytearray(0x10000)
        port_memory[0xA000:0xE000] = relocated[0x8000:0xC000]
        for field in range(0xCAC8, 0xD858, 2):
            native = MPU(memory=bytearray(native_memory), pc=0xC06C)
            target = MPU(memory=bytearray(port_memory), pc=0xA06C)
            native.memory[0x3E:0x40] = field.to_bytes(2, "little")
            target.memory[0x3E:0x40] = relocated_address(field).to_bytes(2, "little")
            run_until(native, 0xC0A4, 1000)
            run_until(target, 0xA0A4, 1000)
            expected = native.memory[:0x800]
            for address in (4, 0x3F, 0x1FE):
                expected[address] -= 0x20
            self.assertEqual(target.memory[:0x800], expected, f"field={field:04X}")
            self.assertEqual((target.a, target.x, target.y, target.p, target.sp),
                             (native.a - 0x20, native.x, native.y, native.p, native.sp))

    def test_match_text_pointer_evidence_cannot_use_another_observer_or_consumer(self):
        source = verified_rom(ROOT / "Captain Tsubasa (Japan).nes")
        observer = ROOT / "scripts" / "mesen_match_text_pointers.lua"
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder / "trace_manifest.json").write_text(json.dumps({
                "completed": True,
                "rom_sha256": hashlib.sha256(source).hexdigest(),
                "script_sha256": hashlib.sha256(observer.read_bytes()).hexdigest(),
            }), encoding="utf-8")
            (folder / "completed.txt").write_text("completed", encoding="ascii")
            (folder / "match_pointer_base_script.lua").write_bytes(
                (ROOT / "scripts" / "mesen_trace.lua").read_bytes(),
            )
            table = folder / "typed_pointer_words.tsv"
            table.write_text("prg_offset\tconsumer_prg\tvalue\n1CB90\t0367B\tD6EF\n", encoding="ascii")
            self.assertEqual(load_pointer_words(source, [folder], match_text=True), {0x1CB90})
            with self.assertRaisesRegex(ValueError, "source or observer changed"):
                load_pointer_words(source, [folder])
            table.write_text("prg_offset\tconsumer_prg\tvalue\n1CB90\t00356\tD6EF\n", encoding="ascii")
            with self.assertRaisesRegex(ValueError, "unrecognized pointer consumer"):
                load_pointer_words(source, [folder], match_text=True)

    def test_match_commentary_reader_keeps_the_text_stream_not_unrelated_graphics(self):
        source_memory = bytearray(0x10000)
        source_memory[0x8000:0xC000] = self.source[:0x4000]
        source_memory[0xC000:] = self.source[0x1C000:0x20000]
        for field in (0xC842, 0xC8F5, 0xC8F8, 0xCB90):
            port_memory = bytearray(0x10000)
            port_memory[0xA000:0xE000] = self.source[0x1C000:0x20000]
            port_memory[0xE000:] = self.source[0x2000:0x4000]
            value = int.from_bytes(source_memory[field:field + 2], "little")
            port_field = relocated_address(field)
            port_memory[port_field:port_field + 2] = relocated_address(value).to_bytes(2, "little")
            native = MPU(memory=bytearray(source_memory), pc=0xB678)
            target = MPU(memory=port_memory, pc=0xF678)
            native.memory[0x27:0x29] = field.to_bytes(2, "little")
            target.memory[0x27:0x29] = port_field.to_bytes(2, "little")
            run_until(native, 0xB684, 100)
            run_until(target, 0xF684, 100)
            expected = native.memory[:0x800]
            expected[1] -= 0x20
            expected[0x28] -= 0x20
            self.assertEqual(target.memory[:0x800], expected, f"field={field:04X}")
            self.assertEqual((target.a, target.x, target.y, target.p, target.sp),
                             (native.a - 0x20, native.x, native.y, native.p, native.sp))
            self.assertEqual(target.memory[relocated_address(value):relocated_address(value) + 32],
                             native.memory[value:value + 32])

    def test_actor_parameter_and_frame_streams_keep_the_original_sprite_ids(self):
        source = verified_rom(ROOT / "Captain Tsubasa (Japan).nes")
        cdl = bytearray(len(self.source))
        for offset in (0x3F0, 0x3F5):
            cdl[offset:offset + 3] = bytes([1, 1, 1])
        instructions = decode_observed(self.source, bytes(cdl), [(0x3F0, 0x83F0), (0x3F5, 0x83F5)])
        relocated = relocate_observed_code(self.source, instructions)
        for offset in typed_pointer_words(source, []):
            value = int.from_bytes(self.source[offset:offset + 2], "little")
            relocated[offset:offset + 2] = relocated_address(value).to_bytes(2, "little")
        native_memory = bytearray(0x10000)
        native_memory[0x8000:0xC000] = self.source[:0x4000]
        native_memory[0xC000:] = self.source[0x14000:0x18000]
        port_memory = bytearray(0x10000)
        port_memory[0x8000:0xA000] = relocated[:0x2000]
        port_memory[0xA000:0xE000] = relocated[0x14000:0x18000]
        for entry, stop, count, pointer_high in ((0xC3B6, 0xC3CB, 63, 0x8D), (0xC3FB, 0xC40A, 20, 0x8F)):
            for index in range(count):
                native = MPU(memory=bytearray(native_memory), pc=entry)
                target = MPU(memory=bytearray(port_memory), pc=relocated_address(entry))
                native.a = target.a = index
                run_until(native, stop, 1000)
                run_until(target, relocated_address(stop), 1000)
                expected = native.memory[:0x800]
                for address in (0x87, pointer_high, 0x1FF):
                    expected[address] -= 0x20
                self.assertEqual(target.memory[:0x800], expected, f"entry={entry:04X} index={index}")
                self.assertEqual((target.a, target.x, target.y, target.p, target.sp),
                                 (native.a - (0x20 if entry == 0xC3FB else 0),
                                  native.x, native.y, native.p, native.sp))

    def test_actor_stream_jumps_keep_reading_animation_data_not_machine_code(self):
        source = verified_rom(ROOT / "Captain Tsubasa (Japan).nes")
        cdl = bytearray(len(self.source))
        cdl[0x33C2:0x33D6] = b"\x01" * 20
        starts = (0x33C2, 0x33C4, 0x33C5, 0x33C7, 0x33C8, 0x33C9,
                  0x33CB, 0x33CD, 0x33CF, 0x33D1, 0x33D3)
        instructions = decode_observed(self.source, bytes(cdl), [
            (offset, offset + 0x8000) for offset in starts
        ])
        relocated = relocate_observed_code(self.source, instructions)
        for offset in typed_pointer_words(source, []):
            value = int.from_bytes(self.source[offset:offset + 2], "little")
            relocated[offset:offset + 2] = relocated_address(value).to_bytes(2, "little")
        native_memory = bytearray(0x10000)
        native_memory[0x8000:0xC000] = self.source[:0x4000]
        native_memory[0xC000:] = self.source[0x14000:0x18000]
        port_memory = bytearray(0x10000)
        port_memory[0xA000:0xE000] = relocated[0x14000:0x18000]
        port_memory[0xE000:] = relocated[0x2000:0x4000]
        for field in (0xC67B, 0xC7D2, 0xC7F8, 0xC808, 0xC83B, 0xC861,
                      0xC86B, 0xC88E, 0xC8B0, 0xC98E, 0xC9C4, 0xCAE9):
            with self.subTest(field=f"{field:04X}"):
                native = MPU(memory=bytearray(native_memory), pc=0xB3C2)
                target = MPU(memory=bytearray(port_memory), pc=0xF3C2)
                native.memory[0x45:0x47] = (field - 1).to_bytes(2, "little")
                target.memory[0x45:0x47] = relocated_address(field - 1).to_bytes(2, "little")
                run_until(native, 0xB338, 100)
                run_until(target, 0xF338, 100)
                expected = native.memory[:0x800]
                expected[0x46] -= 0x20
                self.assertEqual(target.memory[:0x800], expected)
                self.assertEqual((target.a, target.x, target.y, target.p, target.sp),
                                 (native.a, native.x, native.y, native.p, native.sp))
                native_pointer = int.from_bytes(native.memory[0x45:0x47], "little")
                target_pointer = int.from_bytes(target.memory[0x45:0x47], "little")
                self.assertEqual(target.memory[target_pointer:target_pointer + 2],
                                 native.memory[native_pointer:native_pointer + 2])

    def test_actor_frame_selectors_dispatch_all_native_fixed_bank_targets(self):
        source = verified_rom(ROOT / "Captain Tsubasa (Japan).nes")
        cdl = bytearray(len(self.source))
        cdl[0x370E:0x3714] = b"\x01" * 6
        instructions = decode_observed(self.source, bytes(cdl), [
            (0x370E, 0xB70E), (0x3711, 0xB711),
        ])
        relocated = relocate_observed_code(self.source, instructions)
        for offset in typed_pointer_words(source, []):
            value = int.from_bytes(self.source[offset:offset + 2], "little")
            relocated[offset:offset + 2] = relocated_address(value).to_bytes(2, "little")
        native_memory = bytearray(0x10000)
        native_memory[0x8000:0xC000] = self.source[:0x4000]
        port_memory = bytearray(0x10000)
        port_memory[0x8000:0xA000] = relocated[:0x2000]
        port_memory[0xE000:] = relocated[0x2000:0x4000]
        for selector in range(50):
            with self.subTest(selector=selector):
                native = MPU(memory=bytearray(native_memory), pc=0xB70E)
                target = MPU(memory=bytearray(port_memory), pc=0xF70E)
                native.memory[0x03BF] = target.memory[0x03BF] = selector
                run_until(native, 0x8361, 100)
                run_until(target, 0x8361, 100)
                expected = native.memory[:0x800]
                expected[0x15] += 0x40
                self.assertEqual(target.memory[:0x800], expected)
                self.assertEqual((target.a, target.x, target.y, target.p, target.sp),
                                 (native.a, native.x, native.y, native.p, native.sp))
                native.step()
                target.step()
                self.assertEqual(target.pc, relocated_address(native.pc))

    def test_match_text_frames_keep_rectangle_edges_and_blank_rows(self):
        source = verified_rom(ROOT / "Captain Tsubasa (Japan).nes")
        cdl = bytearray(len(self.source))
        for offset in (0x8527, 0x852C):
            cdl[offset:offset + 3] = bytes([1, 1, 1])
        instructions = decode_observed(self.source, bytes(cdl), [(0x8527, 0xC527), (0x852C, 0xC52C)])
        relocated = relocate_observed_code(self.source, instructions)
        for offset in typed_pointer_words(source, []):
            value = int.from_bytes(self.source[offset:offset + 2], "little")
            relocated[offset:offset + 2] = relocated_address(value).to_bytes(2, "little")
        native_memory = bytearray(0x10000)
        native_memory[0xC000:] = self.source[0x8000:0xC000]
        port_memory = bytearray(0x10000)
        port_memory[0xA000:0xE000] = relocated[0x8000:0xC000]
        for rectangle in range(20):
            for row in range(16):
                native = MPU(memory=bytearray(native_memory), pc=0xC520)
                target = MPU(memory=bytearray(port_memory), pc=0xA520)
                native.memory[0] = target.memory[0] = 1
                native.memory[0x03F0] = target.memory[0x03F0] = rectangle
                run_until(native, 0xC531, 100)
                run_until(target, 0xA531, 100)
                native.pc, target.pc = 0xC5B0, 0xA5B0
                native.memory[5] = target.memory[5] = row
                native.x = target.x = 0
                run_until(native, 0xC616, 1000)
                run_until(target, 0xA616, 1000)
                expected = native.memory[:0x800]
                expected[3] -= 0x20
                self.assertEqual(target.memory[:0x800], expected, f"rectangle={rectangle} row={row}")
                self.assertEqual((target.a, target.x, target.y, target.p, target.sp),
                                 (native.a, native.x, native.y, native.p, native.sp))

    def test_match_overlay_text_streams_preserve_literal_headers_and_controls(self):
        source = verified_rom(ROOT / "Captain Tsubasa (Japan).nes")
        cdl = bytearray(len(self.source))
        for offset in (0x862B, 0x8630):
            cdl[offset:offset + 3] = bytes([1, 1, 1])
        instructions = decode_observed(self.source, bytes(cdl), [(0x862B, 0xC62B), (0x8630, 0xC630)])
        relocated = relocate_observed_code(self.source, instructions)
        for offset in typed_pointer_words(source, []):
            value = int.from_bytes(self.source[offset:offset + 2], "little")
            relocated[offset:offset + 2] = relocated_address(value).to_bytes(2, "little")
        native_memory = bytearray(0x10000)
        native_memory[0x8000:0xC000] = self.source[:0x4000]
        native_memory[0xC000:] = self.source[0x8000:0xC000]
        port_memory = bytearray(0x10000)
        port_memory[0x8000:0xA000] = self.source[:0x2000]
        port_memory[0xA000:0xE000] = relocated[0x8000:0xC000]
        for index in range(46):
            native = MPU(memory=bytearray(native_memory), pc=0xC625)
            target = MPU(memory=bytearray(port_memory), pc=0xA625)
            native.memory[2:4] = target.memory[2:4] = bytes.fromhex("0007")
            native.memory[0x700] = target.memory[0x700] = index
            run_until(native, 0xC639, 100)
            run_until(target, 0xA639, 100)
            expected = native.memory[:0x800]
            expected[0x0B] -= 0x20
            self.assertEqual(target.memory[:0x800], expected, f"text={index}")
            self.assertEqual((target.a, target.x, target.y, target.p, target.sp),
                             (native.a, native.x, native.y, native.p, native.sp))
        for control in range(0xE4, 0x100):
            native = MPU(memory=bytearray(native_memory), pc=0xC693)
            target = MPU(memory=bytearray(port_memory), pc=0xA693)
            native.a = target.a = control
            field = 0x869B + (control - 0xE4) * 2
            destination = int.from_bytes(self.source[field:field + 2], "little")
            run_until(native, destination, 100)
            run_until(target, relocated_address(destination), 100)
            expected = native.memory[:0x800]
            expected[0x15] -= 0x20
            self.assertEqual(target.memory[:0x800], expected, f"control={control:02X}")
            self.assertEqual((target.a, target.x, target.y, target.p, target.sp),
                             (native.a, native.x, native.y, native.p, native.sp))

    def test_player_shot_lists_preserve_counts_and_all_shot_ids(self):
        source = verified_rom(ROOT / "Captain Tsubasa (Japan).nes")
        cdl = bytearray(len(self.source))
        for offset in (0xC41A, 0xC41F):
            cdl[offset:offset + 3] = bytes([1, 1, 1])
        instructions = decode_observed(self.source, bytes(cdl), [(0xC41A, 0xC41A), (0xC41F, 0xC41F)])
        relocated = relocate_observed_code(self.source, instructions)
        for offset in typed_pointer_words(source, []):
            value = int.from_bytes(self.source[offset:offset + 2], "little")
            relocated[offset:offset + 2] = relocated_address(value).to_bytes(2, "little")
        native_memory = bytearray(0x10000)
        native_memory[0xC000:] = self.source[0xC000:0x10000]
        port_memory = bytearray(0x10000)
        port_memory[0xA000:0xE000] = relocated[0xC000:0x10000]
        for player_type in range(44):
            native = MPU(memory=bytearray(native_memory), pc=0xC414)
            target = MPU(memory=bytearray(port_memory), pc=0xA414)
            native.memory[0x5D:0x5F] = target.memory[0x5D:0x5F] = bytes.fromhex("0007")
            native.memory[0x703] = target.memory[0x703] = player_type
            run_until(native, 0xC428, 100)
            run_until(target, 0xA428, 100)
            expected = native.memory[:0x800]
            expected[1] -= 0x20
            self.assertEqual(target.memory[:0x800], expected, f"player_type={player_type}")
            self.assertEqual((target.a, target.x, target.y, target.p, target.sp),
                             (native.a, native.x, native.y, native.p, native.sp))
            original_address = native.memory[0] | native.memory[1] << 8
            address = target.memory[0] | target.memory[1] << 8
            count = native.a
            self.assertLessEqual(count, 5)
            self.assertEqual(target.memory[address:address + count + 1],
                             native.memory[original_address:original_address + count + 1])
            self.assertTrue(all(3 <= shot <= 18 for shot in target.memory[address + 1:address + count + 1]))

    def test_player_fatigue_boundary_clamps_or_dispatches_without_changing_original_state(self):
        cdl = bytearray(len(self.source))
        cdl[0xF88:0xF9B] = b"\x01" * 19
        starts = (0xF88, 0xF8A, 0xF8C, 0xF8E, 0xF90, 0xF91, 0xF93, 0xF94, 0xF95, 0xF97, 0xF99)
        observed = decode_observed(self.source, bytes(cdl), [(offset, offset + 0x8000) for offset in starts])
        instructions = include_reviewed_code(self.source, observed)
        relocated = relocate_observed_code(self.source, instructions)
        original_memory = bytearray(0x10000)
        original_memory[0x8000:0xC000] = self.source[:0x4000]
        port_memory = bytearray(0x10000)
        port_memory[0x8000:0xA000] = relocated[:0x2000]
        for energy in (0, 1, 13, 39, 40, 41, 300, 3000):
            for cost in (0, 1, 40, 255, 256):
                for action in range(5):
                    native = MPU(memory=bytearray(original_memory), pc=0x8F88)
                    target = MPU(memory=bytearray(port_memory), pc=0x8F88)
                    for cpu in (native, target):
                        cpu.x, cpu.y = cost & 255, cost >> 8
                        cpu.memory[0x5D:0x5F] = bytes.fromhex("0007")
                        cpu.memory[0x70F:0x711] = energy.to_bytes(2, "little")
                        cpu.memory[0x5E7] = action
                    dispatch = energy < cost and action not in (1, 3)
                    stop = 0xADEC if dispatch else 0x8FAF
                    run_until(native, stop, 100)
                    run_until(target, relocated_address(stop), 100)
                    self.assertEqual(target.memory[:0x800], native.memory[:0x800])
                    self.assertEqual((target.a, target.x, target.y, target.p, target.sp),
                                     (native.a, native.x, native.y, native.p, native.sp))
                    if dispatch:
                        self.assertEqual(target.a, 0x38)
                    else:
                        self.assertEqual(target.a << 8 | target.x, max(0, energy - cost))
        changed = bytearray(self.source)
        changed[0xF9B] ^= 1
        with self.assertRaisesRegex(ValueError, "fatigue handler differs"):
            include_reviewed_code(bytes(changed), observed)

    def test_zero_energy_stat_penalty_preserves_predicates_registers_and_flags(self):
        cdl = bytearray(len(self.source))
        cdl[0x1A62:0x1A73] = b"\x01" * 17
        cdl[0x6A0:0x6A8] = b"\x01" * 8
        starts = (0x1A62, 0x1A65, 0x1A67, 0x1A6A, 0x1A6C, 0x1A6E, 0x1A71,
                  0x6A0, 0x6A2, 0x6A4, 0x6A5, 0x6A7)
        observed = decode_observed(self.source, bytes(cdl), [(offset, offset + 0x8000) for offset in starts])
        instructions = include_reviewed_code(self.source, observed)
        relocated = relocate_observed_code(self.source, instructions)
        original_memory = bytearray(0x10000)
        original_memory[0x8000:0xC000] = self.source[:0x4000]
        port_memory = bytearray(0x10000)
        port_memory[0x8000:0xA000] = relocated[:0x2000]
        for energy in (0, 1, 13, 300):
            for action in range(4):
                for modifier in (0, 1):
                    for stat in (0, 1, 3, 4, 13, 40, 255):
                        native = MPU(memory=bytearray(original_memory), pc=0x9A62)
                        target = MPU(memory=bytearray(port_memory), pc=0x9A62)
                        for cpu in (native, target):
                            cpu.memory[0x5D:0x5F] = bytes.fromhex("0007")
                            cpu.memory[0x70F:0x711] = energy.to_bytes(2, "little")
                            cpu.memory[0x5E7], cpu.memory[0x5E3], cpu.memory[0x6E] = action, modifier, stat
                        run_until(native, 0x9A77, 100)
                        run_until(target, 0x9A77, 100)
                        self.assertEqual(target.memory[:0x800], native.memory[:0x800])
                        self.assertEqual((target.a, target.x, target.y, target.p, target.sp),
                                         (native.a, native.x, native.y, native.p, native.sp))
                        penalty = energy == 0 and action == 3 and modifier == 0
                        self.assertEqual(target.memory[0x6E], stat // 4 if penalty else stat)

    def test_runtime_pointer_evidence_requires_unchanged_source_and_completed_observation(self):
        source = verified_rom(ROOT / "Captain Tsubasa (Japan).nes")
        wrapper = ROOT / "scripts" / "mesen_pointer_calls.lua"
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            manifest = {
                "completed": True,
                "rom_sha256": hashlib.sha256(source).hexdigest(),
                "script_sha256": hashlib.sha256(wrapper.read_bytes()).hexdigest(),
            }
            manifest_path = folder / "trace_manifest.json"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            (folder / "completed.txt").write_text("completed", encoding="ascii")
            (folder / "pointer_base_script.lua").write_bytes((ROOT / "scripts" / "mesen_trace.lua").read_bytes())
            table = folder / "typed_pointer_words.tsv"
            table.write_text("prg_offset\tconsumer_prg\tvalue\n0404B\t00356\tC05B\n1C002\t003F0\tE2F8\n", encoding="ascii")
            self.assertEqual(load_pointer_words(source, [folder]), {0x404B, 0x1C002})
            table.write_text("prg_offset\tconsumer_prg\tvalue\n0404B\t00356\tC05C\n", encoding="ascii")
            with self.assertRaisesRegex(ValueError, "differs from source bytes"):
                load_pointer_words(source, [folder])
            manifest["completed"] = False
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "did not complete"):
                load_pointer_words(source, [folder])


@unittest.skipUnless((ROOT / "build" / "Captain_Tsubasa_HK_roster.nes").exists(), "build --names first")
class GraphicsRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = verified_rom(ROOT / "Captain Tsubasa (Japan).nes")
        target = (ROOT / "build" / "Captain_Tsubasa_HK_roster.nes").read_bytes()
        cls.prg = target[16:]
        bus = GraphicsBus(cls.prg)
        cpu = MPU(memory=bus, pc=0xBFDA)
        run_until(cpu, 0x809B)
        cls.boot_chr = bytes(bus.chr)
        cls.boot_ram = bytes(bus.ram)
        cls.report = json.loads((ROOT / "build" / "hk_roster_report.json").read_text(encoding="utf-8"))

    def cpu(self):
        bus = GraphicsBus(self.prg)
        bus.ram[:] = self.boot_ram
        bus.chr[:] = self.boot_chr
        bus.ram[0x18:0x1D] = bytes((0x06, 0x10, 0, 0x18, 1))
        return MPU(memory=bus)

    def test_real_boot_loader_restores_every_original_chr_page(self):
        self.assertEqual(self.boot_chr, self.source[0x20010:])
        self.assertEqual(self.boot_ram[0x6F00], 0)

    def test_real_lzss_loader_handles_overlap_and_the_full_history_distance(self):
        half = random.Random(127).randbytes(2048)
        for expected in (bytes(4096), bytes(range(256)) * 16, half * 2):
            with self.subTest(prefix=expected[:8]):
                prg = bytearray(self.prg)
                packet = pack_graphics(expected)
                prg[15 * 0x4000:15 * 0x4000 + len(packet)] = packet
                bus = GraphicsBus(bytes(prg))
                bus.ram[:] = self.boot_ram
                bus.chr[:] = self.boot_chr
                bus.bank = 15
                bus.ram[:2] = bytes.fromhex("00 C0")
                bus.ram[4] = 3
                cpu = MPU(memory=bus)
                call(cpu, 0x6106)
                self.assertEqual(bytes(bus.chr[3 * 4096:4 * 4096]), expected)
                self.assertEqual(bytes(bus.chr[:3 * 4096]), self.boot_chr[:3 * 4096])
                self.assertEqual(bytes(bus.chr[4 * 4096:]), self.boot_chr[4 * 4096:])

    def test_both_profiles_render_and_restore_all_graphics_on_reentry(self):
        cpu = self.cpu()
        bus = cpu.memory
        font = (ROOT / "build" / "zh_hk.chr").read_bytes()
        manifest = json.loads((ROOT / "build" / "font_manifest.json").read_text(encoding="utf-8"))
        glyphs = {
            entry["char"]: (
                font[entry["byte_offset"]:entry["byte_offset"] + 64],
                12 if entry["source"] == "Ark Pixel zh-HK" else 16,
            )
            for entry in manifest["glyphs"]
        }
        for index in (0, 1, 0):
            with self.subTest(profile=index):
                bus.ram[0x6DE] = index
                bus.ram[0x6F00] = 1
                bus.ram[:11] = bytes(range(0xE0, 0xEB))
                cpu.a, cpu.x, cpu.y = 0xAB, 0xCD, 0xEF
                call(cpu, 0x6340)
                self.assertEqual(bus.ram[:11], bytes(range(0xE0, 0xEB)))
                self.assertEqual((cpu.a, cpu.x, cpu.y, cpu.sp), (0xAB, 0xCD, 0xEF, 0xFF))
                self.assertEqual((bus.bank, bus.chr_bank), (1, 0x18))
                self.assertEqual((bus.ram[0x2000], bus.ram[0x2001]), (0x10, 0x06))
                self.assertEqual(bus.chr[4096:], self.boot_chr[4096:])
                for tile in self.report["roster"]["protected_tiles"]:
                    self.assertEqual(bus.chr[tile * 16:tile * 16 + 16], self.boot_chr[tile * 16:tile * 16 + 16])
                profile = self.report["roster"]["profiles"][index]
                for name_id, text in profile["names"].items():
                    for start in (0, 3):
                        bus.ram[0x330:0x360] = b"\xAA" * 48
                        cpu.a, cpu.x = int(name_id, 16), start
                        call(cpu, 0xC9B9)
                        self.assertEqual(cpu.x, start + 6)
                        self.assertEqual(cpu.sp, 0xFF)
                        self.assertEqual(bus.ram[0x68], 0)
                        tiles = []
                        written = set()
                        for column in range(ROSTER_NAME_PIXELS // 8):
                            for base in (0x349, 0x33D):
                                address = base + start + column
                                written.add(address)
                                tile = bus.ram[address]
                                tiles.append(bytes(bus.chr[tile * 16:tile * 16 + 16]))
                        self.assertEqual(tiles, text_tiles(text, glyphs, width=ROSTER_NAME_PIXELS))
                        for address in range(0x330, 0x360):
                            if address not in written:
                                self.assertEqual(bus.ram[address], 0xAA)
                bus.ram[0x6F00] = 0
                call(cpu, 0x6340)
                self.assertEqual(bytes(bus.chr), self.source[0x20010:])

    def test_lineup_names_preserve_roles_and_original_fallback_on_both_profiles(self):
        glyphs = load_glyphs()
        for profile_index in (0, 1):
            cpu = self.cpu()
            bus = cpu.memory
            bus.ram[0x6DE] = profile_index * 2
            bus.ram[0x6F00] = 2
            call(cpu, 0x6340)
            profile = self.report["roster"]["profiles"][profile_index]
            for slot, name_id in enumerate(profile["roster_ids"]):
                with self.subTest(profile=profile_index, slot=slot, name_id=name_id):
                    original_bus = GraphicsBus(self.source[16:0x20010])
                    original_bus.ram[:] = bus.ram
                    original = MPU(memory=original_bus, pc=0xCD99)
                    original.a = cpu.a = name_id | (0x80 if slot >= 19 else 0)
                    original.y = cpu.y = slot
                    cpu.pc = 0xCD99
                    run_until(original, 0xCE17)
                    run_until(cpu, 0xCE17)
                    self.assertEqual(bus.ram[0x67:0x69], original_bus.ram[0x67:0x69])
                    text = profile["names"].get(f"{name_id:02X}")
                    if text:
                        tiles = [
                            bytes(bus.chr[bus.ram[base + x] * 16:bus.ram[base + x] * 16 + 16])
                            for x in range(5) for base in (0x34B, 0x340)
                        ]
                        self.assertEqual(tiles, text_tiles(text, glyphs, width=40))
                        for address in range(0x33A, 0x352):
                            if not (0x340 <= address < 0x345 or 0x34B <= address < 0x350):
                                self.assertEqual(bus.ram[address], original_bus.ram[address])
                    else:
                        self.assertEqual(bus.ram[0x33A:0x352], original_bus.ram[0x33A:0x352])
            bus.ram[0x6F00] = 1
            call(cpu, 0x6340)
            for tile in range(0x64, 0x6E):
                offset = tile * 16
                self.assertEqual(bus.chr[offset:offset + 16], self.boot_chr[offset:offset + 16])
            bus.ram[0x6F00] = 0
            call(cpu, 0x6340)
            self.assertEqual(bytes(bus.chr), self.source[0x20010:])

    def test_lineup_overlay_rejects_live_font_collisions_and_source_drift(self):
        translations, originals = squad_names(self.source)
        with self.assertRaisesRegex(ValueError, "scene-only tile budget"):
            lineup_packet(self.source, set(range(256)), originals, translations)
        changed = bytearray(self.source)
        changed[0x4FDC] ^= 1
        with self.assertRaisesRegex(ValueError, "unexpected original lineup label bytes"):
            lineup_packet(bytes(changed), set(), originals, translations)

    def test_roster_names_preserve_all_four_stamina_digits(self):
        for squad in (0, 1, 2):
            with self.subTest(squad=squad):
                cpu = self.cpu()
                bus = cpu.memory
                bus.ram[0x6DE], bus.ram[0x6F00] = squad, 1
                call(cpu, 0x6340)
                bus.ram[0x342:0x346] = bytes((0x65, 0x64, 0x64, 0x64))
                bus.ram[0x34E:0x352] = bytes(4)
                cpu.a, cpu.x = 1, 0
                call(cpu, 0xC9B9)
                self.assertEqual(bus.ram[0x342:0x346], bytes((0x65, 0x64, 0x64, 0x64)))
                self.assertEqual(bus.ram[0x34E:0x352], bytes(4))

    def test_inactive_and_unmapped_names_keep_the_original_renderer(self):
        translated = self.cpu()
        original = MPU()
        original.memory[0x8000:0x10000] = self.source[16:0x8010]
        for active in (0, 1):
            translated.memory.ram[0x6F00] = active
            if active:
                call(translated, 0x6340)
            for name_id in range(1, 0x6D):
                if active and f"{name_id:02X}" in self.report["roster"]["profiles"][0]["names"]:
                    continue
                for start in (0, 3):
                    for cpu in (original, translated):
                        for address in range(0x330, 0x360):
                            cpu.memory[address] = 0xAA
                        cpu.a, cpu.x = name_id, start
                        call(cpu, 0xC9B9)
                    self.assertEqual(
                        [translated.memory[address] for address in range(0x330, 0x360)],
                        original.memory[0x330:0x360],
                        (active, name_id, start),
                    )
                    self.assertEqual(
                        (translated.a, translated.x, translated.y, translated.sp),
                        (original.a, original.x, original.y, original.sp),
                    )

    def test_squad_exit_preserves_the_original_stack_return_value_and_flags(self):
        translated = self.cpu()
        translated.memory.ram[0x6F00] = 1
        call(translated, 0x6340)
        original = MPU()
        original.memory[0x8000:0x10000] = self.source[16:0x8010]
        for cpu in (original, translated):
            cpu.a, cpu.x, cpu.y, cpu.p = 0x42, 0x17, 0x29, 0x35
            cpu.stPushWord(0x7FFE)
            cpu.stPushWord(0xC6EA)
            cpu.pc = 0xC7E0
            run_until(cpu, 0x7FFF)
        self.assertEqual(
            (translated.a, translated.x, translated.y, translated.p & 0xEF, translated.sp),
            (original.a, original.x, original.y, original.p & 0xEF, original.sp),
        )
        self.assertEqual(bytes(translated.memory.chr), self.source[0x20010:])

    def test_margin_cursor_never_overlaps_names_and_keeps_original_machine_state(self):
        for active in (0, 1):
            for selection in range(21):
                with self.subTest(active=active, selection=selection):
                    translated = self.cpu()
                    translated.memory.ram[0x6F00] = active
                    original = MPU()
                    original.memory[0x8000:0x10000] = self.source[16:0x8010]
                    for cpu in (original, translated):
                        cpu.memory[0x5DF] = selection
                        cpu.memory[0x59F] = 0x3E
                        cpu.memory[0x5DE] = 7
                        call(cpu, 0xC81B)
                    self.assertEqual(
                        (translated.a, translated.x, translated.y, translated.p & 0xEF, translated.sp),
                        (original.a, original.x, original.y, original.p & 0xEF, original.sp),
                    )
                    self.assertEqual(translated.memory[0x59F], original.memory[0x59F])
                    self.assertEqual(translated.memory[0x5DE], original.memory[0x5DE])
                    if active:
                        self.assertEqual(translated.memory[0x203], 0x50 if selection >= 11 else 0)
                        self.assertEqual(translated.memory[0x200], 0x35 + 16 * (selection % 11))
                        for address in (0x204, 0x208, 0x20C):
                            self.assertEqual(translated.memory[address], 0xF8)
                    else:
                        self.assertEqual(
                            [translated.memory[address] for address in range(0x200, 0x210)],
                            original.memory[0x200:0x210],
                        )


if __name__ == "__main__":
    unittest.main()
import hashlib
