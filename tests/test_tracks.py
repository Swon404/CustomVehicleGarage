import tempfile
import tkinter as tk
import unittest
import zipfile
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from xml.etree import ElementTree

from tests.test_archives import build_u8
from tests.test_kmp import course_kmp
from tests import destroy_tk_app
from vehiclegarage import cli, export, tracks, yaz0
from vehiclegarage.app import GarageApp
from vehiclegarage.settings import Settings
from vehiclegarage.track_browser import TrackBrowser


def course(marker=b"main"):
    return yaz0.compress(build_u8({
        "course.kmp": marker, "course.kcl": b"collision", "course_model.brres": b"bres",
    }))


class TrackTests(unittest.TestCase):
    def test_cli_build_includes_only_active_names_when_tracks_enabled(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "course.szs"
            source.write_bytes(course())
            library = tracks.Library(root)
            active = library.import_file(source, "Active")
            inactive = library.import_file(source, "Inactive")
            active.slot, active.enabled, active.game_name = 0, True, "New name"
            inactive.slot, inactive.game_name = 1, "Not active"
            library.save([active, inactive])
            settings = Settings(game_id="RMCE01", include_tracks=True)
            args = SimpleNamespace(data=str(root), disc=None, dolphintool=None, out=str(root / "out"))
            with patch("vehiclegarage.cli.export.build_mod", return_value=root / "out") as build:
                settings.save(root)
                self.assertEqual(cli.build(args), 0)
                self.assertEqual(build.call_args.kwargs["track_names"], {0: "New name"})
                self.assertEqual(len(build.call_args.kwargs["track_files"]), 2)
                settings.include_tracks = False
                settings.save(root)
                self.assertEqual(cli.build(args), 0)
                self.assertEqual(build.call_args.kwargs["track_names"], {})
                self.assertIsNone(build.call_args.kwargs["track_files"])

    def test_game_names_are_optional_validated_and_only_active_names_are_exported(self):
        original = tracks.Track(id="a" * 32, name="Track", digest="b" * 64)
        old_record = asdict(original)
        del old_record["game_name"]
        self.assertEqual(tracks.Track.from_json(old_record).game_name, "")
        original.slot, original.enabled, original.game_name = 0, True, "New name"
        disabled = tracks.Track(id="c" * 32, name="Off", digest="b" * 64,
                                slot=1, game_name="Unused")
        unnamed = tracks.Track(id="d" * 32, name="Stock name", digest="b" * 64,
                               slot=2, enabled=True)
        self.assertEqual(tracks.active_game_names([original, disabled, unnamed]), {0: "New name"})
        with tempfile.TemporaryDirectory() as temp:
            library = tracks.Library(Path(temp))
            library.save([original, disabled, unnamed])
            self.assertEqual(library.all()[0].game_name, "New name")
            original.game_name = "Bad\nname"
            with self.assertRaisesRegex(ValueError, "printable"):
                library.save([original])

    def test_lap_overrides_patch_both_variants_and_preserve_default_tracks(self):
        def archive(laps):
            return yaz0.compress(build_u8({
                "course.kmp": course_kmp(laps), "course.kcl": b"collision", "course_model.brres": b"model",
            }))

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            first = root / "first.szs"
            first.write_bytes(archive(3))
            first.with_name("first_d.szs").write_bytes(archive(3))
            second = root / "second.szs"
            second.write_bytes(archive(7))
            library = tracks.Library(root / "data")
            one = library.import_file(first)
            two = library.import_file(second)
            one.slot, one.enabled, one.laps = 0, True, 5
            two.slot, two.enabled = 1, True
            library.save([one, two])
            self.assertTrue(tracks.needs_lap_patch(library.all()))
            result = library.outputs()
            from vehiclegarage import u8
            self.assertEqual([u8.read_file(yaz0.decompress(data), "course.kmp")[28] for _, data in result],
                             [5, 5, 3, 3])
            self.assertEqual(first.read_bytes(), archive(3))
            one.laps = None
            self.assertFalse(tracks.needs_lap_patch([one, two]))
            self.assertEqual(library.outputs([one, two])[2][1], second.read_bytes())
            one.laps = 10
            with self.assertRaisesRegex(ValueError, "between 1 and 9"):
                library.save([one, two])

    def test_invalid_kmp_is_reported_for_custom_laps(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "course.szs"
            source.write_bytes(course())
            library = tracks.Library(Path(temp) / "data")
            item = library.import_file(source)
            item.slot, item.enabled, item.laps = 0, True, 5
            with self.assertRaisesRegex(ValueError, "cannot set laps"):
                library.outputs([item])

    def test_import_assign_and_install_replaces_both_course_variants(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "course.szs"
            source.write_bytes(course())
            source.with_name("course_d.szs").write_bytes(course(b"split"))
            library = tracks.Library(root / "data")
            item = library.import_file(source, "My track", tags="Retro, 3DS")
            item.slot, item.enabled = 0, True
            library.save([item])
            self.assertEqual(library.all()[0].tags, "Retro, 3DS")
            outputs = library.outputs()
            self.assertEqual([name for name, _ in outputs],
                             ["Race/Course/beginner_course.szs", "Race/Course/beginner_course_d.szs"])
            self.assertEqual(outputs[1][1], course(b"split"))
            out = root / "out"
            export.install_mod(root / "empty", "RMCE01", [], [out], track_files=outputs)
            xml = ElementTree.parse(out / "riivolution" / "CustomVehicleGarage.xml")
            self.assertEqual(len(xml.findall(".//file")), 2)
            self.assertEqual((out / export.MOD_FOLDER / outputs[0][0]).read_bytes(), outputs[0][1])
            export.install_mod(root / "empty", "RMCE01", [], [out])
            self.assertFalse((out / export.MOD_FOLDER / outputs[0][0]).exists())

    def test_conflicts_are_rejected_and_missing_multiplayer_uses_main(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "track.szs"
            source.write_bytes(course())
            library = tracks.Library(root / "data")
            a = library.import_file(source, "A")
            b = library.import_file(source, "B")
            a.slot = b.slot = 3
            a.enabled = b.enabled = True
            with self.assertRaisesRegex(ValueError, "deactivate"):
                library.save([a, b])
            b.enabled = False
            library.save([a, b])
            self.assertEqual(library.outputs()[0][1], library.outputs()[1][1])

    def test_import_rejects_bad_ambiguous_and_unsafe_archives(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            library = tracks.Library(root / "data")
            bad = root / "bad.szs"
            bad.write_bytes(yaz0.compress(build_u8({"not-track": b"x"})))
            with self.assertRaisesRegex(ValueError, "missing"):
                library.import_file(bad)
            archive = root / "pack.zip"
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("a.szs", course())
                z.writestr("b.szs", course())
            with self.assertRaisesRegex(ValueError, "multiple tracks"):
                library.import_file(archive)
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("../course.szs", course())
            with self.assertRaisesRegex(ValueError, "unsafe"):
                library.import_file(archive)
            self.assertEqual(library.all(), [])

    def test_imports_multiple_tracks_and_pairs_multiplayer_files(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            archive = root / "pack.zip"
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("first/course.szs", course(b"first"))
                z.writestr("first/course_d.szs", course(b"split"))
                z.writestr("second/course.szs", course(b"second"))
                z.writestr("notes.txt", "notes")
            library = tracks.Library(root / "data")
            items = library.import_files(archive, "Catalogue title", "Creator", "source", "Retro")
            self.assertEqual([x.name for x in items], ["first course", "second course"])
            self.assertEqual([x.game_name for x in items], ["first course", "second course"])
            self.assertEqual([x.name for x in library.all()], [x.name for x in items])
            self.assertTrue(all(not x.enabled and x.slot is None and not x.author for x in items))
            self.assertTrue(all(x.source == "source" and x.tags == "Retro" for x in items))
            self.assertEqual((library.files / (items[0].multiplayer_digest + ".szs")).read_bytes(), course(b"split"))
            self.assertEqual(items[1].multiplayer_digest, "")

    def test_import_uses_catalogue_or_track_filename_for_both_names(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            library = tracks.Library(root / "data")
            source = root / "Moonlight_Road.szs"
            source.write_bytes(course())
            item = library.import_file(source)
            self.assertEqual((item.name, item.game_name), ("Moonlight Road", "Moonlight Road"))
            item = library.import_file(source, "Wiki Title")
            self.assertEqual((item.name, item.game_name), ("Wiki Title", "Wiki Title"))
            archive = root / "Download_Pack.zip"
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("folder/Actual_Track.szs", course())
            item = library.import_file(archive)
            self.assertEqual((item.name, item.game_name), ("Actual Track", "Actual Track"))
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("beginner_course.szs", course())
            item = library.import_file(archive)
            self.assertEqual((item.name, item.game_name), ("Download Pack", "Download Pack"))
            self.assertEqual(library.all()[-1].game_name, "Download Pack")

    def test_import_rejects_names_that_cannot_be_used_in_game_before_saving(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            archive = root / "pack.zip"
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("bad\nname.szs", course())
            library = tracks.Library(root / "data")
            with self.assertRaisesRegex(ValueError, "rename"):
                library.import_file(archive)
            self.assertEqual(library.all(), [])
            self.assertFalse(library.files.exists())

    def test_multi_track_import_is_atomic_for_invalid_or_ambiguous_entries(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            archive = root / "pack.zip"
            library = tracks.Library(root / "data")
            for entries, error in (
                ([("first.szs", course()), ("bad.szs", b"bad")], "bad:"),
                ([("first.szs", course()), ("orphan_d.szs", course())], "without its main"),
                ([("First.szs", course()), ("first.SZS", course())], "duplicate track path"),
                ([("first.szs", course()), ("../second.szs", course())], "unsafe"),
            ):
                with self.subTest(error=error):
                    with zipfile.ZipFile(archive, "w") as z:
                        for name, data in entries:
                            z.writestr(name, data)
                    with self.assertRaisesRegex(ValueError, error):
                        library.import_files(archive)
                    self.assertEqual(library.all(), [])

    def test_browser_confirms_multiple_saved_tracks(self):
        browser = SimpleNamespace(winfo_exists=lambda: True, status=Mock(), changed=Mock())
        items = [SimpleNamespace(name="First"), SimpleNamespace(name="Second")]
        with patch("vehiclegarage.track_browser.messagebox.showinfo") as confirmation:
            TrackBrowser._done(browser, items, None)
        self.assertIn("2 tracks", confirmation.call_args.args[1])
        self.assertIn("My Tracks", confirmation.call_args.args[1])
        browser.changed.assert_called_once()

    def test_checksum_failure_prevents_install(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "course.szs"
            source.write_bytes(course())
            library = tracks.Library(root / "data")
            item = library.import_file(source)
            item.slot, item.enabled = 1, True
            library.save([item])
            (library.files / (item.digest + ".szs")).write_bytes(b"damaged")
            with self.assertRaisesRegex(ValueError, "checksum"):
                library.outputs()

    def test_catalogue_paginates_and_caches_category_tags(self):
        def api(params):
            if params["cmtitle"].endswith("Custom") and "cmcontinue" not in params:
                return {"query": {"categorymembers": [{"title": "First"}]}, "continue": {"cmcontinue": "next"}}
            if params["cmtitle"].endswith("Custom"):
                return {"query": {"categorymembers": [{"title": "Second"}]}}
            if params["cmtitle"].endswith("Retro"):
                return {"query": {"categorymembers": [{"title": "First"}]}}
            return {"query": {"categorymembers": []}}
        with tempfile.TemporaryDirectory() as temp, patch("vehiclegarage.textures._api", side_effect=api):
            cache = Path(temp)
            result = tracks.catalogue(cache)
            self.assertEqual(result["First"], ["Custom", "Retro"])
            self.assertEqual(result["Second"], ["Custom"])
            self.assertEqual(tracks.catalogue(cache), result)
            self.assertEqual(tracks.search_terms("Mario Kart 7"), ["3ds"])

    def test_track_page_extracts_creator_preview_and_download(self):
        html = ('<table class="textbox float-right"><tr><td><img src="https://library.mkwiiki.org/a.jpg"></td></tr>'
                '<tr><th>Creator:</th><td>Example Creator</td></tr>'
                '<tr><th>Download:</th><td><a href="https://example.com/track.zip">Download</a></td></tr></table>')
        with tempfile.TemporaryDirectory() as temp, patch(
            "vehiclegarage.textures._api", return_value={"parse": {"text": {"*": html}}}
        ):
            result = tracks.page_details("Example", Path(temp))
        self.assertEqual(result["author"], "Example Creator")
        self.assertEqual(result["preview"], "https://library.mkwiiki.org/a.jpg")
        self.assertEqual(result["downloads"], ["https://example.com/track.zip"])

    def test_invalid_export_path_does_not_replace_installed_mod(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            out = root / "out"
            export.install_mod(root, "RMCE01", [], [out])
            xml = out / "riivolution" / "CustomVehicleGarage.xml"
            previous = xml.read_bytes()
            with self.assertRaisesRegex(ValueError, "Invalid track output path"):
                export.install_mod(root, "RMCE01", [], [out], track_files=[("../bad.szs", b"x")])
            self.assertEqual(xml.read_bytes(), previous)

    def test_ui_replaces_active_track_only_after_confirmation(self):
        try:
            probe = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk display unavailable: {error}")
        probe.destroy()
        with tempfile.TemporaryDirectory() as temp, \
                patch.object(GarageApp, "_autodetect_tool"), patch.object(GarageApp, "_check_update"), \
                patch("vehiclegarage.app.messagebox.askyesno", return_value=True) as split_screen, \
                patch("vehiclegarage.app.ConfirmDialog") as confirm:
            root = Path(temp)
            source = root / "course.szs"
            source.write_bytes(course())
            app = GarageApp(root)
            try:
                first = app.track_library.import_file(source, "First")
                second = app.track_library.import_file(source, "Second")
                app._navigate("tracks")
                app.update()
                self.assertEqual(len(app.track_slots.get_children()), 32)
                self.assertTrue(app.include_tracks.get())
                app.track_slots.selection_set("0")
                app.saved_tracks.selection_set(first.id)
                app._activate_track()
                app.saved_tracks.selection_set(second.id)
                confirm.return_value.result = False
                app._activate_track()
                self.assertEqual([x.name for x in app.track_library.all() if x.enabled], ["First"])
                confirm.return_value.result = True
                split_screen.return_value = False
                app._activate_track()
                self.assertEqual([x.name for x in app.track_library.all() if x.enabled], ["First"])
                split_screen.return_value = True
                app._activate_track()
                self.assertEqual([x.name for x in app.track_library.all() if x.enabled], ["Second"])
                self.assertEqual({x.name for x in app.track_library.all()}, {"First", "Second"})
                app.include_tracks.set(True)
                app._refresh_install_summary()
                self.assertIn("1 active custom track", app.install_summary.cget("text"))
            finally:
                destroy_tk_app(app)

    def test_restore_stock_uses_left_slot_even_with_other_saved_track_selected(self):
        try:
            probe = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk display unavailable: {error}")
        probe.destroy()
        with tempfile.TemporaryDirectory() as temp, \
                patch.object(GarageApp, "_autodetect_tool"), patch.object(GarageApp, "_check_update"), \
                patch("vehiclegarage.app.messagebox.showinfo") as info:
            root = Path(temp)
            source = root / "course.szs"
            source.write_bytes(course())
            app = GarageApp(root)
            try:
                first = app.track_library.import_file(source, "First")
                second = app.track_library.import_file(source, "Second")
                first.slot, first.enabled = 0, True
                second.slot, second.enabled = 1, True
                app.track_library.put(first)
                app.track_library.put(second)
                app._refresh_tracks()
                app.track_slots.selection_set("0")
                app.saved_tracks.selection_set(second.id)
                app._restore_track_slot()
                self.assertEqual([x.name for x in app.track_library.all() if x.enabled], ["Second"])
                self.assertEqual(app.track_slots.item("0", "values")[0], "Stock")
                app._restore_track_slot()
                info.assert_called_once()
                self.assertEqual(len(app.track_library.all()), 2)
            finally:
                destroy_tk_app(app)

    def test_replacement_checks_stale_slot_and_preserves_library_on_save_failure(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "course.szs"
            source.write_bytes(course())
            library = tracks.Library(root)
            first = library.import_file(source, "First")
            second = library.import_file(source, "Second")
            library.activate(first.id, 0, None)
            with self.assertRaisesRegex(ValueError, "slot changed"):
                library.activate(second.id, 0, None)
            with patch.object(library, "save", side_effect=OSError("disk full")):
                with self.assertRaisesRegex(OSError, "disk full"):
                    library.activate(second.id, 0, first.id)
            self.assertEqual([x.name for x in library.all() if x.enabled], ["First"])

    def test_track_actions_fit_at_minimum_window_size(self):
        try:
            probe = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk display unavailable: {error}")
        probe.destroy()
        with tempfile.TemporaryDirectory() as temp, \
                patch.object(GarageApp, "_autodetect_tool"), patch.object(GarageApp, "_check_update"):
            app = GarageApp(Path(temp))
            try:
                app.geometry("900x640")
                app._navigate("tracks")
                app.update()
                actions = next(widget for widget in app.pages["tracks"].winfo_children()
                               if any(child.winfo_class() == "TButton" and child.cget("text") == "ACTIVATE FOR SLOT"
                                      for child in widget.winfo_children()))
                for button in actions.winfo_children():
                    self.assertTrue(button.winfo_ismapped())
                    self.assertGreaterEqual(button.winfo_height(), button.winfo_reqheight())
                    self.assertLessEqual(button.winfo_rooty() + button.winfo_height(),
                                         app.winfo_rooty() + app.winfo_height())
                    self.assertLessEqual(button.winfo_rootx() + button.winfo_width(),
                                         app.winfo_rootx() + app.winfo_width())
                heading = app.track_slots.master.winfo_children()[0]
                for widget in heading.winfo_children():
                    self.assertTrue(widget.winfo_ismapped())
                    self.assertGreaterEqual(widget.winfo_width(), widget.winfo_reqwidth())
            finally:
                destroy_tk_app(app)

    def test_track_selection_shows_slot_and_saved_track_details(self):
        try:
            probe = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk display unavailable: {error}")
        probe.destroy()
        with tempfile.TemporaryDirectory() as temp, \
                patch.object(GarageApp, "_autodetect_tool"), patch.object(GarageApp, "_check_update"):
            root = Path(temp)
            source = root / "fig8.szs"
            source.write_bytes(course())
            app = GarageApp(root)
            try:
                item = app.track_library.import_file(source, "Figure Eight")
                item.game_name, item.laps = "fig8", 1
                app.track_library.put(item)
                app.track_library.activate(item.id, 0, None)
                app._refresh_tracks()
                app.track_slots.selection_set("1")
                app.saved_tracks.selection_set(item.id)
                app.update()
                self.assertIn("Moo Moo Meadows", app.track_slot_summary.cget("text"))
                self.assertIn("Currently: Stock track", app.track_slot_summary.cget("text"))
                details = app.track_summary.cget("text")
                self.assertIn("SAVED TRACK: Figure Eight", details)
                self.assertIn("In-game name: fig8", details)
                self.assertIn("Active in Luigi Circuit", details)
                self.assertIn("Laps: 1", details)
                item = next(entry for entry in app.track_library.all() if entry.id == item.id)
                item.game_name = ""
                app.track_library.put(item)
                app.track_library.restore_stock(0)
                app._refresh_tracks()
                self.assertIn("In-game name: (stock name)", app.track_summary.cget("text"))
                self.assertIn("Not active", app.track_summary.cget("text"))
                app.track_search.set("nothing matches")
                self.assertIn("None selected", app.track_summary.cget("text"))
            finally:
                destroy_tk_app(app)

    def test_edit_game_name_saves_and_can_clear_the_name(self):
        try:
            probe = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk display unavailable: {error}")
        probe.destroy()
        with tempfile.TemporaryDirectory() as temp, \
                patch.object(GarageApp, "_autodetect_tool"), patch.object(GarageApp, "_check_update"), \
                patch("vehiclegarage.app.StringDialog",
                      side_effect=[SimpleNamespace(result=" New name "), SimpleNamespace(result="")]):
            root = Path(temp)
            source = root / "course.szs"
            source.write_bytes(course())
            app = GarageApp(root)
            try:
                item = app.track_library.import_file(source)
                app._refresh_tracks()
                app.saved_tracks.selection_set(item.id)
                app._edit_track_name()
                self.assertEqual(app.track_library.all()[0].game_name, "New name")
                app._edit_track_name()
                self.assertEqual(app.track_library.all()[0].game_name, "")
            finally:
                destroy_tk_app(app)

    def test_edit_laps_saves_clears_and_rejects_invalid_values(self):
        try:
            probe = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk display unavailable: {error}")
        probe.destroy()
        with tempfile.TemporaryDirectory() as temp, \
                patch.object(GarageApp, "_autodetect_tool"), patch.object(GarageApp, "_check_update"), \
                patch("vehiclegarage.app.StringDialog", side_effect=[
                    SimpleNamespace(result="5"), SimpleNamespace(result="10"), SimpleNamespace(result=""),
                ]), patch("vehiclegarage.app.messagebox.showerror") as error:
            root = Path(temp)
            source = root / "course.szs"
            source.write_bytes(course())
            app = GarageApp(root)
            try:
                item = app.track_library.import_file(source)
                app._refresh_tracks()
                app.saved_tracks.selection_set(item.id)
                app._edit_track_laps()
                self.assertEqual(app.track_library.all()[0].laps, 5)
                app._edit_track_laps()
                error.assert_called_once()
                self.assertEqual(app.track_library.all()[0].laps, 5)
                app._edit_track_laps()
                self.assertIsNone(app.track_library.all()[0].laps)
            finally:
                destroy_tk_app(app)

    def test_browser_search_and_import_keep_creator_and_tags(self):
        try:
            probe = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk display unavailable: {error}")
        probe.destroy()
        with tempfile.TemporaryDirectory() as temp, \
                patch.object(GarageApp, "_autodetect_tool"), patch.object(GarageApp, "_check_update"), \
                patch("vehiclegarage.tracks.catalogue", return_value={"3DS Course": ["Retro"], "Other": ["Custom"]}), \
                patch("vehiclegarage.tracks.page_details", return_value={
                    "title": "3DS Course", "author": "Creator", "url": "https://mkwiiki.org/wiki/Course",
                    "downloads": ["https://example.com/course.zip"], "preview": "",
                }), patch("vehiclegarage.track_browser.messagebox.showinfo") as confirmation:
            root = Path(temp)
            source = root / "course.szs"
            source.write_bytes(course())
            app = GarageApp(root)
            try:
                app._run_in_background = lambda work, done: done(work(), None)
                browser = TrackBrowser(app, app.track_library, app._refresh_tracks)
                browser.search.set("Mario Kart 7")
                self.assertEqual(browser.visible, ["3DS Course"])
                browser.listbox.selection_set(0)
                browser._selected()
                self.assertIn("Creator: Creator", browser.info.cget("text"))
                self.assertIn("Wiki source: https://mkwiiki.org/wiki/Course", browser.info.cget("text"))
                self.assertIn("Download site: example.com", browser.info.cget("text"))
                app._choose_path = Mock(return_value=str(source))
                browser._import()
                item = app.track_library.all()[0]
                self.assertEqual(item.author, "Creator")
                self.assertEqual(item.game_name, "3DS Course")
                self.assertTrue(tracks.matches_search(item.tags, "Mario Kart 7"))
                confirmation.assert_called_once()
                self.assertIn("3DS Course", confirmation.call_args.args[1])
                self.assertIn("My Tracks", confirmation.call_args.args[1])
                self.assertEqual(confirmation.call_args.kwargs["parent"], browser)
                pack = root / "pack.zip"
                with zipfile.ZipFile(pack, "w") as archive:
                    archive.writestr("first.szs", course(b"first"))
                    archive.writestr("second.szs", course(b"second"))
                app._choose_path.return_value = str(pack)
                browser._import()
                self.assertEqual([x.name for x in app.track_library.all()],
                                 ["3DS Course", "first", "second"])
                self.assertEqual([x.game_name for x in app.track_library.all()],
                                 ["3DS Course", "first", "second"])
                self.assertIn("2 tracks", confirmation.call_args.args[1])
                browser.geometry("760x500")
                browser.update()
                credits = next(widget for widget in browser.info.master.master.master.winfo_children()
                               if any(child.winfo_class() == "TButton" and child.cget("text") == "OPEN WIIKI"
                                      for child in widget.winfo_children()))
                self.assertTrue(any("Custom Mario Kart Wiiki" in child.cget("text")
                                    for child in credits.winfo_children() if child.winfo_class() == "TLabel"))
                for child in credits.winfo_children():
                    if child.winfo_class() == "TButton":
                        self.assertTrue(child.winfo_ismapped())
                        self.assertLessEqual(child.winfo_rootx() + child.winfo_width(),
                                             browser.winfo_rootx() + browser.winfo_width())
                with patch("vehiclegarage.track_browser.webbrowser.open", return_value=True) as open_page:
                    for child in credits.winfo_children():
                        if child.winfo_class() == "TButton":
                            child.invoke()
                    self.assertEqual([call.args[0] for call in open_page.call_args_list],
                                     ["https://mkwiiki.org", "https://github.com/WiiListZ/mkwii-advanced-editor"])
                panel = browser.info.master
                buttons = [widget for widget in panel.winfo_children() if widget.winfo_class() == "TButton"]
                self.assertEqual(len(buttons), 3)
                for button in buttons:
                    self.assertTrue(button.winfo_ismapped())
                    self.assertGreaterEqual(button.winfo_height(), button.winfo_reqheight())
                close = next(widget for widget in browser.status.master.winfo_children()
                             if widget.winfo_class() == "TButton" and widget.cget("text") == "CLOSE")
                self.assertTrue(close.winfo_ismapped())
                close.invoke()
                self.assertFalse(browser.winfo_exists())
            finally:
                destroy_tk_app(app)

    def test_download_page_uses_creator_link_or_wiki_fallback(self):
        from types import SimpleNamespace

        browser = SimpleNamespace(details={"url": "https://mkwiiki.org/wiki/Track",
                                           "downloads": ["https://example.com/track.zip"]}, status=Mock())
        with patch("vehiclegarage.track_browser.webbrowser.open", return_value=True) as open_page, \
                patch("vehiclegarage.track_browser.messagebox.showinfo") as info:
            TrackBrowser._open_download(browser)
            open_page.assert_called_with("https://example.com/track.zip")
            self.assertIn("import", browser.status.config.call_args.kwargs["text"].lower())
            browser.details["downloads"] = []
            TrackBrowser._open_download(browser)
            info.assert_called_once()
            open_page.assert_called_with("https://mkwiiki.org/wiki/Track")

    def test_browser_import_error_does_not_confirm_success(self):
        browser = SimpleNamespace(winfo_exists=lambda: True, status=Mock(), changed=Mock())
        with patch("vehiclegarage.track_browser.messagebox.showerror") as error, \
                patch("vehiclegarage.track_browser.messagebox.showinfo") as confirmation:
            TrackBrowser._done(browser, None, ValueError("Invalid track"))
        error.assert_called_once()
        confirmation.assert_not_called()
        browser.changed.assert_not_called()

    def test_browser_shows_import_progress_only_after_file_is_chosen(self):
        app = SimpleNamespace(_choose_path=Mock(return_value="course.szs"), _run_in_background=Mock())
        browser = SimpleNamespace(app=app, details=None, status=Mock(), _import_tags=Mock(return_value=""),
                                  _start_import=Mock(), import_extensions=TrackBrowser.import_extensions)
        TrackBrowser._import(browser)
        browser.status.config.assert_called_once_with(text="Importing track...")
        browser._start_import.assert_called_once()
        app._choose_path.return_value = ""
        browser.status.reset_mock()
        browser._start_import.reset_mock()
        TrackBrowser._import(browser)
        browser.status.config.assert_not_called()
        browser._start_import.assert_not_called()


if __name__ == "__main__":
    unittest.main()
