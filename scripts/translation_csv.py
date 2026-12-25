#!/usr/bin/env python3
"""Export and re-import ALL Captain Tsubasa (FC) HK localization strings as a single UTF-8-BOM CSV.

Usage:
  Export all strings (JP raw + current zh_hk + control tags + length hints):
    python scripts/translation_csv.py export [output.csv]

  Re-import an edited CSV back into text/zh_hk_full/*.json & text/zh_hk/*.json
  (validating that all [CTRL:...] tags are preserved):
    python scripts/translation_csv.py import [input.csv]
"""
from __future__ import annotations

import argparse
import csv
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "text" / "raw"
ZH_OLD = ROOT / "text" / "zh_hk"
ZH_FULL = ROOT / "text" / "zh_hk_full"
DEFAULT_CSV = ROOT / "text" / "ct1_all_translations_hk_tw.csv"

CTRL_RE = re.compile(r"\[CTRL:[0-9A-F]{2}(?::[0-9A-F]+)?\]")

TITLE_JP = {
    "title_logo": "キャプテン翼",
    "title_kickoff": "キックオフ",
    "title_continue": "コンティニュー",
}
LINEUP_JP = {
    "lineup_player": "せんしゅ",
    "lineup_starters": "スターティングメンバー",
    "lineup_bench": "ひかえ",
    "lineup_change": "チェンジ",
    "lineup_reset": "リセット",
    "lineup_finish": "おわり",
}

# Ordered list of (category, rel_zh_path, raw_json_name_or_None)
SOURCES: list[tuple[str, str, str | None]] = [
    ("標題畫面", "text/zh_hk/title.json", None),
    ("開機字幕 (Intro)", "text/zh_hk/intro_captions.json", "intro_captions.json"),
    ("開場旁白 (Opening)", "text/zh_hk/opening_dialogue.json", "opening_dialogue.json"),
    ("開場旁述席招牌", "text/zh_hk/opening_caption.txt", None),
    ("正選陣容標籤", "text/zh_hk/lineup_labels.json", None),
    ("人名/球隊/系統標籤", "text/zh_hk_full/name_catalog.json", "name_catalog.json"),
    ("18招必殺射球", "text/zh_hk_full/match_shots.json", "match_shots.json"),
    ("比賽提示", "text/zh_hk/match_prompts.json", "match_prompts.json"),
    ("會議開頭語", "text/zh_hk/meeting_dialogue.json", "meeting_dialogue.json"),
    ("會議選單", "text/zh_hk/meeting_menu.json", "meeting_menu.json"),
    ("戰前情報/劇情 (Bank 6 indexed)", "text/zh_hk/indexed_messages.json", "indexed_messages.json"),
    ("賽事表/中場/對決/情報 (Bank 6 extra)", "text/zh_hk_full/bank6_extra.json", "bank6_extra.json"),
    ("比賽旁述 (Bank 7)", "text/zh_hk_full/bank7_commentary.json", "bank7_commentary.json"),
    ("劇情/巴黎冒險對話 (Bank 5)", "text/zh_hk_full/bank5_dialogue.json", "bank5_dialogue.json"),
    ("比賽/PK雜項 (Bank 5 misc)", "text/zh_hk_full/bank5_misc.json", "bank5_misc.json"),
    ("結局劇情 (Bank 4 ending)", "text/zh_hk_full/bank4_ending.json", "bank4_ending.json"),
    ("製作人員名單 (Bank 4 credits)", "text/zh_hk_full/bank4_credits.json", "bank4_credits.json"),
]

FIELDNAMES = [
    "row_num",
    "source_file",
    "id",
    "category",
    "raw_jp",
    "zh_hk",
    "zh_tw",
    "required_controls",
    "max_chars_hint",
    "notes",
]


def load_raw_lookup(raw_name: str | None) -> tuple[dict[str, dict], dict[int, list[str]]]:
    if not raw_name:
        return {}, {}
    entries = json.loads((RAW_DIR / raw_name).read_text(encoding="utf-8"))
    by_id: dict[str, dict] = {}
    by_addr: dict[int, list[str]] = {}
    for e in entries:
        by_id[e["id"]] = e
        addr = e.get("text_cpu_address")
        if isinstance(addr, int):
            by_addr.setdefault(addr, []).append(e["id"])
    return by_id, by_addr


