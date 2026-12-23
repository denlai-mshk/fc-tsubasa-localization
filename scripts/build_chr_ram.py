import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path

from asm6502 import assemble
from ct1_names import verified_rom


ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"


def pack_graphics(data: bytes) -> bytes:
    if len(data) > 4096:
        raise ValueError("graphics packet exceeds one 4096-byte CHR page")
    output = bytearray()
    seen: dict[bytes, list[int]] = defaultdict(list)
    position = 0
    bit = 8
    flags_offset = 0
    while position < len(data):
        if bit == 8:
            flags_offset = len(output)
            output.append(0)
            bit = 0
        length, distance = 0, 0
        if position + 3 <= len(data):
            for prior in reversed(seen[data[position:position + 3]][-64:]):
                if position - prior > 2048:
                    break
                count = 3
                while (
                    count < 255 and position + count < len(data)
                    and data[prior + count] == data[position + count]
                ):
                    count += 1
                if count > length:
                    length, distance = count, position - prior
                if count == 255:
                    break
        if length >= 3:
            output[flags_offset] |= 1 << bit
            encoded_distance = distance - 1
            output.extend((
                encoded_distance & 0xFF,
                (min(length - 3, 31) << 3) | (encoded_distance >> 8),
            ))
            if length >= 34:
                output.append(length - 34)
        else:
            output.append(data[position])
            length = 1
        for offset in range(position, position + length):
            seen[data[offset:offset + 3]].append(offset)
        position += length
        bit += 1
    return bytes(output)


def unpack_graphics(data: bytes) -> bytes:
    output = bytearray()
    position = 0
    while position < len(data):
        flags = data[position]
        position += 1
        if position == len(data):
            raise ValueError("truncated graphics LZSS flags")
        for bit in range(8):
            if position == len(data):
                if flags >> bit:
                    raise ValueError("truncated graphics LZSS reference")
                break
            if flags & (1 << bit):
                if position + 2 > len(data):
                    raise ValueError("truncated graphics LZSS reference")
                low, high = data[position:position + 2]
                position += 2
                distance = 1 + low + ((high & 7) << 8)
                length = (high >> 3) + 3
                if length == 34:
                    if position == len(data):
                        raise ValueError("truncated graphics LZSS length")
                    length += data[position]
                    position += 1
                    if length > 255:
                        raise ValueError("graphics LZSS length exceeds the 6502 counter")
                if distance > len(output):
                    raise ValueError("graphics LZSS reference precedes the output")
                for _ in range(length):
                    output.append(output[-distance])
            else:
                output.append(data[position])
                position += 1
            if len(output) > 4096:
                raise ValueError("graphics packet exceeds one 4096-byte CHR page")
    return bytes(output)


def build(path: Path, *, with_names: bool = False) -> Path:
    source = verified_rom(path)
    if source[16:18] != bytes.fromhex("9B 80") or any(source[0x3FEA:0x400A]):
        raise ValueError("unexpected original reset entry or stub padding")
    code = assemble(ROOT / "asm" / "chr_ram_boot.asm")
    if set(code) != {0xBFDA, 0xC000, 0x6000, 0x6100, 0x6120}:
        raise ValueError("unexpected graphics-loader segments")
    if (
        len(code[0xBFDA]) > 32 or len(code[0xC000]) > 0x100
        or len(code[0x6000]) > 0x100 or len(code[0x6100]) > 0x100
        or len(code[0x6120]) > 0xE0
    ):
        raise ValueError("graphics loader exceeds its allocated space")

    header = bytearray(source[:16])
    header[4:6] = bytes((16, 0))
    header[7] = 0x08
    header[10] = 0x07
    header[11] = 0x0B
    prg = bytearray(source[16:0x20010]) + bytearray(b"\xff" * 0x20000)
    prg[:2] = bytes.fromhex("DA BF")
    prg[0x3FDA:0x3FDA + len(code[0xBFDA])] = code[0xBFDA]
    for bank in range(8, 16):
        prg[bank * 0x4000 + 0x3FC0:(bank + 1) * 0x4000] = source[0x3FD0:0x4010]
    prg[0x20000:0x20000 + len(code[0xC000])] = code[0xC000]
    prg[0x20100:0x21200] = b"\xea" * 0x1100
    for address in (0x6000, 0x6100, 0x6120):
        offset = 0x20100 + address - 0x6000
        prg[offset:offset + len(code[address])] = code[address]

    bank, offset = 8, 0x1200
    descriptors = bytearray()
    records = []
    for page in range(32):
        original = source[0x20010 + page * 4096:0x21010 + page * 4096]
        compressed = pack_graphics(original)
        if unpack_graphics(compressed) != original:
            raise ValueError(f"graphics page {page}: compression roundtrip failed")
        if offset + len(compressed) > 0x3FC0:
            bank, offset = bank + 1, 0
        if bank > 15:
            raise ValueError("compressed graphics exceed the added PRG banks")
        address = 0xC000 + offset
        descriptors.extend((bank, address & 0xFF, address >> 8))
        position = bank * 0x4000 + offset
        prg[position:position + len(compressed)] = compressed
        records.append({"chr_page": page, "bank": bank, "address": address, "size": len(compressed)})
        offset += len(compressed)
    prg[0x20300:0x20300 + len(descriptors)] = descriptors
    roster = None
    if with_names:
        from roster_font import install_roster

        roster = install_roster(source, prg, records)
    target = bytes(header + prg)
    if len(target) != 0x40010:
        raise ValueError("unexpected expanded PRG file size")
    BUILD.mkdir(exist_ok=True)
    output = BUILD / ("Captain_Tsubasa_HK_roster.nes" if with_names else "Captain_Tsubasa_CHRRAM_engine.nes")
    output.write_bytes(target)
    report = {
        "scope": (
            "experimental Hong Kong squad names; not a complete translation or final MMC3 migration"
            if with_names else
            "experimental Japanese baseline with 128-KiB CHR RAM; not a translation or final MMC3 migration"
        ),
        "target_sha256": hashlib.sha256(target).hexdigest(),
        "compressed_chr_bytes": sum(record["size"] for record in records),
        "graphics_codec": "LZSS: 2048-byte ring, 3-255-byte references",
        "graphics_scratch": {"start": 0x7800, "bytes": 0x800},
        "loader_bytes": sum(len(code[address]) for address in (0x6000, 0x6100, 0x6120)),
        "pages": records,
        "roster": roster,
    }
    report_path = BUILD / ("hk_roster_report.json" if with_names else "chr_ram_report.json")
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if verified_rom(path) != source:
        raise ValueError("source changed during graphics-RAM build")
    print(json.dumps({key: value for key, value in report.items() if key not in ("pages", "roster")}))
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description="Build a local graphics-RAM experiment, not a finished localization.")
    parser.add_argument("rom", type=Path)
    parser.add_argument("--names", action="store_true", help="Install experimental glossary-matched squad names.")
    args = parser.parse_args()
    try:
        build(args.rom, with_names=args.names)
    except (OSError, KeyError, ValueError) as error:
        parser.exit(1, f"graphics-RAM build failed: {error}\n")


if __name__ == "__main__":
    main()
