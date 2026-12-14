"""Browse the community track catalogue and import downloaded courses."""

import tkinter as tk
import urllib.parse
import webbrowser
from pathlib import Path
from tkinter import messagebox, ttk

from vehiclegarage import preview, textures, tracks


class TrackBrowser(tk.Toplevel):
    window_title = "Browse Tracks"
    heading = "TRACK LIBRARY"
    item_label = "track"
    cache_folder = "track-cache"
    window_key = "track_browser"
    tag_values = ("All", "Custom", "Retro", "Edit", "Texture")
    editor_label = "CREATE TRACKS"
    editor_url = "https://github.com/WiiListZ/mkwii-advanced-editor"
    import_extensions = "*.szs *.zip *.rar"
    import_description = "SZS, ZIP or RAR"

    def __init__(self, app, library, changed):
        super().__init__(app)
        self.app, self.library, self.changed = app, library, changed
        self.cache = app.root_dir / self.cache_folder
        self.items: dict[str, list[str]] = {}
        self.visible: list[str] = []
        self.details = None
        self.image = None
        self.content_matches: set[str] = set()
        self.search_job = None
        self.search_generation = 0
        self.load_generation = 0
        self.catalogue_error = ""
        self.title(self.window_title)
        self.transient(app)
        self.geometry("850x600")
        self.minsize(760, 500)
        self.configure(background="#07152d")
        outer = ttk.Frame(self, style="App.TFrame", padding=12)
        outer.pack(fill="both", expand=True)
        ttk.Label(outer, text=self.heading, style="PageTitle.TLabel").pack(anchor="w")
        ttk.Label(outer, text=f"1. Select a {self.item_label}.  2. Open its download page and save the file.  "
                  f"3. Return here and import the downloaded {self.import_description}.",
                  style="Muted.TLabel").pack(anchor="w")
        credits = ttk.Frame(outer, style="App.TFrame")
        credits.pack(fill="x", pady=(2, 0))
        ttk.Label(credits, text="Catalogue and previews: Custom Mario Kart Wiiki.",
                  style="Muted.TLabel").pack(side="left")
        ttk.Button(credits, text="OPEN WIIKI", style="Secondary.TButton",
                   command=lambda: self._open_url(textures.WIKI)).pack(side="left", padx=8)
        ttk.Button(credits, text=self.editor_label, style="Secondary.TButton",
                   command=lambda: self._open_url(self.editor_url)).pack(side="left")
        row = ttk.Frame(outer, style="App.TFrame")
        row.pack(fill="x", pady=8)
        ttk.Label(row, text="Search", style="App.TLabel").pack(side="left", padx=(0, 8))
        self.search = tk.StringVar()
        ttk.Entry(row, textvariable=self.search).pack(side="left", fill="x", expand=True)
        self.tag = tk.StringVar(value="All")
        tag_picker = ttk.Combobox(row, textvariable=self.tag, state="readonly", width=10,
                                  values=self.tag_values)
        tag_picker.pack(side="left", padx=(8, 0))
        tag_picker.bind("<<ComboboxSelected>>", lambda _event: self._filter())
        ttk.Button(row, text="REFRESH", style="Secondary.TButton",
                   command=lambda: self._load(True)).pack(side="left", padx=8)
        self.search.trace_add("write", lambda *_: self._schedule_search())
        body = ttk.Frame(outer, style="App.TFrame")
        body.pack(fill="both", expand=True)
        self.listbox = tk.Listbox(
            body, background="#102444", foreground="#f7f6f8", selectbackground="#755700",
            selectforeground="#ffffff", highlightthickness=0, borderwidth=0, exportselection=False,
        )
        self.listbox.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(body, orient="vertical", command=self.listbox.yview)
        scroll.pack(side="left", fill="y")
        self.listbox.configure(yscrollcommand=scroll.set)
        self.listbox.bind("<<ListboxSelect>>", self._selected)
        details = ttk.Frame(body, style="Panel.TFrame", padding=12, width=350)
        details.pack(side="right", fill="y", padx=(8, 0))
        details.pack_propagate(False)
        self.info = ttk.Label(details, text=f"Select a {self.item_label}", style="Panel.TLabel", wraplength=320)
        self.info.pack(anchor="w", fill="x")
        self.preview = ttk.Label(details, text="No preview", style="Panel.TLabel")
        self.preview.pack(anchor="center", pady=6)
        ttk.Button(details, text="OPEN WIKI PAGE", style="Secondary.TButton",
                   command=self._open_page).pack(fill="x", pady=(12, 0))
        ttk.Button(details, text="OPEN DOWNLOAD PAGE", style="Secondary.TButton",
                   command=self._open_download).pack(fill="x", pady=(8, 0))
        ttk.Button(details, text="IMPORT DOWNLOADED FILE", style="Primary.TButton",
                   command=self._import).pack(fill="x", pady=(8, 0))
        footer = ttk.Frame(outer, style="App.TFrame")
        footer.pack(side="bottom", fill="x", pady=(8, 0), before=body)
        ttk.Button(footer, text="CLOSE", style="Secondary.TButton", command=self.destroy).pack(side="right")
        self.status = ttk.Label(footer, text="Loading...", style="Muted.TLabel")
        self.status.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.app.window_positions.remember(self, self.window_key)
        self._load(False)

    def destroy(self):
        if self.search_job is not None:
            self.after_cancel(self.search_job)
            self.search_job = None
        super().destroy()

    def _load(self, refresh):
        self.load_generation += 1
        generation = self.load_generation
        self.catalogue_error = ""
        self.status.config(text=f"Loading {self.item_label} catalogue...")
        def done(result, error):
            if not self.winfo_exists() or generation != self.load_generation:
                return
            if error:
                self.catalogue_error = str(error)
                self.status.config(text=f"Catalogue unavailable: {error}")
                return
            self.items = result
            self._filter()
        self.app._run_in_background(lambda: self._catalogue(refresh), done)

    def _catalogue(self, refresh):
        return tracks.catalogue(self.cache, refresh)

    def _filter(self):
        selection = self.listbox.curselection()
        selected_title = self.visible[selection[0]] if selection and selection[0] < len(self.visible) else None
        query = self.search.get()
        tag = self.tag.get()
        self.visible = sorted((name for name, tags in self.items.items()
                               if (tag == "All" or tag in tags)
                               and self._matches_item(name)
                               and (tracks.matches_search(name + " " + " ".join(tags), query)
                                    or name in self.content_matches)),
                              key=str.casefold)
        self.listbox.delete(0, "end")
        for name in self.visible:
            self.listbox.insert("end", name)
        if selected_title in self.visible:
            self.listbox.selection_set(self.visible.index(selected_title))
        else:
            self.details = None
            self.image = None
            self.preview.config(image="", text="No preview")
            self.info.config(text=f"Select a {self.item_label}")
        self.status.config(text=f"{len(self.visible)} results. Tags depend on wiki categories.")

    def _matches_item(self, name):
        return True

    def _schedule_search(self):
        self.search_generation += 1
        generation = self.search_generation
        if self.search_job:
            self.after_cancel(self.search_job)
            self.search_job = None
        self.content_matches.clear()
        self._filter()
        query = self.search.get().strip()
        if not query:
            return
        def start():
            self.search_job = None
            def done(result, error):
                if not self.winfo_exists() or generation != self.search_generation:
                    return
                if error:
                    self.status.config(text=f"Wiki content search unavailable: {error}. Showing local matches.")
                    return
                self.content_matches = result
                self._filter()
            self.app._run_in_background(lambda: tracks.wiki_search(query), done)
        self.search_job = self.after(500, start)

    def _selected(self, _event=None):
        selected = self.listbox.curselection()
        if not selected:
            return
        title = self.visible[selected[0]]
        self.details = None
        self.image = None
        self.preview.config(image="", text="Loading preview...")
        self.info.config(text=f"{title}\nLoading details...")
        def done(result, error):
            if not self.winfo_exists() or not self.listbox.curselection():
                return
            if self.visible[self.listbox.curselection()[0]] != title:
                return
            if error:
                self.info.config(text=f"{title}\nCould not load details: {error}")
                return
            details, image_data, image_error = result
            self.details = details
            downloads = details.get("downloads", [])
            download_host = urllib.parse.urlsplit(downloads[0]).hostname if downloads else None
            self.info.config(text=f"{title}\nCreator: {details.get('author') or 'Unknown'}\n"
                             f"Tags: {', '.join(self.items[title])}\nWiki source: {details['url']}\n"
                             f"Download site: {download_host or 'See wiki page'}")
            if image_data:
                try:
                    self.image = tk.PhotoImage(master=self, data=image_data)
                    factor = max(1, (max(self.image.width(), self.image.height()) + 239) // 240)
                    self.image = self.image.subsample(factor)
                    self.preview.config(image=self.image, text="")
                except tk.TclError as err:
                    image_error = str(err)
            if image_error:
                self.preview.config(image="", text="No preview available")
                self.status.config(text=f"Preview unavailable: {image_error}")
            elif not image_data:
                self.preview.config(image="", text="No preview available")
        def work():
            details = self._details(title)
            image_data = None
            image_error = None
            if details.get("preview"):
                try:
                    image_data = tracks.preview_bytes(details["preview"], self.cache)
                    if not image_data.startswith((b"\x89PNG", b"GIF8")):
                        image_data = preview.decode(image_data)
                except (OSError, ValueError) as err:
                    image_error = str(err)
            return details, image_data, image_error
        self.app._run_in_background(work, done)

    def _details(self, title):
        return tracks.page_details(title, self.cache)

    def _open_url(self, url):
        if not webbrowser.open(url):
            messagebox.showerror("Browser", f"Could not open {url}", parent=self)

    def _open_page(self):
        if self.details:
            self._open_url(self.details["url"])

    def _open_download(self):
        if not self.details:
            messagebox.showinfo("Download", f"Select a {self.item_label} first.", parent=self)
            return
        downloads = self.details.get("downloads", [])
        if not downloads:
            messagebox.showinfo("Download", "No direct download link was found. "
                                "The wiki page will open so you can look for one.", parent=self)
        if not webbrowser.open(downloads[0] if downloads else self.details["url"]):
            messagebox.showerror("Browser", "Could not open the download link", parent=self)
        else:
            self.status.config(text="Page opened. Download the file there, then import it here.")

    def _import_tags(self, details):
        tags = list(self.items.get(details["title"], [])) if details else []
        query = self.search.get().strip()
        if query and query.casefold() not in {tag.casefold() for tag in tags}:
            tags.append(query)
        return ", ".join(tags)

    def _import_path(self, path: Path, details, tags: str):
        return self.library.import_files(path, details["title"] if details else "",
                                         details.get("author", "") if details else "",
                                         details["url"] if details else "", tags)

    def _done(self, result, error):
        if not self.winfo_exists():
            return
        if error:
            self.status.config(text=f"Import failed: {error}")
            messagebox.showerror("Track import", str(error), parent=self)
            return
        self.changed()
        saved = result[0].name if len(result) == 1 else f"{len(result)} tracks"
        self.status.config(text=f"Saved {saved}. Assign and activate in My Tracks.")
        messagebox.showinfo(
            "Tracks saved",
            f"{saved} {'has' if len(result) == 1 else 'have'} been added to your saved tracks.\n\n"
            "Close the track library, then choose a stock slot and activate the track in My Tracks. "
            "The in-game name is set automatically; edit it if it does not fit.",
            parent=self,
        )

    def _import(self):
        label = getattr(self, "item_label", "track")
        path = self.app._choose_path(f"{label}_import", is_file=True, parent=self,
                                     title=f"Choose a {label}",
                                     filetypes=[(f"{label.title()} files", self.import_extensions), ("All files", "*.*")])
        if path:
            details = self.details
            tags = self._import_tags(details)
            self.status.config(text=f"Importing {label}...")
            self._start_import(Path(path), details, tags)

    def _start_import(self, path: Path, details, tags: str):
        self.app._run_in_background(lambda: self._import_path(path, details, tags), self._done)