def hint_and_note(source_file: str, eid: str, raw_entry: dict | None, zh: str, shared_ids: list[str]) -> tuple[str, str]:
    hints: list[str] = []
    notes: list[str] = []

    if source_file == "text/zh_hk_full/name_catalog.json":
        nid = raw_entry.get("name_id", 0) if raw_entry else 0
        if 0x01 <= nid <= 0x26 or 0x5D <= nid <= 0x6C:
            hints.append("建議 2-3 字 (最多 4 字)")
            notes.append("香港角色譯名 (參考 ct1_fc_glossary_hk.csv)")
        elif 0x3A <= nid <= 0x4F:
            hints.append("球隊名 2-4 字")
            if nid == 0x48:
                notes.append("此處保留全名「馬來西亞」，比賽記分牌已自動簡稱「大馬」")
            else:
                notes.append("3字球隊記分牌會自動以 10px 完整顯示")
        elif 0x50 <= nid <= 0x56:
            hints.append("2 字能力名＋保留尾隨空格")
            notes.append("右側能力欄固定寬度，請保留尾隨空白")
        else:
            hints.append("短詞 1-5 字")
    elif source_file == "text/zh_hk_full/match_shots.json":
        hints.append("必殺技 2-5 字")
    elif source_file == "text/zh_hk/match_prompts.json":
        hints.append("限 2-3 字 (勿加問號)")
        notes.append("系統會自動喺尾段補「？」，請勿重複加問號")
    elif source_file == "text/zh_hk/intro_captions.json":
        hints.append("每行約 7-11 字")
    elif source_file == "text/zh_hk/title.json":
        hints.append("保留原裝日版標題 (不覆蓋)")
        notes.append("標題畫面保留原版日文，右下角自動顯示 de9港式漢化2026 / de9繁中漢化2026")
    elif source_file == "text/zh_hk/lineup_labels.json":
        hints.append("標籤 2-4 字")
    elif source_file == "text/zh_hk/opening_caption.txt":
        hints.append("限 3 字 (招牌寬度)")
    elif source_file == "text/zh_hk_full/bank4_ending.json":
        hints.append("每行 <= 15 中文字 (<= 31 bytes)")
    elif source_file == "text/zh_hk_full/bank4_credits.json":
        hints.append("簡短人名/職稱")
    elif source_file == "text/zh_hk_full/bank5_misc.json" and eid == "miss_kick":
        hints.append("<= 10 中文字 (限 18 bytes)")
    elif source_file in ("text/zh_hk_full/bank5_dialogue.json", "text/zh_hk_full/bank6_extra.json", "text/zh_hk/indexed_messages.json"):
        hints.append("保持相近篇幅，勿刪除 [CTRL:...]")
    elif source_file == "text/zh_hk_full/bank7_commentary.json":
        hints.append("短句旁述，勿刪除 [CTRL:...]")

    if len(shared_ids) > 1:
        others = [x for x in shared_ids if x != eid]
        notes.append(f"與 {', '.join(others[:4])} 共用原版字串位址，請保持譯文一致")

    if raw_entry and raw_entry.get("glossary_status"):
        notes.append(f"glossary={raw_entry['glossary_status']}")

    if not zh.strip():
        notes.append("原版排版空格/清行用，請保留原有空白勿改空")

    return "; ".join(hints), "; ".join(notes)


def export_csv(out_path: Path) -> None:
    rows: list[dict[str, str]] = []
    row_num = 0

    for category, rel_zh, raw_name in SOURCES:
        zh_path = ROOT / rel_zh
        tw_rel = rel_zh.replace("text/zh_hk_full/", "text/zh_tw_full/").replace("text/zh_hk/", "text/zh_tw/")
        tw_path = ROOT / tw_rel
        raw_by_id, raw_by_addr = load_raw_lookup(raw_name)

        if rel_zh == "text/zh_hk/opening_caption.txt":
            row_num += 1
            zh_txt = zh_path.read_text(encoding="utf-8").strip()
            tw_txt = tw_path.read_text(encoding="utf-8").strip() if tw_path.exists() else ""
            rows.append({
                "row_num": str(row_num),
                "source_file": rel_zh,
                "id": "opening_booth_caption",
                "category": category,
                "raw_jp": "ほうそうせき",
                "zh_hk": zh_txt,
                "zh_tw": tw_txt,
                "required_controls": "",
                "max_chars_hint": "限 3 字 (招牌寬度)",
                "notes": "開場旁述席頂部招牌",
            })
            continue

        entries = json.loads(zh_path.read_text(encoding="utf-8"))
        tw_entries = json.loads(tw_path.read_text(encoding="utf-8")) if tw_path.exists() else None

        if rel_zh == "text/zh_hk/match_prompts.json":
            # Map by descriptor_ids -> raw entries
            raw_list = json.loads((RAW_DIR / "match_prompts.json").read_text(encoding="utf-8"))
            raw_by_desc = {r["descriptor_cpu_address"]: r for r in raw_list}
            for idx, e in enumerate(entries):
                row_num += 1
                desc0 = e["descriptor_ids"][0]
                re_item = raw_by_desc.get(desc0)
                raw_jp = re_item["raw_jp"] if re_item else ""
                eid = f"match_prompt_{idx}"
                h, n = hint_and_note(rel_zh, eid, re_item, e["zh_hk"], [])
                tw_val = tw_entries[idx]["zh_hk"] if (tw_entries and idx < len(tw_entries)) else ""
                rows.append({
                    "row_num": str(row_num),
                    "source_file": rel_zh,
                    "id": eid,
                    "category": category,
                    "raw_jp": raw_jp,
                    "zh_hk": e["zh_hk"],
                    "zh_tw": tw_val,
                    "required_controls": "",
                    "max_chars_hint": h,
                    "notes": n,
                })
            continue

        tw_by_id = {te["id"]: te["zh_hk"] for te in tw_entries} if tw_entries else {}

        for e in entries:
            row_num += 1
            eid = e["id"]
            zh = e["zh_hk"]
            tw = tw_by_id.get(eid, zh if not zh.strip() else "")
            re_item = raw_by_id.get(eid)
            if rel_zh == "text/zh_hk/title.json":
                raw_jp = TITLE_JP.get(eid, "")
            elif rel_zh == "text/zh_hk/lineup_labels.json":
                raw_jp = LINEUP_JP.get(eid, "")
            else:
                raw_jp = (re_item or {}).get("raw_jp", e.get("raw_jp", ""))
            shared = raw_by_addr.get(re_item["text_cpu_address"], []) if re_item and "text_cpu_address" in re_item else []
            ctrls = CTRL_RE.findall(zh)
            h, n = hint_and_note(rel_zh, eid, re_item, zh, shared)
            rows.append({
                "row_num": str(row_num),
                "source_file": rel_zh,
                "id": eid,
                "category": category,
                "raw_jp": raw_jp,
                "zh_hk": zh,
                "zh_tw": tw,
                "required_controls": " ".join(ctrls),
                "max_chars_hint": h,
                "notes": n,
            })

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES)
        writer.writeheader()
        writer.writerows(rows)

    print(f"Exported {len(rows)} rows to {out_path}")


