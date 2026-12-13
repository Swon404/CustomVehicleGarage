import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from vehiclegarage.app import GarageApp
from vehiclegarage.settings import Settings
from vehiclegarage.window_geometry import ConfirmDialog, StringDialog, WindowGeometry, fit_geometry


class PickerTests(unittest.TestCase):
    def test_tracks_enabled_by_default_but_saved_choice_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertTrue(Settings.load(root).include_tracks)
            (root / "settings.json").write_text('{"disc": "old.rvz"}', encoding="utf-8")
            self.assertTrue(Settings.load(root).include_tracks)
            Settings(include_tracks=False).save(root)
            self.assertFalse(Settings.load(root).include_tracks)

    def test_remembers_separate_folders_and_ignores_cancel(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            downloads = root / "Downloads"
            files = root / "Files"
            output = root / "Output"
            for folder in (downloads, files, output):
                folder.mkdir()
            app = SimpleNamespace(settings=Settings(), root_dir=root)
            with patch("vehiclegarage.settings.downloads_dir", return_value=downloads), \
                    patch("vehiclegarage.app.filedialog.askopenfilename", side_effect=[str(files / "pack.zip"), ""]) as open_file, \
                    patch("vehiclegarage.app.filedialog.askdirectory", return_value=str(output)):
                GarageApp._choose_path(app, "texture_import", is_file=True)
                self.assertEqual(open_file.call_args.kwargs["initialdir"], str(downloads))
                GarageApp._choose_path(app, "install_folder", is_file=False)
                app.settings = Settings.load(root)
                GarageApp._choose_path(app, "texture_import", is_file=True)
                self.assertEqual(open_file.call_args.kwargs["initialdir"], str(files))
                self.assertEqual(app.settings.recent_folders["texture_import"], str(files))
                self.assertEqual(app.settings.recent_folders["install_folder"], str(output))
                self.assertEqual(Settings.load(root).recent_folders, app.settings.recent_folders)

    def test_missing_folder_and_existing_settings_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "settings.json").write_text('{"disc": "old.rvz"}', encoding="utf-8")
            settings = Settings.load(root)
            settings.recent_folders["game_image"] = str(root / "missing")
            with patch("vehiclegarage.settings.downloads_dir", return_value=root):
                self.assertEqual(settings.picker_folder("game_image"), root)
                self.assertEqual(settings.picker_folder("game_image", str(root / "game.rvz"), True), root)
                self.assertEqual(settings.picker_folder("install_folder", str(root)), root)

    def test_save_failure_is_reported_without_discarding_selection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            settings = Settings()
            app = SimpleNamespace(settings=settings, root_dir=root)
            with patch("vehiclegarage.settings.downloads_dir", return_value=root), \
                    patch("vehiclegarage.app.filedialog.askopenfilename", return_value=str(root / "pack.zip")), \
                    patch.object(settings, "save", side_effect=OSError("disk full")), \
                    patch("vehiclegarage.app.messagebox.showwarning") as warning:
                self.assertEqual(GarageApp._choose_path(app, "texture_import", is_file=True), str(root / "pack.zip"))
                warning.assert_called_once()


