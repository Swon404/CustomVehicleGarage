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

    def test_item_switches_zero_every_position_and_restore_stock_instead_of_previous_values(self):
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
                expected = initial['probabilities'].get(f'{table}:{column}',
                           item_rules.column_weights(tables, table, column)).copy()
                expected[0] = 100
                actual = restored['probabilities'].get(f'{table}:{column}',
                         item_rules.column_weights(tables, table, column))
                self.assertEqual(actual, expected)
            self.assertEqual(restored['timers'], {'star': 900})
            if table == 5:
                for column in range(12, 16):
                    self.assertNotIn(f'5:{column}', off['probabilities'])
                    self.assertEqual(item_rules.column_weights(parsed, 5, column), [0] * 19)
        off = item_rules.set_item_enabled(tables, initial, 0, 0, False)
        restored = item_rules.set_item_enabled(tables, off, 0, 0, True)
        self.assertEqual(restored['probabilities']['0:3'][:3], [100, 60, 100])
        self.assertEqual(set(restored['probabilities']), {'0:3'})

    def test_item_switch_cannot_clear_a_position_or_enable_unavailable_items(self):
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

    def test_icon_switches_persist_and_stock_restore_preserves_per_position_values(self):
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
                app.settings = SimpleNamespace(game_id='RMCP01')
                app.cache = root / 'cache'
                app.garages = Garages(root)
                app.window_positions = Mock()
                original = bytearray(slots())
                for column in range(12):
                    original[3 + column] = 20 + 5 * column
                    original[15 + column] = 180 - 5 * column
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
                    self.assertEqual(rules['probabilities'][f'0:{column}'][:2], [70, 0])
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
                    self.assertEqual(actual[:2], [70, 180 - 5 * column])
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
                app.settings = SimpleNamespace(game_id='RMCP01')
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
                app.settings = SimpleNamespace(game_id='RMCE01')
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
