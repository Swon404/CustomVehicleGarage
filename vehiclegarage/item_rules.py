"""Per-garage item weights and narrowly verified original-game timer patches."""

import hashlib
import struct

from vehiclegarage import u8, yaz0
from vehiclegarage.disc import validate_game_id

ITEM_NAMES = (
    "Green Shell", "Red Shell", "Banana", "Fake Item Box", "Mushroom",
    "Triple Mushrooms", "Bob-omb", "Blue Shell", "Lightning", "Star",
    "Golden Mushroom", "Mega Mushroom", "Blooper", "POW Block",
    "Thunder Cloud", "Bullet Bill", "Triple Green Shells", "Triple Red Shells",
    "Triple Bananas",
)
TABLE_NAMES = (
    "Grand Prix — human", "Grand Prix — CPU", "VS — human", "VS — CPU",
    "Online VS", "Special item boxes", "Balloon Battle — human",
    "Balloon Battle — CPU", "Coin Runners — human", "Coin Runners — CPU",
    "Online Balloon Battle", "Online Coin Runners",
)
COLUMNS = (12, 12, 12, 12, 12, 16, 3, 3, 3, 3, 3, 3)
TIMERS = {
    "mushroom": ("Mushroom boost", 0x3A5308),
    "golden": ("Golden Mushroom usable window", 0x293366),
    "star": ("Star effect", 0x3A5298),
    "mega": ("Mega Mushroom effect", 0x3A51A4),
}
# Investigated original RMCE01 StaticR.rel. Offsets are FILE offsets, not RAM
# addresses. Other regions/revisions remain disabled until independently checked.
TIMER_REVISIONS = {
    "RMCE01": "1168107f8fdef27a356df76036db55afe4fbf7752606dbac991726701133a617",
}


def empty() -> dict:
    return {"probabilities": {}, "timers": {}}


def validate(rules: object) -> dict:
    """Validate and copy a sparse, JSON-compatible ruleset."""
    if (not isinstance(rules, dict) or not {"probabilities", "timers"} <= rules.keys()
            or not rules.keys() <= {"probabilities", "timers", "equal_tables"}
            or not isinstance(rules["probabilities"], dict) or not isinstance(rules["timers"], dict)):
        raise ValueError("Invalid item rules")
    result = empty()
    equal_tables = rules.get("equal_tables", [])
    if (not isinstance(equal_tables, list)
            or any(type(table) is not int or not 0 <= table < len(TABLE_NAMES) for table in equal_tables)
            or len(set(equal_tables)) != len(equal_tables)):
        raise ValueError("Invalid equal-probability tables")
    if equal_tables:
        result["equal_tables"] = sorted(equal_tables)
    for key, weights in rules["probabilities"].items():
        if not isinstance(key, str):
            raise ValueError("Invalid item probability column")
        parts = key.split(":")
        if len(parts) != 2 or not all(p.isascii() and p.isdecimal() for p in parts):
            raise ValueError("Invalid item probability column")
        table, column = map(int, parts)
        if (key != f"{table}:{column}" or not 0 <= table < 12
                or not 0 <= column < COLUMNS[table] or (table == 5 and column >= 12)):
            raise ValueError("Unsupported item probability column")
        if (not isinstance(weights, list) or len(weights) != 19
                or any(type(w) is not int or not 0 <= w <= 255 for w in weights)
                or not any(weights)):
            raise ValueError("Item weights must be nineteen integers from 0 to 255, with a positive total")
        if table >= 6 and weights[15]:
            raise ValueError("Bullet Bill cannot be enabled in Battle without item-route support")
        result["probabilities"][key] = weights.copy()
    for key, frames in rules["timers"].items():
        if key not in TIMERS or type(frames) is not int or not 1 <= frames <= 3600:
            raise ValueError("Item timers must be whole frames from 1 to 3600")
        result["timers"][key] = frames
    return result


