import hashlib
import json
from pathlib import Path

from ct1_names import BASE_FONT_SYMBOLS, KANA, decode_name, verified_rom

ROOT = Path(__file__).resolve().parents[1]
HEADER_SIZE = 16
BANK_SIZE = 0x4000

BANK6_CONTROLS = {0xF6: 0, 0xF7: 0, 0xF8: 0, 0xF9: 1, 0xFA: 1, 0xFB: 0, 0xFC: 0, 0xFD: 0, 0xFE: 0}
BANK7_CONTROLS = {code: (1 if code == 0xFE else 0) for code in range(0xEE, 0xFF)}


def bank_slice(rom: bytes, bank: int) -> bytes:
    start = HEADER_SIZE + bank * BANK_SIZE
    return rom[start : start + BANK_SIZE]


def decode_stream(raw: bytes, control_operands: dict[int, int]) -> tuple[str, list[str], list[dict[str, object]]]:
    parts: list[str] = []
    unresolved: list[str] = []
    controls: list[dict[str, object]] = []
    pos = 0
    while pos < len(raw):
        offset = pos
        code = raw[pos]
        pos += 1
        if code in control_operands:
            op_len = control_operands[code]
            if pos + op_len > len(raw):
                parts.append(f"[CTRL:{code:02X}]")
                controls.append({"offset": offset, "opcode": f"{code:02X}", "operands_hex": ""})
                continue
            ops = raw[pos : pos + op_len]
            pos += op_len
            suffix = ":" + ops.hex().upper() if ops else ""
            parts.append(f"[CTRL:{code:02X}{suffix}]")
            controls.append({"offset": offset, "opcode": f"{code:02X}", "operands_hex": ops.hex().upper()})
        else:
            text, unknown = decode_name(bytes((code,)))
            parts.append(text)
            unresolved.extend(unknown)
    return "".join(parts), sorted(set(unresolved)), controls


def extract_bank4_ending(rom: bytes) -> list[dict[str, object]]:
    b4 = bank_slice(rom, 4)
    table_addr = 0xD7AF
    group_count = 52
    entries = []
    for gi in range(group_count):
        addr = int.from_bytes(b4[table_addr - 0xC000 + gi * 2 : table_addr - 0xC000 + gi * 2 + 2], "little")
        cur = addr
        ri = 0
        while True:
            off = cur - 0xC000
            lo, hi = b4[off], b4[off + 1]
            if lo == 0:
                break
            ppu = lo | ((hi & 0x03) << 8) | 0x2000
            flags = hi & 0xFC
            tptr = int.from_bytes(b4[off + 2 : off + 4], "little")
            toff = tptr - 0xC000
            tlen = b4[toff]
            raw = b4[toff + 1 : toff + 1 + tlen]
            decoded, unresolved = decode_name(raw)
            entries.append({
                "id": f"ending_{gi + 1:02X}_{ri:02X}",
                "bank": 4,
                "group_id": gi + 1,
                "record_index": ri,
                "table_cpu_address": cur,
                "ppu_address": ppu,
                "ppu_flags": flags,
                "text_cpu_address": tptr,
                "file_offset": HEADER_SIZE + 4 * BANK_SIZE + toff,
                "length": tlen,
                "raw_hex": raw.hex().upper(),
                "raw_jp": decoded,
                "unresolved_codes": unresolved,
                "zh_hk": "",
            })
            cur += 4
            ri += 1
    return entries


