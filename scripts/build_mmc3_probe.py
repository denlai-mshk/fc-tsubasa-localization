import hashlib
import json
from pathlib import Path

from asm6502 import assemble


ROOT = Path(__file__).resolve().parents[1]


def build() -> Path:
    probe_path = ROOT / "asm" / "mmc3_probe.asm"
    mapper_path = ROOT / "asm" / "mmc3_mapper.asm"
    segments = assemble(probe_path)
    mapper = assemble(mapper_path)
    if set(mapper) != {0x6260} or len(mapper[0x6260]) > 0x9E:
        raise ValueError("MMC3 adapter exceeds the space after the 96-byte CHR descriptor table")
    page = bytearray(256)
    page[0x60:0x60 + len(mapper[0x6260])] = mapper[0x6260]
    if 0xE600 in segments:
        raise ValueError("homebrew probe already uses the adapter image address")
    segments[0xE600] = bytes(page)
    header = bytearray(b"NES\x1a" + bytes(12))
    header[4] = 16
    header[6] = 0x40
    header[7] = 8
    header[10] = 7
    header[11] = 12
    prg = bytearray(b"".join(bytes([bank]) * 8192 for bank in range(32)))
    occupied: set[int] = set()
    for address, data in segments.items():
        if not 0xE100 <= address < address + len(data) <= 0xFFFA:
            raise ValueError("homebrew probe segment leaves the fixed MMC3 bank")
        span = set(range(address, address + len(data)))
        if span & occupied:
            raise ValueError("overlapping homebrew probe segments")
        occupied.update(span)
        offset = 31 * 8192 + address - 0xE000
        prg[offset:offset + len(data)] = data
    prg[-6:] = (0xE100).to_bytes(2, "little") * 3
    target = bytes(header + prg)
    output = ROOT / "build" / "MMC3_mapper_probe.nes"
    output.write_bytes(target)
    report = {
        "scope": "Entirely homebrew hardware/protocol probe; not a Captain Tsubasa port.",
        "rom_sha256": hashlib.sha256(target).hexdigest(),
        "mapper_entry": 0x6260, "mapper_bytes": len(mapper[0x6260]),
        "mapper_scratch": 0x62FE, "mapper_error_status": 0x62FF,
        "sources": {str(path): hashlib.sha256(path.read_bytes()).hexdigest()
                    for path in (probe_path, mapper_path)},
    }
    (output.parent / "mmc3_probe_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return output


if __name__ == "__main__":
    build()
