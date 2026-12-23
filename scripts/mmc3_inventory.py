import argparse
import csv
import hashlib
import json
from collections import Counter
from collections.abc import Iterable
from pathlib import Path
from typing import TypedDict

from py65.devices.mpu6502 import MPU
from py65.disassembler import Disassembler

from ct1_names import verified_rom


ROOT = Path(__file__).resolve().parents[1]
BANK_SIZE = 0x4000


class Instruction(TypedDict):
    prg_offset: int
    file_offset: int
    cpu_address: int
    raw_hex: str
    assembly: str
    addressing_mode: str
    category: str
    proposed_operand: int | None
    operand_shared_with: list[int]


class InventoryReport(TypedDict):
    scope: str
    proposed_layout: str
    source_sha256: str
    rom_written: bool
    global_coverage_verified: bool
    unresolved: list[str]
    traces: list[dict[str, object]]
    banks: list[dict[str, int]]
    instruction_views: int
    physical_opcodes: int
    categories: dict[str, int]
    instructions: list[Instruction]


def relocated_address(address: int) -> int:
    if address >= 0xC000:
        return address - 0x2000
    if address >= 0xA000:
        return address + 0x4000
    return address


def decode_observed(
    prg: bytes, cdl: bytes, opcodes: Iterable[tuple[int, int]],
) -> list[Instruction]:
    if not prg or len(prg) % BANK_SIZE or len(cdl) != len(prg):
        raise ValueError("PRG and CDL must have the same nonzero whole-16-KiB size")
    if any(flag & ~0x0F for flag in cdl):
        raise ValueError("unsupported CDL flags")
    memory = bytearray(0x10000)
    cpu = MPU(memory=memory)
    decoder = Disassembler(cpu)
    instructions: list[Instruction] = []
    owners: dict[int, set[int]] = {}
    seen: set[tuple[int, int]] = set()
    for offset, pc in sorted(opcodes):
        if (offset, pc) in seen:
            raise ValueError("duplicate opcode entry")
        seen.add((offset, pc))
        if not 0 <= offset < len(prg) or not 0x8000 <= pc <= 0xFFFF:
            raise ValueError("opcode entry is outside PRG ROM")
        if offset % BANK_SIZE != pc % BANK_SIZE:
            raise ValueError("inconsistent physical/CPU opcode address")
        mnemonic, mode = cpu.disassemble[prg[offset]]
        if mnemonic == "???":
            raise ValueError(f"unsupported executed opcode at PRG {offset:05X}")
        size = 1 if mode in ("acc", "imp") else 3 if mode in ("abs", "abx", "aby", "ind") else 2
        if offset % BANK_SIZE + size > BANK_SIZE:
            raise ValueError("instruction crosses a 16-KiB window")
        memory[pc:pc + size] = prg[offset:offset + size]
        _, assembly = decoder.instruction_at(pc)
        span = range(offset, offset + size)
        if offset + size > len(prg) or any(not cdl[index] & 1 for index in span):
            raise ValueError(f"incomplete executed code span at PRG {offset:05X}")
        for index in span:
            owners.setdefault(index, set()).add(offset)

        operand = int.from_bytes(prg[offset + 1:offset + size], "little")
        category = "unchanged"
        proposed = None
        if mode in ("abs", "abx", "aby", "ind"):
            if mnemonic in ("STA", "STX", "STY", "INC", "DEC", "ASL", "LSR", "ROL", "ROR"):
                category = "mapper_write" if operand >= 0x8000 else "ram_or_io_write"
            elif mode == "ind":
                category = "rom_indirect_vector" if operand >= 0x8000 else "ram_indirect_vector"
            elif mnemonic in ("JMP", "JSR"):
                category = "rom_control_transfer" if operand >= 0x8000 else "ram_control_transfer"
            else:
                category = "rom_read" if operand >= 0x8000 else "ram_or_io_read"
            if category in ("rom_read", "rom_control_transfer", "rom_indirect_vector"):
                proposed = relocated_address(operand)
        elif mode == "imm" and operand >= 0x80:
            category = "high_immediate_untyped"
        elif mode in ("inx", "iny"):
            category = "indirect_write" if mnemonic == "STA" else "indirect_read"
        elif mode == "rel":
            displacement = operand if operand < 0x80 else operand - 256
            target = (pc + size + displacement) & 0xFFFF
            relocated_target = (relocated_address(pc) + size + displacement) & 0xFFFF
            if relocated_target != relocated_address(target):
                category = "relative_cross_window"
        instructions.append({
            "prg_offset": offset, "file_offset": offset + 16, "cpu_address": pc,
            "raw_hex": prg[offset:offset + size].hex().upper(),
            "assembly": assembly, "addressing_mode": mode, "category": category,
            "proposed_operand": proposed, "operand_shared_with": [],
        })

    if any(flag & 1 and index not in owners for index, flag in enumerate(cdl)):
        raise ValueError("CDL contains executed code not covered by captured opcode entries")
    if not instructions:
        raise ValueError("no executed instructions were captured")
    for instruction in instructions:
        offset = instruction["prg_offset"]
        size = len(instruction["raw_hex"]) // 2
        instruction["operand_shared_with"] = sorted({
            other for index in range(offset + 1, offset + size)
            for other in owners[index] if other != offset
        })
    return instructions


