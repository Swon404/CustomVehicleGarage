from vehiclegarage.garages import Garages
import tempfile
import tkinter as tk
import unittest
import warnings
import zipfile
import queue
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from xml.etree import ElementTree

from tests import destroy_tk_app
from tests.test_archives import build_u8
from tests.test_export import fake_szs
from vehiclegarage import characters, cli, export, textures, yaz0
from vehiclegarage.app import GarageApp
from vehiclegarage.character_browser import CharacterBrowser, import_character_pack
from vehiclegarage.creations import Creation
from vehiclegarage.settings import Settings


def character_archive(marker=b"character") -> bytes:
    return yaz0.compress(build_u8({".": {"driver_model.brres": b"bres " + marker}}))


class CharacterTests(unittest.TestCase):
    def test_import_names_and_legacy_records(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "Moonlight_Mario.zip"
            with zipfile.ZipFile(source, "w") as archive:
                archive.writestr("mdf_kart-mr.szs", character_archive())
            library = characters.Library(root / "data")
            named = library.import_file(source, 0)
            wiki = library.import_file(source, 0, "Wiki Character")
            self.assertEqual((named.name, named.game_name), ("Moonlight Mario", "Moonlight Mario"))
            self.assertEqual((wiki.name, wiki.game_name), ("Wiki Character", "Wiki Character"))
            old_record = asdict(named)
            del old_record["game_name"]
            self.assertEqual(characters.CharacterPack.from_json(old_record).game_name, "")
            named.enabled = True
            self.assertEqual(characters.active_game_names([named, wiki]), {0: "Moonlight Mario"})
            named.game_name = "Bad\nname"
            with self.assertRaisesRegex(ValueError, "printable"):
                library.put(named)

    def test_edit_character_name_and_clear_to_stock(self):
        pack = characters.CharacterPack("a" * 32, "Saved", 0, {"mdf_kart-mr.szs": "b" * 64},
                                        game_name="Original")
        app = SimpleNamespace(_selected_character_pack=lambda: pack, window_positions=Mock(),
                              character_library=Mock(), _refresh_characters=Mock())
        with patch("vehiclegarage.app.StringDialog", return_value=SimpleNamespace(result="New name")):
            GarageApp._edit_character_name(app)
        self.assertEqual(pack.game_name, "New name")
        app.character_library.put.assert_called_once_with(pack)
        with patch("vehiclegarage.app.StringDialog", return_value=SimpleNamespace(result="")):
            GarageApp._edit_character_name(app)
        self.assertEqual(pack.game_name, "")

    def test_import_only_matching_slots_and_multiplayer_variants(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "pack.zip"
            with zipfile.ZipFile(source, "w") as archive:
                archive.writestr("Race/Kart/mdf_kart-mr.szs", character_archive())
                archive.writestr("Race/Kart/ma_bike-mr_4.szs", character_archive())
                archive.writestr("Race/Kart/sdf_kart-mr.szs", character_archive())
                archive.writestr("Race/Kart/mdf_kart-lg.szs", character_archive())
            library = characters.Library(root)
            pack = library.import_file(source, 0)
            self.assertEqual(set(pack.files), {"mdf_kart-mr.szs", "ma_bike-mr_4.szs"})
            self.assertFalse(pack.enabled)
            self.assertEqual(library.outputs(), [])
            pack.enabled = True
            library.put(pack)
            self.assertEqual([path for path, _ in library.outputs()],
                             ["Race/Kart/ma_bike-mr_4.szs", "Race/Kart/mdf_kart-mr.szs"])

    def test_import_rejects_bad_names_models_duplicates_and_unsafe_paths(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            library = characters.Library(root)
            source = root / "mdf_kart-lg.szs"
            source.write_bytes(character_archive())
            with self.assertRaisesRegex(ValueError, "No race archives"):
                library.import_file(source, 0)
            source = root / "mdf_kart-mr.szs"
            source.write_bytes(yaz0.compress(build_u8({".": {"vehicle.brres": b"bres vehicle"}})))
            with self.assertRaisesRegex(ValueError, "driver_model"):
                library.import_file(source, 0)
            source = root / "unsafe.zip"
            with zipfile.ZipFile(source, "w") as archive:
                archive.writestr("../mdf_kart-mr.szs", character_archive())
            with self.assertRaisesRegex(ValueError, "unsafe"):
                library.import_file(source, 0)
            with zipfile.ZipFile(source, "w") as archive:
                archive.writestr("one/mdf_kart-mr.szs", character_archive())
                archive.writestr("two/mdf_kart-mr.szs", character_archive())
            with self.assertRaises(textures.PackVariants):
                library.import_file(source, 0)
            self.assertEqual(library.all(), [])
            self.assertFalse(library.files.exists())

    def test_selecting_alternative_preserves_common_files_and_rejects_bad_choices(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "pack.zip"
            with zipfile.ZipFile(source, "w") as archive:
                archive.writestr("Pack/Kart/ma_bike-mr.szs", character_archive(b"common"))
                archive.writestr("Pack/Kart/mb_kart-mr.szs", character_archive(b"standard"))
                archive.writestr("Pack/Kart/Bumble V/mb_kart-mr.szs", character_archive(b"bumble"))
                archive.writestr("Pack/Kart/Bumble V/mb_kart-mr_4.szs", character_archive(b"bumble split"))
            library = characters.Library(root / "data")
            with self.assertRaises(textures.PackVariants) as raised:
                library.import_file(source, 0)
            self.assertEqual(raised.exception.folders, ("Pack/Kart", "Pack/Kart/Bumble V"))
            self.assertFalse(library.files.exists())
            standard = library.import_file(source, 0, variant="Pack/Kart")
            self.assertEqual(set(standard.files), {"ma_bike-mr.szs", "mb_kart-mr.szs"})
            alternative = library.import_file(source, 0, variant="Pack/Kart/Bumble V")
            self.assertEqual(set(alternative.files), {"ma_bike-mr.szs", "mb_kart-mr.szs", "mb_kart-mr_4.szs"})
            self.assertEqual((library.files / (alternative.files["mb_kart-mr.szs"] + ".szs")).read_bytes(),
                             character_archive(b"bumble"))
            self.assertEqual((library.files / (standard.files["mb_kart-mr.szs"] + ".szs")).read_bytes(),
                             character_archive(b"standard"))
            with self.assertRaisesRegex(ValueError, "no longer available"):
                library.import_file(source, 0, variant="Pack/Other")
            self.assertEqual(len(library.all()), 2)

    def test_independent_alternatives_are_not_silently_combined(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "pack.zip"
            with zipfile.ZipFile(source, "w") as archive:
                for folder, filename in (("A", "ma_kart-mr.szs"), ("B", "ma_kart-mr.szs"),
                                         ("C", "mb_kart-mr.szs"), ("D", "mb_kart-mr.szs")):
                    archive.writestr(f"{folder}/{filename}", character_archive(folder.encode()))
            library = characters.Library(root / "data")
            with self.assertRaisesRegex(ValueError, "separate sets"):
                library.import_file(source, 0, variant="A")
            self.assertFalse(library.files.exists())

    def test_duplicate_entries_in_same_folder_are_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "pack.zip"
            with warnings.catch_warnings(), zipfile.ZipFile(source, "w") as archive:
                warnings.simplefilter("ignore", UserWarning)
                archive.writestr("Pack/ma_kart-mr.szs", character_archive(b"first"))
                archive.writestr("Pack/ma_kart-mr.szs", character_archive(b"second"))
            library = characters.Library(root / "data")
            with self.assertRaisesRegex(ValueError, "same folder"):
                library.import_file(source, 0)
            self.assertFalse(library.files.exists())

    def test_cancelled_variant_selection_does_not_save(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "pack.zip"
            with zipfile.ZipFile(source, "w") as archive:
                archive.writestr("A/ma_kart-mr.szs", character_archive(b"A"))
                archive.writestr("B/ma_kart-mr.szs", character_archive(b"B"))
            library = characters.Library(root / "data")
            def run(work, done):
                try:
                    result = work()
                except ValueError as err:
                    done(None, err)
                else:
                    done(result, None)
            app = SimpleNamespace(_run_in_background=run)
            parent = SimpleNamespace(winfo_exists=lambda: True)
            done = Mock()
            with patch("vehiclegarage.character_browser.choose_pack_variant", return_value=None):
                import_character_pack(app, parent, library, source, 0, done)
            done.assert_called_once_with(None, None)
            self.assertEqual(library.all(), [])

    def test_browser_and_direct_import_prompt_for_variant(self):
        try:
            probe = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk display unavailable: {error}")
        probe.destroy()
        with tempfile.TemporaryDirectory() as temp, \
                patch.object(GarageApp, "_autodetect_tool"), patch.object(GarageApp, "_check_update"), \
                patch("vehiclegarage.characters.catalogue", return_value={"Test": ["Texture"]}), \
                patch("vehiclegarage.characters.character_index", return_value={"Mario": ["Test"]}), \
                patch("vehiclegarage.character_browser.choose_pack_variant", return_value="Pack/Alternative") as choose, \
                patch("vehiclegarage.character_browser.messagebox.showinfo"), \
                patch("vehiclegarage.app.messagebox.showinfo"):
            root = Path(temp)
            source = root / "pack.zip"
            with zipfile.ZipFile(source, "w") as archive:
                archive.writestr("Pack/ma_kart-mr.szs", character_archive(b"standard"))
                archive.writestr("Pack/Alternative/ma_kart-mr.szs", character_archive(b"alternative"))
            app = GarageApp(root)
            try:
                def run(work, done):
                    try:
                        result = work()
                    except ValueError as err:
                        done(None, err)
                    else:
                        done(result, None)
                app._run_in_background = run
                app._choose_path = lambda *args, **kwargs: str(source)
                app._navigate("characters")
                app.character_slots.selection_set("0")
                browser = CharacterBrowser(app, app.character_library, app._refresh_characters, 0)
                browser._import()
                app._import_character()
                self.assertEqual(choose.call_count, 2)
                packs = app.character_library.all()
                self.assertEqual(len(packs), 2)
                for pack in packs:
                    digest = pack.files["ma_kart-mr.szs"]
                    self.assertEqual((app.character_library.files / (digest + ".szs")).read_bytes(),
                                     character_archive(b"alternative"))
            finally:
                destroy_tk_app(app)

    def test_selecting_character_filters_saved_packs(self):
        try:
            probe = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk display unavailable: {error}")
        probe.destroy()
        with tempfile.TemporaryDirectory() as temp, \
                patch.object(GarageApp, "_autodetect_tool"), patch.object(GarageApp, "_check_update"):
            root = Path(temp)
            app = GarageApp(root)
            try:
                mario = root / "mdf_kart-mr.szs"
                luigi = root / "mdf_kart-lg.szs"
                mario.write_bytes(character_archive())
                luigi.write_bytes(character_archive())
                a = app.character_library.import_file(mario, 0, "Mario pack")
                b = app.character_library.import_file(luigi, 7, "Luigi pack")
                app._navigate("characters")
                self.assertEqual(app.saved_characters.get_children(), ())
                app.character_slots.selection_set("0")
                app.update()
                self.assertEqual(app.saved_characters.get_children(), (a.id,))
                app.character_search.set("Luigi")
                self.assertEqual(app.saved_characters.get_children(), ())
                app.character_search.set("")
                app.character_slots.selection_set("7")
                app.update()
                self.assertEqual(app.saved_characters.get_children(), (b.id,))
            finally:
                destroy_tk_app(app)

    def test_activation_and_saved_file_integrity(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "mdf_kart-mr.szs"
            source.write_bytes(character_archive())
            library = characters.Library(root)
            first = library.import_file(source, 0)
            second = library.import_file(source, 0)
            first.enabled = second.enabled = True
            with self.assertRaisesRegex(ValueError, "same slot"):
                library.save([first, second])
            library.put(first)
            file = library.files / (first.files[source.name] + ".szs")
            file.write_bytes(b"corrupt")
            with self.assertRaisesRegex(ValueError, "checksum"):
                library.outputs()
            file.unlink()
            with self.assertRaisesRegex(ValueError, "missing"):
                library.outputs()

    def test_replacement_checks_stale_slot_and_preserves_library_on_save_failure(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "mdf_kart-mr.szs"
            source.write_bytes(character_archive())
            library = characters.Library(root)
            first = library.import_file(source, 0, "First")
            second = library.import_file(source, 0, "Second")
            library.activate(first.id, 0, None)
            with self.assertRaisesRegex(ValueError, "changed"):
                library.activate(second.id, 0, None)
            with patch.object(library, "save", side_effect=OSError("disk full")):
                with self.assertRaisesRegex(OSError, "disk full"):
                    library.activate(second.id, 0, first.id)
            self.assertEqual([x.name for x in library.all() if x.enabled], ["First"])

    def test_character_ui_replaces_or_restores_selected_slot(self):
        try:
            probe = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk display unavailable: {error}")
        probe.destroy()
        with tempfile.TemporaryDirectory() as temp, \
                patch.object(GarageApp, "_autodetect_tool"), patch.object(GarageApp, "_check_update"), \
                patch("vehiclegarage.app.ConfirmDialog") as confirm, \
                patch("vehiclegarage.app.messagebox.showinfo") as info:
            root = Path(temp)
            source = root / "mdf_kart-mr.szs"
            source.write_bytes(character_archive())
            app = GarageApp(root)
            try:
                first = app.character_library.import_file(source, 0, "First")
                second = app.character_library.import_file(source, 0, "Second")
                app._navigate("characters")
                app.character_slots.selection_set("0")
                app.update()
                app.saved_characters.selection_set(first.id)
                app._activate_character()
                app.saved_characters.selection_set(second.id)
                confirm.return_value.result = False
                app._activate_character()
                self.assertEqual([x.name for x in app.character_library.all() if x.enabled], ["First"])
                confirm.return_value.result = True
                app._activate_character()
                self.assertEqual([x.name for x in app.character_library.all() if x.enabled], ["Second"])
                app._restore_character_slot()
                self.assertEqual([x for x in app.character_library.all() if x.enabled], [])
                self.assertEqual(app.character_slots.item("0", "values")[0], "Stock")
                self.assertEqual(len(app.character_library.all()), 2)
                app._restore_character_slot()
                info.assert_called_once()
                app.geometry("900x640")
                app.update()
                heading = app.character_slots.master.master.winfo_children()[0]
                for widget in heading.winfo_children():
                    self.assertTrue(widget.winfo_ismapped())
                    self.assertGreaterEqual(widget.winfo_width(), widget.winfo_reqwidth())
            finally:
                destroy_tk_app(app)

    def test_build_writes_xml_and_conflicts_preserve_previous_install(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "mdf_kart-mr.szs"
            source.write_bytes(character_archive())
            library = characters.Library(root / "data")
            item = library.import_file(source, 0)
            item.enabled = True
            library.put(item)
            out = root / "out"
            outputs = library.outputs()
            export.install_mod(root / "game", "RMCE01", [], [out], character_files=outputs)
            installed = out / export.MOD_FOLDER / outputs[0][0]
            self.assertEqual(installed.read_bytes(), character_archive())
            xml = ElementTree.parse(out / "riivolution" / "CustomVehicleGarage.xml")
            self.assertTrue(any(node.get("disc") == "/Race/Kart/mdf_kart-mr.szs" for node in xml.findall(".//file")))
            texture = textures.import_pack(source, 1, root / "textures")
            cache = root / "game" / "Race"
            cache.mkdir(parents=True)
            (cache / "Common.szs").write_bytes(fake_szs("kartParam.bin"))
            with self.assertRaisesRegex(ValueError, "Character and vehicle textures"):
                export.install_mod(root / "game", "RMCE01", [Creation("Standard Kart M", slot=1, texture=texture)],
                                   [out], texture_dir=root / "textures", character_files=outputs)
            self.assertEqual(installed.read_bytes(), character_archive())
            with self.assertRaisesRegex(ValueError, "Invalid character output path"):
                export.install_mod(root / "game", "RMCE01", [], [out],
                                   character_files=[("Race/Kart/../evil.szs", b"x")])
            self.assertEqual(installed.read_bytes(), character_archive())
            export.install_mod(root / "game", "RMCE01", [], [out])
            self.assertFalse(installed.exists())

    def test_cli_build_includes_active_characters(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "mdf_kart-mr.szs"
            source.write_bytes(character_archive())
            library = characters.Library(root)
            pack = library.import_file(source, 0)
            pack.enabled = True
            library.put(pack)
            Settings(game_id="RMCE01").save(root)
            args = SimpleNamespace(data=str(root), disc=None, dolphintool=None, out=str(root / "out"))
            with patch("vehiclegarage.cli.export.build_mod", return_value=root / "out") as build:
                self.assertEqual(cli.build(args), 0)
                self.assertEqual(build.call_args.kwargs["character_files"], library.outputs())
                self.assertEqual(build.call_args.kwargs["character_names"], {0: "mdf kart-mr"})

    def test_gui_build_includes_active_characters(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "mdf_kart-mr.szs"
            source.write_bytes(character_archive())
            library = characters.Library(root)
            pack = library.import_file(source, 0)
            pack.enabled = True
            library.put(pack)
            app = SimpleNamespace(
                _require_stock=lambda: True, library=SimpleNamespace(all=lambda: []),
                track_library=Mock(), character_library=library,
                _install_targets=lambda: [root / "out"],
                settings=SimpleNamespace(game_id="RMCE01", disc="", dolphintool="", save=Mock()),
                use_riivolution=Mock(get=Mock(return_value=False)), use_sd_sync=Mock(get=Mock(return_value=False)),
                use_custom=Mock(get=Mock(return_value=True)), custom_var=Mock(get=Mock(return_value="")),
                root_dir=root, garages=Garages(root), cache=root / "cache", build_button=Mock(), play_button=Mock(),
                cancel_build_button=Mock(), install_status=Mock(), progress=Mock(), events=queue.Queue(),
                build_collection=Mock(get=Mock(return_value="garage")),
                fit_garage_names=Mock(get=Mock(return_value=False)),
                include_tracks=Mock(get=Mock(return_value=False)),
                _run_in_background=lambda work, done: done(work(), None),
            )
            with patch("vehiclegarage.app.export.install_mod", return_value=[root / "out"]) as install:
                GarageApp._build_mod(app)
                self.assertEqual(install.call_args.kwargs["character_files"], library.outputs())
                self.assertEqual(install.call_args.kwargs["character_names"], {0: "mdf kart-mr"})

    def test_character_catalogue_pagination_and_cache(self):
        with tempfile.TemporaryDirectory() as temp:
            cache = Path(temp)
            responses = [
                {"query": {"categorymembers": [{"title": "First"}]}, "continue": {"cmcontinue": "next"}},
                {"query": {"categorymembers": [{"title": "Second"}]}},
                *[{"query": {"categorymembers": []}} for _ in range(len(characters.CATEGORIES) - 1)],
            ]
            with patch("vehiclegarage.textures._api", side_effect=responses) as api:
                result = characters.catalogue(cache)
                self.assertEqual(result, {"First": ["Custom"], "Second": ["Custom"]})
                self.assertEqual(api.call_count, len(characters.CATEGORIES) + 1)
            with patch("vehiclegarage.textures._api") as api:
                self.assertEqual(characters.catalogue(cache), result)
                api.assert_not_called()

    def test_character_index_uses_wiki_columns_and_exact_names(self):
        html = """
        <table><tr><th>Title</th><th>Character</th><th>Vehicle</th></tr>
        <tr><td rowspan="2"><a href="/wiki/Mario_as_Luigi">Mario as Luigi</a></td>
        <td>Luigi</td><td>Mach Bike</td></tr>
        <tr><td>Mario, Baby Mario</td><td>Standard Kart M</td></tr>
        <tr><td><a href="/wiki/Baby_Mario">Baby Mario</a></td><td>Baby Mario</td><td>Bullet Bike</td></tr>
        <tr><td><a href="/wiki/Dry_Bowser">Dry Bowser</a></td><td>Dry Bowser</td><td>Flame Runner</td></tr>
        <tr><td><a href="/wiki/Bowser_Jr">Bowser Jr</a></td><td>Bowser Jr.</td><td>Mach Bike</td></tr>
        </table>
        <table><tr><th>Title</th><th>Character</th><th>Type</th></tr>
        <tr><td><a href="/wiki/Piplup_%28Keta%29">Piplup</a></td><td>Koopa Troopa</td><td>Import</td></tr>
        </table>
        """
        with tempfile.TemporaryDirectory() as temp:
            cache = Path(temp)
            with patch.object(textures, "_api", return_value={"parse": {"text": {"*": html}}}) as api:
                index = characters.character_index(cache)
                self.assertEqual(index["Mario"], ["Mario as Luigi"])
                self.assertEqual(index["Baby Mario"], ["Baby Mario", "Mario as Luigi"])
                self.assertEqual(index["Luigi"], ["Mario as Luigi"])
                self.assertEqual(index["Dry Bowser"], ["Dry Bowser"])
                self.assertNotIn("Bowser", index)
                self.assertEqual(index["Bowser Jr."], ["Bowser Jr"])
                self.assertEqual(index["Koopa Troopa"], ["Piplup (Keta)"])
                self.assertEqual(characters.character_index(cache), index)
                self.assertEqual(api.call_count, 1)
                characters.character_index(cache, refresh=True)
                self.assertEqual(api.call_count, 2)
            (cache / "character-index.json").write_text('{"Mario": [1]}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "invalid"):
                characters.character_index(cache)

    def test_character_browser_imports_for_selected_slot(self):
        try:
            probe = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk display unavailable: {error}")
        probe.destroy()
        with tempfile.TemporaryDirectory() as temp, \
                patch.object(GarageApp, "_autodetect_tool"), patch.object(GarageApp, "_check_update"), \
                patch("vehiclegarage.characters.catalogue", return_value={"Cool Mario": ["Texture"]}), \
                patch("vehiclegarage.characters.character_index", return_value={"Mario": ["Cool Mario"]}), \
                patch("vehiclegarage.tracks.page_details", return_value={
                    "title": "Cool Mario", "author": "Creator", "url": "https://mkwiiki.org/wiki/Cool_Mario",
                    "downloads": [], "preview": "",
                }), patch("vehiclegarage.character_browser.messagebox.showinfo") as info:
            root = Path(temp)
            source = root / "mdf_kart-mr.szs"
            source.write_bytes(character_archive())
            app = GarageApp(root)
            try:
                app._run_in_background = lambda work, done: done(work(), None)
                app._choose_path = lambda *args, **kwargs: str(source)
                browser = CharacterBrowser(app, app.character_library, app._refresh_characters, 0)
                browser.update()
                credits = next(widget for widget in browser.info.master.master.master.winfo_children()
                               if any(child.winfo_class() == "TButton"
                                      and child.cget("text") == "CREATE CHARACTER SKINS"
                                      for child in widget.winfo_children()))
                editor = next(child for child in credits.winfo_children()
                              if child.winfo_class() == "TButton"
                              and child.cget("text") == "CREATE CHARACTER SKINS")
                with patch("vehiclegarage.track_browser.webbrowser.open", return_value=True) as open_page:
                    editor.invoke()
                open_page.assert_called_once_with("https://github.com/karps-games/mk-skin-studio")
                browser.listbox.selection_set(0)
                browser._selected()
                browser._import()
                pack = app.character_library.all()[0]
                self.assertEqual((pack.name, pack.author, pack.slot), ("Cool Mario", "Creator", 0))
                info.assert_called_once()
                self.assertIn("My Characters", info.call_args.args[1])
            finally:
                destroy_tk_app(app)

    def test_character_browser_filters_by_index_and_can_show_all(self):
        try:
            probe = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk display unavailable: {error}")
        probe.destroy()
        luigi_title = "1983 Mario Colored Luigi on Mach Bike (Luigi Texture)"
        with tempfile.TemporaryDirectory() as temp, \
                patch.object(GarageApp, "_autodetect_tool"), patch.object(GarageApp, "_check_update"), \
                patch("vehiclegarage.characters.catalogue", return_value={
                    luigi_title: ["Texture"], "Cool Mario": ["Texture"], "Mystery": ["Import"],
                }), \
                patch("vehiclegarage.characters.character_index",
                      return_value={"Mario": ["Cool Mario", "Mystery"], "Luigi": [luigi_title]}):
            app = GarageApp(Path(temp))
            try:
                app._run_in_background = lambda work, done: done(work(), None)
                browser = CharacterBrowser(app, app.character_library, app._refresh_characters, 0)
                self.assertEqual(browser.visible, ["Cool Mario", "Mystery"])
                browser.search.set("cool")
                self.assertEqual(browser.visible, ["Cool Mario"])
                browser.search.set("")
                browser.only_character.set(False)
                browser._filter()
                self.assertEqual(set(browser.visible), {luigi_title, "Cool Mario", "Mystery"})
                browser.only_character.set(True)
                browser._filter()
                self.assertNotIn(luigi_title, browser.visible)
                browser.geometry("760x500")
                browser.update()
                options = browser.listbox.master.master.winfo_children()
                checkbox = next(child for frame in options if frame.winfo_class() == "TFrame"
                                for child in frame.winfo_children() if child.winfo_class() == "TCheckbutton")
                self.assertGreaterEqual(checkbox.winfo_width(), checkbox.winfo_reqwidth())
            finally:
                destroy_tk_app(app)

    def test_character_filter_reports_unavailable_index_and_allows_browsing(self):
        try:
            probe = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk display unavailable: {error}")
        probe.destroy()
        with tempfile.TemporaryDirectory() as temp, \
                patch.object(GarageApp, "_autodetect_tool"), patch.object(GarageApp, "_check_update"), \
                patch("vehiclegarage.characters.catalogue", return_value={"Unknown": ["Custom"]}), \
                patch("vehiclegarage.characters.character_index", side_effect=ValueError("offline")), \
                patch("vehiclegarage.character_browser.messagebox.showwarning") as warning:
            app = GarageApp(Path(temp))
            try:
                def run(work, done):
                    try:
                        result = work()
                    except ValueError as err:
                        done(None, err)
                    else:
                        done(result, None)
                app._run_in_background = run
                browser = CharacterBrowser(app, app.character_library, app._refresh_characters, 0)
                self.assertEqual(browser.visible, [])
                self.assertIn("offline", warning.call_args.args[1])
                browser.only_character.set(False)
                browser._filter()
                self.assertEqual(browser.visible, ["Unknown"])
            finally:
                destroy_tk_app(app)

    def test_character_filter_ignores_outdated_refresh_results(self):
        try:
            probe = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk display unavailable: {error}")
        probe.destroy()
        with tempfile.TemporaryDirectory() as temp, \
                patch.object(GarageApp, "_autodetect_tool"), patch.object(GarageApp, "_check_update"):
            app = GarageApp(Path(temp))
            try:
                jobs = []
                app._run_in_background = lambda work, done: jobs.append((work, done))
                browser = CharacterBrowser(app, app.character_library, app._refresh_characters, 0)
                browser._load(True)
                jobs[2][1]({"New": ["Texture"]}, None)
                jobs[3][1]({"Mario": ["New"]}, None)
                jobs[0][1]({"Old": ["Texture"]}, None)
                jobs[1][1]({"Mario": ["Old"]}, None)
                self.assertEqual(browser.visible, ["New"])
            finally:
                destroy_tk_app(app)

    def test_my_characters_ui_import_and_activate(self):
        try:
            probe = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk display unavailable: {error}")
        probe.destroy()
        with tempfile.TemporaryDirectory() as temp, \
                patch.object(GarageApp, "_autodetect_tool"), patch.object(GarageApp, "_check_update"), \
                patch("vehiclegarage.app.messagebox.showinfo") as info:
            root = Path(temp)
            source = root / "mdf_kart-mr.szs"
            source.write_bytes(character_archive())
            app = GarageApp(root)
            try:
                app._run_in_background = lambda work, done: done(work(), None)
                app._choose_path = lambda *args, **kwargs: str(source)
                app._navigate("characters")
                app.character_slots.selection_set("0")
                app._import_character()
                pack = app.character_library.all()[0]
                info.assert_called_once()
                app.saved_characters.selection_set(pack.id)
                app._activate_character()
                self.assertTrue(app.character_library.all()[0].enabled)
                app._deactivate_character()
                self.assertFalse(app.character_library.all()[0].enabled)
                app.geometry("900x640")
                app.update_button.pack(side="right")
                app.update()
                for button in [*app.nav_buttons.values(), app.update_button]:
                    self.assertTrue(button.winfo_ismapped())
                    self.assertGreaterEqual(button.winfo_width(), button.winfo_reqwidth())
            finally:
                destroy_tk_app(app)
