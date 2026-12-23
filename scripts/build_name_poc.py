import argparse
import json
from pathlib import Path

from py65.assembler import Assembler
from py65.devices.mpu6502 import MPU

from bps import apply_patch, create_patch
from ct1_names import extract_names, verified_rom


ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"
FONT_SLOTS = (0x71, 0x72, 0x74, 0x75, 0x76, 0x77, 0xD6, 0xD7, 0x0E, 0x0F)


def assemble_hook() -> dict[int, bytes]:
    assembler = Assembler(MPU())
    segments: dict[int, bytearray] = {}
    origin: int | None = None
    pc = 0
    for line in (ROOT / "asm" / "name_poc.asm").read_text(encoding="ascii").splitlines():
        line = line.split(";", 1)[0].strip()
        if not line:
            continue
        if line.startswith(".org $"):
            pc = int(line[6:], 16)
            origin = pc
            segments[origin] = bytearray()
        else:
            if origin is None:
                raise ValueError("assembly instruction appears before .org")
            instruction = assembler.assemble(line, pc=pc)
            segments[origin].extend(instruction)
            pc += len(instruction)
    if set(segments) != {0xBFDA, 0xFFDA} or len(segments[0xBFDA]) != 32 or len(segments[0xFFDA]) != 10:
        raise ValueError("assembled hook does not fit the two verified padding regions")
    return {start: bytes(data) for start, data in segments.items()}


def name_tiles(name: str) -> list[bytes]:
    manifest = json.loads((BUILD / "font_manifest.json").read_text(encoding="utf-8"))
    offsets = {glyph["char"]: glyph["byte_offset"] for glyph in manifest["glyphs"]}
    font = (BUILD / "zh_hk.chr").read_bytes()
    if len(name) != 3:
        raise ValueError("the experimental hook is limited to a three-character name")
    raster = [0] * 16
    for position, char in enumerate(name):
        start = offsets[char]
        glyph = font[start:start + 64]
        if len(glyph) != 64:
            raise ValueError(f"truncated glyph U+{ord(char):04X}")
        for y in range(16):
            bits = 0
            for x in range(16):
                address = ((y // 8) * 2 + x // 8) * 16 + y % 8
                if glyph[address + 8]:
                    raise ValueError("expected monochrome font tiles")
                if glyph[address] & (0x80 >> (x % 8)):
                    if x < 2 or x >= 14:
                        raise ValueError("the PoC requires a native 12px glyph with 2px padding")
                    bits |= 1 << (47 - position * 12 - (x - 2))
            raster[y] |= bits
    tiles: list[bytes] = []
    for y in (0, 8):
        for column in range(6):
            plane = bytes((row >> (40 - 8 * column)) & 0xFF for row in raster[y:y + 8])
            # Both existing name palettes use NES color index 2 for their text.
            tiles.append(bytes(8) + plane)
    return tiles


def build(rom_path: Path) -> None:
    source = verified_rom(rom_path)
    entries = extract_names(source, ROOT / "ct1_fc_glossary_hk.csv")
    entry = next(entry for entry in entries if entry["name_id"] == 1)
    name = entry["zh_hk"]
    if not isinstance(name, str) or not name or entry["glossary_status"] != "confirmed":
        raise ValueError("Tsubasa must have a confirmed glossary translation")

    target = bytearray(source)
    if source[0x49D0:0x49D3] != bytes.fromhex("20 29 80"):
        raise ValueError("unexpected original squad-name decode call")
    if any(source[0x3FEA:0x400A]) or any(source[0x7FEA:0x800A]):
        raise ValueError("original reset-stub padding is not empty")
    target[0x49D0:0x49D3] = bytes.fromhex("20 DA BF")
    hook = assemble_hook()
    target[0x3FEA:0x400A] = hook[0xBFDA]
    target[0x7FEA:0x7FF4] = hook[0xFFDA]

    tile_map = {bytes(16): 0}
    available = iter(FONT_SLOTS)
    row_tiles: list[int] = []
    for tile in name_tiles(name):
        if tile not in tile_map:
            slot = next(available, None)
            if slot is None:
                raise ValueError("the composed name exceeds the experimental tile budget")
            tile_map[tile] = slot
            offset = 0x20010 + slot * 16
            target[offset:offset + 16] = tile
        row_tiles.append(tile_map[tile])
    target[0x7FF4:0x8000] = bytes(row_tiles)
    if target[:16] != source[:16] or len(target) != len(source):
        raise ValueError("the PoC unexpectedly changed the mapper or ROM size")
    metadata = json.dumps({
        "title": "CT1 zh-HK squad-name PoC",
        "scope": "name ID 01 in the bank-1 squad renderer only; experimental graphics slots",
    }, separators=(",", ":"))
    patch = create_patch(source, bytes(target), metadata)
    if apply_patch(source, patch) != target:
        raise ValueError("BPS roundtrip does not reproduce the test ROM")
    BUILD.mkdir(exist_ok=True)
    (BUILD / "Captain_Tsubasa_HK_name_poc.nes").write_bytes(target)
    (BUILD / "ct1_name_poc.bps").write_bytes(patch)
    report = {
        "scope": "experimental squad-screen name ID 01 only; not a full localization",
        "name": name,
        "font_slots": [f"{slot:02X}" for slot in FONT_SLOTS],
        "row_tiles": [f"{slot:02X}" for slot in row_tiles],
        "changed_bytes": sum(a != b for a, b in zip(source, target)),
        "patch_bytes": len(patch),
        "bps_roundtrip": True,
    }
    (BUILD / "name_poc_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if verified_rom(rom_path) != source:
        raise ValueError("source ROM changed during the build")
    print(json.dumps(report, ensure_ascii=True))


def main() -> None:
    parser = argparse.ArgumentParser(description="Build an explicitly experimental squad-name patch, not a finished translation.")
    parser.add_argument("rom", type=Path)
    parser.add_argument("--experimental", action="store_true", required=True, help="acknowledge the limited renderer and font-slot scope")
    args = parser.parse_args()
    try:
        build(args.rom)
    except (OSError, KeyError, ValueError) as error:
        parser.exit(1, f"PoC build failed: {error}\n")


if __name__ == "__main__":
    main()
