"""Item appearance library and the Wiiki's shared-file catalogue."""

import urllib.parse
from pathlib import Path
from tkinter import messagebox, ttk

from vehiclegarage import disc, item_rules, items, tracks
from vehiclegarage.item_rules_editor import ItemRulesEditor
from vehiclegarage.track_browser import TrackBrowser


class ItemPage(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, style="App.TFrame")
        self.app = app
        self.library = items.Library(app.root_dir)
        ttk.Label(self, text="MY ITEMS", style="PageTitle.TLabel").pack(anchor="w")
        self.description = ttk.Label(self, style="Muted.TLabel", wraplength=850)
        self.description.pack(anchor="w", pady=8)
        properties = ttk.Frame(self, style="App.TFrame")
        properties.pack(fill="x", pady=4)
        ttk.Button(properties, text="ITEM PROPERTIES", style="Secondary.TButton",
                   command=self.properties).pack(side="left", padx=(0, 10))
        self.rules_summary = ttk.Label(properties, style="Muted.TLabel")
        self.rules_summary.pack(side="left")
        buttons = ttk.Frame(self, style="App.TFrame")
        buttons.pack(fill="x", pady=8)
        for label, action in (("BROWSE ITEMS", self.browse), ("IMPORT FILE", self.import_file),
                              ("ACTIVATE", self.activate), ("DEACTIVATE", self.deactivate),
                              ("REMOVE", self.remove), ("RESTORE STOCK", self.restore)):
            ttk.Button(buttons, text=label, style="Secondary.TButton", command=action).pack(side="left", padx=(0, 8))
        self.listing = ttk.Treeview(self, columns=("models", "author", "state"), show="tree headings", selectmode="browse")
        self.listing.heading("#0", text="Saved appearance pack")
        self.listing.heading("models", text="Replaces")
        self.listing.heading("state", text="Status")
        self.listing.heading("author", text="Creator")
        self.listing.column("#0", width=220)
        self.listing.column("models", width=250)
        self.listing.column("author", width=150)
        self.listing.column("state", width=80)
        scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.listing.yview)
        self.listing.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.listing.pack(fill="both", expand=True)
        ttk.Label(self, text="Shared models, animations and race effects. "
                  "Activate several packs when they replace different files.\n"
                  "Item Properties controls gameplay rules separately. Build again to apply changes; lap signs may require a game re-import.",
                  style="Muted.TLabel", wraplength=850).pack(anchor="w", pady=10)
        self.refresh()

    def refresh(self):
        self.description.config(text=f"Garage: {self.app.garages.active_name}. "
                                "Browse the Wiiki, download a model, then import its original filename, Common.szs or ZIP/RAR pack.")
        try:
            self.rules_summary.config(text=item_rules.summary(self.app.garages.item_rules()))
            selection = self.app.garages.selections("items")
            selected = self.listing.selection()
            packs = self.library.all()
            self.listing.delete(*self.listing.get_children())
            for pack in packs:
                self.listing.insert("", "end", iid=pack["id"], text=pack["name"],
                                    values=(", ".join(items.slot_label(n) for n in pack["files"]),
                                            pack.get("author", ""),
                                            "Active" if pack["id"] in selection else "Inactive"))
            if selected and self.listing.exists(selected[0]):
                self.listing.selection_set(selected[0])
        except (OSError, ValueError) as err:
            messagebox.showerror("Item library", str(err), parent=self)

    def properties(self):
        if not self.app._require_stock():
            return
        if getattr(self, "_loading_icons", False):
            return
        settings = self.app.settings
        game_id = settings.game_id
        cache = self.app.cache / game_id
        if (not (cache / disc.item_icon_archive(game_id)).is_file()
                and settings.disc and settings.dolphintool):
            self._loading_icons = True
            self.rules_summary.configure(text="Loading original game item icons…")
            tool, image = Path(settings.dolphintool), Path(settings.disc)

            def loaded(_result, error):
                self._loading_icons = False
                if not self.winfo_exists():
                    return
                self.refresh()
                if error:
                    messagebox.showerror("Game item icons", str(error), parent=self)
                elif self.app.settings.game_id == game_id:
                    self._open_properties()

            self.app._run_in_background(lambda: disc.cache_item_icon_archive(tool, image, cache, game_id), loaded)
            return
        self._open_properties()

    def _open_properties(self):
        try:
            ItemRulesEditor(self.app, self._properties_saved)
        except (OSError, ValueError, KeyError) as err:
            messagebox.showerror("Item properties", f"Could not read original item data. Re-import the game on Setup.\n{err}", parent=self)

    def _properties_saved(self):
        self.refresh()
        if hasattr(self.app, "install_summary"):
            self.app._refresh_install_summary()

    def import_file(self, name=""):
        path = self.app._choose_path("item_import", is_file=True, parent=self, title="Import item appearance",
                                     filetypes=[("Item models", items.IMPORT_EXTENSIONS), ("All files", "*.*")])
        if not path:
            return

        def done(result, error):
            if error:
                messagebox.showerror("Item import", str(error), parent=self)
            else:
                self.refresh()
                self.listing.selection_set(result["id"])
                messagebox.showinfo("Item saved", f"Saved {result['name']}. Select Activate, then build the mod.", parent=self)
        self.app._run_in_background(lambda: self.library.import_file(Path(path), name), done)

    def activate(self):
        selected = self.listing.selection()
        if not selected:
            messagebox.showinfo("Choose a pack", "Select a saved item appearance pack first.", parent=self)
            return
        try:
            current, conflicts = self.library.conflicts(self.app.garages, selected[0])
            packs = {pack["id"]: pack for pack in self.library.all()}
            if conflicts and not messagebox.askyesno("Replace item appearances",
                    "These active packs replace some of the same files:\n" +
                    "\n".join(packs[ident]["name"] for ident in conflicts) +
                    "\n\nDeactivate them and activate this pack? Saved packs stay in the library.", parent=self):
                return
            self.library.activate(self.app.garages, selected[0], current)
            self.refresh()
        except (OSError, ValueError) as err:
            messagebox.showerror("Activate items", str(err), parent=self)

    def restore(self):
        try:
            current = self.app.garages.selections("items")
            self.app.garages.replace_item_selection(self.app.garages.active_id, current, {})
            self.refresh()
        except (OSError, ValueError) as err:
            messagebox.showerror("Restore items", str(err), parent=self)

    def deactivate(self):
        selected = self.listing.selection()
        if not selected:
            messagebox.showinfo("Choose a pack", "Select a saved appearance pack first.", parent=self)
            return
        try:
            self.library.deactivate(self.app.garages, selected[0])
            self.refresh()
        except (OSError, ValueError) as err:
            messagebox.showerror("Deactivate items", str(err), parent=self)

    def remove(self):
        selected = self.listing.selection()
        if not selected:
            messagebox.showinfo("Choose a pack", "Select a saved appearance pack first.", parent=self)
            return
        try:
            if messagebox.askyesno("Remove item pack", "Remove this saved pack from the shared library?", parent=self):
                self.library.remove(self.app.garages, selected[0])
                self.refresh()
        except (OSError, ValueError) as err:
            messagebox.showerror("Remove items", str(err), parent=self)

    def browse(self):
        ItemBrowser(self.app, self)