def import_csv(in_path: Path, lang: str = "both") -> None:
    with in_path.open("r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))

    langs = ["zh_hk", "zh_tw"] if lang == "both" else [lang]
    errors: list[str] = []
    for lg in langs:
        for r in rows:
            sf = r["source_file"].strip()
            if sf == "text/zh_hk/title.json":
                continue  # Original JP title screen preserved; skip empty zh_tw check on title.json
            eid = r["id"].strip()
            val = r.get(lg, "")
            req = r.get("required_controls", "").strip()
            req_list = req.split() if req else []
            got_list = CTRL_RE.findall(val)
            if req_list != got_list:
                errors.append(f"[{lg}] {sf}:{eid} controls mismatch: expected {req_list}, got {got_list}")
            if not val:
                errors.append(f"[{lg}] {sf}:{eid} has empty {lg}")

    if errors:
        print(f"ABORTED: {len(errors)} validation errors:")
        for err in errors[:30]:
            print("  -", err)
        raise SystemExit(1)

    for lg in langs:
        by_file: dict[str, dict[str, str]] = {}
        for r in rows:
            sf = r["source_file"].strip()
            if sf == "text/zh_hk/title.json":
                continue
            by_file.setdefault(sf, {})[r["id"].strip()] = r[lg]

        updated = 0
        for sf, mapping in by_file.items():
            src_path = ROOT / sf
            dst_sf = sf if lg == "zh_hk" else sf.replace("text/zh_hk_full/", "text/zh_tw_full/").replace("text/zh_hk/", "text/zh_tw/")
            dst_path = ROOT / dst_sf
            dst_path.parent.mkdir(parents=True, exist_ok=True)

            if sf == "text/zh_hk/opening_caption.txt":
                new_val = mapping["opening_booth_caption"].strip()
                old_val = dst_path.read_text(encoding="utf-8").strip() if dst_path.exists() else None
                if old_val != new_val:
                    dst_path.write_text(new_val + "\n", encoding="utf-8")
                    updated += 1
                continue

            entries = json.loads(src_path.read_text(encoding="utf-8"))
            changed = (lg != "zh_hk") or (not dst_path.exists())
            if sf == "text/zh_hk/match_prompts.json":
                for idx, e in enumerate(entries):
                    eid = f"match_prompt_{idx}"
                    if eid in mapping:
                        if lg == "zh_hk":
                            if e["zh_hk"] != mapping[eid]:
                                e["zh_hk"] = mapping[eid]
                                changed = True
                                updated += 1
                        else:
                            e["zh_hk"] = mapping[eid]
                            updated += 1
            else:
                for e in entries:
                    eid = e["id"]
                    if eid in mapping:
                        if lg == "zh_hk":
                            if e["zh_hk"] != mapping[eid]:
                                e["zh_hk"] = mapping[eid]
                                changed = True
                                updated += 1
                        else:
                            e["zh_hk"] = mapping[eid]
                            updated += 1
            if changed:
                dst_path.write_text(json.dumps(entries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"Imported [{lg}] from {in_path}: wrote {updated} entries across {len(by_file)} files.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Export/import full Captain Tsubasa HK+TW translation CSV.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_exp = sub.add_parser("export")
    p_exp.add_argument("path", type=Path, nargs="?", default=DEFAULT_CSV)
    p_imp = sub.add_parser("import")
    p_imp.add_argument("path", type=Path, nargs="?", default=DEFAULT_CSV)
    p_imp.add_argument("--lang", choices=("zh_hk", "zh_tw", "both"), default="both")
    args = parser.parse_args()
    if args.cmd == "export":
        export_csv(args.path)
    else:
        import_csv(args.path, lang=args.lang)


if __name__ == "__main__":
    main()
