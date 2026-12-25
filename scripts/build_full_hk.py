import argparse
import hashlib
import json
import re
from pathlib import Path

from asm6502 import assemble
from bps import apply_patch, create_patch
from build_chr_ram import pack_graphics, unpack_graphics
from ct1_names import verified_rom
from extract_story_text import extract_intro_captions
from full_hk_font import (
    SRAM_MENU_STRINGS,
    build_full_font,
    encode_zh_string,
    load_unified_12x12_glyphs,
    render_scoreboard_special_teams,
)
from intro_text import intro_packets, intro_translations
from roster_font import lineup_packet, squad_names
from title_text import TITLE_VERSION_CREDITS, title_credit_packet

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "text" / "raw"
ZH_OLD = ROOT / "text" / "zh_hk"
ZH_FULL = ROOT / "text" / "zh_hk_full"
BUILD = ROOT / "build"

HEADER_SIZE = 16
BANK_SIZE = 0x4000

# 180 CHR page 0 dynamic tile slots:
# - Slots 0..115 (116 slots): 100% pure-text plane-1 tiles (SAFE on EVERY screen including Match!):
#     $26..$59 (52 hiragana), $78..$AD (54 katakana), $5A..$5F (6 JP punct), $62..$63 (「」), $76..$77 (,.)
#   * Pool A (0..39, 40 slots): Match UI / sidebar / names / prompts
#   * Pool B (40..101, 62 slots): Match commentary
#   * Pool C-Static (0..83, 84 slots): Roster left list, Lineup, Meeting menu, Tournament, Paris, Ending, Credits
# - Slots 116..150 (35 slots): Match-only radar/pitch/icon tiles (100% unused on Roster/Meeting/Tournament/Lineup!)
#   * Pool C-Dynamic (80..150, 71 slots): Roster right panel (resets on cursor move) & Meeting/Halftime typewriter
# - Slots 151..179 (29 slots): Opening-only extra tiles (CHR0 auto-restored on clear!)
#   * Pool D (0..179, 180 slots): Bank 5 Opening 5-line cutscene only
PURE_TEXT_116 = (
    list(range(0x26, 0x5A))
    + list(range(0x78, 0xAE))
    + list(range(0x5A, 0x60))
    + [0x62, 0x63, 0x76, 0x77]
)  # 116 tiles
NON_MATCH_EXTRA_35 = (
    [0x0E, 0x0F]
    + list(range(0x70, 0x76))
    + [0xD6, 0xD7, 0xD8, 0xD9, 0xDA, 0xDB, 0xDC, 0x14, 0xDE, 0x15]
    + [0xE0, 0xE1, 0xE2, 0xE3, 0xE8, 0xE9, 0xEA, 0xEB, 0x16, 0xEF]
    + [0xF1, 0xF2, 0xF3, 0xF5, 0xF6, 0xFA, 0xFB]
)  # 2 + 6 + 10 + 10 + 7 = 35 tiles (ZERO reporter/announcer $DD/$DF/$EE or border tiles!)
OPENING_PROTECTED_FULL = (
    {0x00, 0x01, 0x02, 0x0C, 0x0D, 0x60, 0xDD, 0xDF, 0xEE}
    | set(range(0x5A, 0x70))
    | set(range(0xB0, 0xD6))
    | {0xE4, 0xE5, 0xE6, 0xE7, 0xEC, 0xED, 0xF0, 0xF4, 0xFF}
    | set(PURE_TEXT_116)
    | set(NON_MATCH_EXTRA_35)
)
OPENING_EXTRA_29 = [t for t in range(0x03, 0xFE) if t not in OPENING_PROTECTED_FULL][:29]
SLOT_TABLE = bytes(PURE_TEXT_116 + NON_MATCH_EXTRA_35 + OPENING_EXTRA_29)
assert len(SLOT_TABLE) == 180 and len(set(SLOT_TABLE)) == 180, f"slot table len={len(SLOT_TABLE)}"


def patch_bytes(prg: bytearray, bank: int, cpu_addr: int, expected_hex: str, replacement_hex: str, label: str) -> None:
    base = 0x8000 if bank == 0 else 0xC000
    offset = bank * BANK_SIZE + (cpu_addr - base)
    expected = bytes.fromhex(expected_hex)
    replacement = bytes.fromhex(replacement_hex)
    if len(expected) != len(replacement):
        raise ValueError(f"{label}: expected/replacement length mismatch")
    actual = bytes(prg[offset : offset + len(expected)])
    if actual != expected:
        raise ValueError(f"{label} at Bank {bank} ${cpu_addr:04X}: expected {expected_hex}, got {actual.hex().upper()}")
    prg[offset : offset + len(replacement)] = replacement


def load_zh_map(path: Path) -> dict[str, str]:
    return {e["id"]: e["zh_hk"] for e in json.loads(path.read_text(encoding="utf-8"))}


def install_bank0_names(prg: bytearray, char_to_hex: dict[str, str], zh_full: Path = ZH_FULL) -> dict[str, int]:
    raw_names = json.loads((RAW_DIR / "name_catalog.json").read_text(encoding="utf-8"))
    zh_names = load_zh_map(zh_full / "name_catalog.json")
    # Original strings occupy Bank 0 CPU $BD65..$BFBF (stop strictly before $BFC0 reset stub!)
    cursor = 0xBD65
    limit = 0xBFC0
    for entry in raw_names:
        nid = entry["name_id"]
        enc = encode_zh_string(zh_names[entry["id"]], char_to_hex)
        if cursor + 1 + len(enc) > limit:
            raise ValueError(f"Bank 0 name_catalog overflow at {entry['id']}")
        ptr_off = 0x3C8B + nid * 2  # prg offset (without 16-byte header)
        prg[ptr_off : ptr_off + 2] = cursor.to_bytes(2, "little")
        str_off = cursor - 0x8000
        prg[str_off] = len(enc)
        prg[str_off + 1 : str_off + 1 + len(enc)] = enc
        cursor += 1 + len(enc)
    # Zero remaining slack up to $BFDA (leave $BFDA..$FFFF untouched!)
    prg[cursor - 0x8000 : limit - 0x8000] = b"\x00" * (limit - cursor)

    # Bank 0 $896F: dynamic unnamed opponent template copied to RAM $05F0..$05F7!
    # $05F0=len(7), $05F1..$05F2='對手'(2B), $05F3=' '(1B), $05F4=tens(patched at $AD93), $05F5=ones($AD96), $05F6..$05F7='號'(2B)
    enc_prefix = encode_zh_string("對手 ", char_to_hex)
    enc_suffix = encode_zh_string("號", char_to_hex)
    tpl = bytes((len(enc_prefix) + 2 + len(enc_suffix),)) + enc_prefix + b"\x01\x01" + enc_suffix
    if len(tpl) != 8 or len(enc_prefix) != 3:
        raise ValueError(f"Bank 0 $896F template must be 8 bytes with 3-byte prefix, got len={len(tpl)} prefix={len(enc_prefix)}")
    prg[0x096F : 0x0977] = tpl
    return {"names_used_bytes": cursor - 0xBD65, "names_free_bytes": limit - cursor}


