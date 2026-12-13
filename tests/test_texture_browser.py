import unittest
import tkinter as tk
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from vehiclegarage.texture_browser import TextureBrowser


class Listbox:
    def __init__(self, selection=()):
        self.selection = selection
        self.items = []

    def curselection(self):
        return self.selection

    def delete(self, *_args):
        self.items.clear()
        self.selection = ()

    def insert(self, _where, item):
        self.items.append(item)

    def selection_set(self, index):
        self.selection = (index,)


class TextureBrowserTests(unittest.TestCase):
    def test_download_opens_creator_link_or_explains_wiki_fallback(self):
        browser = SimpleNamespace(
            details={"url": "https://mkwiiki.org/wiki/Texture", "downloads": ["https://example.com/pack.zip"]},
            _open_url=Mock(),
        )
        TextureBrowser._open_download(browser)
        browser._open_url.assert_called_once_with("https://example.com/pack.zip")
        browser.details["downloads"] = []
        with patch("vehiclegarage.texture_browser.messagebox.showinfo") as info:
            TextureBrowser._open_download(browser)
        info.assert_called_once()
        browser._open_url.assert_called_with("https://mkwiiki.org/wiki/Texture")

    def test_index_matches_are_combined_and_selection_is_preserved(self):
        title = "Tails Doll (Baby Mario Edit)"
        browser = SimpleNamespace(
            slot=0, search=SimpleNamespace(get=lambda: ""), only_vehicle=SimpleNamespace(get=lambda: True),
            titles=[title, "Standard Kart S texture", "Unrelated"], visible=["Standard Kart S texture"],
            index_matches={title}, content_matches=set(), listbox=Listbox((0,)),
            details={"title": "Standard Kart S texture"}, status=Mock(), search_errors={},
            _set_detail_buttons=Mock(),
        )
        browser._show_search_status = lambda: TextureBrowser._show_search_status(browser)
        TextureBrowser._filter(browser)
        self.assertEqual(browser.visible, [title, "Standard Kart S texture"])
        self.assertEqual(browser.listbox.curselection(), (1,))
        self.assertEqual(browser.details["title"], "Standard Kart S texture")
        browser._set_detail_buttons.assert_not_called()

    def test_index_error_remains_visible_after_content_search_finishes(self):
        jobs = []
        browser = SimpleNamespace(
            load_generation=0, content_matches=set(), index_matches=set(), search_errors={}, visible=[],
            refresh_button=Mock(), status=Mock(), slot=0, cache=Path("unused"),
            app=SimpleNamespace(_run_in_background=lambda work, done: jobs.append((work, done))),
            _alive=lambda: True, _filter=Mock(),
        )
        TextureBrowser._load(browser, False)
        jobs[0][1](["Result"], None)
        with patch("vehiclegarage.texture_browser.messagebox.showwarning") as warning:
            jobs[2][1](None, ValueError("unavailable"))
            warning.assert_called_once()
        jobs[1][1](["Result"], None)
        self.assertEqual(browser.content_matches, {"Result"})
        self.assertIn("Wiki vehicle list", browser.search_errors)
        TextureBrowser._show_search_status(SimpleNamespace(
            search_errors=browser.search_errors, visible=["Result"], status=browser.status,
        ))
        self.assertIn("Wiki vehicle list unavailable", browser.status.config.call_args.kwargs["text"])

    def test_older_refresh_results_do_not_overwrite_newer_search(self):
        jobs = []
        browser = SimpleNamespace(
            load_generation=0, content_matches=set(), index_matches=set(), search_errors={}, visible=[],
            refresh_button=Mock(), status=Mock(), slot=0, cache=Path("unused"),
            app=SimpleNamespace(_run_in_background=lambda work, done: jobs.append((work, done))),
            _alive=lambda: True, _filter=Mock(),
        )
        TextureBrowser._load(browser, False)
        jobs[0][1](["Old"], None)
        TextureBrowser._load(browser, True)
        jobs[3][1](["New"], None)
        jobs[2][1]({"Standard Kart S": ["Old"]}, None)
        jobs[5][1]({"Standard Kart S": ["New"]}, None)
        self.assertEqual(browser.titles, ["New"])
        self.assertEqual(browser.index_matches, {"New"})


class TextureBrowserWindowTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk display unavailable: {error}")
        self.addCleanup(self.root.destroy)
        self.root.root_dir = Path("unused")
        self.root.window_positions = Mock()
        self.root._run_in_background = Mock()
        self.root.update()
        self.browser = TextureBrowser(self.root, 0, Mock())
        self.root.update()

    def test_hiding_and_restoring_popup_releases_and_restores_modality(self):
        self.assertIs(self.root.grab_current(), self.browser)
        self.browser.withdraw()
        self.root.update()
        self.assertIsNone(self.root.grab_current())
        self.browser.deiconify()
        self.root.update()
        self.assertIs(self.root.grab_current(), self.browser)
        self.browser.destroy()
        self.root.update()
        self.assertIsNone(self.root.grab_current())

    def test_manual_import_remains_available_without_a_selection(self):
        self.assertNotIn("disabled", self.browser.import_button.state())
        self.assertEqual(self.browser.import_button.cget("text"), "IMPORT DOWNLOADED FILE")
        self.assertFalse(hasattr(self.browser, "direct_button"))

    def test_catalogue_credit_and_creation_links_open_their_websites(self):
        top = self.browser.winfo_children()[0]
        credits = next(widget for widget in top.winfo_children()
                       if any(child.winfo_class() == "TButton" and child.cget("text") == "OPEN WIIKI"
                              for child in widget.winfo_children()))
        self.assertTrue(any("Custom Mario Kart Wiiki" in child.cget("text")
                            for child in credits.winfo_children() if child.winfo_class() == "TLabel"))
        with patch("vehiclegarage.texture_browser.webbrowser.open", return_value=True) as open_page:
            for child in credits.winfo_children():
                if child.winfo_class() == "TButton":
                    child.invoke()
        self.assertEqual([call.args[0] for call in open_page.call_args_list],
                         ["https://mkwiiki.org", "https://github.com/snailspeed3/RiiStudio"])

    def test_restore_does_not_take_another_dialogs_grab(self):
        self.browser.withdraw()
        self.root.update()
        other = tk.Toplevel(self.root)
        self.root.update()
        other.grab_set()
        self.browser.deiconify()
        self.root.update()
        self.assertIs(self.root.grab_current(), other)

    def test_minimizing_owner_does_not_leave_hidden_popup_blocking_it(self):
        self.root.iconify()
        self.root.update()
        self.assertFalse(self.browser.winfo_viewable())
        self.assertIsNone(self.root.grab_current())
        self.root.deiconify()
        self.root.update()
        self.assertTrue(self.browser.winfo_viewable())
        self.assertIs(self.root.grab_current(), self.browser)


if __name__ == "__main__":
    unittest.main()
