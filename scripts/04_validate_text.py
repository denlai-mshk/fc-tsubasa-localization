import argparse
import json
import re
from pathlib import Path

from build_story import OPENING_COLUMNS
from ct1_names import verified_rom
from extract_story_text import (
    extract_indexed_messages, extract_meeting_dialogue, extract_meeting_menu, extract_opening_dialogue,
)
from indexed_story import FIELD_PIXELS
from roster_font import load_glyphs
from text_controls import translation_parts


ROOT = Path(__file__).resolve().parents[1]


def validate_catalog(
    source: list[dict[str, object]],
    translations: object,
    glyphs: dict[str, tuple[bytes, int]],
    width: int | None = None,
) -> list[str]:
    if not isinstance(translations, list):
        return ["translations must be a list"]
    expected: dict[str, dict[str, object]] = {}
    for raw in source:
        text_id = raw.get("id")
        if not isinstance(text_id, str) or text_id in expected:
            raise ValueError("source catalog has an invalid or duplicate ID")
        expected[text_id] = raw
    seen: set[str] = set()
    errors: list[str] = []
    shared_sources: dict[str, str] = {}
    for entry in translations:
        if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
            errors.append("translation has no valid ID")
            continue
        text_id = entry["id"]
        if text_id not in expected or text_id in seen:
            errors.append(f"{text_id}: unexpected or duplicate ID")
            continue
        seen.add(text_id)
        text = entry.get("zh_hk")
        if not isinstance(text, str) or not text.strip() or not text.isprintable():
            errors.append(f"{text_id}: missing or nonprintable translation")
            continue
        raw = expected[text_id]
        raw_text = raw["raw_jp"]
        if not isinstance(raw_text, str):
            raise ValueError(f"{text_id}: source has no decoded Japanese text")
        try:
            parts = translation_parts(text)
            raw_parts = translation_parts(raw_text)
        except ValueError as error:
            errors.append(f"{text_id}: {error}")
            continue
        controls = [part for part in parts if isinstance(part, bytes)]
        raw_controls = [part for part in raw_parts if isinstance(part, bytes)]
        if controls != raw_controls:
            errors.append(f"{text_id}: changed control order, count or operands")
        visible = "".join(part for part in parts if isinstance(part, str))
        if re.search(r"[\u3040-\u30FF]", visible):
            errors.append(f"{text_id}: Japanese kana remains")
        missing = set(visible) - glyphs.keys()
        if missing:
            codes = ", ".join(f"U+{ord(char):04X}" for char in sorted(missing))
            errors.append(f"{text_id}: missing font glyphs: {codes}")
        elif width is not None and sum(glyphs[char][1] for char in visible) > width:
            errors.append(f"{text_id}: translation exceeds the verified {width}-pixel field")
        terms = entry.get("review_terms", [])
        if not isinstance(terms, list):
            errors.append(f"{text_id}: review_terms must be a list")
        elif terms:
            errors.append(f"{text_id}: {len(terms)} unconfirmed glossary terms")
        raw_hex = raw["raw_hex"]
        if not isinstance(raw_hex, str):
            raise ValueError(f"{text_id}: source has no raw bytes")
        if raw_hex in shared_sources and shared_sources[raw_hex] != text:
            errors.append(f"{text_id}: shared source string has inconsistent translations")
        shared_sources[raw_hex] = text
    for missing_id in sorted(expected.keys() - seen):
        errors.append(f"{missing_id}: missing translation")
    return errors


def main() -> None:
    parser = argparse.ArgumentParser(description="Check verified text integrity, not global runtime readiness.")
    parser.add_argument("--rom", type=Path, default=ROOT / "Captain Tsubasa (Japan).nes")
    args = parser.parse_args()
    try:
        source = verified_rom(args.rom)
        glyphs = load_glyphs()
        reports = []
        errors = []
        for name, entries, width in (
            ("opening_dialogue", extract_opening_dialogue(source), OPENING_COLUMNS * 8),
            ("indexed_messages", extract_indexed_messages(source), None),
            ("meeting_dialogue", extract_meeting_dialogue(source), FIELD_PIXELS),
            ("meeting_menu", extract_meeting_menu(source), 48),
        ):
            path = ROOT / "text" / "zh_hk" / f"{name}.json"
            translated = json.loads(path.read_text(encoding="utf-8"))
            issues = validate_catalog(entries, translated, glyphs, width)
            errors.extend(issues)
            reports.append({
                "catalog": name, "entries": len(entries),
                "errors": issues, "field_width_checked": width is not None,
                "runtime_insertion_checked": False,
            })
        report = {
            "scope": "verified opening, 44 indexed messages, fixed meeting greeting and menu; NOT the complete game catalog",
            "catalogs": reports, "error_count": len(errors),
            "global_insertion_ready": False,
            "remaining_gates": [
                "unconfirmed names", "remaining indexed opponent-name variants and scene coverage",
                "remaining game text", "MMC3 migration", "whole-game regression",
            ],
        }
        report_path = ROOT / "build" / "text_validation_report.json"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.exit(1, f"text validation failed: {error}\n")
    for error in errors:
        print(error)
    print(f"{len(errors)} text-integrity errors; global insertion remains unverified.")
    if errors:
        parser.exit(1)


if __name__ == "__main__":
    main()