def parse_slots(data: bytes) -> list[tuple[int, bytes]]:
    if not data or data[0] != 12:
        raise ValueError("Unrecognized ItemSlot.bin: expected twelve tables")
    offset, tables = 1, []
    for columns in COLUMNS:
        end = offset + 2 + columns * 19
        if end > len(data) or data[offset:offset + 2] != bytes([columns, 19]):
            raise ValueError("Unrecognized or truncated ItemSlot.bin table")
        tables.append((columns, data[offset + 2:end]))
        offset = end
    if offset != len(data):
        raise ValueError("Unexpected trailing ItemSlot.bin data")
    return tables


def column_weights(tables: list[tuple[int, bytes]], table: int, column: int) -> list[int]:
    columns, cells = tables[table]
    if not 0 <= column < columns:
        raise ValueError("Invalid item column")
    return list(cells[column::columns])


def game_weights(weights: list[int]) -> list[int]:
    """Keep edited columns at the stock total, preserving enabled/disabled items.

    Positive items receive at least one of the 200 units. Rounding is deterministic
    and the same result is used by the preview and export. Stock data is untouched.
    """
    if (len(weights) != 19 or any(type(w) is not int or not 0 <= w <= 255 for w in weights)
            or not any(weights)):
        raise ValueError("Item weights must be nineteen integers from 0 to 255, with a positive total")
    return _balanced_weights(weights)


