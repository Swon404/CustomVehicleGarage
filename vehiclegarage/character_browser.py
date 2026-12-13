"""Browse community character packs for a selected stock character."""

from pathlib import Path
import tkinter as tk
from tkinter import messagebox, ttk

from vehiclegarage import characters, textures
from vehiclegarage.track_browser import TrackBrowser


def choose_pack_variant(parent, folders: tuple[str, ...]) -> str | None:
    window = tk.Toplevel(parent)
    window.title("Choose character version")
    window.transient(parent)
    window.configure(background="#07152d")
    frame = ttk.Frame(window, style="App.TFrame", padding=12)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text="This archive contains different versions of the same files.\n"
              "Choose a folder. Files in its parent folders are also included.",
              style="Muted.TLabel", justify="left").pack(anchor="w", pady=(0, 8))
    list_frame = ttk.Frame(frame, style="App.TFrame")
    list_frame.pack(fill="both", expand=True)
    listing = tk.Listbox(list_frame, width=70, height=min(8, len(folders)), exportselection=False,
                         background="#102444", foreground="#f7f6f8", selectbackground="#755700",
                         highlightthickness=0, borderwidth=0)
    vertical = ttk.Scrollbar(list_frame, orient="vertical", command=listing.yview)
    horizontal = ttk.Scrollbar(list_frame, orient="horizontal", command=listing.xview)
    listing.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
    vertical.pack(side="right", fill="y")
    horizontal.pack(side="bottom", fill="x")
    listing.pack(side="left", fill="both", expand=True)
    for folder in folders:
        listing.insert("end", "(archive root)" if folder == "." else folder)
    chosen: list[str] = []

    def select():
        selection = listing.curselection()
        if not selection:
            messagebox.showinfo("Choose a version", "Select a folder first.", parent=window)
            return
        chosen.append(folders[selection[0]])
        window.destroy()

    buttons = ttk.Frame(frame, style="App.TFrame")
    buttons.pack(fill="x", pady=(8, 0))
    ttk.Button(buttons, text="IMPORT SELECTED", style="Primary.TButton", command=select).pack(side="left")
    ttk.Button(buttons, text="CANCEL", style="Secondary.TButton", command=window.destroy).pack(side="right")
    listing.bind("<Double-Button-1>", lambda _event: select())
    window.bind("<Escape>", lambda _event: window.destroy())
    parent._root().window_positions.remember(window, "character_variant")
    window.grab_set()
    parent.wait_window(window)
    return chosen[0] if chosen else None


def import_character_pack(app, parent, library, path: Path, slot: int, done,
                          name: str = "", author: str = "", source: str = "", tags: str = "") -> None:
    def start(variant: str | None):
        def finished(result, error):
            if not parent.winfo_exists():
                return
            if isinstance(error, textures.PackVariants):
                selected = choose_pack_variant(parent, error.folders)
                if selected is not None:
                    start(selected)
                else:
                    done(None, None)
            else:
                done(result, error)
        app._run_in_background(
            lambda: library.import_file(path, slot, name, author, source, tags, variant=variant), finished
        )
    start(None)


class CharacterBrowser(TrackBrowser):
    window_title = "Browse Characters"
    heading = "CHARACTER LIBRARY"
    item_label = "character"
    cache_folder = "character-cache"
    window_key = "character_browser"
    tag_values = ("All", "Custom", "Edit", "Import", "Model Swap", "Retro", "Texture")
    editor_label = "CREATE CHARACTER SKINS"
    editor_url = "https://github.com/karps-games/mk-skin-studio"

    def __init__(self, app, library: characters.Library, changed, slot: int):
        self.slot = slot
        self.only_character = tk.BooleanVar(master=app, value=True)
        self.index_matches: set[str] = set()
        self.index_loading = True
        self.index_error = ""
        super().__init__(app, library, changed)
        character = characters.CHARACTERS[slot][0]
        self.title(f"Browse Characters - replacing {character}")
        body = self.listbox.master
        options = ttk.Frame(body.master, style="App.TFrame")
        options.pack(fill="x", before=body, pady=(0, 6))
        ttk.Checkbutton(options, text=f"Show wiki matches for {character}", variable=self.only_character,
                        command=self._filter).pack(side="left")
        ttk.Label(options, text="Incomplete list; compatibility is checked on import.",
                  style="Muted.TLabel").pack(side="left", padx=8)

    def _catalogue(self, refresh):
        return characters.catalogue(self.cache, refresh)

    def _load(self, refresh):
        self.index_loading = True
        self.index_error = ""
        self.index_matches.clear()
        self._filter()
        super()._load(refresh)
        generation = self.load_generation

        def done(index, error):
            if not self.winfo_exists() or generation != self.load_generation:
                return
            self.index_loading = False
            if error:
                self.index_error = str(error)
                messagebox.showwarning(
                    "Character list unavailable",
                    f"Could not load the wiki's character list: {error}\n\n"
                    "Uncheck the character filter to browse all packs, or try Refresh.",
                    parent=self,
                )
            else:
                self.index_matches = set(index.get(characters.CHARACTERS[self.slot][0], []))
            self._filter()

        self.app._run_in_background(lambda: characters.character_index(self.cache, refresh), done)

    def _matches_item(self, name):
        return not self.only_character.get() or name in self.index_matches

    def _filter(self):
        super()._filter()
        if self.catalogue_error:
            self.status.config(text=f"Catalogue unavailable: {self.catalogue_error}")
        elif not self.only_character.get():
            self.status.config(text=f"{len(self.visible)} results; showing all characters.")
        elif self.index_loading:
            self.status.config(text="Loading wiki character matches...")
        elif self.index_error:
            self.status.config(text="Character matches unavailable; uncheck the filter or refresh.")
        else:
            self.status.config(text=f"{len(self.visible)} wiki matches; verify compatibility when importing.")

    def _start_import(self, path: Path, details, tags: str):
        import_character_pack(self.app, self, self.library, path, self.slot, self._done,
                              details["title"] if details else "",
                              details.get("author", "") if details else "",
                              details["url"] if details else "", tags)

    def _done(self, result, error):
        if not self.winfo_exists():
            return
        if error:
            self.status.config(text=f"Import failed: {error}")
            messagebox.showerror("Character import", str(error), parent=self)
            return
        if result is None:
            self.status.config(text="Import cancelled.")
            return
        self.changed()
        self.status.config(text=f"Saved {result.name}. Activate it in My Characters.")
        messagebox.showinfo("Character saved",
                            f"{result.name} was saved for {characters.CHARACTERS[self.slot][0]}.\n\n"
                            "Close this window and activate it in My Characters.", parent=self)
