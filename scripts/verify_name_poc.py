import argparse
import hashlib
import json
import re
from pathlib import Path

from PIL import Image, ImageChops

from bps import apply_patch
from build_name_poc import FONT_SLOTS
from ct1_names import verified_rom


ROOT = Path(__file__).resolve().parents[1]
SQUAD_ROUTE = "Start:180,Start:180,Start:300,Start:180,A:300,Start:180".split(",")
NAME_BOXES = ((8, 48, 56, 64), (200, 48, 248, 64))


def verify(baseline: Path, modified: Path, independent_rom: Path) -> dict:
    source = verified_rom(ROOT / "Captain Tsubasa (Japan).nes")
    target = (ROOT / "build" / "Captain_Tsubasa_HK_name_poc.nes").read_bytes()
    if independent_rom.read_bytes() != target:
        raise ValueError("independently applied BPS does not reproduce the target ROM")
    patch = (ROOT / "build" / "ct1_name_poc.bps").read_bytes()
    if apply_patch(source, patch) != target:
        raise ValueError("BPS does not reproduce the target ROM")

    manifests = [
        json.loads((folder / "trace_manifest.json").read_text(encoding="utf-8"))
        for folder in (baseline, modified)
    ]
    for manifest, rom in zip(manifests, (source, target)):
        if not manifest["completed"] or manifest["rom_sha256"] != hashlib.sha256(rom).hexdigest():
            raise ValueError("trace is incomplete or was recorded using a different ROM")
        if manifest["boot_frames"] != 250 or manifest["press_frames"] != 8:
            raise ValueError("trace used different input timing")
    for key in ("actions", "emulator_sha256", "script_sha256"):
        if manifests[0][key] != manifests[1][key]:
            raise ValueError(f"baseline and modified trace differ in {key}")
    actions = manifests[0]["actions"].split(",")
    if actions[:len(SQUAD_ROUTE)] != SQUAD_ROUTE:
        raise ValueError("trace does not follow the verified squad-screen route")
    usage = (baseline / "glyph_usage.txt").read_text(encoding="utf-8")
    original_tiles = {int(tile, 16) for tile in re.findall(r"tile=([0-9A-F]{2}) ", usage)}
    if original_tiles.intersection(FONT_SLOTS):
        raise ValueError("experimental font slots overlap original graphics used on this route")

    differences = []
    for index in range(len(actions) + 1):
        filename = f"{index:02d}.png"
        with Image.open(baseline / filename) as old, Image.open(modified / filename) as new:
            if old.size != (256, 240) or new.size != old.size:
                raise ValueError(f"{filename}: unexpected screenshot dimensions")
            difference = ImageChops.difference(old.convert("RGB"), new.convert("RGB"))
        bounds = difference.getbbox()
        if index == 6:
            for box in NAME_BOXES:
                if difference.crop(box).getbbox() is None:
                    raise ValueError(f"{filename}: intended name area {box} did not change")
                difference.paste((0, 0, 0), box)
            if difference.getbbox() is not None:
                raise ValueError(f"{filename}: pixels outside the name areas changed")
        elif bounds is not None:
            raise ValueError(f"{filename}: an unrelated screen changed")
        if bounds is not None:
            differences.append({"snapshot": filename, "bounds": bounds})

    report = {
        "scope": "experimental name ID 01 in the squad screen only; not a full localization",
        "source_sha1": hashlib.sha1(source).hexdigest(),
        "target_sha256": hashlib.sha256(target).hexdigest(),
        "patch_sha256": hashlib.sha256(patch).hexdigest(),
        "independent_bps_application": True,
        "snapshots_checked": len(actions) + 1,
        "different_snapshots": differences,
        "all_pixels_outside_name_areas_unchanged": True,
        "limits": [
            "Only the recorded route and snapshots were checked, not every frame or every game screen.",
            "Experimental CHR slots were unread on this original route; global safety is not established.",
            "Other names, menus, story and gameplay text remain Japanese.",
        ],
    }
    (modified / "verification_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare hash-bound original and name-PoC Mesen traces.")
    parser.add_argument("baseline", type=Path)
    parser.add_argument("modified", type=Path)
    parser.add_argument("--independent-rom", type=Path, required=True, help="output ROM independently patched with Floating IPS")
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.baseline, args.modified, args.independent_rom)))
    except (OSError, KeyError, ValueError) as error:
        parser.exit(1, f"PoC verification failed: {error}\n")


if __name__ == "__main__":
    main()
