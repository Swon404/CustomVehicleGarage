import struct
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch

from tests.test_archives import build_u8
from vehiclegarage import export, items, u8, yaz0
from vehiclegarage.garages import Garages


def model(payload=b"model"):
    data = bytearray(b"bres\xfe\xff\x00\x00" + bytes(8) + payload)
    struct.pack_into(">I", data, 8, len(data))
    return bytes(data)


class ItemTests(unittest.TestCase):
    def test_saved_metadata_activation_replacement_and_removal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            library, garages = items.Library(root), Garages(root)
            path = root / "banana.brres"
            path.write_bytes(model())
            first = library.import_file(path, "First", "Creator", "https://example.org/source")
            second = library.import_file(path, "Second")
            library.activate(garages, first["id"], {})
            current, conflicts = library.conflicts(garages, second["id"])
            self.assertEqual(conflicts, [first["id"]])
            with self.assertRaisesRegex(ValueError, "changed"):
                library.activate(garages, second["id"], {})
            library.activate(garages, second["id"], current)
            copied = garages.create("Copy", copy_from=garages.active_id)
            with self.assertRaisesRegex(ValueError, "active in"):
                library.remove(garages, second["id"])
            library.deactivate(garages, second["id"])
            with self.assertRaisesRegex(ValueError, "Copy"):
                library.remove(garages, second["id"])
            library.deactivate(garages, second["id"], copied)
            library.remove(garages, second["id"])
            saved = items.Library(root).all()
            self.assertEqual(len(saved), 1)
            self.assertEqual(saved[0]["author"], "Creator")
            self.assertEqual(saved[0]["source"], "https://example.org/source")

    def test_refresh_metadata_stays_attached_to_its_own_result(self):
        from types import SimpleNamespace
        from vehiclegarage.item_browser import ItemBrowser
        with tempfile.TemporaryDirectory() as tmp:
            browser = SimpleNamespace(cache=Path(tmp), entries_by_title={"existing": {}})
            first = dict(name="First", slot="banana.brres", author="A", kind="Model", download="")
            second = dict(name="Second", slot="banana.brres", author="B", kind="Model", download="")
            with patch.object(items, "catalogue", side_effect=[[first], [second]]):
                old = ItemBrowser._catalogue(browser, True)
                new = ItemBrowser._catalogue(browser, True)
            self.assertEqual(browser.entries_by_title, {"existing": {}})
            self.assertEqual(next(iter(old.entries.values()))["name"], "First")
            self.assertEqual(next(iter(new.entries.values()))["name"], "Second")

    def test_all_shared_models_effects_and_full_archive_import(self):
        files = {}
        for name in items.SLOTS:
            data = model(name.encode())
            if name.endswith(".breff"):
                data = b"REFF" + data[4:]
            elif name.endswith(".breft"):
                data = b"REFT" + data[4:]
            files[name] = data
        source = yaz0.compress(build_u8({**files, "kartParam.bin": b"stock", "ItemSlot.bin": b"odds"}))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "Common.szs"
            path.write_bytes(source)
            library = items.Library(Path(tmp))
            pack = library.import_file(path)
            self.assertEqual(set(pack["files"]), set(items.SLOTS))
            updated = {name: data + b"extra" for name, data in files.items()}
            for name, data in updated.items():
                updated[name] = data[:8] + len(data).to_bytes(4, "big") + data[12:]
            raw = yaz0.decompress(items.patch_common(source, updated))
            self.assertEqual(u8.read_file(raw, "kartParam.bin"), b"stock")
            self.assertEqual(u8.read_file(raw, "ItemSlot.bin"), b"odds")
            for name, data in updated.items():
                self.assertEqual(u8.read_file(raw, name), data)

    def test_disjoint_packs_combine_and_overlaps_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            library, garages = items.Library(root), Garages(root)
            packs = []
            for name in ("banana.brres", "koura_red.brres", "banana.brres"):
                path = root / name
                path.write_bytes(model())
                packs.append(library.import_file(path))
            selected = {pack["id"]: 0 for pack in packs[:2]}
            garages.replace_item_selection(garages.active_id, {}, selected)
            self.assertEqual(set(library.selected_models(Garages(root))), {"banana.brres", "koura_red.brres"})
            with self.assertRaisesRegex(ValueError, "changed"):
                garages.replace_item_selection(garages.active_id, {}, {})
            garages.replace_item_selection(garages.active_id, selected, {pack["id"]: 0 for pack in packs})
            with self.assertRaisesRegex(ValueError, "both replace"):
                library.selected_models(garages)

    def test_localized_lakitu_signs_and_missing_game_data(self):
        from vehiclegarage.disc import localized_common_archives
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            models = {"jugemu_lap.brres": model(b"new sign")}
            with self.assertRaisesRegex(ValueError, "Re-import"):
                items.localized_outputs(root, "RMCE01", models)
            for name in localized_common_archives("RMCE01"):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(yaz0.compress(build_u8({"jugemu_lap.brres": model(), "other": b"preserved"})))
            outputs = items.localized_outputs(root, "RMCE01", models)
            self.assertEqual(len(outputs), 3)
            for _, data in outputs:
                raw = yaz0.decompress(data)
                self.assertEqual(u8.read_file(raw, "jugemu_lap.brres"), models["jugemu_lap.brres"])
                self.assertEqual(u8.read_file(raw, "other"), b"preserved")

    def test_catalogue_includes_packs_effects_unavailable_and_rowspans(self):
        parser = items.CatalogueParser()
        parser.feed('''<h4>Golden Mushroom - kinoko_p.brres</h4><table>
        <tr><td rowspan="2">Golden Model</td><td>Model</td><td>A</td><td><a href="https://example.org/a">A</a></td></tr>
        <tr><td>Texture</td><td>B</td><td>No download</td></tr>
        <tr><td>&mdash;</td><td>&mdash;</td><td>&mdash;</td><td>&mdash;</td></tr></table>
        <h3>Item Distributions</h3><table><tr><td>Full pack</td><td>Creator</td><td><a href="https://example.org/pack">File</a></td></tr></table>
        <h3>Effect Hacks</h3><table><tr><td>Drift colours</td><td>BREFF</td><td>Creator</td><td><a href="https://example.org/effect">File</a></td></tr></table>''')
        self.assertEqual(len(parser.entries), 4)
        self.assertEqual([e["slot"] for e in parser.entries], ["kinoko_p.brres", "kinoko_p.brres", "packs", "effects"])
        self.assertEqual(parser.entries[1]["name"], "Golden Model")
        self.assertFalse(parser.entries[1]["download"])

    def test_repack_resizes_nested_models_preserving_other_files(self):
        original = build_u8({".": {"kartParam.bin": b"statistics", "items": {
            "banana.brres": model(), "other.bin": b"unchanged"}}})
        replacement = model(b"a much larger model" * 30)
        packed = items.patch_common(yaz0.compress(original), {"banana.brres": replacement})
        raw = yaz0.decompress(packed)
        self.assertEqual(u8.read_file(raw, "items/banana.brres"), replacement)
        self.assertEqual(u8.read_file(raw, "kartParam.bin"), b"statistics")
        self.assertEqual(u8.read_file(raw, "items/other.bin"), b"unchanged")
        smaller = u8.replace_files(raw, {"items/banana.brres": model()})
        self.assertEqual(u8.read_file(smaller, "items/other.bin"), b"unchanged")
        self.assertTrue(all(offset % 32 == 0 for offset, _ in u8.find_files(smaller).values()))

    def test_library_and_garage_selection_roundtrip_and_tampering(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            library, garages = items.Library(root), Garages(root)
            path = root / "download.zip"
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("models/banana.brres", model())
                archive.writestr("kartParam.bin", b"do not import")
            pack = library.import_file(path)
            self.assertEqual(set(pack["files"]), {"banana.brres"})
            original_index = garages.index.read_bytes()
            garages.set_selection("items", garages.active_id, pack["id"], 0)
            self.assertEqual(garages.index.read_bytes(), original_index)
            copied = garages.create("Copied", copy_from=garages.active_id)
            new = garages.create("Stock")
            self.assertEqual(items.Library(root).selected_models(Garages(root), copied), {"banana.brres": model()})
            self.assertEqual(library.selected_models(garages, new), {})
            digest = pack["files"]["banana.brres"]
            (library.files / digest).write_bytes(b"corrupted")
            with self.assertRaisesRegex(ValueError, "checksum"):
                library.selected_models(garages)

    def test_invalid_and_conflicting_imports(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            library = items.Library(root)
            for name, data in (("banana.brres", b"not a model"), ("kartParam.bin", b"stats"),
                               ("Common.szs", b"archive")):
                path = root / name
                path.write_bytes(data)
                with self.assertRaises(ValueError):
                    library.import_file(path)
            path = root / "versions.zip"
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("a/banana.brres", model())
                archive.writestr("b/banana.brres", model())
            with self.assertRaises(ValueError):
                library.import_file(path)
            self.assertEqual(library.all(), [])

    def test_unknown_and_missing_models_are_rejected(self):
        source = yaz0.compress(build_u8({"banana.brres": model()}))
        for name in ("kartParam.bin", "item_killer.brres"):
            with self.assertRaises(ValueError):
                items.patch_common(source, {name: model()})

    def test_build_combines_stats_and_items_and_item_only_build(self):
        from vehiclegarage.creations import Creation
        from vehiclegarage.disc import kartparam_archives
        from vehiclegarage.vehicles import VEHICLES
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache = root / "cache"
            common = build_u8({"banana.brres": model(), "kartParam.bin": b"stock stats"})
            for archive in kartparam_archives("RMCE01"):
                path = cache / archive
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(yaz0.compress(common))
            replacement = model(b"new appearance" * 50)
            # Isolate the existing stats patcher, verifying the item merge receives its output.
            def patch_stats(source, *args):
                raw = u8.replace_files(yaz0.decompress(source), {"kartParam.bin": b"edited stats"})
                return yaz0.compress(raw)
            with patch.object(export, "patch_archive", side_effect=patch_stats):
                export.build_mod(cache, "RMCE01", [Creation(name=VEHICLES[0].name, slot=0, stats={"weight": 1})],
                                 root / "out", item_models={"banana.brres": replacement})
            raw = yaz0.decompress((root / "out" / export.MOD_FOLDER / "Race/Common.szs").read_bytes())
            self.assertEqual(u8.read_file(raw, "kartParam.bin"), b"edited stats")
            self.assertEqual(u8.read_file(raw, "banana.brres"), replacement)
            export.build_mod(cache, "RMCE01", [], root / "out", item_models={"banana.brres": replacement})
            raw = yaz0.decompress((root / "out" / export.MOD_FOLDER / "Race/Common.szs").read_bytes())
            self.assertEqual(u8.read_file(raw, "kartParam.bin"), b"stock stats")
            xml = (root / "out/riivolution" / (export.MOD_FOLDER + ".xml")).read_text()
            self.assertIn("Race/Common.szs", xml)

    def test_catalogue_uses_supported_sections_and_direct_downloads(self):
        html = '''<h4>Banana – banana.brres</h4><table><tr><th>Title</th></tr>
        <tr><td><a href="/wiki/Rubber_Ducky">Rubber Ducky</a><img src="/images/ducky.png"></td><td>Model/Port</td><td>Creator</td>
        <td><a href="https://example.org/download">Download</a></td></tr></table>
        <h4>Unrelated effect</h4><table><tr><td>Effect</td><td>Texture</td><td>Other</td>
        <td><a href="https://example.org/effect">Download</a></td></tr></table>'''
        with tempfile.TemporaryDirectory() as tmp, patch.object(items.textures, "_api", return_value={
                "parse": {"text": {"*": html}}}) as api:
            data = items.catalogue(Path(tmp))
            self.assertEqual(len(data), 1)
            self.assertEqual(data[0]["slot"], "banana.brres")
            self.assertEqual(data[0]["page"], "https://mkwiiki.org/wiki/Rubber_Ducky")
            self.assertEqual(data[0]["preview"], "https://mkwiiki.org/images/ducky.png")
            self.assertEqual(items.catalogue(Path(tmp)), data)
            api.assert_called_once()

    def test_item_screen_import_activate_restore_and_browser(self):
        import tkinter as tk
        from tests import destroy_tk_app
        from vehiclegarage.app import GarageApp
        from vehiclegarage.item_browser import ItemBrowser
        try:
            probe = tk.Tk()
            probe.destroy()
        except tk.TclError as err:
            self.skipTest(str(err))
        with tempfile.TemporaryDirectory() as tmp, patch.object(GarageApp, "_autodetect_tool"), \
                patch.object(GarageApp, "_check_update"), patch("vehiclegarage.item_browser.messagebox.showinfo"):
            app = GarageApp(Path(tmp))
            try:
                app._run_in_background = lambda work, done: done(work(), None)
                source = Path(tmp) / "banana.brres"
                source.write_bytes(model())
                app._choose_path = lambda *args, **kwargs: str(source)
                app._navigate("items")
                app.item_page.import_file("Test banana")
                app.item_page.activate()
                self.assertEqual(app.item_page.library.selected_models(app.garages), {"banana.brres": model()})
                with patch.object(items, "catalogue", return_value=[dict(name="Ducky", slot="banana.brres",
                        author="Creator", kind="Model", download="https://example.org")]):
                    browser = ItemBrowser(app, app.item_page)
                    self.assertEqual(len(browser.visible), 1)
                    browser.listbox.selection_set(0)
                    browser._selected()
                    self.assertIn("Creator", browser.info.cget("text"))
                    self.assertIn("Banana", browser.info.cget("text"))
                    self.assertEqual(browser.preview.cget("text"), "No preview available")
                    with patch("vehiclegarage.track_browser.webbrowser.open", return_value=True) as opened:
                        browser._open_download()
                        opened.assert_called_once_with("https://example.org")
                    app._choose_path = Mock(return_value=str(source))
                    browser._import()
                    self.assertIn("*.brres", app._choose_path.call_args.kwargs["filetypes"][0][1])
                    self.assertEqual(app.item_page.library.all()[-1]["name"], "Ducky")
                    browser.tag.set("Bullet Bill")
                    browser._filter()
                    self.assertEqual(len(browser.visible), 0)
                    self.assertIsNone(browser.details)
                    browser.tag.set("All")
                    browser.search.set("missing")
                    self.assertEqual(len(browser.visible), 0)
                    browser.destroy()
                app.item_page.restore()
                self.assertEqual(app.item_page.library.selected_models(app.garages), {})
            finally:
                destroy_tk_app(app)