def install_bank2_match(prg: bytearray, char_to_hex: dict[str, str], zh_old: Path = ZH_OLD, zh_full: Path = ZH_FULL) -> dict[str, int]:
    b2_base = 2 * BANK_SIZE
    raw_shots = json.loads((RAW_DIR / "match_shots.json").read_text(encoding="utf-8"))
    zh_shots = load_zh_map(zh_full / "match_shots.json")
    cursor = 0xF406
    limit = 0xF4AC
    for entry in raw_shots:
        sid = entry["shot_id"]
        enc = encode_zh_string(zh_shots[entry["id"]], char_to_hex)
        if cursor + 1 + len(enc) > limit:
            raise ValueError(f"Bank 2 match_shots overflow at {entry['id']}")
        ptr_off = b2_base + (0xF3E2 + sid * 2 - 0xC000)
        prg[ptr_off : ptr_off + 2] = cursor.to_bytes(2, "little")
        str_off = b2_base + (cursor - 0xC000)
        prg[str_off] = len(enc)
        prg[str_off + 1 : str_off + 1 + len(enc)] = enc
        cursor += 1 + len(enc)

    # Bank 2 literal prompts: $F914 (len 6), $F942 (len 6), $F97A (len 6)
    # Space-pad ($01) to 6 bytes BEFORE $FF so Bank 2 $C678 ALWAYS loops 6 cols (never clipping '？'!)
    prompt_entries = json.loads((zh_old / "match_prompts.json").read_text(encoding="utf-8"))
    for p_entry in prompt_entries:
        txt = p_entry["zh_hk"] + "？"
        enc = encode_zh_string(txt, char_to_hex)
        if len(enc) > 6:
            raise ValueError(f"Bank 2 prompt {txt} exceeds 6 bytes: {len(enc)}")
        padded = enc.ljust(6, b"\x01") + b"\xFF\xFF"
        for desc_addr in p_entry["descriptor_ids"]:
            off = b2_base + (desc_addr + 1 - 0xC000)
            prg[off : off + 8] = padded
    return {"shots_used_bytes": cursor - 0xF406, "shots_free_bytes": limit - cursor}


def install_bank4_ending_and_credits(prg: bytearray, char_to_hex: dict[str, str], zh_full: Path = ZH_FULL) -> dict[str, int]:
    b4_base = 4 * BANK_SIZE
    raw_end = json.loads((RAW_DIR / "bank4_ending.json").read_text(encoding="utf-8"))
    zh_end = load_zh_map(zh_full / "bank4_ending.json")

    # Collect unique original text_cpu_address payloads; reclaim their exact spans!
    # Wait: the table headers ($D817..$E2D7) are INTERLEAVED with strings in Bank 4!
    # So we MUST NOT overwrite the 4-byte group record tables — only overwrite the string bytes,
    # OR collect all reclaimed string spans as a free allocator!
    # Check exact string byte spans [tptr .. tptr + 1 + orig_len) (never touching table headers!):
    unique_spans: dict[int, tuple[int, str]] = {}
    for e in raw_end:
        addr = e["text_cpu_address"]
        if addr not in unique_spans:
            unique_spans[addr] = (1 + e["length"], zh_end[e["id"]])

    # Verify NO string span overlaps ANY 4-byte group record table entry!
    table_bytes: set[int] = set()
    for e in raw_end:
        for a in range(e["table_cpu_address"], e["table_cpu_address"] + 4):
            table_bytes.add(a)
    for addr, (span_len, _) in unique_spans.items():
        for a in range(addr, addr + span_len):
            if a in table_bytes:
                raise ValueError(f"Bank 4 string ${addr:04X} overlaps group table at ${a:04X}")

    # Build contiguous free intervals from all unique_spans!
    intervals = sorted((addr, addr + slen) for addr, (slen, _) in unique_spans.items())
    merged: list[list[int]] = []
    for s, t in intervals:
        if merged and s <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], t)
        else:
            merged.append([s, t])

    # Allocate encoded Chinese strings (sorted largest-first for best-fit packing!)
    encoded_map: dict[int, bytes] = {}
    for addr, (_, zh_text) in unique_spans.items():
        enc = encode_zh_string(zh_text, char_to_hex)
        if len(enc) > 31:
            raise ValueError(f"Bank 4 ending at ${addr:04X} exceeds 31 encoded bytes ({len(enc)}): {zh_text}")
        encoded_map[addr] = bytes((len(enc),)) + enc

    new_addr_map: dict[int, int] = {}
    for orig_addr in sorted(encoded_map, key=lambda a: -len(encoded_map[a])):
        payload = encoded_map[orig_addr]
        # Best-fit interval
        best_i = -1
        best_rem = 10**9
        for idx, (s, t) in enumerate(merged):
            rem = (t - s) - len(payload)
            if 0 <= rem < best_rem:
                best_rem = rem
                best_i = idx
        if best_i < 0:
            raise ValueError(f"Bank 4 ending failed to pack string from ${orig_addr:04X} ({len(payload)} B)")
        alloc_addr = merged[best_i][0]
        merged[best_i][0] += len(payload)
        off = b4_base + (alloc_addr - 0xC000)
        prg[off : off + len(payload)] = payload
        new_addr_map[orig_addr] = alloc_addr

    # Update all 133 group record text pointers!
    for e in raw_end:
        rec_off = b4_base + (e["table_cpu_address"] - 0xC000)
        new_ptr = new_addr_map[e["text_cpu_address"]]
        prg[rec_off + 2 : rec_off + 4] = new_ptr.to_bytes(2, "little")

    ending_free = sum(t - s for s, t in merged)

    # Now rebuild Bank 4 Credits stream ($F99C..$FC43)!
    # Walk the original credits stream byte-for-byte, replacing each text segment with encoded Chinese!
    zh_cred = load_zh_map(zh_full / "bank4_credits.json")
    b4_orig = bytes(prg[b4_base : b4_base + BANK_SIZE])
    pos = 0x399C
    row_idx = 0
    rebuilt = bytearray()
    while pos < 0x3FC0:
        b = b4_orig[pos]
        rebuilt.append(b)
        pos += 1
        if b == 0xFF:
            break
        if b == 0xFE:
            b = b4_orig[pos]
            rebuilt.append(b)
            pos += 1
        count = b
        if count == 0:
            row_idx += 1
            continue
        for seg in range(count):
            col = b4_orig[pos]
            pos += 1
            if col & 0x80:
                rebuilt.append(col)
                break
            # Scan original segment to find if raw_tiles ($F1)
            seg_start = pos
            is_raw_tiles = False
            while True:
                c = b4_orig[pos]
                pos += 1
                if c == 0xFF:
                    break
                if c == 0xF0:
                    pos += 1
                elif c == 0xF1:
                    n = b4_orig[pos]
                    pos += 1 + n
                    is_raw_tiles = True
            cid = f"credits_{row_idx:03d}_{seg}"
            if is_raw_tiles or cid not in zh_cred:
                rebuilt.append(col)
                rebuilt.extend(b4_orig[seg_start:pos])
            else:
                txt = zh_cred[cid]
                enc = encode_zh_string(txt, char_to_hex)
                # Shift column left slightly if long staff name at col 16 would exceed col 31
                new_col = min(col, 10) if (col >= 14 and len(txt) >= 9) else col
                rebuilt.append(new_col)
                rebuilt.extend(enc)
                rebuilt.append(0xFF)
        row_idx += 1

    orig_cred_len = pos - 0x399C
    if len(rebuilt) <= orig_cred_len:
        prg[b4_base + 0x399C : b4_base + 0x399C + len(rebuilt)] = rebuilt
        cred_loc = 0xF99C
    else:
        # Check if Bank 4 has free tail space after $FC44 before $FFC0!
        # Verify $FC44..$FFC0 is all $FF or $00 or unused
        tail_space = 0x3FC0 - pos
        if len(rebuilt) <= orig_cred_len + tail_space and all(v in (0x00, 0xFF) for v in b4_orig[pos:0x3FC0]):
            prg[b4_base + 0x399C : b4_base + 0x399C + len(rebuilt)] = rebuilt
            cred_loc = 0xF99C
        else:
            raise ValueError(f"Bank 4 credits ({len(rebuilt)} B) > original ({orig_cred_len} B) and tail not empty")

    return {
        "ending_free_bytes": ending_free,
        "credits_orig_bytes": orig_cred_len,
        "credits_new_bytes": len(rebuilt),
        "credits_cpu_addr": cred_loc,
    }


