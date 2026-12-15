"""Inspect imported item data without writing or installing game files.

Run from the repository root: python tools/investigate_item_data.py
Only JSON metadata is printed. A sample probability edit exists in memory only.
The US behaviour offsets are research checks, not a supported patch manifest.
"""

import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from vehiclegarage import u8, yaz0
from vehiclegarage.disc import validate_game_id
from vehiclegarage.settings import Settings, cache_dir, data_dir


TABLE_NAMES = (
    "GP human", "GP CPU", "VS human", "VS CPU", "Online VS human",
    "Special boxes", "Balloon human", "Balloon CPU", "Coin human", "Coin CPU",
    "Online Balloon human", "Online Coin human",
)

# name, mode field's FILE offset, expected physical-object ID, count, use mode.
# Source: https://mkwiiki.org/wiki/Filesystem/rel/StaticR.rel
# Offsets are explicitly for RMCE01; do not port them with one global delta.
US_BEHAVIOURS = (
    ("Banana", 0x394A44, 2, 1, 1),
    ("Triple Banana", 0x394A60, 2, 3, 2),
    ("Bob-omb", 0x394B5C, 9, 1, 1),
    ("Fake Item Box", 0x394DBC, 7, 1, 1),
    ("Mushroom", 0x394F50, 3, 1, 0),
    ("Triple Mushroom", 0x394F6C, 3, 3, 0),
    ("Golden Mushroom", 0x394FA0, 12, 1, 0),
    ("Red Shell", 0x394FDC, 1, 1, 1),
    ("Triple Red Shell", 0x394FF8, 1, 3, 3),
    ("Blue Shell", 0x3950F4, 5, 1, 1),
    ("Green Shell", 0x3952E4, 0, 1, 1),
    ("Triple Green Shell", 0x395300, 0, 3, 3),
    ("Star", 0x395528, 4, 1, 0),
    ("Lightning", 0x3955D8, 6, 1, 0),
    ("Blooper", 0x396E10, 10, 1, 0),
    ("Mega Mushroom", 0x396ED0, 8, 1, 0),
    ("Bullet Bill", 0x396E88, 13, 1, 0),
    ("Thunder Cloud", 0x396F0C, 14, 1, 0),
    ("POW", 0x39709C, 11, 1, 0),
)

# FILE offsets cross-checked in the imported US REL. These are observations,
# not a generic RAM-to-file conversion or a production patch registry.
US_CONSTANTS = (
    ("Mushroom boost frames", 0x3A5308, "H"),
    ("Star frames", 0x3A5298, "H"),
    ("Mega Mushroom frames", 0x3A51A4, "H"),
    ("Blooper character ink frames", 0x3A5394, "H"),
    ("Golden Mushroom usable frames", 0x293366, "H"),
    ("Bullet Bill landing speed", 0x3A51D4, "f"),
    ("Bullet Bill normal speed", 0x3A51D8, "f"),
    ("Green Shell deployment speed", 0x395384, "f"),
    ("Green Shell second speed constant", 0x395388, "f"),
    ("Fake Item Box hitbox constant", 0x394E04, "f"),
)
US_REL_SHA256 = "1168107f8fdef27a356df76036db55afe4fbf7752606dbac991726701133a617"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def parse_slots(data: bytes) -> list[tuple[int, int, bytes]]:
    require(bool(data), "Empty ItemSlot.bin")
    tables = []
    offset = 1
    for index in range(data[0]):
        require(offset + 2 <= len(data), f"Truncated table {index} header")
        columns, rows = data[offset:offset + 2]
        require(columns > 0 and rows > 0, f"Empty table {index}")
        end = offset + 2 + columns * rows
        require(end <= len(data), f"Truncated table {index} cells")
        tables.append((columns, rows, data[offset + 2:end]))
        offset = end
    require(offset == len(data), "Unexpected trailing ItemSlot.bin bytes")
    return tables


def encode_slots(tables: list[tuple[int, int, bytes]]) -> bytes:
    return bytes([len(tables)]) + b"".join(
        bytes([columns, rows]) + cells for columns, rows, cells in tables
    )


