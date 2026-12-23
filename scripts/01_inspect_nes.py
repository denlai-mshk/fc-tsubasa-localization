import argparse
import hashlib
import json
from pathlib import Path


PRG_BANK_SIZE = 16 * 1024
CHR_BANK_SIZE = 8 * 1024


def padding_tail(bank: bytes, offset: int) -> dict[str, int | str] | None:
    last = bank[-1:]
    if last not in (b"\x00", b"\xff"):
        return None
    data_size = len(bank.rstrip(last))
    return {
        "file_offset": offset + data_size,
        "byte": last.hex().upper(),
        "length": len(bank) - data_size,
    }


def inspect_rom(rom: bytes) -> dict[str, object]:
    if len(rom) < 16 or rom[:4] != b"NES\x1a":
        raise ValueError("expected an iNES header")

    header = rom[:16]
    flags6, flags7 = header[6:8]
    if flags7 & 0x0C or any(header[12:16]):
        raise ValueError("only clean iNES 1.0 headers are supported")

    prg_banks, chr_banks = header[4:6]
    if not prg_banks:
        raise ValueError("iNES header declares no PRG ROM")

    trainer = bool(flags6 & 0x04)
    prg_offset = 16 + (512 if trainer else 0)
    chr_offset = prg_offset + prg_banks * PRG_BANK_SIZE
    expected_size = chr_offset + chr_banks * CHR_BANK_SIZE
    if len(rom) != expected_size:
        raise ValueError(f"iNES header declares {expected_size} bytes, file contains {len(rom)}")

    return {
        "header_hex": header.hex(" ").upper(),
        "file_size": len(rom),
        "sha1": hashlib.sha1(rom, usedforsecurity=False).hexdigest(),
        "md5": hashlib.md5(rom, usedforsecurity=False).hexdigest(),
        "mapper": (flags6 >> 4) | (flags7 & 0xF0),
        "header_mirroring": (
            "four-screen" if flags6 & 0x08 else "vertical" if flags6 & 1 else "horizontal"
        ),
        "battery": bool(flags6 & 0x02),
        "trainer": trainer,
        "prg_bytes": prg_banks * PRG_BANK_SIZE,
        "chr_type": "ROM" if chr_banks else "RAM",
        "chr_rom_bytes": chr_banks * CHR_BANK_SIZE,
        "chr_file_offset": chr_offset if chr_banks else None,
        "prg_banks": [
            {
                "bank": bank,
                "file_offset": offset,
                "padding_tail_candidate": padding_tail(rom[offset : offset + PRG_BANK_SIZE], offset),
            }
            for bank, offset in enumerate(range(prg_offset, chr_offset, PRG_BANK_SIZE))
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect an iNES 1.0 file without writing to it.")
    parser.add_argument("rom", type=Path)
    args = parser.parse_args()
    try:
        report = inspect_rom(args.rom.read_bytes())
    except (OSError, ValueError) as error:
        parser.exit(1, f"{args.rom}: {error}\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
