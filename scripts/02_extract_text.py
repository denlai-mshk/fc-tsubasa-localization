import argparse
import json
from collections import Counter
from pathlib import Path

from ct1_names import extract_names, verified_rom


ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract the verified length-prefixed name/UI catalog, not story text.")
    parser.add_argument("rom", type=Path)
    args = parser.parse_args()
    try:
        entries = extract_names(verified_rom(args.rom), ROOT / "ct1_fc_glossary_hk.csv")
        destination = ROOT / "text" / "raw"
        destination.mkdir(parents=True, exist_ok=True)
        (destination / "name_catalog.json").write_text(
            json.dumps(entries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    except (OSError, ValueError) as error:
        parser.exit(1, f"extraction failed: {error}\n")
    counts = dict(Counter(entry["glossary_status"] for entry in entries))
    print(f"Extracted {len(entries)} name/UI entries: {counts}")
    unresolved = [entry["id"] for entry in entries if entry["unresolved_codes"]]
    print(f"Entries retaining explicit undecoded byte tokens: {unresolved}")


if __name__ == "__main__":
    main()