def extract_bank4_credits(rom: bytes) -> list[dict[str, object]]:
    b4 = bank_slice(rom, 4)
    pos = 0x399C
    row_idx = 0
    entries = []
    while pos < 0x3FC0:
        b = b4[pos]
        if b == 0xFF:
            break
        pos += 1
        speed_flag = False
        if b == 0xFE:
            speed_flag = True
            b = b4[pos]
            pos += 1
        count = b
        if count == 0:
            row_idx += 1
            continue
        for seg in range(count):
            col = b4[pos]
            pos += 1
            if col & 0x80:
                break
            start_pos = pos
            parts: list[str] = []
            raw = bytearray()
            unresolved: list[str] = []
            controls: list[dict[str, object]] = []
            is_raw_tiles = False
            while True:
                c = b4[pos]
                pos += 1
                if c == 0xFF:
                    break
                offset_in_str = len(raw)
                raw.append(c)
                if c == 0xF0:
                    nid = b4[pos]
                    pos += 1
                    raw.append(nid)
                    parts.append(f"[CTRL:F0:{nid:02X}]")
                    controls.append({"offset": offset_in_str, "opcode": "F0", "operands_hex": f"{nid:02X}"})
                elif c == 0xF1:
                    n = b4[pos]
                    pos += 1
                    raw.append(n)
                    tiles = b4[pos : pos + n]
                    pos += n
                    raw.extend(tiles)
                    parts.append(f"[TILES:{tiles.hex().upper()}]")
                    is_raw_tiles = True
                else:
                    ch, un = decode_name(bytes((c,)))
                    parts.append(ch)
                    unresolved.extend(un)
            if is_raw_tiles:
                continue
            entries.append({
                "id": f"credits_{row_idx:03d}_{seg}",
                "bank": 4,
                "row": row_idx,
                "segment": seg,
                "column": col,
                "speed_flag": speed_flag,
                "text_cpu_address": 0xC000 + start_pos,
                "file_offset": HEADER_SIZE + 4 * BANK_SIZE + start_pos,
                "length": len(raw),
                "raw_hex": raw.hex().upper(),
                "raw_jp": "".join(parts),
                "controls": controls,
                "unresolved_codes": sorted(set(unresolved)),
                "zh_hk": "",
            })
        row_idx += 1
    return entries


def extract_bank5_misc(rom: bytes) -> list[dict[str, object]]:
    entries = []
    # Bank 0 $896F: てきの  ばん
    b0 = bank_slice(rom, 0)
    raw0 = b0[0x0970:0x0977]
    dec0, un0 = decode_name(raw0)
    entries.append({
        "id": "enemy_turn",
        "bank": 0,
        "text_cpu_address": 0x896F,
        "file_offset": HEADER_SIZE + 0x096F,
        "length": len(raw0),
        "raw_hex": raw0.hex().upper(),
        "raw_jp": dec0,
        "unresolved_codes": un0,
        "zh_hk": "",
    })
    # Bank 5 $E469: 「おっと！ これは ミスキックだ！」
    b5 = bank_slice(rom, 5)
    raw5 = b5[0x2469 : 0x2469 + 0x13]
    dec5, un5 = decode_name(raw5)
    entries.append({
        "id": "miss_kick",
        "bank": 5,
        "text_cpu_address": 0xE469,
        "file_offset": HEADER_SIZE + 5 * BANK_SIZE + 0x2469,
        "length": len(raw5),
        "raw_hex": raw5.hex().upper(),
        "raw_jp": dec5,
        "unresolved_codes": un5,
        "zh_hk": "",
    })
    # Bank 1 $C698: PK shootout selection prefab labels (direct tile IDs)
    entries.extend([
        {
            "id": "pk_select_prompt",
            "bank": 1,
            "text_cpu_address": 0xC698,
            "file_offset": HEADER_SIZE + BANK_SIZE + 0x0698,
            "ppu_address": 0x2067,
            "length": 18,
            "raw_jp": "PKせんのメンバーをえらんでください",
            "unresolved_codes": [],
            "zh_hk": "",
        },
        {
            "id": "pk_select_shoot",
            "bank": 1,
            "text_cpu_address": 0xC6B7,
            "file_offset": HEADER_SIZE + BANK_SIZE + 0x06B7,
            "ppu_address": 0x20AA,
            "length": 4,
            "raw_jp": "シュート",
            "unresolved_codes": [],
            "zh_hk": "",
        },
        {
            "id": "pk_select_header",
            "bank": 1,
            "text_cpu_address": 0xC6C2,
            "file_offset": HEADER_SIZE + BANK_SIZE + 0x06C2,
            "ppu_address": 0x2134,
            "length": 9,
            "raw_jp": "PKせんのメンバー",
            "unresolved_codes": [],
            "zh_hk": "",
        },
    ])
    return entries