def install_bank5_dialogue(prg: bytearray, char_to_hex: dict[str, str], zh_full: Path = ZH_FULL) -> dict[str, int]:
    b5_base = 5 * BANK_SIZE
    raw_d = json.loads((RAW_DIR / "bank5_dialogue.json").read_text(encoding="utf-8"))
    zh_d = load_zh_map(zh_full / "bank5_dialogue.json")

    unique_spans: dict[int, tuple[int, str]] = {}
    table_bytes: set[int] = set()
    for e in raw_d:
        for a in range(e["table_cpu_address"], e["table_cpu_address"] + 4):
            table_bytes.add(a)
        addr = e["text_cpu_address"]
        if addr not in unique_spans:
            unique_spans[addr] = (1 + e["length"], zh_d[e["id"]])

    for addr, (slen, _) in unique_spans.items():
        for a in range(addr, addr + slen):
            if a in table_bytes:
                raise ValueError(f"Bank 5 string ${addr:04X} overlaps group table at ${a:04X}")

    intervals = sorted((addr, addr + slen) for addr, (slen, _) in unique_spans.items())
    merged: list[list[int]] = []
    for s, t in intervals:
        if merged and s <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], t)
        else:
            merged.append([s, t])

    encoded_map: dict[int, bytes] = {}
    for addr, (_, zh_text) in unique_spans.items():
        enc = encode_zh_string(zh_text, char_to_hex)
        encoded_map[addr] = bytes((len(enc),)) + enc

    new_addr_map: dict[int, int] = {}
    for orig_addr in sorted(encoded_map, key=lambda a: -len(encoded_map[a])):
        payload = encoded_map[orig_addr]
        best_i = -1
        best_rem = 10**9
        for idx, (s, t) in enumerate(merged):
            rem = (t - s) - len(payload)
            if 0 <= rem < best_rem:
                best_rem = rem
                best_i = idx
        if best_i < 0:
            raise ValueError(f"Bank 5 dialogue failed to pack string from ${orig_addr:04X} ({len(payload)} B)")
        alloc_addr = merged[best_i][0]
        merged[best_i][0] += len(payload)
        off = b5_base + (alloc_addr - 0xC000)
        prg[off : off + len(payload)] = payload
        new_addr_map[orig_addr] = alloc_addr

    for e in raw_d:
        rec_off = b5_base + (e["table_cpu_address"] - 0xC000)
        new_ptr = new_addr_map[e["text_cpu_address"]]
        prg[rec_off + 2 : rec_off + 4] = new_ptr.to_bytes(2, "little")

    # Bank 5 $E469: miss_kick (19 bytes available -> length-prefixed)
    misc = load_zh_map(zh_full / "bank5_misc.json")
    enc_mk = encode_zh_string(misc["miss_kick"], char_to_hex)
    if 1 + len(enc_mk) > 19:
        raise ValueError(f"Bank 5 miss_kick exceeds 19 bytes: {1 + len(enc_mk)}")
    mk_off = b5_base + (0xE469 - 0xC000)
    prg[mk_off] = len(enc_mk)
    prg[mk_off + 1 : mk_off + 1 + len(enc_mk)] = enc_mk

    return {"dialogue_free_bytes": sum(t - s for s, t in merged)}


def split_into_atomic_tokens(enc: bytes, bank: int) -> list[bytes]:
    """Split encoded bytes into atomic units (1B char, 2B char, or control+operand) so $E0 never splits a token."""
    tokens: list[bytes] = []
    i = 0
    while i < len(enc):
        c = enc[i]
        if 0xB0 <= c <= 0xB7:
            tokens.append(enc[i : i + 2])
            i += 2
        elif bank == 6 and c in (0xF9, 0xFA):
            tokens.append(enc[i : i + 2])
            i += 2
        elif bank == 7 and c == 0xFE:
            tokens.append(enc[i : i + 2])
            i += 2
        else:
            tokens.append(enc[i : i + 1])
            i += 1
    return tokens


def install_inplace_with_e0_redirects(
    prg: bytearray,
    bank: int,
    entries: list[tuple[int, int, bytes, str]],
    extra_free_regions: list[list[int]] | None = None,
) -> dict[str, int]:
    """Install $FF-terminated strings at their EXACT original CPU addresses.
    Strings <= orig_len stay in-place; leftover slack becomes a free pool for $E0 <lo> <hi> redirects
    (automatically chaining across chunks at atomic token boundaries if needed!).
    """
    b_base = bank * BANK_SIZE
    free_regions: list[list[int]] = list(extra_free_regions or [])
    overflow: list[tuple[int, int, bytes, str]] = []
    inplace_count = 0

    for addr, orig_len, enc, label in entries:
        if len(enc) <= orig_len:
            off = b_base + (addr - 0xC000)
            prg[off : off + len(enc)] = enc
            prg[off + len(enc)] = 0xFF
            slack_start = addr + len(enc) + 1
            slack_end = addr + orig_len + 1
            if slack_end - slack_start >= 4:
                free_regions.append([slack_start, slack_end])
            inplace_count += 1
        else:
            if orig_len + 1 < 3:
                raise ValueError(f"Bank {bank} {label} at ${addr:04X}: enc={len(enc)} > orig={orig_len} (<2 cannot $E0 redirect)")
            overflow.append((addr, orig_len, enc, label))

    free_regions.sort()
    merged: list[list[int]] = []
    for s, t in free_regions:
        if merged and s <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], t)
        else:
            merged.append([s, t])

    def alloc_chunk(tokens: list[bytes]) -> int:
        full_bytes = b"".join(tokens)
        need = len(full_bytes) + 1
        # Try single best-fit chunk first
        best_i = -1
        best_rem = 10**9
        for idx, (s, t) in enumerate(merged):
            rem = (t - s) - need
            if 0 <= rem < best_rem:
                best_rem = rem
                best_i = idx
        if best_i >= 0:
            target = merged[best_i][0]
            merged[best_i][0] += need
            off = b_base + (target - 0xC000)
            prg[off : off + len(full_bytes)] = full_bytes
            prg[off + len(full_bytes)] = 0xFF
            return target
        # Otherwise pick largest chunk (>= 5 bytes), pack prefix tokens + $E0 <next_lo> <next_hi>!
        largest_i = max(range(len(merged)), key=lambda i: merged[i][1] - merged[i][0], default=-1)
        if largest_i < 0 or (merged[largest_i][1] - merged[largest_i][0]) < 5:
            raise ValueError(f"Bank {bank}: out of slack ({sum(t - s for s, t in merged)} B left)")
        cap = (merged[largest_i][1] - merged[largest_i][0]) - 3  # reserve 3 bytes for $E0 <lo> <hi>
        prefix = bytearray()
        split_idx = 0
        while split_idx < len(tokens) and len(prefix) + len(tokens[split_idx]) <= cap:
            prefix.extend(tokens[split_idx])
            split_idx += 1
        if split_idx == 0:
            raise ValueError(f"Bank {bank}: chunk too small ({cap + 3} B) for next token")
        target = merged[largest_i][0]
        merged[largest_i][0] += len(prefix) + 3
        next_addr = alloc_chunk(tokens[split_idx:])
        off = b_base + (target - 0xC000)
        prg[off : off + len(prefix)] = prefix
        prg[off + len(prefix) : off + len(prefix) + 3] = bytes((0xE0, next_addr & 0xFF, next_addr >> 8))
        return target

    chained_count = 0
    for addr, orig_len, enc, label in sorted(overflow, key=lambda x: -(len(x[2]) - x[1])):
        tokens = split_into_atomic_tokens(enc, bank)
        # Pack maximum atomic prefix in-place inside [addr .. addr + orig_len] (orig_len + 1 total bytes),
        # leaving 3 bytes for $E0 <target_lo> <target_hi>, so only the small overflow tail uses free slack!
        in_cap = (orig_len + 1) - 3
        prefix = bytearray()
        split_idx = 0
        while split_idx < len(tokens) and len(prefix) + len(tokens[split_idx]) <= in_cap:
            prefix.extend(tokens[split_idx])
            split_idx += 1
        target_addr = alloc_chunk(tokens[split_idx:])
        o_off = b_base + (addr - 0xC000)
        prg[o_off : o_off + len(prefix)] = prefix
        prg[o_off + len(prefix) : o_off + len(prefix) + 3] = bytes((0xE0, target_addr & 0xFF, target_addr >> 8))
        chained_count += 1

    return {
        "inplace": inplace_count,
        "redirected": chained_count,
        "slack_free_bytes": sum(t - s for s, t in merged),
    }