def _balanced_weights(weights: list[int]) -> list[int]:
    """Normalize positive integer weights, including totals pooled across positions."""
    total = sum(weights)
    result = [max(1, w * 200 // total) if w else 0 for w in weights]
    while sum(result) < 200:
        row = max((i for i, w in enumerate(weights) if w),
                  key=lambda i: weights[i] * 200 - result[i] * total)
        result[row] += 1
    while sum(result) > 200:
        row = max((i for i, w in enumerate(result) if w > 1),
                  key=lambda i: result[i] * total - weights[i] * 200)
        result[row] -= 1
    return result


def editable_columns(table: int) -> range:
    if type(table) is not int or not 0 <= table < len(COLUMNS):
        raise ValueError("Invalid item table")
    return range(12 if table == 5 else COLUMNS[table])


def set_item_enabled(tables: list[tuple[int, bytes]], rules: dict, table: int,
                     row: int, enabled: bool) -> dict:
    """Rebalance a table's enabled items using stock position profiles.

    Positions with no stock chance for any selected item use their pooled stock
    weights across this table. Never leave a playable column empty. Manual-only
    items without a stock profile use their current weights as the profile.
    """
    columns = editable_columns(table)
    if type(row) is not int or not 0 <= row < len(ITEM_NAMES) or type(enabled) is not bool:
        raise ValueError("Invalid item switch")
    candidate = validate(rules)
    stock = [column_weights(tables, table, column) for column in columns]
    if enabled and (not any(weights[row] for weights in stock) or (table >= 6 and row == 15)):
        raise ValueError(f"{ITEM_NAMES[row]} has no stock probability in this table")
    current = [candidate["probabilities"].get(f"{table}:{column}", original)
               for column, original in zip(columns, stock)]
    selected = [any(weights[item] for weights in current) for item in range(len(ITEM_NAMES))]
    selected[row] = enabled
    if not any(selected):
        raise ValueError("Keep at least one item switched on in this table.")
    return _rebalance_table(tables, candidate, table, selected)


def _rebalance_table(tables: list[tuple[int, bytes]], candidate: dict, table: int,
                     selected: list[bool]) -> dict:
    columns = editable_columns(table)
    stock = [column_weights(tables, table, column) for column in columns]
    current = [candidate["probabilities"].get(f"{table}:{column}", original)
               for column, original in zip(columns, stock)]
    stock_totals = [sum(original[item] for original in stock) for item in range(len(ITEM_NAMES))]
    profiles = [[weights[item] if stock_totals[item] else existing[item]
                 for item in range(len(ITEM_NAMES))]
                for weights, existing in zip(stock, current)]
    pooled = [sum(weights[item] for weights in profiles) if selected[item] else 0
              for item in range(len(ITEM_NAMES))]
    for column, original, profile in zip(columns, stock, profiles):
        key = f"{table}:{column}"
        weights = ([int(on) for on in selected] if table in candidate.get("equal_tables", []) else
                   [weight if selected[item] else 0 for item, weight in enumerate(profile)])
        weights = _balanced_weights(weights if any(weights) else pooled)
        if weights == original:
            candidate["probabilities"].pop(key, None)
        else:
            candidate["probabilities"][key] = weights
    return validate(candidate)


def set_equal_probabilities(tables: list[tuple[int, bytes]], rules: dict, table: int | None,
                            enabled: bool) -> dict:
    """Remember equal/stock balancing for one table or all tables and apply it now."""
    if type(enabled) is not bool:
        raise ValueError("Invalid equal-probability setting")
    targets = range(len(TABLE_NAMES)) if table is None else (table,)
    candidate = validate(rules)
    equal_tables = set(candidate.get("equal_tables", []))
    for target in targets:
        columns = editable_columns(target)
        if enabled:
            equal_tables.add(target)
        else:
            equal_tables.discard(target)
        if equal_tables:
            candidate["equal_tables"] = sorted(equal_tables)
        else:
            candidate.pop("equal_tables", None)
        selected = [any(candidate["probabilities"].get(f"{target}:{column}",
                        column_weights(tables, target, column))[item] for column in columns)
                    for item in range(len(ITEM_NAMES))]
        candidate = _rebalance_table(tables, candidate, target, selected)
    return validate(candidate)


def switch_states(tables: list[tuple[int, bytes]], rules: dict, table: int | None) -> list[str]:
    """Summarize switches across one table, or all supported tables for None."""
    rules = validate(rules)
    targets = range(len(TABLE_NAMES)) if table is None else (table,)
    states = [[] for _ in ITEM_NAMES]
    for target in targets:
        columns = editable_columns(target)
        stock = [column_weights(tables, target, c) for c in columns]
        current = [rules["probabilities"].get(f"{target}:{c}", original)
                   for c, original in zip(columns, stock)]
        for row in range(len(ITEM_NAMES)):
            enabled = any(weights[row] for weights in current)
            available = any(weights[row] for weights in stock) and not (target >= 6 and row == 15)
            if enabled or available:
                states[row].append(enabled)
    return ["UNAVAILABLE" if not values else "ON" if all(values) else
            "MIXED" if any(values) else "OFF" for values in states]


def set_item_enabled_all(tables: list[tuple[int, bytes]], rules: dict, row: int, enabled: bool) -> dict:
    """Apply a switch atomically, filling empty tables from the global selection."""
    if type(row) is not int or not 0 <= row < len(ITEM_NAMES) or type(enabled) is not bool:
        raise ValueError("Invalid item switch")
    candidate = validate(rules)
    stock_totals = [0] * len(ITEM_NAMES)
    current_totals = [0] * len(ITEM_NAMES)
    for table in range(len(TABLE_NAMES)):
        for column in editable_columns(table):
            original = column_weights(tables, table, column)
            current = candidate["probabilities"].get(f"{table}:{column}", original)
            for item in range(len(ITEM_NAMES)):
                stock_totals[item] += original[item]
                current_totals[item] += current[item]
    selected = [bool(weight) for weight in current_totals]
    selected[row] = enabled
    fallback = [(stock or current) if selected[item] else 0
                for item, (stock, current) in enumerate(zip(stock_totals, current_totals))]
    applied = False
    for table in range(len(TABLE_NAMES)):
        columns = editable_columns(table)
        available = (any(column_weights(tables, table, c)[row] for c in columns)
                     and not (table >= 6 and row == 15))
        current = any(candidate["probabilities"].get(f"{table}:{c}",
                      column_weights(tables, table, c))[row] for c in columns)
        if (enabled and available) or (not enabled and current):
            has_other = any(any(weight for item, weight in enumerate(
                candidate["probabilities"].get(f"{table}:{c}", column_weights(tables, table, c)))
                if item != row) for c in columns)
            if not enabled and not has_other:
                weights = fallback.copy()
                if table >= 6:
                    weights[15] = 0
                if not any(weights):
                    note = " Bullet Bill cannot be used in Battle." if table >= 6 and fallback[15] else ""
                    raise ValueError(f"{TABLE_NAMES[table]}: Keep at least one supported item switched on.{note}")
                if table in candidate.get("equal_tables", []):
                    weights = [int(bool(weight)) for weight in weights]
                weights = _balanced_weights(weights)
                for column in columns:
                    key = f"{table}:{column}"
                    if weights == column_weights(tables, table, column):
                        candidate["probabilities"].pop(key, None)
                    else:
                        candidate["probabilities"][key] = weights.copy()
            else:
                candidate = set_item_enabled(tables, candidate, table, row, enabled)
            applied = True
    if enabled and not applied:
        raise ValueError(f"{ITEM_NAMES[row]} has no stock probability in any table")
    return validate(candidate)


def patch_slots(data: bytes, rules: dict) -> bytes:
    rules = validate(rules)
    tables = parse_slots(data)
    result = bytearray(data)
    starts, offset = [], 1
    for columns, cells in tables:
        starts.append(offset + 2)
        offset += 2 + len(cells)
    for key, weights in rules["probabilities"].items():
        table, column = map(int, key.split(":"))
        for row, weight in enumerate(game_weights(weights)):
            result[starts[table] + row * COLUMNS[table] + column] = weight
    return bytes(result)


def stock_tables(szs: bytes) -> list[tuple[int, bytes]]:
    return parse_slots(u8.read_file(yaz0.decompress(szs), "ItemSlot.bin"))


def patch_common(szs: bytes, rules: dict, check=lambda: None) -> bytes:
    rules = validate(rules)
    if not rules["probabilities"]:
        return szs
    check()
    raw = yaz0.decompress(szs)
    original = u8.read_file(raw, "ItemSlot.bin")
    patched = patch_slots(original, rules)
    if patched == original:
        return szs
    check()
    return yaz0.compress(u8.replace_file(raw, "ItemSlot.bin", patched), progress=lambda _fraction: check())


def timer_defaults(module: bytes, game_id: str) -> dict[str, int]:
    validate_game_id(game_id)
    expected = TIMER_REVISIONS.get(game_id)
    if expected is None or hashlib.sha256(module).hexdigest() != expected:
        raise ValueError("Item timers require verified original US game data (RMCE01). "
                         "Re-import the original game or restore stock item timers.")
    if any((offset & ~3) + 4 > len(module) for _, offset in TIMERS.values()):
        raise ValueError("Truncated item timer data")
    return {key: struct.unpack_from(">H", module, offset)[0] for key, (_, offset) in TIMERS.items()}


def timer_parts(module: bytes, game_id: str, rules: dict) -> list[tuple[str, int, bytes]]:
    rules = validate(rules)
    if not rules["timers"]:
        return []
    defaults = timer_defaults(module, game_id)
    words = {}
    for key, frames in sorted(rules["timers"].items()):
        if frames == defaults[key]:
            continue
        offset = TIMERS[key][1]
        # Riivolution and Dolphin discard the bottom two bits of file offsets.
        # Golden's timer is the second half of a PowerPC instruction: a raw
        # two-byte fragment would overwrite the opcode instead of the immediate.
        start = offset & ~3
        if start not in words:
            words[start] = (bytearray(module[start:start + 4]), [])
        data, keys = words[start]
        struct.pack_into(">H", data, offset - start, frames)
        keys.append(key)
    return [(f"item-rules/{'-'.join(keys)}.bin", start, bytes(data))
            for start, (data, keys) in sorted(words.items())]


def check_parts(parts: list[tuple[str, int, bytes]]) -> None:
    names = {}
    previous_end = 0
    for name, offset, data in sorted(parts, key=lambda part: part[1]):
        if offset % 4:
            raise ValueError("Executable file patches must start at a four-byte boundary")
        if ((name in names and names[name] != data) or offset < previous_end or not data or offset < 0):
            raise ValueError("Executable patches overlap or have duplicate output names")
        # Existing lap relocations reuse an identical fragment at separate sites.
        names[name] = data
        previous_end = offset + len(data)


def summary(rules: dict) -> str:
    rules = validate(rules)
    columns, timers = len(rules["probabilities"]), len(rules["timers"])
    return (f"Item rules: {columns} custom probability column(s), {timers} custom timer(s)."
            if columns or timers else "Item gameplay rules: stock.")
