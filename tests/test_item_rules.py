import hashlib
import struct
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from xml.etree import ElementTree

from tests.test_archives import build_u8
from tests.test_items import model
from vehiclegarage import export, item_rules, u8, yaz0
from vehiclegarage.creations import Creation
from vehiclegarage.disc import kartparam_archives
from vehiclegarage.garages import Garages
from vehiclegarage.settings import Settings
from vehiclegarage.vehicles import VEHICLES


def slots():
    data = bytearray([12])
    for table, columns in enumerate(item_rules.COLUMNS):
        data.extend([columns, 19])
        data.extend(200 if table != 5 or col < 12 else 0 for col in range(columns))
        data.extend(bytes(columns * 18))
    return bytes(data)


def custom_rules():
    rules = item_rules.empty()
    rules["probabilities"]["0:0"] = [100, 100] + [0] * 17
    return rules


def switch_slots():
    data = bytearray([12])
    for table, columns in enumerate(item_rules.COLUMNS):
        data.extend([columns, 19])
        weights = ([80, 80, 20] + [0] * 12 + [20] + [0] * 3 if table < 6 else
                   [120, 80] + [0] * 17)
        for weight in weights:
            data.extend(weight if column in item_rules.editable_columns(table) else 0
                        for column in range(columns))
    return bytes(data)


def limited_switch_slots():
    """Golden is the sole stock item for special boxes; triples cover other modes."""
    data = bytearray([12])
    for table, columns in enumerate(item_rules.COLUMNS):
        data.extend([columns, 19])
        weights = [0] * 19
        weights[10] = 200 if table == 5 else 100 if table < 5 else 0
        weights[16] = 0 if table == 5 else 100 if table < 5 else 200
        for weight in weights:
            data.extend(weight if column in item_rules.editable_columns(table) else 0
                        for column in range(columns))
    return bytes(data)


@contextmanager
def verified_timers():
    module = b"xx" + struct.pack(">4H", 90, 450, 450, 450) + b"yy"
    timers = {key: (label, 2 + i * 2) for i, (key, (label, _)) in enumerate(item_rules.TIMERS.items())}
    with patch.object(item_rules, "TIMERS", timers), patch.object(item_rules, "TIMER_REVISIONS", {
            "RMCE01": hashlib.sha256(module).hexdigest()}):
        yield module


