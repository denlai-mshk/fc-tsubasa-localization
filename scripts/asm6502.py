import re
from pathlib import Path

from py65.assembler import Assembler
from py65.devices.mpu6502 import MPU
from py65.utils.addressing import AddressParser


def assemble(path: Path) -> dict[int, bytes]:
    lines = [line.split(";", 1)[0].strip() for line in path.read_text(encoding="ascii").splitlines()]
    labels = {line[:-1]: 0xFFFF for line in lines if re.fullmatch(r"[a-z_]\w*:", line)}
    parser = AddressParser(labels=labels)
    labels = parser.labels
    assembler = Assembler(MPU(), parser)
    segments: dict[int, bytearray] = {}
    for pass_number in (0, 1):
        pc = 0
        origin = None
        segments = {}
        for line in lines:
            if not line:
                continue
            if line.endswith(":"):
                labels[line[:-1]] = pc
            elif line.startswith(".org $"):
                pc = int(line[6:], 16)
                origin = pc
                if origin in segments:
                    raise ValueError(f"{path}: duplicate origin")
                segments[origin] = bytearray()
            else:
                if origin is None:
                    raise ValueError(f"{path}: instruction before origin")
                if pass_number and line[:3] in ("BCC", "BCS", "BEQ", "BNE", "BMI", "BPL", "BVC", "BVS"):
                    destination = parser.number(line[4:])
                    if not -128 <= destination - pc - 2 <= 127:
                        raise ValueError(f"{path}: branch out of range: {line}")
                instruction = assembler.assemble(line, pc=pc)
                segments[origin].extend(instruction)
                pc += len(instruction)
                if pc > 0x10000:
                    raise ValueError(f"{path}: segment exceeds the CPU address space")
    addresses = sorted(segments)
    for previous, current in zip(addresses, addresses[1:]):
        if previous + len(segments[previous]) > current:
            raise ValueError(f"{path}: overlapping segments")
    return {start: bytes(data) for start, data in segments.items()}