class _Catalogue(dict):
    """Keep entries with their matching result so an old refresh cannot replace metadata."""

    def __init__(self, entries):
        self.entries = entries
        super().__init__({title: [items.slot_label(entry["slot"]), entry["kind"], entry["author"]]
                          for title, entry in entries.items()})


class ItemBrowser(TrackBrowser):
    window_title = "Browse Item Appearances"
    heading = "ITEM APPEARANCES"
    item_label = "item appearance"
    cache_folder = "item-cache"
    window_key = "item_browser"
    tag_values = ("All", *dict.fromkeys(items.SLOTS.values()), *items.CATALOGUE_GROUPS.values())
    editor_label = "CREATE ITEM MODELS"
    editor_url = "https://github.com/snailspeed3/RiiStudio"
    import_extensions = items.IMPORT_EXTENSIONS
    import_description = "appearance file, SZS, ZIP or RAR"

    def __init__(self, app, page):
        self.page = page
        self.entries_by_title = {}
        super().__init__(app, page.library, page.refresh)

    def _catalogue(self, refresh):
        entries = items.catalogue(self.cache, refresh)
        entries_by_title = {}
        for entry in entries:
            title = f"{entry['name']} ({items.slot_label(entry['slot'])}; {entry['author']})"
            if not entry["download"]:
                title += " [no download]"
            unique, number = title, 2
            while unique in entries_by_title:
                unique = f"{title} [{number}]"
                number += 1
            entries_by_title[unique] = entry
        return _Catalogue(entries_by_title)

    def _filter(self):
        if isinstance(self.items, _Catalogue):
            self.entries_by_title = self.items.entries
        super()._filter()
        if not self.catalogue_error:
            unavailable = sum(not self.entries_by_title[title]["download"] for title in self.visible)
            self.status.config(text=f"{len(self.visible)} appearances; {unavailable} without a download link. "
                               "Open the wiki page for availability and usage terms.")

    def _schedule_search(self):
        # These are rows in one shared wiki page, rather than separate wiki pages.
        self._filter()

    def _details(self, title):
        entry = self.entries_by_title[title].copy()
        details = {"title": title, "author": entry["author"], "downloads": [entry["download"]] if entry["download"] else [],
                   "preview": entry.get("preview", ""),
                   "url": entry.get("page") or items.URL + "#" + urllib.parse.quote(
                       entry.get("section") or items.slot_label(entry["slot"]) + "_" + entry["slot"])}
        if entry.get("page") and not details["preview"]:
            try:
                wiki_title = urllib.parse.unquote(urllib.parse.urlsplit(entry["page"]).path.split("/wiki/", 1)[1])
                details["preview"] = tracks.page_details(wiki_title, self.cache).get("preview", "")
            except (OSError, ValueError, KeyError):
                # A missing optional image must not hide the creator's download.
                pass
        return details

    def _import_path(self, path, details, tags):
        entry = self.entries_by_title.get(details["title"]) if details else None
        return self.library.import_file(path, entry["name"] if entry else "",
                                        entry["author"] if entry else "", details["url"] if details else "")

    def _done(self, result, error):
        if not self.winfo_exists():
            return
        if error:
            self.status.config(text=f"Import failed: {error}")
            messagebox.showerror("Item import", str(error), parent=self)
            return
        self.changed()
        self.page.listing.selection_set(result["id"])
        self.status.config(text=f"Saved {result['name']}. Activate it in My Items.")
        messagebox.showinfo("Item saved", f"Saved {result['name']}. Close this browser, select Activate in My Items, "
                            "then build the mod.", parent=self)