def investigate(root: Path) -> dict:
    settings = Settings.load(root)
    game_id = validate_game_id(settings.game_id)
    base = cache_dir(root) / game_id
    common = yaz0.decompress((base / "Race/Common.szs").read_bytes())
    files = u8.find_files(common)
    slot_path = next(p for p in files if p.split("/")[-1] == "ItemSlot.bin")
    slot_data = u8.read_file(common, slot_path)
    tables = parse_slots(slot_data)
    require(len(tables) == 12, "Expected the stock twelve-table layout")
    require(all(rows == 19 for _, rows, _ in tables), "Expected nineteen item rows")
    require([c for c, _, _ in tables] == [12] * 5 + [16] + [3] * 6,
            "Unexpected stock table dimensions")
    require(encode_slots(tables) == slot_data, "Lossless table round trip failed")

    # Move one unit of weight between two items in the first GP-human column.
    # This does not change the imported cache or any installed build.
    columns, rows, cells = tables[0]
    edited = bytearray(cells)
    source = next(row * columns for row in range(rows) if cells[row * columns] > 0)
    target = next(row * columns for row in range(rows)
                  if row * columns != source and cells[row * columns] < 255)
    edited[source] -= 1
    edited[target] += 1
    changed_tables = [(columns, rows, bytes(edited)), *tables[1:]]
    changed = encode_slots(changed_tables)
    require(sum(a != b for a, b in zip(slot_data, changed)) == 2,
            "Sample edit changed unexpected bytes")
    repacked = u8.replace_file(common, slot_path, changed)
    require(parse_slots(u8.read_file(repacked, slot_path)) == changed_tables,
            "Edited table did not survive archive replacement")
    require(sum(a != b for a, b in zip(common, repacked)) == 2,
            "Sample edit touched unrelated archive bytes")
    require(len(common) == len(repacked), "Sample archive size changed")
    require(all(u8.read_file(common, p) == u8.read_file(repacked, p)
                for p in files if p != slot_path), "Another archive member changed")

    result = {
        "game_id": game_id,
        "scope": "Read-only inspection; sample edit only in memory; no gameplay test",
        "item_slot": {
            "size": len(slot_data),
            "sha256": hashlib.sha256(slot_data).hexdigest(),
            "tables": [{
                "index": index, "name": TABLE_NAMES[index],
                "columns": c, "rows": r,
                "column_weight_totals": [sum(weights[j::c]) for j in range(c)],
                "all_zero_columns": [j for j in range(c) if not any(weights[j::c])],
            } for index, (c, r, weights) in enumerate(tables)],
        },
        "verification": {
            "lossless_table_round_trip": True,
            "two_cell_edit_and_archive_readback": True,
            "other_archive_members_unchanged": True,
        },
        "collision_tables": [],
    }
    for path in files:
        if path.split("/")[-1].startswith("GeoHitTable"):
            content = u8.read_file(common, path)
            objects, fields = struct.unpack_from(">HH", content)
            result["collision_tables"].append({
                "name": path, "bytes": len(content),
                "objects": objects, "fields_per_object": fields,
            })

    module_path = base / "rel/StaticR.rel"
    if module_path.is_file():
        module = module_path.read_bytes()
        result["static_rel"] = {
            "size": len(module), "sha256": hashlib.sha256(module).hexdigest(),
            "us_template_checks": [],
        }
        if game_id == "RMCE01":
            for name, offset, obj_id, count, mode in US_BEHAVIOURS:
                require(offset + 4 <= len(module), f"Truncated {name} template")
                actual_obj, actual_count = struct.unpack_from(">II", module, offset - 0x10)
                actual_mode = struct.unpack_from(">I", module, offset)[0]
                matches = (actual_obj, actual_count, actual_mode) == (obj_id, count, mode)
                result["static_rel"]["us_template_checks"].append({
                    "name": name, "mode_file_offset": hex(offset),
                    "object_id": actual_obj, "count": actual_count,
                    "use_mode": actual_mode, "matches_documentation": matches,
                })
            require(all(x["matches_documentation"] for x in
                        result["static_rel"]["us_template_checks"]),
                    "US templates differ from documented stock values")
            recognized = hashlib.sha256(module).hexdigest() == US_REL_SHA256
            result["static_rel"]["matches_investigated_us_revision"] = recognized
            if recognized:
                result["static_rel"]["observed_constants"] = [{
                    "name": name, "file_offset": hex(offset),
                    "storage": "big-endian u16" if fmt == "H" else "big-endian float32",
                    "value": struct.unpack_from(">" + fmt, module, offset)[0],
                } for name, offset, fmt in US_CONSTANTS]
        else:
            result["static_rel"]["note"] = "No local template checks defined for this region"
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=None,
                        help="Existing CVG data directory; defaults to the app setting")
    args = parser.parse_args()
    try:
        print(json.dumps(investigate(args.data_root or data_dir()), indent=2))
    except (OSError, ValueError, KeyError, StopIteration, struct.error) as error:
        parser.exit(1, f"Inspection failed: {error}\n")
