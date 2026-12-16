import struct
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from tests.test_archives import build_u8
from tests.test_item_rules import slots
from vehiclegarage import disc, item_icons, u8, yaz0
from vehiclegarage.garages import Garages
from vehiclegarage.settings import Settings


def texture(width=8, height=4):
    data = bytearray(64)
    struct.pack_into('>III', data, 0, 0x0020AF30, 1, 12)
    struct.pack_into('>II', data, 12, 20, 0)
    struct.pack_into('>HHII', data, 20, height, width, 5, 64)
    # Two adjacent 4x4 blocks with deliberately different colours.
    data.extend(struct.pack('>16H', 0xFC00, 0x83E0, 0x801F, 0xFFFF,
                            0x8000, 0x0123, 0x4123, 0x7123, *([0xFC00] * 8)))
    if width > 4:
        data.extend(struct.pack('>16H', *([0x83E0] * 16)))
    return bytes(data)


def archive():
    return yaz0.compress(build_u8({'game_image': {'timg': {
        name: texture() for name in item_icons.TEXTURES}}}))


class ItemIconTests(unittest.TestCase):
    def test_rgb5a3_colours_alpha_and_block_order(self):
        width, height, pixels = item_icons.decode_tpl(texture())
        self.assertEqual((width, height), (8, 4))

        def pixel(x, y):
            start = (y * width + x) * 4
            return tuple(pixels[start:start + 4])

        self.assertEqual(pixel(0, 0), (255, 0, 0, 255))
        self.assertEqual(pixel(1, 0), (0, 255, 0, 255))
        self.assertEqual(pixel(2, 0), (0, 0, 255, 255))
        self.assertEqual(pixel(3, 0), (255, 255, 255, 255))
        self.assertEqual(pixel(0, 1), (0, 0, 0, 255))
        self.assertEqual(pixel(1, 1), (17, 34, 51, 0))
        self.assertEqual(pixel(2, 1), (17, 34, 51, 146))
        self.assertEqual(pixel(3, 1), (17, 34, 51, 255))
        self.assertEqual(pixel(4, 0), (0, 255, 0, 255))
        self.assertEqual(pixel(7, 3), (0, 255, 0, 255))

    def test_partial_tiles_are_cropped_to_declared_dimensions(self):
        width, height, rgba = item_icons.decode_tpl(texture(5, 3))
        self.assertEqual((width, height, len(rgba)), (5, 3, 60))
        self.assertEqual(rgba[16:20], bytes((0, 255, 0, 255)))

    def test_invalid_texture_headers_formats_and_bounds_are_rejected(self):
        cases = [b'', texture()[:-1]]
        for offset, fmt, value in ((0, '>I', 0), (4, '>I', 0), (8, '>I', 0xFFFFFFFF),
                                   (12, '>I', 0xFFFFFF), (16, '>I', 1),
                                   (20, '>H', 0), (22, '>H', 129),
                                   (24, '>I', 6), (28, '>I', 16)):
            bad = bytearray(texture())
            struct.pack_into(fmt, bad, offset, value)
            cases.append(bytes(bad))
        for data in cases:
            with self.subTest(size=len(data)), self.assertRaises(ValueError):
                item_icons.decode_tpl(data)

    def test_original_and_dimmed_pngs_load_in_tk_with_transparency(self):
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(str(error))
        try:
            root.withdraw()
            width, height, pixels = item_icons.decode_tpl(texture())
            normal = tk.PhotoImage(master=root, data=item_icons.png_bytes(width, height, pixels), format='png')
            dim = tk.PhotoImage(master=root, data=item_icons.png_bytes(width, height, pixels, dim=True), format='png')
            self.assertEqual((normal.width(), normal.height()), (8, 4))
            self.assertEqual(normal.get(0, 0), (255, 0, 0))
            self.assertNotEqual(dim.get(0, 0), normal.get(0, 0))
            self.assertTrue(normal.transparency_get(1, 1))
            self.assertTrue(dim.transparency_get(1, 1))
            self.assertFalse(normal.transparency_get(0, 0))
        finally:
            root.destroy()

    def test_loader_maps_all_inventory_icons_and_korean_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            self.assertEqual(item_icons.load_icons(base, 'RMCE01'), {})
            for game_id in ('RMCE01', 'RMCK01'):
                target = base / disc.item_icon_archive(game_id)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(archive())
                icons = item_icons.load_icons(base, game_id)
                self.assertEqual(set(icons), set(range(19)))
                self.assertTrue(all(on.startswith(b'\x89PNG') and on != off for on, off in icons.values()))
            self.assertEqual(item_icons.TEXTURES[5], 'tt_item_kinoko_3.tpl')
            self.assertEqual(item_icons.TEXTURES[18], 'item_banana_3.tpl')
            raw = u8.replace_files(yaz0.decompress(archive()), {'game_image/timg/tt_item_star.tpl': b'bad'})
            (base / disc.item_icon_archive('RMCE01')).write_bytes(yaz0.compress(raw))
            with self.assertRaises(ValueError):
                item_icons.load_icons(base, 'RMCE01')

    def test_existing_import_is_augmented_once_without_replacing_other_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            original = cache / 'Race/Common.szs'
            original.parent.mkdir()
            original.write_bytes(b'keep original game data')

            def extract(args):
                stage = Path(args[args.index('-o') + 1])
                target = stage / 'DATA/files' / args[args.index('-s') + 1]
                target.parent.mkdir(parents=True)
                target.write_bytes(archive())
                return Mock(returncode=0, stdout='', stderr='')

            with patch.object(disc, 'read_game_id', return_value='RMCE01'), \
                    patch.object(disc, '_run', side_effect=extract) as run:
                result = disc.cache_item_icon_archive(cache / 'tool', cache / 'disc', cache, 'RMCE01')
                self.assertEqual(len(item_icons.load_icons(cache, 'RMCE01')), 19)
                self.assertEqual(disc.cache_item_icon_archive(cache / 'tool', cache / 'disc', cache, 'RMCE01'), result)
                run.assert_called_once()
            self.assertEqual(original.read_bytes(), b'keep original game data')
            self.assertFalse(list(cache.glob('.item-icons-*')))

    def test_failed_or_wrong_region_icon_import_keeps_existing_game_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            with patch.object(disc, 'read_game_id', return_value='RMCP01'), patch.object(disc, '_run') as run:
                with self.assertRaisesRegex(disc.DiscError, 'region'):
                    disc.cache_item_icon_archive(cache / 'tool', cache / 'disc', cache, 'RMCE01')
                run.assert_not_called()
            with patch.object(disc, 'read_game_id', return_value='RMCE01'), \
                    patch.object(disc, '_run', return_value=Mock(returncode=1, stderr='failed', stdout='')):
                with self.assertRaisesRegex(disc.DiscError, 'Could not load'):
                    disc.cache_item_icon_archive(cache / 'tool', cache / 'disc', cache, 'RMCE01')
            self.assertFalse((cache / disc.item_icon_archive('RMCE01')).exists())
            self.assertFalse(list(cache.glob('.item-icons-*')))

    def test_editor_renders_original_images_and_switches_to_dimmed_image(self):
        from vehiclegarage.item_rules_editor import ItemRulesEditor
        try:
            app = tk.Tk()
        except tk.TclError as error:
            self.skipTest(str(error))
        try:
            app.withdraw()
            with tempfile.TemporaryDirectory() as tmp:
                base = Path(tmp)
                app.settings = Settings(game_id='RMCE01', item_editor_tables={'default': 12})
                app.cache = base / 'cache'
                app.garages = Garages(base)
                app.window_positions = Mock()
                game = app.cache / 'RMCE01'
                common = game / 'Race/Common.szs'
                common.parent.mkdir(parents=True)
                common.write_bytes(yaz0.compress(build_u8({'ItemSlot.bin': slots()})))
                target = game / disc.item_icon_archive('RMCE01')
                target.parent.mkdir(parents=True)
                target.write_bytes(archive())
                editor = ItemRulesEditor(app, Mock())
                self.assertEqual(len(editor.icon_images), 19)
                canvas = editor.switch_cards[0]['icon']
                self.assertEqual(canvas.type(canvas.find_all()[0]), 'image')
                self.assertEqual(canvas.itemcget(canvas.find_all()[0], 'image'), str(editor.icon_images[0][0]))
                editor._render_switches()
                canvas = editor.switch_cards[1]['icon']
                self.assertEqual(canvas.itemcget(canvas.find_all()[0], 'image'), str(editor.icon_images[1][1]))
                editor.destroy()
        finally:
            app.destroy()