class WindowGeometryTests(unittest.TestCase):
    def test_positions_fit_connected_or_missing_monitors(self):
        primary = (0, 0, 1920, 1080)
        left = (-1280, 0, 0, 1024)
        saved = [800, 600, -1100, 100]
        self.assertEqual(fit_geometry(saved, [primary, left]), saved)
        self.assertEqual(fit_geometry(saved, [primary]), [800, 600, 0, 100])
        self.assertEqual(fit_geometry([800, 600, 1800, 800], [primary]), [800, 600, 1120, 480])
        self.assertEqual(fit_geometry([2500, 1200, 100, 0], [primary]), [1920, 1080, 0, 0])
        spanning = [1000, 600, -500, 100]
        self.assertEqual(fit_geometry(spanning, [primary, left]), spanning)
        self.assertEqual(fit_geometry([800, 600, 1500, 100], [primary, primary]), [800, 600, 1120, 100])

    def test_invalid_geometry_is_rejected(self):
        for value in ([0, 100, 0, 0], [100, 100, "0", 0], [100, 100, True, 0], [100, 100, 0]):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "Invalid"):
                fit_geometry(value, [(0, 0, 1920, 1080)])
        with self.assertRaisesRegex(ValueError, "monitor"):
            fit_geometry([100, 100, 0, 0], [])

    def test_windows_save_and_restore_separate_geometry(self):
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk display unavailable: {error}")
        root.withdraw()
        try:
            with tempfile.TemporaryDirectory() as temp, \
                    patch("vehiclegarage.window_geometry.monitor_work_areas", return_value=[(0, 0, 1920, 1080)]):
                path = Path(temp)
                positions = WindowGeometry(Settings(), path)
                for key, geometry in (("first", "360x240+100+120"), ("second", "410x260+300+320")):
                    window = tk.Toplevel(root)
                    positions.remember(window, key)
                    window.geometry(geometry)
                    root.update()
                    window.destroy()
                loaded = Settings.load(path)
                self.assertEqual(loaded.window_geometries["first"], [360, 240, 100, 120])
                self.assertEqual(loaded.window_geometries["second"], [410, 260, 300, 320])
                window = tk.Toplevel(root)
                WindowGeometry(loaded, path).remember(window, "first")
                root.update()
                self.assertEqual((window.winfo_width(), window.winfo_height(), window.winfo_x(), window.winfo_y()),
                                 (360, 240, 100, 120))
                window.destroy()
        finally:
            root.destroy()

    def test_input_dialog_remembers_geometry_and_returns_text(self):
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk display unavailable: {error}")
        root.withdraw()
        try:
            with tempfile.TemporaryDirectory() as temp:
                path = Path(temp)
                positions = WindowGeometry(Settings(), path)

                def complete():
                    dialog = next(child for child in root.winfo_children() if isinstance(child, StringDialog))
                    self.assertEqual(dialog.cget("background"), "#07152d")
                    self.assertEqual(dialog.entry.winfo_class(), "TEntry")
                    buttons = [widget for child in dialog.winfo_children() for widget in child.winfo_children()
                               if widget.winfo_class() == "TButton"]
                    self.assertEqual({button.cget("style") for button in buttons},
                                     {"Primary.TButton", "Secondary.TButton"})
                    dialog.geometry("400x180+100+120")
                    root.update()
                    dialog.entry.delete(0, "end")
                    dialog.entry.insert(0, "Changed")
                    dialog.ok()

                root.after(100, complete)
                dialog = StringDialog(root, positions, "name", "Name", "Name:", "Original")
                self.assertEqual(dialog.result, "Changed")
                self.assertEqual(Settings.load(path).window_geometries["name"], [400, 180, 100, 120])
        finally:
            root.destroy()

    def test_confirmation_dialog_returns_replace_or_cancel(self):
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk display unavailable: {error}")
        root.withdraw()
        try:
            for button_name, expected in (("REPLACE", True), ("CANCEL", None)):
                def complete():
                    dialog = next(child for child in root.winfo_children() if isinstance(child, ConfirmDialog))
                    self.assertEqual(dialog.cget("background"), "#07152d")
                    buttons = [widget for child in dialog.winfo_children() for widget in child.winfo_children()
                               if widget.winfo_class() == "TButton"]
                    self.assertEqual({button.cget("style") for button in buttons},
                                     {"Primary.TButton", "Secondary.TButton"})
                    next(button for button in buttons if button.cget("text") == button_name).invoke()

                root.after(100, complete)
                self.assertEqual(ConfirmDialog(root, "Replace", "Replace this track?", "REPLACE").result, expected)
        finally:
            root.destroy()

    def test_maximized_and_minimized_geometry_is_not_saved(self):
        settings = Settings()
        positions = WindowGeometry(settings, Path("unused"))
        window = MagicMock()
        window.winfo_ismapped.return_value = True
        window.winfo_x.return_value = 100
        window.winfo_y.return_value = 120
        bindings = {}
        window.bind.side_effect = lambda name, callback, **kwargs: bindings.update({name: callback})
        with patch.object(settings, "save"):
            positions.remember(window, "test")
            window.state.return_value = "normal"
            bindings["<Configure>"](SimpleNamespace(widget=window, width=360, height=240))
            for state in ("zoomed", "iconic"):
                window.state.return_value = state
                bindings["<Configure>"](SimpleNamespace(widget=window, width=1920, height=1080))
            bindings["<Destroy>"](SimpleNamespace(widget=window))
        self.assertEqual(settings.window_geometries["test"], [360, 240, 100, 120])

    def test_monitor_error_is_reported(self):
        settings = Settings(window_geometries={"test": [360, 240, 100, 120]})
        window = MagicMock()
        window.winfo_screenwidth.return_value = 1920
        window.winfo_screenheight.return_value = 1080
        with patch("vehiclegarage.window_geometry.monitor_work_areas", side_effect=OSError("monitor error")), \
                patch("vehiclegarage.window_geometry.messagebox.showwarning") as warning:
            WindowGeometry(settings, Path("unused")).remember(window, "test")
        self.assertIn("monitor error", warning.call_args.args[1])
        window.geometry.assert_called_once_with("360x240+100+120")

    def test_save_failure_is_reported(self):
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk display unavailable: {error}")
        root.withdraw()
        try:
            settings = Settings()
            positions = WindowGeometry(settings, Path("unused"))
            with patch.object(settings, "save", side_effect=OSError("disk full")), \
                    patch("vehiclegarage.window_geometry.messagebox.showwarning") as warning:
                window = tk.Toplevel(root)
                positions.remember(window, "test")
                window.geometry("360x240+100+120")
                root.update()
                window.destroy()
                self.assertIn("disk full", warning.call_args.args[1])
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main()
