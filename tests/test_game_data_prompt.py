import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from tests import destroy_tk_app
from vehiclegarage import disc
from vehiclegarage.app import GarageApp
from vehiclegarage.settings import Settings


def complete_cache(folder, game_id):
    for archive in disc.required_archives(game_id):
        path = folder / archive
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'original')


def startup_app(root):
    return SimpleNamespace(
        settings=Settings(game_id='RMCE01'), cache=root / 'cache', stock=object(),
        _launch_game_id='RMCE01', _startup_import_checked=False, _importing=False,
        disc_var=Mock(get=Mock(return_value='')), tool_var=Mock(get=Mock(return_value='')),
        show_page=Mock(), setup_status=Mock(), _import_game=Mock(),
    )


class GameDataPromptTests(unittest.TestCase):
    def test_required_file_check_handles_all_regions_missing_and_empty_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for game_id in ('RMCE01', 'RMCP01', 'RMCJ01', 'RMCK01'):
                folder = root / game_id
                complete_cache(folder, game_id)
                self.assertEqual(disc.missing_game_data(folder, game_id), [])
                icons = disc.item_icon_archive(game_id)
                (folder / icons).unlink()
                self.assertEqual(disc.missing_game_data(folder, game_id), [icons])
                (folder / disc.LAP_MODULE).write_bytes(b'')
                self.assertEqual(set(disc.missing_game_data(folder, game_id)), {icons, disc.LAP_MODULE})

    def test_complete_import_first_launch_changed_game_and_active_import_do_not_prompt(self):
        with tempfile.TemporaryDirectory() as tmp, patch('vehiclegarage.app.ConfirmDialog') as dialog:
            root = Path(tmp)
            app = startup_app(root)
            complete_cache(app.cache / app.settings.game_id, app.settings.game_id)
            GarageApp._check_game_data_on_launch(app)
            app = startup_app(root)
            app._launch_game_id = ''
            GarageApp._check_game_data_on_launch(app)
            app = startup_app(root)
            app.settings.game_id = 'RMCP01'
            GarageApp._check_game_data_on_launch(app)
            app = startup_app(root)
            app._importing = True
            GarageApp._check_game_data_on_launch(app)
            dialog.assert_not_called()

    def test_declining_is_once_per_launch_and_does_not_import_or_modify_files(self):
        with tempfile.TemporaryDirectory() as tmp, patch('vehiclegarage.app.ConfirmDialog') as dialog:
            app = startup_app(Path(tmp))
            sentinel = app.cache / 'RMCE01/Race/Common.szs'
            sentinel.parent.mkdir(parents=True)
            sentinel.write_bytes(b'keep cached files')
            dialog.return_value.result = False
            GarageApp._check_game_data_on_launch(app)
            GarageApp._check_game_data_on_launch(app)
            dialog.assert_called_once()
            self.assertIn('saved garages', dialog.call_args.args[2])
            app._import_game.assert_not_called()
            app.show_page.assert_not_called()
            self.assertEqual(sentinel.read_bytes(), b'keep cached files')

    def test_accepting_with_valid_saved_paths_starts_existing_import_flow(self):
        with tempfile.TemporaryDirectory() as tmp, patch('vehiclegarage.app.ConfirmDialog') as dialog:
            root = Path(tmp)
            app = startup_app(root)
            image, tool = root / 'game.rvz', root / 'DolphinTool.exe'
            image.touch()
            tool.touch()
            app.disc_var.get.return_value = str(image)
            app.tool_var.get.return_value = str(tool)
            dialog.return_value.result = True
            GarageApp._check_game_data_on_launch(app)
            self.assertEqual(dialog.call_args.args[3], 'IMPORT NOW')
            app.show_page.assert_called_once_with('setup')
            app._import_game.assert_called_once()

    def test_accepting_without_source_paths_opens_setup_for_selection(self):
        with tempfile.TemporaryDirectory() as tmp, patch('vehiclegarage.app.ConfirmDialog') as dialog:
            app = startup_app(Path(tmp))
            dialog.return_value.result = True
            GarageApp._check_game_data_on_launch(app)
            self.assertEqual(dialog.call_args.args[3], 'OPEN SETUP')
            app.show_page.assert_called_once_with('setup')
            app._import_game.assert_not_called()

    def test_unreadable_stock_data_and_failed_file_check_offer_reimport(self):
        with tempfile.TemporaryDirectory() as tmp, patch('vehiclegarage.app.ConfirmDialog') as dialog:
            app = startup_app(Path(tmp))
            complete_cache(app.cache / app.settings.game_id, app.settings.game_id)
            app.stock = None
            dialog.return_value.result = False
            GarageApp._check_game_data_on_launch(app)
            self.assertIn('could not be read', dialog.call_args.args[2])
            app._startup_import_checked = False
            with patch.object(disc, 'missing_game_data', side_effect=OSError('unreadable')):
                GarageApp._check_game_data_on_launch(app)
            self.assertIn('could not be checked', dialog.call_args.args[2])

    def test_real_launch_runs_prompt_after_window_initialization(self):
        try:
            probe = tk.Tk()
            probe.destroy()
        except tk.TclError as error:
            self.skipTest(str(error))
        with tempfile.TemporaryDirectory() as tmp, patch.object(GarageApp, '_autodetect_tool'), \
                patch.object(GarageApp, '_check_update'), patch('vehiclegarage.app.ConfirmDialog') as dialog:
            root = Path(tmp)
            Settings(game_id='RMCE01').save(root)
            dialog.return_value.result = False
            app = GarageApp(root)
            try:
                app.withdraw()
                dialog.assert_not_called()
                app.after(450, app.quit)
                app.mainloop()
                dialog.assert_called_once()
                self.assertEqual(dialog.call_args.args[1], 'Game data update needed')
            finally:
                destroy_tk_app(app)


if __name__ == '__main__':
    unittest.main()
