import shutil
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image
from py65.devices.mpu6502 import MPU

from test_chr_ram import GraphicsBus, call, run_until


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from ct1_names import verified_rom
from title_text import (
    extract_title_prefabs, title_field_tiles, title_font_page, title_nametable, title_packet,
    title_rendering_control, title_translations,
)
from verify_title import verify_title


class TitleBus(GraphicsBus):
    def __init__(self, prg):
        super().__init__(prg)
        self.nametable = bytearray(0x4000)

    def __setitem__(self, address, value):
        if address == 0x2007 and 0x2000 <= self.ppu_address < 0x2800:
            self.nametable[self.ppu_address] = value
        super().__setitem__(address, value)


@unittest.skipUnless((ROOT / "Captain Tsubasa (Japan).nes").exists(), "requires the local source ROM")
class TitleTextTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = verified_rom(ROOT / "Captain Tsubasa (Japan).nes")
        cls.packet, cls.metadata = title_packet(cls.source, title_translations())

    def test_native_inline_pointer_registration_and_nmi_match_every_original_title_record(self):
        prefabs = extract_title_prefabs(self.source)
        bus = TitleBus(self.source[16:0x20010])
        bus.bank = 1
        cpu = MPU(memory=bus)
        for prefab in prefabs:
            bus.ram[0x3D0:0x3D6] = bytes.fromhex("20 23 80") + prefab["address"].to_bytes(2, "little") + b"\x60"
            call(cpu, 0x3D0)
            self.assertEqual(bus.ram[0x305], 1)
            self.assertEqual(int.from_bytes(bus.ram[0x306:0x308], "little"), prefab["address"])
            self.assertEqual(bus.ram[0x339], 0)
            call(cpu, 0x812F)
            self.assertEqual(bus.ram[0x305], 0)
            for record in prefab["records"]:
                address = record["ppu_address"]
                self.assertEqual(bytes(bus.nametable[address:address + len(record["data"])]), record["data"])
        ppu = (ROOT / "build" / "qa-title-select-original" / "03.ppu").read_bytes()
        self.assertEqual(bus.nametable[0x2000:0x2400], ppu[0x2000:0x2400])
        self.assertEqual(ppu[0x1000:0x2000], self.source[0x3F010:0x40010])
        modified = bytearray(self.source)
        modified[0x553C] ^= 1
        with self.assertRaisesRegex(ValueError, "SHA-1 mismatch"):
            extract_title_prefabs(bytes(modified))

    def test_title_packet_rejects_bad_fields_and_never_uses_picture_or_copyright_slots(self):
        font = title_font_page(self.source, self.packet)
        self.assertEqual(font[:0x800], self.source[0x3F010:0x3F810])
        self.assertLessEqual(self.metadata["table_bytes"], 128)
        with self.assertRaisesRegex(ValueError, "verified field"):
            title_field_tiles(title_translations()[0], width=8, scale=3)
        with self.assertRaisesRegex(ValueError, "both menu"):
            title_packet(self.source, title_translations()[:2])
        with self.assertRaisesRegex(ValueError, "invalid title"):
            title_font_page(self.source, self.packet[:-1])
        unsafe = bytearray(self.packet)
        unsafe[129] = 0x24
        with self.assertRaisesRegex(ValueError, "ordered allocation"):
            title_font_page(self.source, bytes(unsafe))

    @unittest.skipUnless((ROOT / "build" / "Captain_Tsubasa_HK_story.nes").exists(), "build story first")
    def test_title_upload_lower_menu_halves_and_shared_clear_preserve_machine_state(self):
        target = (ROOT / "build" / "Captain_Tsubasa_HK_story.nes").read_bytes()
        control = title_rendering_control(self.source, target)
        native_bus = TitleBus(self.source[16:0x20010])
        native_bus.bank = 1
        native = MPU(memory=native_bus)
        native_costs = []
        for prefab in extract_title_prefabs(self.source):
            native_bus.ram[0x305] = 1
            native_bus.ram[0x306:0x308] = prefab["address"].to_bytes(2, "little")
            before = native.processorCycles
            call(native, 0x812F)
            native_costs.append(native.processorCycles - before)
        prefabs = extract_title_prefabs(self.source)
        lower_rows = bytes.fromhex("08 2C 22") + bytes(8) + bytes.fromhex("08 6C 22") + bytes(8)
        oversized = prefabs[-1]["raw"][:-1] + lower_rows + b"\x00"
        native_bus.ram[0x6E00:0x6E00 + len(oversized)] = oversized
        native_bus.ram[0x305] = 1
        native_bus.ram[0x306:0x308] = bytes.fromhex("00 6E")
        before = native.processorCycles
        call(native, 0x812F)
        self.assertGreater(native.processorCycles - before, max(native_costs))
        results = []
        for rom, inverted in ((target, False), (control, True)):
            bus = TitleBus(rom[16:])
            cpu = MPU(memory=bus, pc=0xBFDA)
            run_until(cpu, 0x809B)
            bus.bank = 1
            bus.ram[0x18:0x1D] = bytes((0x1E, 0x90, 0x1F, 0x1E, 1))
            bus.ram[0x6F1B] = 5
            bus.chr[31 * 4096:] = b"\xA5" * 4096
            bus.ram[:11] = bytes(range(0xE0, 0xEB))
            cpu.a, cpu.x, cpu.y, cpu.p = 0xAB, 0xCD, 0xEF, 0x75
            # Skip only the original NMI wait; execute the complete title state wrapper.
            call(cpu, 0x6C43)
            self.assertEqual((cpu.a, cpu.x, cpu.y, cpu.p, cpu.sp), (0xAB, 0xCD, 0xEF, 0x75, 0xFF))
            self.assertEqual(bus.ram[:11], bytes(range(0xE0, 0xEB)))
            self.assertEqual((bus.bank, bus.chr_bank, bus.ram[0x6F1B]), (1, 30, 6))
            expected = self.source[0x20010:0x3F010] + title_font_page(self.source, self.packet, inverted=inverted)
            self.assertEqual(bytes(bus.chr), expected)
            for address in (0x2249, 0x2289):
                bus.nametable[address:address + 15] = b"\x80" * 15
            for index in range(11):
                pointer = int.from_bytes(rom[0x5528 + index * 2:0x552A + index * 2], "little")
                bus.ram[0x3D0:0x3D6] = bytes.fromhex("20 23 80") + pointer.to_bytes(2, "little") + b"\x60"
                call(cpu, 0x3D0)
                before = cpu.processorCycles
                call(cpu, 0x812F)
                self.assertLessEqual(cpu.processorCycles - before, max(native_costs))
            self.assertEqual(bytes(bus.nametable[0x2000:0x2400]), title_nametable(self.source, self.packet, self.metadata))
            for index, text in enumerate(title_translations()[1:]):
                rendered = title_field_tiles(text, width=64)
                for row in (0, 1):
                    address = (0x220C, 0x224C)[index] + row * 32
                    for column in range(8):
                        tile = bus.nametable[address + column]
                        data = bytes(bus.chr[31 * 4096 + tile * 16:31 * 4096 + tile * 16 + 16])
                        bitmap = rendered[row * 8 + column]
                        if inverted and tile:
                            bitmap = bytes(value ^ 255 for value in bitmap)
                        self.assertEqual(data, bitmap)
            results.append((bytes(bus.ram[:0x800]), bytes(bus.ram[0x6000:0x8000]), cpu.processorCycles))
            call(cpu, 0x7400)
            self.assertEqual(bus.ram[0x6F1B], 0)
            self.assertEqual(bytes(bus.chr), self.source[0x20010:])
        self.assertEqual(results[0], results[1])

    @unittest.skipUnless((ROOT / "build" / "qa-title-select-full" / "completed.txt").exists(),
                         "requires recorded real title inputs")
    def test_title_choices_pixels_and_exit_with_corruption_guards(self):
        baseline = ROOT / "build" / "qa-title-select-original"
        translated = ROOT / "build" / "qa-title-select-full"
        control = ROOT / "build" / "qa-title-select-control"
        result = verify_title(baseline, translated, control)
        self.assertEqual(result["native_selection_values"], [0, 1])
        self.assertTrue(result["native_page31_restored_on_exit"])
        continuation = verify_title(
            ROOT / "build" / "qa-title-continue-original",
            ROOT / "build" / "qa-title-continue-full",
            ROOT / "build" / "qa-title-continue-control",
        )
        self.assertTrue(continuation["native_page31_restored_on_exit"])
        for pixel, error in (
            ((120, 132), "wrong Chinese"), ((120, 84), "wrong Chinese"),
            ((32, 172), "non-title pixels"),
        ):
            with self.subTest(pixel=pixel), TemporaryDirectory() as directory:
                copy = Path(directory) / "target"
                shutil.copytree(translated, copy, ignore=shutil.ignore_patterns("runner"))
                with Image.open(copy / "03.png") as original:
                    image = original.convert("RGB")
                image.putpixel(pixel, (255, 0, 0))
                image.save(copy / "03.png")
                with self.assertRaisesRegex(ValueError, error):
                    verify_title(baseline, copy, control)
        for offset, error in ((0x1005, "wrong title font"), (0x20C7, "wrong title nametable")):
            with self.subTest(offset=offset), TemporaryDirectory() as directory:
                copies = [Path(directory) / name for name in ("target", "control")]
                for folder, copy in zip((translated, control), copies):
                    shutil.copytree(folder, copy, ignore=shutil.ignore_patterns("runner"))
                    path = copy / "03.rendered.ppu"
                    damaged = bytearray(path.read_bytes())
                    damaged[offset] ^= 1
                    path.write_bytes(damaged)
                with self.assertRaisesRegex(ValueError, error):
                    verify_title(baseline, *copies)


if __name__ == "__main__":
    unittest.main()