def extract_bank6_extra(rom: bytes) -> list[dict[str, object]]:
    b6 = bank_slice(rom, 6)
    known_starts: set[int] = set()
    for fn in ("indexed_messages.json", "meeting_dialogue.json", "meeting_menu.json"):
        for item in json.loads((ROOT / "text" / "raw" / fn).read_text(encoding="utf-8")):
            known_starts.add(item["text_cpu_address"])

    entries = []
    # Ranges of FF-terminated strings in Bank 6:
    # 1. $E1A2-$E22B: 14 team/tournament names
    # 2. $E276-$E7AE: 109 halftime/cutscene/rival/score-memo lines
    # 3. $E7AE-$EF5C: anything not already in indexed_messages / meeting_dialogue / meeting_menu
    ranges = [
        ("team", 0xE1A2, 0xE22B),
        ("halftime", 0xE276, 0xE7AE),
        ("extra", 0xE7AE, 0xEF5C),
    ]
    for kind, start_addr, end_addr in ranges:
        cur = start_addr - 0xC000
        end_off = end_addr - 0xC000
        idx = 0
        while cur < end_off:
            term = b6.find(b"\xFF", cur, end_off)
            if term < 0:
                break
            cpu_addr = 0xC000 + cur
            raw = b6[cur:term]
            cur = term + 1
            if not raw or cpu_addr in known_starts:
                continue
            decoded, unresolved, controls = decode_stream(raw, BANK6_CONTROLS)
            # Skip pure space / pure divider / pure control-only fragments that carry no visible text?
            # Keep ALL non-empty entries so the catalog is 100% lossless, tag control_only!
            entries.append({
                "id": f"bank6_{kind}_{cpu_addr:04X}",
                "section": kind,
                "bank": 6,
                "text_cpu_address": cpu_addr,
                "file_offset": HEADER_SIZE + 6 * BANK_SIZE + (cpu_addr - 0xC000),
                "length": len(raw),
                "raw_hex": raw.hex().upper(),
                "raw_jp": decoded,
                "controls": controls,
                "unresolved_codes": unresolved,
                "zh_hk": "",
            })
            idx += 1
    return entries


def extract_bank7_commentary(rom: bytes) -> list[dict[str, object]]:
    b7 = bank_slice(rom, 7)
    cur = 0x0D03
    end_off = 0x1CCC
    entries = []
    while cur < end_off:
        term = b7.find(b"\xFF", cur, end_off)
        if term < 0:
            break
        cpu_addr = 0xC000 + cur
        raw = b7[cur:term]
        cur = term + 1
        if not raw:
            continue
        decoded, unresolved, controls = decode_stream(raw, BANK7_CONTROLS)
        entries.append({
            "id": f"commentary_{cpu_addr:04X}",
            "bank": 7,
            "text_cpu_address": cpu_addr,
            "file_offset": HEADER_SIZE + 7 * BANK_SIZE + (cpu_addr - 0xC000),
            "length": len(raw),
            "raw_hex": raw.hex().upper(),
            "raw_jp": decoded,
            "controls": controls,
            "unresolved_codes": unresolved,
            "zh_hk": "",
        })
    return entries


def main() -> None:
    rom = verified_rom(ROOT / "Captain Tsubasa (Japan).nes")
    catalogs = {
        "bank4_ending.json": extract_bank4_ending(rom),
        "bank4_credits.json": extract_bank4_credits(rom),
        "bank5_misc.json": extract_bank5_misc(rom),
        "bank6_extra.json": extract_bank6_extra(rom),
        "bank7_commentary.json": extract_bank7_commentary(rom),
    }
    raw_dir = ROOT / "text" / "raw"
    for name, data in catalogs.items():
        (raw_dir / name).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        unres = sum(1 for e in data if e.get("unresolved_codes"))
        total_bytes = sum(e["length"] for e in data)
        print(f"{name}: {len(data)} entries, {total_bytes} raw bytes, unresolved={unres}")


if __name__ == "__main__":
    main()