def load_opcodes(path: Path) -> list[tuple[int, int]]:
    with path.open(newline="", encoding="ascii") as file:
        rows = csv.DictReader(file, delimiter="\t")
        if rows.fieldnames != ["prg_offset", "cpu_address"]:
            raise ValueError(f"{path}: unexpected opcode TSV columns")
        return [(int(row["prg_offset"], 16), int(row["cpu_address"], 16)) for row in rows]


def inventory(rom: bytes, traces: list[Path]) -> InventoryReport:
    digest = hashlib.sha256(rom).hexdigest()
    prg = rom[16:16 + rom[4] * BANK_SIZE]
    cdl = bytearray(len(prg))
    opcodes: set[tuple[int, int]] = set()
    provenance: list[dict[str, object]] = []
    wrapper_digest = hashlib.sha256((ROOT / "scripts" / "mesen_cdl.lua").read_bytes()).hexdigest()
    fixture_digest = hashlib.sha256((ROOT / "scripts" / "mesen_cdl_rng_fixture.lua").read_bytes()).hexdigest()
    base_digest = hashlib.sha256((ROOT / "scripts" / "mesen_trace.lua").read_bytes()).hexdigest()
    for folder in traces:
        manifest = json.loads((folder / "trace_manifest.json").read_text(encoding="utf-8-sig"))
        if manifest.get("completed") is not True or manifest.get("rom_sha256") != digest:
            raise ValueError(f"{folder}: incomplete trace or different source ROM")
        fixture = manifest.get("script_sha256") == fixture_digest
        if fixture:
            if hashlib.sha256((folder / "rng_fixture_cdl.lua").read_bytes()).hexdigest() != wrapper_digest:
                raise ValueError(f"{folder}: RNG fixture CDL wrapper does not match")
            with (folder / "rng_fixture.tsv").open(encoding="ascii", newline="") as log:
                rows = csv.DictReader(log, delimiter="\t")
                if rows.fieldnames != ["prg_offset", "cpu_address", "previous", "fixture"]:
                    raise ValueError(f"{folder}: unexpected RNG fixture columns")
                events = list(rows)
            if (
                len(events) != 1 or events[0]["prg_offset"] != "01A96"
                or events[0]["cpu_address"] != "9A96" or events[0]["fixture"] != "06"
                or not 0 <= int(events[0]["previous"], 16) <= 255
            ):
                raise ValueError(f"{folder}: unexpected original-game RNG branch fixture")
        elif manifest.get("script_sha256") != wrapper_digest:
            raise ValueError(f"{folder}: CDL wrapper hash does not match")
        base = (folder / "cdl_base_script.lua").read_bytes()
        if hashlib.sha256(base).hexdigest() != base_digest:
            raise ValueError(f"{folder}: executed base trace script does not match")
        captured = (folder / "prg.cdl").read_bytes()
        entries = load_opcodes(folder / "prg_opcodes.tsv")
        decode_observed(prg, captured, entries)
        cdl[:] = bytes(old | new for old, new in zip(cdl, captured, strict=True))
        opcodes.update(entries)
        provenance.append({
            "folder": str(folder), "trace_manifest": manifest,
            "base_script_sha256": base_digest,
            "rng_branch_fixture": fixture,
            "cdl_sha256": hashlib.sha256(captured).hexdigest(),
            "opcode_tsv_sha256": hashlib.sha256((folder / "prg_opcodes.tsv").read_bytes()).hexdigest(),
        })
    instructions = decode_observed(prg, bytes(cdl), opcodes)
    banks: list[dict[str, int]] = []
    for bank in range(len(prg) // BANK_SIZE):
        flags = cdl[bank * BANK_SIZE:(bank + 1) * BANK_SIZE]
        banks.append({
            "bank": bank, "code_bytes": sum(bool(flag & 1) for flag in flags),
            "data_bytes": sum(bool(flag & 2) for flag in flags),
            "unobserved_bytes": flags.count(0),
        })
    return {
        "scope": "Observed native paths only; no ROM changes or complete relocation claim.",
        "proposed_layout": (
            "MMC3 mode 1: retain native 8000-9FFF; move native A000-BFFF to E000-FFFF; "
            "move switchable C000-FFFF to A000-DFFF using R7 then R6."
        ),
        "source_sha256": digest, "rom_written": False, "global_coverage_verified": False,
        "unresolved": [
            "Data pointer tables and immediate high bytes require independent typing.",
            "Overlapping operands must not be blindly relocated.",
            "RAM-executed templates, mapper writes and unobserved paths remain unported.",
        ],
        "traces": provenance, "banks": banks,
        "instruction_views": len(instructions),
        "physical_opcodes": len({instruction["prg_offset"] for instruction in instructions}),
        "categories": dict(sorted(Counter(instruction["category"] for instruction in instructions).items())),
        "instructions": instructions,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Inventory measured native code for an MMC3 port; never writes a ROM.")
    parser.add_argument("traces", nargs="+", type=Path)
    parser.add_argument("--rom", type=Path, default=ROOT / "Captain Tsubasa (Japan).nes")
    parser.add_argument("--output", type=Path, default=ROOT / "build" / "mmc3_relocation_inventory.json")
    args = parser.parse_args()
    report = inventory(verified_rom(args.rom), args.traces)
    args.output.write_text(json.dumps(report, ensure_ascii=True, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "scope": report["scope"], "instruction_views": report["instruction_views"],
        "physical_opcodes": report["physical_opcodes"], "categories": report["categories"],
    }, indent=2))


if __name__ == "__main__":
    main()