def find_bank_tail_padding(prg: bytearray, bank: int, min_start: int = 0xF000) -> list[list[int]]:
    """Find contiguous $00/$FF unused padding right before $FFC0 reset stub (verified >= 32 bytes)."""
    b_base = bank * BANK_SIZE
    end = 0x3FC0
    # Scan backwards from $FFC0 for contiguous 0x00 or 0xFF
    fill = prg[b_base + end - 1]
    if fill not in (0x00, 0xFF):
        return []
    pos = end - 1
    while pos > (min_start - 0xC000) and prg[b_base + pos - 1] == fill:
        pos -= 1
    # Keep 16-byte safety buffer after last non-padding byte
    pos += 16
    if end - pos >= 32:
        return [[0xC000 + pos, 0xFFC0]]
    return []


def install_bank6_all(prg: bytearray, char_to_hex: dict[str, str], zh_old: Path = ZH_OLD, zh_full: Path = ZH_FULL) -> dict[str, int]:
    b6_base = 6 * BANK_SIZE
    idx_raw = json.loads((RAW_DIR / "indexed_messages.json").read_text(encoding="utf-8"))
    idx_zh = load_zh_map(zh_old / "indexed_messages.json")
    ext_raw = json.loads((RAW_DIR / "bank6_extra.json").read_text(encoding="utf-8"))
    ext_zh = load_zh_map(zh_full / "bank6_extra.json")

    extra_free: list[list[int]] = find_bank_tail_padding(prg, 6)
    repacked_addrs: set[int] = set()

    # 1. Contiguously repack the 38 verified indexed_messages in $E836-$ECF0 ($ECF1-$ED08 reserved for hook_b6_save!)
    idx_in_block = [e for e in idx_raw if 0xE836 <= e["text_cpu_address"] < 0xED09]
    unique_idx_addr: dict[int, bytes] = {}
    for e in idx_in_block:
        a = e["text_cpu_address"]
        repacked_addrs.add(a)
        if a not in unique_idx_addr:
            unique_idx_addr[a] = encode_zh_string(idx_zh[e["id"]], char_to_hex) + b"\xFF"
    cur = 0xE836
    new_idx_ptr: dict[int, int] = {}
    for orig_a, payload in unique_idx_addr.items():
        if cur + len(payload) > 0xECF1:
            raise ValueError("Bank 6 indexed_messages block overflow (reserved $ECF1-$ED08 for SRAM save hook)")
        prg[b6_base + (cur - 0xC000) : b6_base + (cur - 0xC000) + len(payload)] = payload
        new_idx_ptr[orig_a] = cur
        cur += len(payload)
    for e in idx_in_block:
        t_off = b6_base + (e["table_cpu_address"] - 0xC000)
        prg[t_off : t_off + 2] = new_idx_ptr[e["text_cpu_address"]].to_bytes(2, "little")
    if 0xECF1 - cur >= 6:
        extra_free.append([cur, 0xECF1])

    # 2. Contiguously repack the 14 team names in $E1A2-$E22B ($E170 pointer table)
    team_entries = [e for e in ext_raw if e["section"] == "team"]
    t_cur = 0xE1A2
    for idx_t, e in enumerate(team_entries):
        repacked_addrs.add(e["text_cpu_address"])
        payload = encode_zh_string(ext_zh[e["id"]], char_to_hex) + b"\xFF"
        if t_cur + len(payload) > 0xE22B:
            raise ValueError("Bank 6 team names block overflow")
        prg[b6_base + (t_cur - 0xC000) : b6_base + (t_cur - 0xC000) + len(payload)] = payload
        pt_off = b6_base + (0xE170 + idx_t * 2 - 0xC000)
        prg[pt_off : pt_off + 2] = t_cur.to_bytes(2, "little")
        t_cur += len(payload)
    if 0xE22B - t_cur >= 6:
        extra_free.append([t_cur, 0xE22B])

    # 3. Install all remaining Bank 6 strings in-place (with $E0 redirects into reclaimed slack)
    entries: list[tuple[int, int, bytes, str]] = []
    seen: set[int] = set(repacked_addrs)
    for raw_name, zh_path in (
        ("indexed_messages.json", zh_old / "indexed_messages.json"),
        ("meeting_dialogue.json", zh_old / "meeting_dialogue.json"),
        ("meeting_menu.json", zh_old / "meeting_menu.json"),
        ("bank6_extra.json", zh_full / "bank6_extra.json"),
    ):
        raw_list = json.loads((RAW_DIR / raw_name).read_text(encoding="utf-8"))
        zh_map = load_zh_map(zh_path)
        for e in raw_list:
            addr = e["text_cpu_address"]
            if addr in seen:
                continue
            seen.add(addr)
            if addr in (0xE288, 0xE28A, 0xE28C, 0xE28E):
                continue
            enc = encode_zh_string(zh_map[e["id"]], char_to_hex)
            entries.append((addr, e["length"], enc, e["id"]))
    res = install_inplace_with_e0_redirects(prg, 6, entries, extra_free)
    res["repacked_indexed_free"] = 0xECF1 - cur
    res["repacked_teams_free"] = 0xE22B - t_cur
    return res


def install_bank7_commentary(prg: bytearray, char_to_hex: dict[str, str], zh_full: Path = ZH_FULL) -> dict[str, int]:
    raw_list = json.loads((RAW_DIR / "bank7_commentary.json").read_text(encoding="utf-8"))
    zh_map = load_zh_map(zh_full / "bank7_commentary.json")
    entries = []
    for e in raw_list:
        enc = encode_zh_string(zh_map[e["id"]], char_to_hex)
        entries.append((e["text_cpu_address"], e["length"], enc, e["id"]))
    extra_pad = find_bank_tail_padding(prg, 7)
    return install_inplace_with_e0_redirects(prg, 7, entries, extra_pad)


