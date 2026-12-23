import json
import re
from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import importlib.util

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "text" / "raw"
ZH_OLD = ROOT / "text" / "zh_hk"
ZH_FULL = ROOT / "text" / "zh_hk_full"
BUILD = ROOT / "build"

CTRL_RE = re.compile(r"\[CTRL:([0-9A-F]{2})(?::([0-9A-F]+))?\]")
KANA_RE = re.compile(r"[\u3040-\u30FF]")

# Load ark_glyphs & unifont_glyphs from 03_build_font.py
spec = importlib.util.spec_from_file_location("build_font_mod", ROOT / "scripts" / "03_build_font.py")
bf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bf)


def strip_controls(s: str) -> str:
    return CTRL_RE.sub("", s)


def extract_controls(s: str) -> list[str]:
    return [m.group(0) for m in CTRL_RE.finditer(s)]


def main() -> None:
    # Pair every raw catalog with its zh_hk source
    catalog_pairs = [
        ("name_catalog", RAW_DIR / "name_catalog.json", ZH_FULL / "name_catalog.json", False),
        ("match_shots", RAW_DIR / "match_shots.json", ZH_FULL / "match_shots.json", True),
        ("bank5_misc", RAW_DIR / "bank5_misc.json", ZH_FULL / "bank5_misc.json", False),
        ("bank4_credits", RAW_DIR / "bank4_credits.json", ZH_FULL / "bank4_credits.json", False),
        ("bank4_ending", RAW_DIR / "bank4_ending.json", ZH_FULL / "bank4_ending.json", True),
        ("bank5_dialogue", RAW_DIR / "bank5_dialogue.json", ZH_FULL / "bank5_dialogue.json", True),
        ("bank6_extra", RAW_DIR / "bank6_extra.json", ZH_FULL / "bank6_extra.json", True),
        ("bank7_commentary", RAW_DIR / "bank7_commentary.json", ZH_FULL / "bank7_commentary.json", True),
        ("indexed_messages", RAW_DIR / "indexed_messages.json", ZH_OLD / "indexed_messages.json", True),
        ("intro_captions", RAW_DIR / "intro_captions.json", ZH_OLD / "intro_captions.json", True),
        ("meeting_dialogue", RAW_DIR / "meeting_dialogue.json", ZH_OLD / "meeting_dialogue.json", True),
        ("meeting_menu", RAW_DIR / "meeting_menu.json", ZH_OLD / "meeting_menu.json", True),
        ("opening_dialogue", RAW_DIR / "opening_dialogue.json", ZH_OLD / "opening_dialogue.json", True),
    ]

    errors: list[str] = []
    char_freq: Counter[str] = Counter()
    bank_raw_bytes: Counter[int] = Counter()
    bank_zh_chars: Counter[int] = Counter()
    bank_zh_controls: Counter[int] = Counter()
    catalog_stats = []

    for name, raw_path, zh_path, strict_controls in catalog_pairs:
        raw_list = json.loads(raw_path.read_text(encoding="utf-8"))
        zh_list = json.loads(zh_path.read_text(encoding="utf-8"))
        raw_by_id = {e["id"]: e for e in raw_list}
        zh_by_id = {e["id"]: e for e in zh_list}

        missing_ids = sorted(set(raw_by_id) - set(zh_by_id))
        extra_ids = sorted(set(zh_by_id) - set(raw_by_id))
        if missing_ids:
            errors.append(f"{name}: missing IDs: {missing_ids[:5]} ({len(missing_ids)})")
        if extra_ids:
            errors.append(f"{name}: extra IDs: {extra_ids[:5]} ({len(extra_ids)})")

        max_vis_len = 0
        max_vis_sample = ""
        cat_chars = 0
        for eid, r in raw_by_id.items():
            if eid not in zh_by_id:
                continue
            z = zh_by_id[eid]["zh_hk"]
            if not isinstance(z, str):
                errors.append(f"{name}/{eid}: zh_hk not string")
                continue
            vis = strip_controls(z)
            if KANA_RE.search(vis):
                errors.append(f"{name}/{eid}: Japanese kana remains: {vis}")
            if strict_controls:
                rc = extract_controls(r["raw_jp"])
                zc = extract_controls(z)
                if rc != zc:
                    errors.append(f"{name}/{eid}: controls mismatch raw={rc} zh={zc}")
            for ch in vis:
                char_freq[ch] += 1
            cat_chars += len(vis)
            b = r.get("bank", -1)
            bank_raw_bytes[b] += r.get("length", r.get("max_bytes", 0))
            bank_zh_chars[b] += len(vis)
            bank_zh_controls[b] += len(extract_controls(z))
            if len(vis) > max_vis_len:
                max_vis_len = len(vis)
                max_vis_sample = f"{eid}: {vis}"
        catalog_stats.append((name, len(raw_list), cat_chars, max_vis_len, max_vis_sample))

    # Also include extra zh_hk UI files (title, lineup_labels, match_labels, match_prompts, opening_caption, etc.)
    for extra_json in ("title.json", "lineup_labels.json", "match_labels.json", "match_prompts.json", "opponent_teams.json"):
        for entry in json.loads((ZH_OLD / extra_json).read_text(encoding="utf-8")):
            for ch in strip_controls(entry["zh_hk"]):
                char_freq[ch] += 1
    for extra_txt in ("match_menu.txt", "opening_caption.txt", "story_team.txt"):
        for ch in (ZH_OLD / extra_txt).read_text(encoding="utf-8").replace("\n", "").replace("\r", ""):
            char_freq[ch] += 1

    print("=== VALIDATION ERRORS ===")
    print(f"Total errors: {len(errors)}")
    for err in errors[:30]:
        print("  ERROR:", err)

    print("\n=== CATALOG STATS ===")
    for name, cnt, chars, mx, sample in catalog_stats:
        print(f"  {name:<18}: {cnt:3d} entries, {chars:5d} vis chars, max_len={mx:2d} ({sample[:40]})")

    # Font glyph check
    ark_zip = BUILD / "ark-pixel-font-12px-monospaced-bdf-v2026.11.10.zip"
    unifont_gz = BUILD / "unifont-17.0.03.hex.gz"
    all_chars = set(char_freq.keys())
    hk = bf.ark_glyphs(ark_zip, all_chars)
    fb = bf.unifont_glyphs(unifont_gz, all_chars - hk.keys())
    missing = all_chars - (hk.keys() | fb.keys())
    cjk_chars = {c for c in all_chars if ord(c) >= 0x2E80}
    ascii_punct = all_chars - cjk_chars

    print("\n=== FULL-GAME GLYPH & FONT BUDGET ===")
    print(f"Total visible character occurrences: {sum(char_freq.values())}")
    print(f"Total UNIQUE characters:             {len(all_chars)} (CJK/wide: {len(cjk_chars)}, ASCII/other: {len(ascii_punct)})")
    print(f"  Ark Pixel 12px zh-HK:              {len(hk)}")
    print(f"  GNU Unifont fallback:              {len(fb)}")
    print(f"  Missing glyphs:                    {len(missing)} {sorted(missing)}")
    if fb:
        print("  Unifont fallback chars:", "".join(sorted(fb.keys())))

    # Calculate 1bpp font sizes:
    # 12x12 packed 1bpp = 18 bytes/glyph (12 rows * 12 bits = 144 bits = 18 bytes)
    # 12x12 simple 2-byte/row 1bpp = 24 bytes/glyph (12 rows * 2 bytes)
    # 16x12 (full 16px tall, 12px wide) = 24 bytes/glyph
    n = len(all_chars)
    print(f"\n=== FONT STORAGE ESTIMATES ({n} unique glyphs) ===")
    print(f"  12x12 packed 1bpp (18 B/glyph):    {n * 18:,} bytes")
    print(f"  12x12 byte-aligned (24 B/glyph):   {n * 24:,} bytes")
    print(f"  16x16 1bpp (32 B/glyph):           {n * 32:,} bytes")

    # Calculate encoded text size (top 128 chars = 1 byte, rest = 2 bytes)
    top128 = {c for c, _ in char_freq.most_common(128)}
    top128_hits = sum(cnt for c, cnt in char_freq.items() if c in top128)
    rest_hits = sum(cnt for c, cnt in char_freq.items() if c not in top128)
    est_text_bytes = top128_hits * 1 + rest_hits * 2 + sum(bank_zh_controls.values()) * 2
    print(f"\n=== FULL-GAME TEXT ENCODING ESTIMATE (1B top-128 / 2B rest) ===")
    print(f"  Top-128 coverage: {top128_hits}/{sum(char_freq.values())} ({100*top128_hits/sum(char_freq.values()):.1f}%)")
    print(f"  Estimated ALL game Chinese text:   {est_text_bytes:,} bytes (vs {sum(bank_raw_bytes.values()):,} raw JP bytes)")
    print("\n  Per-bank raw JP bytes vs est ZH bytes:")
    for b in sorted(bank_raw_bytes):
        # approx 1.55 B/char + controls
        est_b = int(bank_zh_chars[b] * (est_text_bytes / max(1, sum(char_freq.values())))) + bank_zh_controls[b] * 2
        print(f"    Bank {b}: JP={bank_raw_bytes[b]:4d} B, ZH chars={bank_zh_chars[b]:4d}, est ZH={est_b:4d} B (diff={est_b - bank_raw_bytes[b]:+d} B)")


if __name__ == "__main__":
    main()