class ItemRuleTests(unittest.TestCase):
    def test_exact_stock_round_trip_and_precise_column_edit(self):
        original = slots()
        self.assertEqual(item_rules.patch_slots(original, item_rules.empty()), original)
        patched = item_rules.patch_slots(original, custom_rules())
        self.assertEqual([i for i, (a, b) in enumerate(zip(original, patched)) if a != b], [3, 15])
        self.assertEqual(item_rules.column_weights(item_rules.parse_slots(patched), 0, 0),
                         [100, 100] + [0] * 17)
        self.assertEqual(patched[0x47F:], original[0x47F:])

    def test_every_table_column_uses_its_own_stride(self):
        for table, columns in enumerate(item_rules.COLUMNS):
            column = min(columns - 1, 11)
            rules = item_rules.empty()
            rules["probabilities"][f"{table}:{column}"] = [20, 180] + [0] * 17
            original = slots()
            patched = item_rules.patch_slots(original, rules)
            parsed = item_rules.parse_slots(patched)
            for t, count in enumerate(item_rules.COLUMNS):
                for c in range(count):
                    expected = ([20, 180] + [0] * 17 if (t, c) == (table, column) else
                                item_rules.column_weights(item_rules.parse_slots(original), t, c))
                    self.assertEqual(item_rules.column_weights(parsed, t, c), expected)

    def test_five_equal_max_weights_export_twenty_percent_for_every_position(self):
        rules = item_rules.empty()
        weights = [255 if row in (9, 10, 11, 15, 17) else 0 for row in range(19)]
        for column in range(12):
            rules['probabilities'][f'0:{column}'] = weights.copy()
        original = slots()
        built = item_rules.patch_slots(original, rules)
        parsed = item_rules.parse_slots(built)
        for column in range(12):
            actual = item_rules.column_weights(parsed, 0, column)
            self.assertEqual(actual, [40 if value else 0 for value in weights])
            self.assertEqual(sum(actual), 200)
        self.assertEqual(built[0xE7:], original[0xE7:])
        self.assertEqual(rules['probabilities']['0:0'], weights)

    def test_normalization_preserves_disabled_and_enabled_items_and_stock_columns(self):
        import random
        rng = random.Random(5)
        for _ in range(250):
            weights = [rng.randint(0, 255) for _ in range(19)]
            weights[rng.randrange(19)] = 0
            normalized = item_rules.game_weights(weights)
            self.assertEqual(sum(normalized), 200)
            self.assertTrue(all(0 <= value <= 200 for value in normalized))
            self.assertEqual([bool(w) for w in weights], [bool(w) for w in normalized])
            self.assertEqual(item_rules.game_weights(normalized), normalized)
        self.assertEqual(item_rules.game_weights([255] + [1] * 18), [182] + [1] * 18)
        with self.assertRaises(ValueError):
            item_rules.game_weights([0] * 19)

    def test_rejects_truncation_unknown_dimensions_and_trailing_data(self):
        for data in (b"", b"\x0b", slots()[:-1], slots() + b"\0", b"\x0c\x0b" + slots()[2:]):
            with self.subTest(size=len(data)), self.assertRaises(ValueError):
                item_rules.parse_slots(data)

    def test_rejects_invalid_or_unsafe_rules(self):
        for key, values in (("0:0", [0] * 19), ("5:12", [1] * 19), ("6:0", [1] * 19),
                            ("00:0", [1] * 19), ("12:0", [1] * 19), ("0:12", [1] * 19),
                            ("0:0", [True] * 19), ("0:0", [256] * 19), ("0:0", [-1] * 19),
                            ("0:0", [1] * 18)):
            rules = item_rules.empty()
            rules["probabilities"][key] = values
            with self.subTest(key=key, values=values), self.assertRaises(ValueError):
                item_rules.validate(rules)
        for key, value in (("star", 0), ("star", 3601), ("star", True), ("star", 2.5), ("other", 90)):
            rules = item_rules.empty()
            rules["timers"][key] = value
            with self.assertRaises(ValueError):
                item_rules.validate(rules)

    def test_timer_patch_preserves_full_word_and_checks_revision(self):
        with verified_timers() as module:
            rules = item_rules.empty()
            rules["timers"] = {"mushroom": 180, "star": 450}
            parts = item_rules.timer_parts(module, "RMCE01", rules)
            self.assertEqual(parts, [("item-rules/mushroom.bin", 0, b"xx\0\xb4")])
            self.assertEqual(item_rules.timer_defaults(module, "RMCE01")["mushroom"], 90)
            for game, source in (("RMCP01", module), ("RMCE01", module + b"x"),
                                 ("RMCE01", bytes(len(module)))):
                with self.assertRaisesRegex(ValueError, "verified original US"):
                    item_rules.timer_parts(source, game, rules)
        self.assertEqual(item_rules.timer_parts(b"", "RMCP01", item_rules.empty()), [])

    def test_patch_overlap_and_duplicate_names_fail(self):
        for parts in ([('a', 0, b'123456'), ('b', 4, b'34')], [('a', 0, b'1'), ('a', 4, b'2')]):
            with self.assertRaises(ValueError):
                item_rules.check_parts(parts)
        item_rules.check_parts([('a', 0, b'12'), ('b', 4, b'34')])
        item_rules.check_parts([('a', 0, b'12'), ('a', 4, b'12')])
        with self.assertRaisesRegex(ValueError, 'four-byte boundary'):
            item_rules.check_parts([('unaligned', 2, b'12')])

    def test_dolphin_aligned_file_patches_preserve_golden_instruction_at_all_durations(self):
        # Golden's frame count is an instruction immediate at word offset +2.
        # Model Dolphin/Riivolution's actual offset rounding, not just XML text.
        module = bytes.fromhex('005a003c 388001c2 01c2000a 01c20000')
        offsets = {'mushroom': 0, 'golden': 6, 'star': 8, 'mega': 12}
        timers = {key: (label, offsets[key]) for key, (label, _) in item_rules.TIMERS.items()}
        with patch.object(item_rules, 'TIMERS', timers), patch.object(item_rules, 'TIMER_REVISIONS', {
                'RMCE01': hashlib.sha256(module).hexdigest()}):
            for frames in (1, 76, 900, 3600):
                for selected in ({'golden': frames}, {key: frames for key in offsets}):
                    with self.subTest(frames=frames, timers=selected):
                        rules = item_rules.empty()
                        rules['timers'] = selected
                        parts = item_rules.timer_parts(module, 'RMCE01', rules)
                        item_rules.check_parts(parts)
                        xml = ElementTree.fromstring(export.riivolution_xml('RMCE01', [], lap_parts=parts))
                        payloads = {f'/{export.MOD_FOLDER}/{name}': data for name, _, data in parts}
                        actual = bytearray(module)
                        for entry in xml.findall('./patch/file'):
                            offset = int(entry.attrib['offset'], 0) & ~3
                            payload = payloads[entry.attrib['external']]
                            actual[offset:offset + len(payload)] = payload
                        expected = bytearray(module)
                        for key, value in selected.items():
                            struct.pack_into('>H', expected, offsets[key], value)
                        self.assertEqual(actual, expected)
                        self.assertEqual(actual[4:6], b'\x38\x80')
                        self.assertEqual(struct.unpack_from('>H', actual, 6)[0], frames)

    def test_timer_fields_sharing_a_word_are_merged_before_export(self):
        with verified_timers() as module:
            rules = item_rules.empty()
            rules['timers'] = {'golden': 900, 'star': 1200}
            parts = item_rules.timer_parts(module, 'RMCE01', rules)
            self.assertEqual(parts, [('item-rules/golden-star.bin', 4, struct.pack('>HH', 900, 1200))])
            item_rules.check_parts(parts)

    def test_item_switches_rebalance_from_stock_and_preserve_other_tables_and_timers(self):
        original = bytearray(slots())
        for table, columns in enumerate(item_rules.COLUMNS):
            start = 1 + sum(2 + count * 19 for count in item_rules.COLUMNS[:table]) + 2
            for column in item_rules.editable_columns(table):
                original[start + column] = 100
                original[start + columns + column] = 100
        original = bytes(original)
        tables = item_rules.parse_slots(original)
        initial = custom_rules()
        initial['probabilities']['0:3'] = [40, 60, 100] + [0] * 16
        initial['timers']['star'] = 900
        snapshot = item_rules.validate(initial)
        for table in range(12):
            off = item_rules.set_item_enabled(tables, initial, table, 0, False)
            built = item_rules.patch_slots(original, off)
            parsed = item_rules.parse_slots(built)
            for column in item_rules.editable_columns(table):
                self.assertEqual(item_rules.column_weights(parsed, table, column)[0], 0)
            self.assertEqual(initial, snapshot)
            restored = item_rules.set_item_enabled(tables, off, table, 0, True)
            for column in item_rules.editable_columns(table):
                expected = item_rules.column_weights(tables, table, column)
                if table == 0 and column == 3:
                    # A manually enabled item without a stock profile retains
                    # its current profile; stock-backed items use stock again.
                    expected[2] = 100
                expected = item_rules.game_weights(expected)
                actual = restored['probabilities'].get(f'{table}:{column}',
                         item_rules.column_weights(tables, table, column))
                self.assertEqual(actual, expected)
            self.assertEqual(restored['timers'], {'star': 900})
            self.assertEqual({key: value for key, value in off['probabilities'].items()
                              if not key.startswith(f'{table}:')},
                             {key: value for key, value in initial['probabilities'].items()
                              if not key.startswith(f'{table}:')})
            if table == 5:
                for column in range(12, 16):
                    self.assertNotIn(f'5:{column}', off['probabilities'])
                    self.assertEqual(item_rules.column_weights(parsed, 5, column), [0] * 19)
        off = item_rules.set_item_enabled(tables, initial, 0, 0, False)
        restored = item_rules.set_item_enabled(tables, off, 0, 0, True)
        self.assertEqual(restored['probabilities']['0:3'][:3], [67, 67, 66])
        self.assertEqual(set(restored['probabilities']), {'0:3'})

    def test_switches_fill_empty_positions_from_pooled_stock_and_allow_one_item(self):
        original = bytearray(slots())
        for table, count in enumerate(item_rules.COLUMNS):
            start = 1 + sum(2 + n * 19 for n in item_rules.COLUMNS[:table]) + 2
            columns = item_rules.editable_columns(table)
            split = len(columns) // 2
            for column in columns:
                original[start + column] = 120 if column < split else 0
                original[start + count + column] = 80 if column < split else 0
                original[start + count * 2 + column] = 0 if column < split else 200
        original = bytes(original)
        tables = item_rules.parse_slots(original)
        for table in range(12):
            with self.subTest(table=table):
                off = item_rules.set_item_enabled(tables, item_rules.empty(), table, 2, False)
                parsed = item_rules.parse_slots(item_rules.patch_slots(original, off))
                for column in item_rules.editable_columns(table):
                    self.assertEqual(item_rules.column_weights(parsed, table, column),
                                     [120, 80] + [0] * 17)
                one = item_rules.set_item_enabled(tables, off, table, 1, False)
                parsed = item_rules.parse_slots(item_rules.patch_slots(original, one))
                for column in item_rules.editable_columns(table):
                    self.assertEqual(item_rules.column_weights(parsed, table, column),
                                     [200] + [0] * 18)
                snapshot = item_rules.validate(one)
                with self.assertRaisesRegex(ValueError, 'Keep at least one item switched on'):
                    item_rules.set_item_enabled(tables, one, table, 0, False)
                self.assertEqual(one, snapshot)
                # The same selected set must give the same result regardless
                # of switch order or temporary fallback probabilities.
                other = item_rules.set_item_enabled(tables, item_rules.empty(), table, 1, False)
                other = item_rules.set_item_enabled(tables, other, table, 2, False)
                self.assertEqual(other, one)
                restored = item_rules.set_item_enabled(tables, one, table, 1, True)
                restored = item_rules.set_item_enabled(tables, restored, table, 2, True)
                self.assertEqual(restored, item_rules.empty())

    def test_item_switch_cannot_clear_whole_table_or_enable_unavailable_items(self):
        tables = item_rules.parse_slots(slots())
        original = item_rules.empty()
        with self.assertRaisesRegex(ValueError, 'Keep at least one'):
            item_rules.set_item_enabled(tables, original, 0, 0, False)
        with self.assertRaisesRegex(ValueError, 'no stock probability'):
            item_rules.set_item_enabled(tables, original, 6, 15, True)
        self.assertEqual(original, item_rules.empty())
        for table, row in ((12, 0), (0, 19), (True, 0), (0, True)):
            with self.assertRaises(ValueError):
                item_rules.set_item_enabled(tables, original, table, row, False)

    def test_all_mode_switches_balance_each_table_and_report_mixed_states(self):
        original = switch_slots()
        tables = item_rules.parse_slots(original)
        rules = item_rules.empty()
        rules['timers']['star'] = 900
        mixed = item_rules.set_item_enabled(tables, rules, 0, 0, False)
        self.assertEqual(item_rules.switch_states(tables, mixed, None)[0], 'MIXED')
        self.assertEqual(item_rules.switch_states(tables, mixed, 0)[0], 'OFF')
        restored = item_rules.set_item_enabled_all(tables, mixed, 0, True)
        self.assertEqual(restored, rules)
        off = item_rules.set_item_enabled_all(tables, restored, 0, False)
        self.assertEqual(item_rules.switch_states(tables, off, None)[0], 'OFF')
        parsed = item_rules.parse_slots(item_rules.patch_slots(original, off))
        for table in range(12):
            for column in item_rules.editable_columns(table):
                actual = item_rules.column_weights(parsed, table, column)
                expected = item_rules.column_weights(tables, table, column)
                expected[0] = 0
                self.assertEqual(actual, item_rules.game_weights(expected))
        for column in range(12, 16):
            self.assertEqual(item_rules.column_weights(parsed, 5, column), [0] * 19)
        self.assertEqual(off['timers'], rules['timers'])
        self.assertEqual(rules['probabilities'], {})
        self.assertEqual(item_rules.set_item_enabled_all(tables, off, 0, True), rules)

    def test_all_mode_switches_skip_unsupported_items_and_preserve_battle(self):
        tables = item_rules.parse_slots(switch_slots())
        rules = item_rules.empty()
        rules['probabilities']['6:1'] = [50, 150] + [0] * 17
        off = item_rules.set_item_enabled_all(tables, rules, 15, False)
        self.assertEqual(item_rules.switch_states(tables, off, None)[15], 'OFF')
        self.assertEqual(item_rules.switch_states(tables, off, 6)[15], 'UNAVAILABLE')
        restored = item_rules.set_item_enabled_all(tables, off, 15, True)
        self.assertEqual(item_rules.switch_states(tables, restored, None)[15], 'ON')
        self.assertEqual(restored, rules)
        self.assertEqual(item_rules.switch_states(tables, rules, None)[18], 'UNAVAILABLE')
        with self.assertRaisesRegex(ValueError, 'no stock probability in any table'):
            item_rules.set_item_enabled_all(tables, rules, 18, True)
        for row, enabled in ((True, True), (19, False), (0, 1)):
            with self.assertRaisesRegex(ValueError, 'Invalid item switch'):
                item_rules.set_item_enabled_all(tables, rules, row, enabled)

    def test_all_mode_switch_failure_is_atomic_and_names_the_blocking_mode(self):
        tables = item_rules.parse_slots(switch_slots())
        rules = item_rules.empty()
        for table in range(12):
            weights = [200] + [0] * 18
            if table < 6:
                weights[0], weights[15] = 100, 100
            for column in item_rules.editable_columns(table):
                rules['probabilities'][f'{table}:{column}'] = weights.copy()
        snapshot = item_rules.validate(rules)
        with self.assertRaisesRegex(ValueError, 'Balloon Battle.*Bullet Bill cannot be used in Battle'):
            item_rules.set_item_enabled_all(tables, rules, 0, False)
        self.assertEqual(rules, snapshot)

    def test_all_mode_switch_fills_special_boxes_from_other_enabled_items(self):
        original = limited_switch_slots()
        tables = item_rules.parse_slots(original)
        initial = item_rules.empty()
        initial['timers']['mushroom'] = 180
        off = item_rules.set_item_enabled_all(tables, initial, 10, False)
        parsed = item_rules.parse_slots(item_rules.patch_slots(original, off))
        for table in range(12):
            for column in item_rules.editable_columns(table):
                weights = item_rules.column_weights(parsed, table, column)
                self.assertEqual(weights[16], 200)
                self.assertEqual(sum(weights), 200)
        for column in range(12, 16):
            self.assertEqual(item_rules.column_weights(parsed, 5, column), [0] * 19)
        self.assertEqual(off['timers'], initial['timers'])
        self.assertEqual(initial['probabilities'], {})
        self.assertEqual(item_rules.switch_states(tables, off, None)[10], 'OFF')
        self.assertEqual(item_rules.switch_states(tables, off, None)[16], 'ON')
        snapshot = item_rules.validate(off)
        with self.assertRaisesRegex(ValueError, 'Keep at least one supported item'):
            item_rules.set_item_enabled_all(tables, off, 16, False)
        self.assertEqual(off, snapshot)

    def test_equal_probability_applies_every_position_keeps_off_items_and_restores_stock(self):
        original = switch_slots()
        tables = item_rules.parse_slots(original)
        initial = item_rules.empty()
        initial['timers']['star'] = 900
        equal = item_rules.set_equal_probabilities(tables, initial, 0, True)
        self.assertEqual(equal['equal_tables'], [0])
        parsed = item_rules.parse_slots(item_rules.patch_slots(original, equal))
        for column in range(12):
            weights = item_rules.column_weights(parsed, 0, column)
            self.assertEqual([weights[row] for row in (0, 1, 2, 15)], [50] * 4)
            self.assertEqual(sum(weights), 200)
        self.assertTrue(all(key.startswith('0:') for key in equal['probabilities']))
        off = item_rules.set_item_enabled(tables, equal, 0, 1, False)
        for column in range(12):
            weights = off['probabilities'][f'0:{column}']
            self.assertEqual(weights[1], 0)
            self.assertLessEqual(max(weights[row] for row in (0, 2, 15)) -
                                 min(weights[row] for row in (0, 2, 15)), 1)
        restored_selection = item_rules.set_item_enabled(tables, off, 0, 1, True)
        self.assertEqual(restored_selection, equal)
        stock = item_rules.set_equal_probabilities(tables, equal, 0, False)
        self.assertEqual(stock, initial)
        self.assertEqual(initial['probabilities'], {})

    def test_equal_probability_all_modes_preserves_selections_restrictions_and_settings(self):
        original = switch_slots()
        tables = item_rules.parse_slots(original)
        off = item_rules.set_item_enabled_all(tables, item_rules.empty(), 1, False)
        equal = item_rules.set_equal_probabilities(tables, off, None, True)
        self.assertEqual(equal['equal_tables'], list(range(12)))
        parsed = item_rules.parse_slots(item_rules.patch_slots(original, equal))
        for table in range(12):
            for column in item_rules.editable_columns(table):
                weights = item_rules.column_weights(parsed, table, column)
                self.assertEqual(weights[1], 0)
                positives = [w for w in weights if w]
                self.assertLessEqual(max(positives) - min(positives), 1)
                self.assertEqual(sum(weights), 200)
                if table >= 6:
                    self.assertEqual(weights[15], 0)
        for column in range(12, 16):
            self.assertEqual(item_rules.column_weights(parsed, 5, column), [0] * 19)
        stock = item_rules.set_equal_probabilities(tables, equal, 0, False)
        self.assertEqual(stock['equal_tables'], list(range(1, 12)))
        self.assertEqual(item_rules.set_equal_probabilities(tables, equal, None, False), off)
        with tempfile.TemporaryDirectory() as tmp:
            garages = Garages(Path(tmp))
            garages.replace_item_rules('default', item_rules.empty(), equal)
            self.assertEqual(Garages(Path(tmp)).item_rules(), equal)
            copied = garages.create('Equal copy', copy_from='default')
            self.assertEqual(garages.item_rules(copied), equal)

    def test_equal_probability_five_items_twenty_percent_and_special_fallback_stays_equal(self):
        tables = item_rules.parse_slots(switch_slots())
        initial = item_rules.empty()
        for column in range(12):
            initial['probabilities'][f'0:{column}'] = [10, 20, 30, 60, 80] + [0] * 14
        equal = item_rules.set_equal_probabilities(tables, initial, 0, True)
        for column in range(12):
            self.assertEqual(equal['probabilities'][f'0:{column}'], [40] * 5 + [0] * 14)
        limited = item_rules.parse_slots(limited_switch_slots())
        equal = item_rules.set_equal_probabilities(limited, item_rules.empty(), None, True)
        off = item_rules.set_item_enabled_all(limited, equal, 10, False)
        for table in range(12):
            for column in item_rules.editable_columns(table):
                weights = off['probabilities'].get(f'{table}:{column}',
                          item_rules.column_weights(limited, table, column))
                self.assertEqual(weights[16], 200)
        self.assertEqual(off['equal_tables'], list(range(12)))

    def test_equal_probability_metadata_validation_is_backward_compatible_and_copies(self):
        self.assertEqual(item_rules.validate(item_rules.empty()), item_rules.empty())
        rules = item_rules.empty()
        rules['equal_tables'] = [6, 0]
        copied = item_rules.validate(rules)
        self.assertEqual(copied['equal_tables'], [0, 6])
        copied['equal_tables'].clear()
        self.assertEqual(rules['equal_tables'], [6, 0])
        for bad in (True, {}, 'all', [True], [12], [-1], [0, 0], [{}]):
            rules['equal_tables'] = bad
            with self.subTest(value=bad), self.assertRaisesRegex(ValueError, 'equal-probability tables'):
                item_rules.validate(rules)
        tables = item_rules.parse_slots(switch_slots())
        for table, enabled in ((12, True), (True, True), (0, 1)):
            with self.assertRaises(ValueError):
                item_rules.set_equal_probabilities(tables, item_rules.empty(), table, enabled)

    def test_garage_isolation_copy_reset_and_stale_edit(self):
        with tempfile.TemporaryDirectory() as tmp:
            garages = Garages(Path(tmp))
            rules = custom_rules()
            garages.replace_item_rules('default', item_rules.empty(), rules)
            other = garages.create('Other')
            copied = garages.create('Copied', copy_from='default')
            self.assertEqual(garages.item_rules(other), item_rules.empty())
            self.assertEqual(Garages(Path(tmp)).item_rules(copied), rules)
            detached = garages.item_rules(copied)
            detached['probabilities']['0:0'][0] = 1
            self.assertEqual(garages.item_rules(copied), rules)
            with self.assertRaisesRegex(ValueError, 'changed while editing'):
                garages.replace_item_rules('default', item_rules.empty(), item_rules.empty())
            garages.replace_item_rules('default', rules, item_rules.empty())
            self.assertEqual(garages.item_rules('default'), item_rules.empty())
            self.assertEqual(garages.item_rules(copied), rules)
            garages.delete(copied)
            with self.assertRaises(ValueError):
                garages.item_rules(copied)

    def test_build_composes_rules_stats_models_and_rel_parts_then_resets(self):
        with tempfile.TemporaryDirectory() as tmp, verified_timers() as module:
            root = Path(tmp)
            cache, out = root / 'cache', root / 'out'
            original = yaz0.compress(build_u8({'ItemSlot.bin': slots(), 'banana.brres': model(),
                                               'kartParam.bin': b'original stats', 'other': b'keep'}))
            for archive in kartparam_archives('RMCE01'):
                path = cache / archive
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(original)
            (cache / 'rel').mkdir()
            (cache / 'rel/StaticR.rel').write_bytes(module)
            rules = custom_rules()
            rules['timers']['mushroom'] = 180
            rules['timers']['golden'] = 3600

            def patch_stats(source, *args):
                raw = u8.replace_file(yaz0.decompress(source), 'kartParam.bin', b'modified stats')
                return yaz0.compress(raw)

            replacement = model(b'custom model')
            with patch.object(export, 'patch_archive', side_effect=patch_stats), \
                    patch.object(export.lap_patch, 'patch_parts', return_value=[('lap.bin', 0x20, b'lap')]):
                export.build_mod(cache, 'RMCE01', [Creation(VEHICLES[0].name, {'weight': 1}, slot=0)], out,
                                 item_models={'banana.brres': replacement}, item_rules=rules, laps_enabled=True)
            mod = out / export.MOD_FOLDER
            raw = yaz0.decompress((mod / 'Race/Common.szs').read_bytes())
            self.assertEqual(u8.read_file(raw, 'kartParam.bin'), b'modified stats')
            self.assertEqual(u8.read_file(raw, 'banana.brres'), replacement)
            self.assertEqual(u8.read_file(raw, 'other'), b'keep')
            self.assertEqual(u8.read_file(raw, 'ItemSlot.bin'), item_rules.patch_slots(slots(), rules))
            self.assertEqual((mod / 'item-rules/mushroom.bin').read_bytes(), b'xx\0\xb4')
            self.assertEqual((mod / 'item-rules/golden.bin').read_bytes(), struct.pack('>HH', 3600, 450))
            xml_path = out / 'riivolution' / (export.MOD_FOLDER + '.xml')
            files = ElementTree.fromstring(xml_path.read_text()).findall('./patch/file')
            self.assertEqual(sum(f.attrib['disc'] == '/Race/Common.szs' for f in files), 1)
            self.assertIn('0x0', [f.attrib.get('offset') for f in files])
            self.assertIn('0x20', [f.attrib.get('offset') for f in files])
            self.assertEqual((cache / 'Race/Common.szs').read_bytes(), original)
            export.build_mod(cache, 'RMCE01', [], out, item_models={'banana.brres': replacement})
            raw = yaz0.decompress((mod / 'Race/Common.szs').read_bytes())
            self.assertEqual(u8.read_file(raw, 'ItemSlot.bin'), slots())
            self.assertFalse((mod / 'item-rules').exists())
            self.assertNotIn('offset=', xml_path.read_text())

    def test_invalid_sidecar_and_failed_save_do_not_silently_reset_rules(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            garages = Garages(root)
            rules = custom_rules()
            garages.replace_item_rules('default', item_rules.empty(), rules)
            before = (root / 'item-rules.json').read_bytes()
            with patch('vehiclegarage.garages._write_json', side_effect=OSError('disk full')):
                with self.assertRaises(OSError):
                    garages.replace_item_rules('default', rules, item_rules.empty())
            self.assertEqual((root / 'item-rules.json').read_bytes(), before)
            (root / 'item-rules.json').write_text('{"version":2,"garages":{}}')
            with self.assertRaisesRegex(ValueError, 'Invalid saved item rules'):
                garages.item_rules()

    def test_cli_build_includes_active_garage_rules(self):
        from vehiclegarage.cli import main
        from vehiclegarage.settings import Settings
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            Settings(game_id='RMCP01').save(root)
            garages = Garages(root)
            garages.replace_item_rules('default', item_rules.empty(), custom_rules())
            source = root / 'game/RMCP01/Race/Common.szs'
            source.parent.mkdir(parents=True)
            source.write_bytes(yaz0.compress(build_u8({'ItemSlot.bin': slots()})))
            out = root / 'out'
            self.assertEqual(main(['--data', str(root), 'build', '--out', str(out)]), 0)
            built = u8.read_file(yaz0.decompress((out / export.MOD_FOLDER / 'Race/Common.szs').read_bytes()),
                                 'ItemSlot.bin')
            self.assertEqual(built, item_rules.patch_slots(slots(), custom_rules()))

    def test_probability_only_build_and_rejected_timers_preserve_install(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache, out = root / 'cache', root / 'out'
            (cache / 'Race').mkdir(parents=True)
            (cache / 'Race/Common.szs').write_bytes(yaz0.compress(build_u8({'ItemSlot.bin': slots()})))
            export.build_mod(cache, 'RMCP01', [], out, item_rules=custom_rules())
            mod = out / export.MOD_FOLDER
            before = (mod / 'Race/Common.szs').read_bytes()
            rules = custom_rules()
            rules['timers']['star'] = 900
            with self.assertRaisesRegex(ValueError, 'Re-import'):
                export.build_mod(cache, 'RMCP01', [], out, item_rules=rules)
            self.assertEqual((mod / 'Race/Common.szs').read_bytes(), before)

    def test_icon_switches_rebalance_empty_positions_persist_and_restore_stock_profiles(self):
        import tkinter as tk
        from vehiclegarage.item_rules_editor import ItemRulesEditor
        try:
            app = tk.Tk()
        except tk.TclError as error:
            self.skipTest(str(error))
        try:
            app.withdraw()
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                app.settings = Settings(game_id='RMCP01', item_editor_tables={'default': 12})
                app.cache = root / 'cache'
                app.garages = Garages(root)
                app.window_positions = Mock()
                original = bytearray(slots())
                for column in range(12):
                    original[3 + column] = 20 + 5 * column if column < 8 else 0
                    original[15 + column] = 180 - 5 * column if column < 8 else 200
                original = bytes(original)
                source = app.cache / 'RMCP01/Race/Common.szs'
                source.parent.mkdir(parents=True)
                source.write_bytes(yaz0.compress(build_u8({'ItemSlot.bin': original})))
                editor = ItemRulesEditor(app, Mock())
                editor.column.current(5)
                editor._switch(False)
                editor.weights[0].set('70')
                editor.weights[1].set('130')
                editor.column.current(12)
                editor._switch(False)
                editor._toggle_item(1)
                self.assertEqual(editor.current, (0, 5))
                self.assertEqual(editor.switch_cards[1]['status'].cget('text'), 'OFF')
                editor.save()
                rules = app.garages.item_rules()
                for column in range(12):
                    self.assertEqual(rules['probabilities'][f'0:{column}'][:2], [200, 0])
                before = item_rules.patch_slots(original, rules)
                self.assertEqual(before[0xE7:], original[0xE7:])
                editor = ItemRulesEditor(app, Mock())
                self.assertEqual(editor.switch_cards[1]['status'].cget('text'), 'OFF')
                editor.column.current(12)
                editor._switch(False)
                editor._toggle_item(1)
                self.assertEqual(editor.switch_cards[1]['status'].cget('text'), 'ON')
                editor.save()
                rules = app.garages.item_rules()
                for column in range(12):
                    actual = rules['probabilities'].get(f'0:{column}',
                             item_rules.column_weights(item_rules.parse_slots(original), 0, column))
                    self.assertEqual(actual, item_rules.column_weights(
                        item_rules.parse_slots(original), 0, column))
                self.assertEqual(rules, item_rules.empty())
                editor = ItemRulesEditor(app, Mock())
                editor.switch_table.current(6)
                editor._switch_table_from_icons()
                self.assertEqual(editor.current[0], 6)
                self.assertEqual(editor.switch_cards[15]['status'].cget('text'), 'UNAVAILABLE')
                editor._toggle_item(15)
                with patch('vehiclegarage.item_rules_editor.messagebox.showerror') as error:
                    editor._toggle_item(0)
                    error.assert_called_once()
                editor.destroy()
                self.assertEqual(app.garages.item_rules(), rules)
        finally:
            app.destroy()

    def test_all_mode_dropdown_mixed_switch_bulk_save_and_individual_scope(self):
        import tkinter as tk
        from vehiclegarage.item_rules_editor import ItemRulesEditor
        try:
            app = tk.Tk()
        except tk.TclError as error:
            self.skipTest(str(error))
        try:
            app.withdraw()
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                app.settings = Settings(game_id='RMCP01', item_editor_tables={'default': 12})
                app.cache = root / 'cache'
                app.garages = Garages(root)
                app.window_positions = Mock()
                original = switch_slots()
                source = app.cache / 'RMCP01/Race/Common.szs'
                source.parent.mkdir(parents=True)
                source.write_bytes(yaz0.compress(build_u8({'ItemSlot.bin': original})))
                editor = ItemRulesEditor(app, Mock())
                self.assertTrue(editor.all_switch_tables)
                self.assertEqual(editor.switch_table.get(), 'All modes and players')
                self.assertEqual(editor.rules, item_rules.empty())
                editor.switch_table.current(0)
                editor._switch_table_from_icons()
                editor._toggle_item(0)
                individual = item_rules.validate(editor.rules)
                editor.switch_table.current(len(item_rules.TABLE_NAMES))
                editor._switch_table_from_icons()
                self.assertEqual(editor.rules, individual)
                self.assertEqual(editor.current, (0, 0))
                self.assertEqual(editor.switch_cards[0]['status'].cget('text'), 'MIXED')
                editor._toggle_item(0)
                self.assertEqual(editor.rules, item_rules.empty())
                self.assertEqual(editor.switch_cards[0]['status'].cget('text'), 'ON')
                editor.column.current(12)
                editor._switch(False)
                editor._toggle_item(0)
                self.assertEqual(editor.current, (0, 0))
                self.assertEqual(editor.switch_table.current(), len(item_rules.TABLE_NAMES))
                self.assertEqual(editor.switch_cards[0]['status'].cget('text'), 'OFF')
                editor.save()
                rules = app.garages.item_rules()
                parsed = item_rules.parse_slots(item_rules.patch_slots(original, rules))
                for table in range(12):
                    for column in item_rules.editable_columns(table):
                        self.assertEqual(item_rules.column_weights(parsed, table, column)[0], 0)
                editor = ItemRulesEditor(app, Mock())
                editor.switch_table.current(len(item_rules.TABLE_NAMES))
                editor._switch_table_from_icons()
                self.assertEqual(editor.switch_cards[0]['status'].cget('text'), 'OFF')
                editor._toggle_item(0)
                self.assertEqual(editor.rules, item_rules.empty())
                editor.switch_table.current(6)
                editor._switch_table_from_icons()
                self.assertFalse(editor.all_switch_tables)
                self.assertEqual(editor.current[0], 6)
                editor._toggle_item(0)
                self.assertTrue(all(key.startswith('6:') for key in editor.rules['probabilities']))
                self.assertEqual(editor.switch_cards[15]['status'].cget('text'), 'UNAVAILABLE')
                editor.destroy()
                self.assertEqual(app.garages.item_rules(), rules)
        finally:
            app.destroy()

    def test_equal_checkbox_scope_switches_save_reopen_and_manual_override(self):
        import tkinter as tk
        from vehiclegarage.item_rules_editor import ItemRulesEditor
        try:
            app = tk.Tk()
        except tk.TclError as error:
            self.skipTest(str(error))
        try:
            app.withdraw()
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                app.settings = Settings(game_id='RMCP01', item_editor_tables={'default': 12})
                app.cache = root / 'cache'
                app.garages = Garages(root)
                app.window_positions = Mock()
                source = app.cache / 'RMCP01/Race/Common.szs'
                source.parent.mkdir(parents=True)
                source.write_bytes(yaz0.compress(build_u8({'ItemSlot.bin': switch_slots()})))
                editor = ItemRulesEditor(app, Mock())
                self.assertEqual(editor.equal_probability.get(), 'off')
                editor.equal_probability_check.invoke()
                self.assertEqual(editor.rules['equal_tables'], list(range(12)))
                editor.equal_probability_check.invoke()
                self.assertEqual(editor.rules, item_rules.empty())
                editor.switch_table.current(0)
                editor._switch_table_from_icons()
                editor.column.current(5)
                editor._switch(False)
                editor.column.current(12)
                editor._switch(False)
                editor.equal_probability_check.invoke()
                self.assertEqual(editor.current, (0, 5))
                self.assertEqual(editor.equal_probability.get(), 'on')
                self.assertEqual(editor.rules['equal_tables'], [0])
                self.assertEqual([editor.weights[row].get() for row in (0, 1, 2, 15)], ['50'] * 4)
                editor.switch_table.current(len(item_rules.TABLE_NAMES))
                editor._switch_table_from_icons()
                self.assertEqual(editor.equal_probability.get(), 'mixed')
                editor.equal_probability_check.invoke()
                self.assertEqual(editor.equal_probability.get(), 'on')
                self.assertEqual(editor.rules['equal_tables'], list(range(12)))
                editor._toggle_item(1)
                self.assertEqual(editor.equal_probability.get(), 'on')
                self.assertEqual(editor.weights[1].get(), '0')
                editor.save()
                saved = app.garages.item_rules()
                self.assertEqual(saved['equal_tables'], list(range(12)))
                editor = ItemRulesEditor(app, Mock())
                self.assertEqual(editor.equal_probability.get(), 'on')
                editor.switch_table.current(6)
                editor._switch_table_from_icons()
                editor.equal_probability_check.invoke()
                self.assertEqual(editor.equal_probability.get(), 'off')
                self.assertEqual(editor.rules['equal_tables'], [table for table in range(12) if table != 6])
                editor.equal_probability_check.invoke()
                editor.weights[0].set('199')
                editor._switch(False)
                self.assertEqual(editor.equal_probability.get(), 'off')
                editor.equal_probability_check.invoke()
                editor._reset_column()
                self.assertEqual(editor.equal_probability.get(), 'off')
                editor._reset_all()
                self.assertEqual(editor.rules, item_rules.empty())
                editor.destroy()
                self.assertEqual(app.garages.item_rules(), saved)
        finally:
            app.destroy()

    def test_item_editor_defaults_and_choices_survive_restart_with_cancel_and_garage_isolation(self):
        import tkinter as tk
        from vehiclegarage.item_rules_editor import ItemRulesEditor
        try:
            app = tk.Tk()
        except tk.TclError as error:
            self.skipTest(str(error))
        try:
            app.withdraw()
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                app.settings = Settings(game_id='RMCP01')
                app.cache = root / 'cache'
                app.garages = Garages(root)
                app.window_positions = Mock()
                source = app.cache / 'RMCP01/Race/Common.szs'
                source.parent.mkdir(parents=True)
                source.write_bytes(yaz0.compress(build_u8({'ItemSlot.bin': switch_slots()})))
                editor = ItemRulesEditor(app, Mock())
                self.assertEqual(editor.switch_table.get(), 'All modes and players')
                self.assertEqual(editor.equal_probability.get(), 'on')
                self.assertEqual(editor.rules['equal_tables'], list(range(12)))
                self.assertEqual(app.garages.item_rules(), item_rules.empty())
                editor.destroy()
                self.assertEqual(app.settings.item_editor_tables, {})
                self.assertFalse((root / 'settings.json').exists())
                editor = ItemRulesEditor(app, Mock())
                editor.switch_table.current(1)
                editor._switch_table_from_icons()
                editor.equal_probability_check.invoke()
                self.assertEqual(editor.equal_probability.get(), 'off')
                editor.save()
                app.settings = Settings.load(root)
                app.garages = Garages(root)
                editor = ItemRulesEditor(app, Mock())
                self.assertEqual(editor.current, (1, 0))
                self.assertEqual(editor.switch_table.current(), 1)
                self.assertEqual(editor.equal_probability.get(), 'off')
                editor.switch_table.current(len(item_rules.TABLE_NAMES))
                editor._switch_table_from_icons()
                self.assertEqual(editor.equal_probability.get(), 'mixed')
                editor.equal_probability_check.invoke()
                editor.save()
                app.settings = Settings.load(root)
                app.garages = Garages(root)
                editor = ItemRulesEditor(app, Mock())
                self.assertEqual(editor.switch_table.get(), 'All modes and players')
                self.assertEqual(editor.equal_probability.get(), 'on')
                editor.switch_table.current(7)
                editor._switch_table_from_icons()
                editor.equal_probability_check.invoke()
                editor.destroy()
                self.assertEqual(Settings.load(root).item_editor_tables['default'], 12)
                self.assertEqual(app.garages.item_rules()['equal_tables'], list(range(12)))
                other = app.garages.create('Other')
                app.garages.select(other)
                editor = ItemRulesEditor(app, Mock())
                self.assertEqual(editor.switch_table.get(), 'All modes and players')
                self.assertEqual(editor.equal_probability.get(), 'on')
                editor.equal_probability_check.invoke()
                editor.save()
                app.settings = Settings.load(root)
                editor = ItemRulesEditor(app, Mock())
                self.assertEqual(editor.equal_probability.get(), 'off')
                self.assertEqual(app.garages.item_rules('default')['equal_tables'], list(range(12)))
                editor.destroy()
        finally:
            app.destroy()

    def test_item_editor_preference_save_failure_can_be_retried(self):
        import tkinter as tk
        from vehiclegarage.item_rules_editor import ItemRulesEditor
        try:
            app = tk.Tk()
        except tk.TclError as error:
            self.skipTest(str(error))
        try:
            app.withdraw()
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                app.settings = Settings(game_id='RMCP01')
                app.cache = root / 'cache'
                app.garages = Garages(root)
                app.window_positions = Mock()
                source = app.cache / 'RMCP01/Race/Common.szs'
                source.parent.mkdir(parents=True)
                source.write_bytes(yaz0.compress(build_u8({'ItemSlot.bin': switch_slots()})))
                changed = Mock()
                editor = ItemRulesEditor(app, changed)
                editor.switch_table.current(6)
                editor._switch_table_from_icons()
                with patch.object(app.settings, 'save', side_effect=OSError('disk full')), \
                        patch('vehiclegarage.item_rules_editor.messagebox.showerror') as error:
                    editor.save()
                    self.assertIn('disk full', error.call_args.args[1])
                self.assertTrue(editor.winfo_exists())
                changed.assert_not_called()
                editor.save()
                changed.assert_called_once()
                self.assertEqual(Settings.load(root).item_editor_tables['default'], 6)
        finally:
            app.destroy()

    def test_all_positions_uses_previous_column_and_preserves_other_tables(self):
        import tkinter as tk
        from vehiclegarage.item_rules_editor import ItemRulesEditor
        try:
            app = tk.Tk()
        except tk.TclError as error:
            self.skipTest(str(error))
        try:
            app.withdraw()
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                app.settings = Settings(game_id='RMCP01', item_editor_tables={'default': 12})
                app.cache = root / 'cache'
                app.garages = Garages(root)
                app.window_positions = Mock()
                original = bytearray(slots())
                for column in range(12):
                    original[3 + column] = 200 - 10 * column
                    original[15 + column] = 10 * column
                original = bytes(original)
                source = app.cache / 'RMCP01/Race/Common.szs'
                source.parent.mkdir(parents=True)
                source.write_bytes(yaz0.compress(build_u8({'ItemSlot.bin': original})))
                editor = ItemRulesEditor(app, Mock())
                editor.column.current(6)
                editor._switch(False)
                self.assertEqual([value.get() for value in editor.weights[:2]], ['140', '60'])
                editor.weights[1].set('59')
                editor.weights[2].set('1')
                editor.column.current(12)
                editor._switch(False)
                self.assertEqual([value.get() for value in editor.weights[:3]], ['140', '59', '1'])
                self.assertIn('Position 7', editor.probability_note.cget('text'))
                self.assertEqual(app.garages.item_rules(), item_rules.empty())
                editor.sliders[0].set(80)
                editor.weights[1].set('119')
                # Selecting the same option again must preserve its original source.
                editor._switch(False)
                self.assertEqual(editor.bulk_source, 6)
                editor.table.current(1)
                editor._switch(True)
                self.assertEqual(editor.weights[0].get(), '200')
                editor.save()
                rules = app.garages.item_rules()
                self.assertEqual(set(rules['probabilities']), {f'0:{c}' for c in range(12)})
                built = item_rules.patch_slots(original, rules)
                tables = item_rules.parse_slots(built)
                for column in range(12):
                    self.assertEqual(item_rules.column_weights(tables, 0, column), [80, 119, 1] + [0] * 16)
                self.assertEqual(built[0xE7:], original[0xE7:])
                editor = ItemRulesEditor(app, Mock())
                editor.column.current(4)
                editor._switch(False)
                editor.column.current(12)
                editor._switch(False)
                # Invalid bulk edits must leave every saved position untouched.
                for value in editor.weights:
                    value.set('0')
                with patch('vehiclegarage.item_rules_editor.messagebox.showerror') as error:
                    editor.save()
                    error.assert_called_once()
                self.assertEqual(app.garages.item_rules(), rules)
                editor._reset_column()
                self.assertEqual(editor.current, (0, 4))
                self.assertEqual([v.get() for v in editor.weights[:2]], ['160', '40'])
                editor.save()
                self.assertEqual(app.garages.item_rules(), item_rules.empty())
                editor = ItemRulesEditor(app, Mock())
                editor.column.current(12)
                editor._switch(False)
                editor.sliders[0].set(90)
                editor.destroy()
                self.assertEqual(app.garages.item_rules(), item_rules.empty())
        finally:
            app.destroy()

    def test_editor_switch_save_reset_and_garage_binding(self):
        import tkinter as tk
        from vehiclegarage.item_rules_editor import ItemRulesEditor
        try:
            app = tk.Tk()
        except tk.TclError as error:
            self.skipTest(str(error))
        try:
            app.withdraw()
            with tempfile.TemporaryDirectory() as tmp, verified_timers() as module:
                root = Path(tmp)
                app.settings = Settings(game_id='RMCE01', item_editor_tables={'default': 12})
                app.cache = root / 'cache'
                app.garages = Garages(root)
                app.window_positions = Mock()
                cache = app.cache / 'RMCE01'
                (cache / 'Race').mkdir(parents=True)
                (cache / 'Race/Common.szs').write_bytes(yaz0.compress(build_u8({'ItemSlot.bin': slots()})))
                (cache / 'rel').mkdir()
                (cache / 'rel/StaticR.rel').write_bytes(module)
                changed = Mock()
                editor = ItemRulesEditor(app, changed)
                editor.sliders[0].set(100.4)
                self.assertEqual(editor.weights[0].get(), '100')
                self.assertEqual(editor.sliders[0].get(), 100)
                editor.weights[1].set('100')
                self.assertEqual(editor.sliders[1].get(), 100)
                editor.timer_sliders['star'].set(900.4)
                self.assertEqual(editor.timer_values['star'].get(), '900')
                editor.timer_values['star'].set('901')
                self.assertEqual(editor.timer_sliders['star'].get(), 901)
                self.assertIn('15.02 seconds', editor.timer_details['star'].cget('text'))
                editor.timer_values['star'].set('1')
                self.assertIn('Experimental: under 1 second', editor.timer_details['star'].cget('text'))
                editor.table.current(6)
                editor._switch(True)
                self.assertTrue(editor.sliders[15].instate(['disabled']))
                self.assertTrue(editor.spins[15].instate(['disabled']))
                editor.table.current(5)
                editor._switch(True)
                editor.column.current(12)
                editor._switch(False)
                self.assertTrue(all(slider.instate(['disabled']) for slider in editor.sliders))
                editor.table.current(2)
                editor._switch(True)
                self.assertTrue(all(slider.instate(['!disabled']) for slider in editor.sliders))
                editor.timer_values['star'].set('900')
                other = app.garages.create('Other')
                app.garages.select(other)
                editor.save()
                changed.assert_called_once()
                rules = app.garages.item_rules('default')
                self.assertEqual(rules['probabilities']['0:0'], [100, 100] + [0] * 17)
                self.assertEqual(rules['timers'], {'star': 900})
                self.assertEqual(app.garages.item_rules(), item_rules.empty())
                app.garages.select('default')
                editor = ItemRulesEditor(app, changed)
                editor._reset_all()
                self.assertEqual(editor.sliders[0].get(), 200)
                self.assertEqual(editor.timer_sliders['star'].get(), 450)
                editor.save()
                self.assertEqual(app.garages.item_rules(), item_rules.empty())
                editor = ItemRulesEditor(app, changed)
                editor.weights[0].set('0')
                with patch('vehiclegarage.item_rules_editor.messagebox.showerror') as error:
                    editor.save()
                    error.assert_called_once()
                self.assertEqual(app.garages.item_rules(), item_rules.empty())
                editor.destroy()
        finally:
            app.destroy()


if __name__ == '__main__':
    unittest.main()