def build_full_hk(source_path: Path, lang: str = "zh_hk") -> Path:
    source = verified_rom(source_path)
    zh_old = ZH_OLD if lang == "zh_hk" else ROOT / "text" / "zh_tw"
    zh_full = ZH_FULL if lang == "zh_hk" else ROOT / "text" / "zh_tw_full"
    prefix = "full_hk" if lang == "zh_hk" else "full_tw"
    rom_name = "Captain_Tsubasa_HK_full.nes" if lang == "zh_hk" else "Captain_Tsubasa_TW_full.nes"
    bps_name = "ct1_hk_full.bps" if lang == "zh_hk" else "ct1_tw_full.bps"
    # 1. Ensure unified 12x12 font is built for this edition
    fusion_zip = BUILD / "fusion-pixel-font-12px-monospaced-bdf-v2026.11.10.zip"
    ark_zip = fusion_zip if fusion_zip.exists() else BUILD / "ark-pixel-font-12px-monospaced-bdf-v2026.11.10.zip"
    unifont_gz = BUILD / "unifont-17.0.03.hex.gz"
    codec = build_full_font(ark_zip, unifont_gz, lang=lang, zh_old=zh_old, zh_full=zh_full)
    font_bin = (BUILD / f"{prefix}_font.bin").read_bytes()
    char_to_hex: dict[str, str] = codec["char_to_hex"]

    # 2. Assemble boot loader, unified dynamic engine, and 3-slot SRAM save/load menu
    boot_code = assemble(ROOT / "asm" / "full_hk_boot.asm")
    eng_code = assemble(ROOT / "asm" / "full_hk_engine.asm")
    sram_code = assemble(ROOT / "asm" / "sram_save_menu.asm")
    if 0x6082 + len(boot_code[0x6082]) > 0x60A0:
        raise ValueError("boot trampoline at $6082 overlaps $60A0-$60FF persistent SRAM save slots")
    if 0x6109 + len(boot_code[0x6109]) > 0x6120:
        raise ValueError("boot password snapshot at $6109 overlaps $6120 LZSS")
    if 0xC000 + len(sram_code[0xC000]) > 0xC600:
        raise ValueError(f"Bank 13 SRAM menu code exceeds $C5FF ({len(sram_code[0xC000])} B)")
    if 0xECF1 + len(sram_code[0xECF1]) > 0xED09:
        raise ValueError(f"Bank 6 SRAM save stub exceeds $ED08 ({len(sram_code[0xECF1])} B)")
    if 0xFF3B + len(sram_code[0xFF3B]) > 0xFFC0:
        raise ValueError(f"Bank 5 SRAM load stub exceeds $FFBF ({len(sram_code[0xFF3B])} B)")
    if max((k + len(v) for k, v in eng_code.items() if 0x6260 <= k < 0x7000), default=0) > 0x6D00:
        raise ValueError("engine part 1 exceeds $6CFF")
    if max((k + len(v) for k, v in eng_code.items() if 0x7000 <= k < 0x7100), default=0) > 0x7100:
        raise ValueError("engine part 4 ($7020) exceeds $70FF")
    if max((k + len(v) for k, v in eng_code.items() if 0x7200 <= k < 0x7300), default=0) > 0x7300:
        raise ValueError("engine part 3 ($7200) exceeds $72FF")
    if max((k + len(v) for k, v in eng_code.items() if 0x7400 <= k < 0x8000), default=0) > 0x7800:
        raise ValueError("engine part 2 exceeds $77FF")
    if max((k + len(v) for k, v in eng_code.items() if 0xC200 <= k < 0xD000), default=0) > 0xC800:
        raise ValueError("engine Bank 13 compositor exceeds $C7FF")
    if max((k + len(v) for k, v in eng_code.items() if k >= 0xFC40), default=0) > 0xFFC0:
        raise ValueError("engine Bank 2 HUD section exceeds $FFBF")
    if any(k < 0x6260 for k in eng_code):
        raise ValueError("engine segment overlaps boot loader ($6000-$625F)")

    # 3. Build NES 2.0 header (MMC1, 256 KiB PRG, 128 KiB CHR-RAM, 8 KiB battery-backed SRAM)
    header = bytearray(source[:16])
    header[4:6] = bytes((16, 0))
    header[6] = (header[6] & 0xFD) | 0x02  # bit 1 = battery-backed PRG-RAM present ($6000-$7FFF)
    header[7] = 0x08
    header[10] = 0x70  # high nibble 7 = 64 << 7 = 8 KiB non-volatile battery-backed PRG-RAM (.sav)
    header[11] = 0x0B

    prg = bytearray(source[16:0x20010]) + bytearray(b"\xFF" * 0x20000)
    # Reset entry -> $BFDA boot stub
    prg[:2] = bytes.fromhex("DA BF")
    prg[0x3FDA : 0x3FDA + len(boot_code[0xBFDA])] = boot_code[0xBFDA]
    # Copy reset footers to added banks 8..15
    for bank in range(8, 16):
        prg[bank * BANK_SIZE + 0x3FC0 : (bank + 1) * BANK_SIZE] = source[0x3FD0:0x4010]

    # Place boot copy routine at Bank 8 $C000
    b8 = 8 * BANK_SIZE
    prg[b8 : b8 + len(boot_code[0xC000])] = boot_code[0xC000]
    # Pre-fill WRAM image area in Bank 8 ($C100..$D4FF = 20 pages: $6000-$6CFF, $7300, $7400-$77FF, $7200, $7000)
    prg[b8 + 0x0100 : b8 + 0x1500] = b"\xEA" * 0x1400

    def place_wram(wram_addr: int, data: bytes) -> None:
        if 0x6000 <= wram_addr < 0x6D00:
            off = b8 + 0x0100 + (wram_addr - 0x6000)
        elif 0x7300 <= wram_addr < 0x7800:
            off = b8 + 0x0E00 + (wram_addr - 0x7300)
        elif 0x7200 <= wram_addr < 0x7300:
            off = b8 + 0x1300 + (wram_addr - 0x7200)
        elif 0x7000 <= wram_addr < 0x7100:
            off = b8 + 0x1400 + (wram_addr - 0x7000)
        else:
            raise ValueError(f"unsupported boot-copied WRAM address ${wram_addr:04X}")
        prg[off : off + len(data)] = data

    # Place NIBBLE_LO ($C000), NIBBLE_HI ($C100), direct unrolled compositor ($C200..$C4FF),
    # and GLYPH_LO/HI address tables ($C500..$CAFF) identically in BOTH Bank 14 & Bank 15!
    # Font glyphs start at $CB00: Bank 14 holds 0..703 (12,672 B), Bank 15 holds 704+.
    nibble_lo = bytes(x >> 4 for x in range(256))
    nibble_hi = bytes((x & 0x0F) << 4 for x in range(256))
    glyph_lo = bytearray(768)
    glyph_hi = bytearray(768)
    for idx in range(704):
        gaddr = 0xCB00 + idx * 18
        glyph_lo[idx] = gaddr & 0xFF
        glyph_hi[idx] = (gaddr >> 8) & 0xFF
    comp_code = None
    for addr in (0x6000, 0x6082, 0x6100, 0x6109, 0x6120):
        place_wram(addr, boot_code[addr])
    for addr, code in eng_code.items():
        if 0xC200 <= addr < 0xC500:
            if addr + len(code) > 0xC500:
                raise ValueError(f"Bank 14/15 direct compositor overflow at ${addr:04X} ({len(code)} B)")
            comp_code = (addr - 0xC000, code)
        elif 0xF300 <= addr < 0xF800:
            if addr + len(code) > 0xF800:
                raise ValueError(f"Bank 4 Ending/Credits code overflow at ${addr:04X} ({len(code)} B)")
            b4_off = 4 * BANK_SIZE + (addr - 0xC000)
            if any(prg[b4_off : b4_off + len(code)]):
                raise ValueError(f"Bank 4 code at ${addr:04X} overlaps non-zero bytes")
            prg[b4_off : b4_off + len(code)] = code
        elif 0xFC40 <= addr < 0xFFC0:
            if addr + len(code) > 0xFFC0:
                raise ValueError(f"Bank 2 HUD code overflow at ${addr:04X} ({len(code)} B)")
            b2_off = 2 * BANK_SIZE + (addr - 0xC000)
            if any(prg[b2_off : b2_off + len(code)]):
                raise ValueError(f"Bank 2 HUD code at ${addr:04X} overlaps non-zero bytes")
            prg[b2_off : b2_off + len(code)] = code
        else:
            place_wram(addr, code)
    if comp_code is None:
        raise ValueError("missing Bank 14/15 compositor segment at $C200")
    for b in (14, 15):
        base = b * BANK_SIZE
        prg[base : base + 0x100] = nibble_lo
        prg[base + 0x100 : base + 0x200] = nibble_hi
        prg[base + comp_code[0] : base + comp_code[0] + len(comp_code[1])] = comp_code[1]
        prg[base + 0x0500 : base + 0x0800] = glyph_lo
        prg[base + 0x0800 : base + 0x0B00] = glyph_hi
    place_wram(0x7300, SLOT_TABLE)
    # Place 6-action Pool A1S reuse lookup table at $73D4..$73DF ($27..$29, $30..$32 -> $53/$52/$51/$56/$54/$55)
    place_wram(0x73D4, bytes((0x27, 0x28, 0x29, 0x30, 0x31, 0x32, 0x53, 0x52, 0x51, 0x56, 0x54, 0x55)))
    # Place Opening booth caption ("旁述席" / "播報席") length-prefixed at $73C6..$73CD
    booth_txt = (zh_old / "opening_caption.txt").read_text(encoding="utf-8").strip()
    enc_booth = encode_zh_string(booth_txt, char_to_hex)
    if len(enc_booth) > 7:
        raise ValueError(f"opening booth caption too long: {len(enc_booth)}")
    place_wram(0x73C6, bytes((len(enc_booth),)) + enc_booth)

    # 4. Place unified 12x12 packed 1bpp Chinese font at $CB00 in Bank 14 (0..703) & Bank 15 (704+)
    b14_font = font_bin[: 704 * 18]
    b15_font = font_bin[704 * 18 :]
    if 0x0B00 + len(b14_font) > 0x3FC0 or 0x0B00 + len(b15_font) > 0x3FC0:
        raise ValueError("font exceeds Bank 14/15 capacity")
    prg[14 * BANK_SIZE + 0x0B00 : 14 * BANK_SIZE + 0x0B00 + len(b14_font)] = b14_font
    prg[15 * BANK_SIZE + 0x0B00 : 15 * BANK_SIZE + 0x0B00 + len(b15_font)] = b15_font

    # 4b. Place Bank 13 3-slot Chinese Save/Load Menu ($C000-$C5FF) & constant tables/strings ($C600-$C6FF),
    # plus Bank 5 Load stub ($FF3B-$FFBF). Bank 6 Save stub ($ECF1-$ED08) is placed after install_bank6_all!
    b13 = 13 * BANK_SIZE
    prg[b13 : b13 + len(sram_code[0xC000])] = sram_code[0xC000]
    b13_tbl = bytearray(0x100)
    str_cursor = 0x1A  # right after 13 x 2-byte pointers ($C600..$C619)
    for idx_s, s_text in enumerate(SRAM_MENU_STRINGS):
        enc_s = encode_zh_string(s_text, char_to_hex)
        if str_cursor + 1 + len(enc_s) > 0xE0:
            raise ValueError(f"Bank 13 SRAM menu strings exceed $C6DF at {s_text}")
        ptr_val = 0xC600 + str_cursor
        b13_tbl[idx_s * 2 : idx_s * 2 + 2] = ptr_val.to_bytes(2, "little")
        b13_tbl[str_cursor] = len(enc_s)
        b13_tbl[str_cursor + 1 : str_cursor + 1 + len(enc_s)] = enc_s
        str_cursor += 1 + len(enc_s)
    b13_tbl[0xE0:0xE5] = bytes((0x55, 0x65, 0x75, 0x8D, 0x9D))  # cursor OAM Y (items 0..4)
    b13_tbl[0xE5:0xE8] = bytes((0x21, 0x21, 0x21))              # slot top-row nametable hi
    b13_tbl[0xE8:0xEB] = bytes((0x47, 0x87, 0xC7))              # slot top-row nametable lo (col 7)
    b13_tbl[0xEB:0xEE] = bytes((0xA0, 0xC0, 0xE0))              # slot SRAM base lo ($60A0/$60C0/$60E0)
    b13_tbl[0xEE:0xF2] = b"CT1!"                                 # 4-byte save magic
    b13_tbl[0xF2:0xF6] = bytes((0x0F, 0x10, 0x30, 0x30))        # black bg, grey, pure white text/border
    prg[b13 + 0x0600 : b13 + 0x0700] = b13_tbl

    b5_stub_off = 5 * BANK_SIZE + (0xFF3B - 0xC000)
    if any(prg[b5_stub_off : b5_stub_off + len(sram_code[0xFF3B])]):
        raise ValueError("Bank 5 SRAM load stub at $FF3B overlaps non-zero bytes")
    prg[b5_stub_off : b5_stub_off + len(sram_code[0xFF3B])] = sram_code[0xFF3B]
    b5_miss_off = 5 * BANK_SIZE + (0xFF70 - 0xC000)
    if 0xFF70 + len(sram_code[0xFF70]) > 0xFFC0:
        raise ValueError("Bank 5 hook_b5_miss exceeds $FFBF")
    if any(prg[b5_miss_off : b5_miss_off + len(sram_code[0xFF70])]):
        raise ValueError("Bank 5 hook_b5_miss at $FF70 overlaps non-zero bytes")
    prg[b5_miss_off : b5_miss_off + len(sram_code[0xFF70])] = sram_code[0xFF70]

    # 5. Best-fit pack all 32 original CHR pages via LZSS into Banks 8..13 and Bank 15 tail!
    bank_ends = {
        8: 0x1500,
        9: 0x0000,
        10: 0x0000,
        11: 0x0000,
        12: 0x0000,
        13: 0x0700,
        15: (0x0B00 + len(b15_font) + 15) & ~15,
    }
    compressed_pages = []
    for page in range(32):
        original = source[0x20010 + page * 4096 : 0x21010 + page * 4096]
        compressed = pack_graphics(original)
        if unpack_graphics(compressed) != original:
            raise ValueError(f"CHR page {page} LZSS roundtrip failed")
        compressed_pages.append((page, compressed))

    desc_list: list[tuple[int, int]] = [(0, 0)] * 32
    chr_records = []
    for page, compressed in sorted(compressed_pages, key=lambda x: -len(x[1])):
        candidates = [b for b, end in bank_ends.items() if end + len(compressed) <= 0x3FC0]
        if not candidates:
            raise ValueError(f"CHR page {page} ({len(compressed)} B) exceeds remaining PRG capacity")
        chosen = min(candidates, key=lambda b: 0x3FC0 - bank_ends[b])
        off = bank_ends[chosen]
        bank_ends[chosen] = off + len(compressed)
        cpu_addr = 0xC000 + off
        pos = chosen * BANK_SIZE + off
        prg[pos : pos + len(compressed)] = compressed
        desc_list[page] = (chosen, cpu_addr)
        chr_records.append({"chr_page": page, "bank": chosen, "address": cpu_addr, "size": len(compressed)})
    descriptors = bytearray()
    for chosen, cpu_addr in desc_list:
        descriptors.extend((chosen, cpu_addr & 0xFF, cpu_addr >> 8))
    place_wram(0x6200, bytes(descriptors))

    # 5b. Pack Boot Intro Captions (5 blocks, CHR-31), Title Screen (CHR-31), and Lineup Labels (CHR-0) into spare PRG!
    def pack_extra_blob(blob: bytes, label: str) -> tuple[int, int]:
        candidates = [b for b, end in bank_ends.items() if end + len(blob) <= 0x3FC0]
        if not candidates:
            raise ValueError(f"{label} ({len(blob)} B) exceeds remaining PRG capacity")
        chosen = min(candidates, key=lambda b: 0x3FC0 - bank_ends[b])
        off = bank_ends[chosen]
        bank_ends[chosen] = off + len(blob)
        cpu_addr = 0xC000 + off
        pos = chosen * BANK_SIZE + off
        prg[pos : pos + len(blob)] = blob
        return chosen, cpu_addr

    # Intro Captions and Lineup Labels: 100% uniform 12x12 glyphs! (Original JP Title Screen preserved untouched!)
    intro_entries = json.loads((zh_old / "intro_captions.json").read_text(encoding="utf-8"))
    intro_texts = [e["zh_hk"] for e in intro_entries]
    lineup_texts = [e["zh_hk"] for e in json.loads((zh_old / "lineup_labels.json").read_text(encoding="utf-8"))]
    unified_12_chars = set("".join(intro_texts + lineup_texts))
    unified_12_glyphs = load_unified_12x12_glyphs(unified_12_chars, ark_zip, unifont_gz, lang=lang)

    intro_pkts = intro_packets(source, intro_texts, glyphs=unified_12_glyphs)
    intro_raw = {e["id"]: e for e in extract_intro_captions(source)}
    intro_desc = bytearray()
    for pkt, rep in intro_pkts:
        b, addr = pack_extra_blob(pkt, f"intro_block_{rep['block_id']}")
        intro_desc.extend((b, addr & 0xFF, addr >> 8))
        for line in rep["lines"]:
            raw = intro_raw[line["id"]]
            prg_off = raw["file_offset"] - HEADER_SIZE
            length = raw["length"]
            prg[prg_off : prg_off + length] = bytes(range(line["code_start"], line["code_start"] + length))
    place_wram(0x73B4, bytes(intro_desc))

    # Original JP Title Screen (100% untouched logo/menu) + 8x8 1988-style version credit at bottom-right ($2337)!
    fusion_8_zip = BUILD / "fusion-pixel-font-8px-monospaced-bdf-v2026.11.10.zip"
    if not fusion_8_zip.exists():
        raise FileNotFoundError(f"Missing 8px Fusion Pixel BDF zip: {fusion_8_zip}")
    title_pkt, title_meta = title_credit_packet(
        source, TITLE_VERSION_CREDITS[lang], fusion_8_zip, bdf_variant=lang
    )
    tb, taddr = pack_extra_blob(title_pkt, "title_credit_packet")
    place_wram(0x73C3, bytes((tb, taddr & 0xFF, taddr >> 8)))
    # Bank 1 file offset 0x5536 = Bank 1 CPU $D526 (Prefab 7 caption-clear + bottom-right credit record!)
    patch_bytes(prg, 1, 0xD526, "96 D6", "00 6E", "Title caption-clear + credit prefab pointer")

    # Lineup Prefab Labels (球員 / 正選陣容 / 後備 / 換人 / 重設 / 完成) outside Pool C-Static (0..79)!
    lu_trans, lu_orig = squad_names(source)
    lu_used = set(SLOT_TABLE[:80])
    lu_pkt, lu_meta, lu_starter_q = lineup_packet(
        source, lu_used, lu_orig, lu_trans, glyphs=unified_12_glyphs, labels_path=zh_old / "lineup_labels.json"
    )
    lb, laddr = pack_extra_blob(lu_pkt, "lineup_labels")
    place_wram(0x73CE, bytes((lb, laddr & 0xFF, laddr >> 8)))
    prg[0x5024 : 0x5024 + len(lu_starter_q)] = lu_starter_q

    # 6. Install ALL translated Chinese text across Banks 0, 2, 4, 5, 6, 7!
    stats = {
        "bank0": install_bank0_names(prg, char_to_hex, zh_full=zh_full),
        "bank2": install_bank2_match(prg, char_to_hex, zh_old=zh_old, zh_full=zh_full),
        "bank4": install_bank4_ending_and_credits(prg, char_to_hex, zh_full=zh_full),
        "bank5": install_bank5_dialogue(prg, char_to_hex, zh_full=zh_full),
        "bank6": install_bank6_all(prg, char_to_hex, zh_old=zh_old, zh_full=zh_full),
        "bank7": install_bank7_commentary(prg, char_to_hex, zh_full=zh_full),
    }
    # Place Bank 6 Save Menu hook stub in reserved $ECF1-$ED08 slack!
    b6_stub_off = 6 * BANK_SIZE + (0xECF1 - 0xC000)
    prg[b6_stub_off : b6_stub_off + len(sram_code[0xECF1])] = sram_code[0xECF1]

    # 6b. Pack pre-rendered 13-team Match scoreboard table + 4-col bitmaps into spare PRG!
    # Built AFTER install_bank0_names so Bank 0 $BC8B team pointers are finalized.
    fusion_10_zip = BUILD / "fusion-pixel-font-10px-monospaced-bdf-v2026.11.10.zip"
    if not fusion_10_zip.exists():
        raise FileNotFoundError(f"Missing 10px Fusion Pixel BDF zip: {fusion_10_zip}")
    sb_teams = render_scoreboard_special_teams(
        fusion_10_zip, ark_zip, lang=lang, name_catalog_path=zh_full / "name_catalog.json"
    )
    sb_tbl_len = len(sb_teams) * 4 + 2
    sb_total_len = sb_tbl_len + len(sb_teams) * 64
    sb_candidates = [b for b, end in bank_ends.items() if end + sb_total_len <= 0x3FC0]
    if not sb_candidates:
        raise ValueError(f"scoreboard_13 ({sb_total_len} B) exceeds remaining PRG capacity")
    sb_bank = min(sb_candidates, key=lambda b: 0x3FC0 - bank_ends[b])
    sb_off = bank_ends[sb_bank]
    bank_ends[sb_bank] = sb_off + sb_total_len
    sb_cpu_addr = 0xC000 + sb_off
    sb_tbl = bytearray()
    sb_bmps = bytearray()
    for idx_sb, (tid, bmp64) in enumerate(sb_teams):
        tptr = int.from_bytes(prg[0x3C8B + tid * 2 : 0x3C8D + tid * 2], "little")
        daddr = sb_cpu_addr + sb_tbl_len + idx_sb * 64
        # Entry format: [ptr_hi, ptr_lo, data_lo, data_hi] so ptr_hi == 0x00 terminates scan cleanly!
        sb_tbl.extend((tptr >> 8, tptr & 0xFF, daddr & 0xFF, daddr >> 8))
        sb_bmps.extend(bmp64)
    sb_tbl.extend((0x00, 0x00))
    sb_blob = bytes(sb_tbl + sb_bmps)
    assert len(sb_blob) == sb_total_len
    prg[sb_bank * BANK_SIZE + sb_off : sb_bank * BANK_SIZE + sb_off + sb_total_len] = sb_blob
    place_wram(0x73D1, bytes((sb_bank, sb_cpu_addr & 0xFF, sb_cpu_addr >> 8)))

    # 7. Install ALL verified 6502 hooks!
    hooks = [
        (0, 0x80F7, "20 2F 81", "20 60 62", "NMI CHR-RAM uploader"),
        (0, 0x812A, "AD 02 20 68 40", "4C C9 62 EA EA", "NMI exit $6FE1 arming past sl=-1"),
        (0, 0x8314, "A9 00 8D 00 03", "4C C0 62 EA EA", "Bank 0 wait-for-NMI Match Sprite-0 guard"),
        (0, 0x838F, "20 FF 82", "4C 66 62", "Screen clear pool reset"),
        (0, 0x83FD, "A6 93 D0 16", "4C C6 62 EA", "Bank 0 MMC1 exit CHR1/CHR0 recovery"),
        (0, 0x8800, "2C 02 20", "4C BD 62", "Bank 0 match Sprite-0 split guard"),
        (0, 0xA41A, "20 9A AD", "4C 78 62", "Bank 0 match dynamic name"),
        (0, 0xAD86, "A0 3A 18 69 3F C9 48 90 04 E9 0A A0 3F", "A0 01 18 69 03 C9 0C 90 04 E9 0A A0 03", "Bank 0 unnamed opponent jersey digits"),
        (0, 0xB6C3, "A9 00 85 02", "4C 81 62 EA", "Bank 7 commentary line loop"),
        (0, 0x8080, "4C 34 B9", "4C 84 62", "Bank 7 commentary control char"),
        (1, 0xC122, "20 05 80", "20 AB 62", "Bank 1 title logo and menus"),
        (1, 0xC3E3, "A2 00 86 21", "20 A5 62 EA", "Bank 1 boot intro CHR-31 loader"),
        (1, 0xC421, "20 29 80", "20 A8 62", "Bank 1 boot intro glyph lookup"),
        (1, 0xC698, "12 67 20 D1 C8 33 53 3E 99 A5 91 6E 52 29 4C 53 38 2D 35 30 27 01 4E 20 58 03 54 20 58 00 58 04 AA 20 83 A8 6E 8B 01 1B 21 58 09 34 21 D1 C8 33 53 3E 99 A5 91 6E",
         "12 67 20 00 00 00 00 D1 C8 00 C8 C7 C1 C8 C3 CA CB 00 00 00 00 01 4E 20 00 03 54 20 00 00 00 04 AA 20 C8 C7 C1 C8 01 1B 21 00 09 34 21 D1 C8 00 C8 C7 C1 C8 C3 CA",
         "Bank 1 PK Kicker Select headings (protected bold ASCII PK KICKERS / KICK / PK KICKER)"),
        (1, 0xC9B9, "20 56 80", "4C 72 62", "Bank 1 roster & PK names"),
        (1, 0xCCA0, "20 C0 CC", "20 AE 62", "Bank 1 lineup prefab labels"),
        (1, 0xCCC6, "C6 CF", "00 6E", "Bank 1 lineup prefab queue pointer"),
        (1, 0xCE02, "A4 67 B1 65", "4C 75 62 EA", "Bank 1 lineup names"),
        (2, 0xC68B, "20 5A C6", "20 7E 62", "Bank 2 literal prompts"),
        (2, 0xC88F, "20 26 C9", "20 B4 62", "Bank 2 scoreboard team name + alignment"),
        (2, 0xC893, "B0 01 E8", "EA EA EA", "Bank 2 scoreboard uniform +4 advance"),
        (2, 0xC8B9, "4C 26 C9", "4C BA 62", "Bank 2 sidebar stat labels (isolated Pool A1S)"),
        (2, 0xC90D, "4C 26 C9", "4C B7 62", "Bank 2 sidebar player name (isolated Pool A1P)"),
        (2, 0xC926, "A4 67 B1 65", "4C 7B 62 EA", "Bank 2 middle box names/pass/18 shots (Pool A2M)"),
        (4, 0xC7AC, "A4 AD B1 AB", "4C 9F 62 EA", "Bank 4 ending typewriter"),
        (4, 0xC7E9, "A0 00 B1 AB 29 1F", "AD 17 6D EA EA EA", "Bank 4 ending line-end col count"),
        (4, 0xF907, "A4 01 E6 01", "4C A2 62 EA", "Bank 4 credits row renderer"),
        (5, 0xC206, "09 80", "EA EA", "Bank 5 commentary name bit7 guard"),
        (5, 0xC21F, "69 3E", "69 02", "Bank 5 commentary dynamic digit base"),
        (5, 0xDDE7, "20 EE D6", "4C 3B FF", "Bank 5 3-slot Chinese Load Menu hook"),
        (5, 0xE567, "B1 00 8D 3A 03", "4C 87 62 EA EA", "Bank 5 cutscene & adventure dialogue"),
        (5, 0xE5B2, "20 2F 80", "20 B1 62", "Bank 5 opening booth caption"),
        (5, 0xE455, "A6 A6 E0 13", "4C 8A 62 EA", "Bank 5 miss-kick line"),
        (5, 0xE0AC, "20 29 80", "20 8D 62", "Bank 5 password keyboard CHR0 restore"),
        (5, 0xE4B5, "20 29 80", "20 90 62", "Bank 5 password display CHR0 restore"),
        (6, 0xC5B6, "E6 E2 A9 07", "4C F1 EC EA", "Bank 6 3-slot Chinese Save Menu hook"),
        (6, 0xC72C, "A9 00 85 07", "20 09 61 EA", "Bank 6 24B password snapshot to $73E0-$73F7"),
        (6, 0xDCA5, "7E", "7D", "Bank 6 Halftime/Sanae Sprite-0 Y=$7D (fixes 1988 top-left corner glitch)"),
        (6, 0xD51F, "20 99 D6", "4C 93 62", "Bank 6 typewriter dialogue"),
        (6, 0xD6A7, "20 99 D6", "4C 96 62", "Bank 6 $F9 newline alignment"),
        (6, 0xD690, "A2 00 86 D5", "4C 99 62 EA", "Bank 6 string init"),
        (6, 0xDA2C, "20 99 D6", "4C 9C 62", "Bank 6 2-pass queued writer"),
        (6, 0xDB90, "2C 02 20", "4C C3 62", "Bank 6 Sprite-0 split guard (zero NMI suppression)"),
    ]
    for h_bank, h_addr, h_exp, h_rep, h_label in hooks:
        patch_bytes(prg, h_bank, h_addr, h_exp, h_rep, h_label)

    # 8. Output ROM & BPS patch (NEVER touching original ROM or 0053!)
    target = bytes(header + prg)
    if len(target) != 0x40010:
        raise ValueError(f"unexpected ROM size: {len(target)}")
    out_rom = BUILD / rom_name
    out_bps = BUILD / bps_name
    out_rom.write_bytes(target)
    desc = (
        "Captain Tsubasa (Japan) Hong Kong Traditional Chinese full localization (de9)."
        if lang == "zh_hk"
        else "Captain Tsubasa (Japan) Taiwan Traditional Chinese full localization (de9)."
    )
    patch = create_patch(source, target, desc)
    if apply_patch(source, patch) != target:
        raise ValueError("BPS roundtrip verification failed")
    out_bps.write_bytes(patch)

    # Verify original ROM untouched
    if verified_rom(source_path) != source:
        raise ValueError("source ROM changed during build!")

    report = {
        "lang": lang,
        "title_credit": title_meta["credit_text"],
        "target_rom": str(out_rom),
        "target_sha256": hashlib.sha256(target).hexdigest(),
        "bps_path": str(out_bps),
        "bps_bytes": len(patch),
        "bps_sha256": hashlib.sha256(patch).hexdigest(),
        "glyph_count": codec["glyph_count"],
        "font_bytes": len(font_bin),
        "compressed_chr_bytes": sum(r["size"] for r in chr_records),
        "added_prg_free_bytes": sum(0x3FC0 - end for end in bank_ends.values()),
        "added_prg_free_by_bank": {str(b): 0x3FC0 - end for b, end in sorted(bank_ends.items())},
        "engine_bytes": sum(len(v) for v in eng_code.values()),
        "scoreboard_13": {"bank": sb_bank, "address": sb_cpu_addr, "bytes": sb_total_len, "teams": len(sb_teams)},
        "text_stats": stats,
    }
    (BUILD / f"{prefix}_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return out_rom


def default_source_rom() -> Path:
    for p in (ROOT / "Captain Tsubasa (Japan).nes", ROOT / "rom" / "original" / "Captain Tsubasa (Japan).nes"):
        if p.exists():
            return p
    return ROOT / "rom" / "original" / "Captain Tsubasa (Japan).nes"


def main() -> None:
    parser = argparse.ArgumentParser(description="Build full Hong Kong / Taiwan Traditional Chinese Captain Tsubasa NES ROM.")
    parser.add_argument("rom", type=Path, nargs="?", default=default_source_rom())
    parser.add_argument("--lang", choices=("zh_hk", "zh_tw", "both"), default="zh_hk")
    args = parser.parse_args()
    langs = ("zh_hk", "zh_tw") if args.lang == "both" else (args.lang,)
    for lg in langs:
        build_full_hk(args.rom, lang=lg)


if __name__ == "__main__":
    main()
