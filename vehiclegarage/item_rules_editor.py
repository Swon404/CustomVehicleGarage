"""Edit one garage's item probabilities and verified effect timers."""

import tkinter as tk
from tkinter import messagebox, ttk

from vehiclegarage import item_rules


class IntegerScale(ttk.Scale):
    """A slider that shares an exact integer value with a text entry."""

    def __init__(self, parent, value, low, high, **kwargs):
        self.text_value, self.low, self.high = value, low, high
        self.position = tk.DoubleVar(parent, value=low)
        self.syncing = False
        super().__init__(parent, from_=low, to=high, variable=self.position,
                         command=self._dragged, style="ItemRules.Horizontal.TScale", **kwargs)
        self.trace = value.trace_add("write", self._typed)
        self.bind("<Destroy>", self._cleanup, add="+")
        self._typed()

    def _dragged(self, position):
        if self.syncing:
            return
        number = max(self.low, min(self.high, round(float(position))))
        self.text_value.set(str(number))

    def _typed(self, *_):
        try:
            number = int(self.text_value.get())
        except ValueError:
            return
        if self.low <= number <= self.high:
            self.syncing = True
            try:
                self.position.set(number)
            finally:
                self.syncing = False

    def _cleanup(self, event):
        if event.widget is self:
            self.text_value.trace_remove("write", self.trace)


class ItemRulesEditor(tk.Toplevel):
    def __init__(self, app, changed):
        game_id = app.settings.game_id
        cache = app.cache / game_id
        tables = item_rules.stock_tables((cache / "Race/Common.szs").read_bytes())
        garage_id = app.garages.active_id
        expected = app.garages.item_rules(garage_id)
        try:
            defaults = item_rules.timer_defaults((cache / "rel/StaticR.rel").read_bytes(), game_id)
            timer_note = "Whole frames, 1–3600. 60 frames = 1 second. Golden's window is separate from each boost."
        except (OSError, ValueError) as err:
            defaults = {}
            timer_note = str(err) if isinstance(err, ValueError) else "Re-import original US game data to edit timers."
        super().__init__(app)
        self._configure_styles()
        self.app, self.changed, self.garage_id = app, changed, garage_id
        self.expected, self.rules = expected, item_rules.validate(expected)
        self.tables, self.defaults = tables, defaults
        self.current = (0, 0)
        self.bulk_source = 0
        self.bulk_weights = []
        self.title("Item Properties — " + app.garages.name(garage_id))
        self.transient(app)
        self.geometry(f"860x{min(740, self.winfo_screenheight() - 100)}")
        self.minsize(700, 500)
        self.configure(background="#07152d")
        outer = ttk.Frame(self, style="App.TFrame", padding=12)
        outer.pack(fill="both", expand=True)
        ttk.Label(outer, text="ITEM PROPERTIES", style="PageTitle.TLabel").pack(anchor="w")
        ttk.Label(outer, text=f"Garage: {app.garages.name(garage_id)}. Save, then build again to apply.",
                  style="Muted.TLabel").pack(anchor="w", pady=(4, 10))
        tabs = ttk.Notebook(outer, style="ItemRules.TNotebook")
        tabs.pack(fill="both", expand=True)
        probabilities = ttk.Frame(tabs, style="App.TFrame", padding=8)
        timers = ttk.Frame(tabs, style="App.TFrame", padding=12)
        tabs.add(probabilities, text="Item Probabilities")
        tabs.add(timers, text="Effect Timers")
        pickers = ttk.Frame(probabilities, style="App.TFrame")
        pickers.pack(fill="x")
        self.table = ttk.Combobox(pickers, state="readonly", width=31, values=item_rules.TABLE_NAMES)
        self.table.current(0)
        self.table.pack(side="left", padx=(0, 10))
        self.column = ttk.Combobox(pickers, state="readonly", width=26)
        self.column.pack(side="left")
        self.table.bind("<<ComboboxSelected>>", lambda _: self._switch(True))
        self.column.bind("<<ComboboxSelected>>", lambda _: self._switch(False))
        ttk.Label(probabilities, text="Relative weights are 0–255. Saved shares use 0.5% steps, before item eligibility checks.",
                  style="Muted.TLabel", wraplength=700).pack(anchor="w", pady=6)
        body = ttk.Frame(probabilities, style="App.TFrame")
        body.pack(fill="both", expand=True)
        canvas = tk.Canvas(body, background="#07152d", highlightthickness=0)
        scrollbar = ttk.Scrollbar(body, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        rows = ttk.Frame(canvas, style="App.TFrame")
        rows.columnconfigure(1, weight=1)
        window = canvas.create_window((0, 0), window=rows, anchor="nw")
        rows.bind("<Configure>", lambda _: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda event: canvas.itemconfigure(window, width=event.width))
        for column, label in enumerate(("ITEM", "WEIGHT", "VALUE", "SHARE")):
            ttk.Label(rows, text=label, style="ItemRules.Header.TLabel").grid(
                row=0, column=column, sticky="w", padx=(0, 12), pady=(8, 10))
        self.weights, self.spins, self.shares, self.sliders = [], [], [], []
        for row, name in enumerate(item_rules.ITEM_NAMES):
            ttk.Label(rows, text=name, style="App.TLabel").grid(row=row + 1, column=0, sticky="w", padx=(0, 20), pady=6)
            value = tk.StringVar(self)
            slider = IntegerScale(rows, value, 0, 255, length=240)
            slider.grid(row=row + 1, column=1, sticky="ew", padx=(0, 16), pady=6)
            spin = ttk.Entry(rows, width=6, textvariable=value, justify="right", style="ItemRules.TEntry")
            spin.grid(row=row + 1, column=2, sticky="w", pady=6)
            share = ttk.Label(rows, style="Muted.TLabel", width=10, anchor="e")
            share.grid(row=row + 1, column=3, sticky="e", padx=(12, 8))
            value.trace_add("write", lambda *_: self._preview())
            self.weights.append(value)
            self.spins.append(spin)
            self.shares.append(share)
            self.sliders.append(slider)
        for widget in (canvas, rows, *rows.winfo_children()):
            widget.bind("<MouseWheel>", lambda event: self._scroll_weights(canvas, event))
        self.probability_note = ttk.Label(probabilities, style="Muted.TLabel", wraplength=700)
        self.probability_note.pack(anchor="w", pady=6)
        self.reset_column_button = ttk.Button(probabilities, text="RESTORE THIS COLUMN", style="Secondary.TButton",
                                             command=self._reset_column)
        self.reset_column_button.pack(anchor="w")
        ttk.Label(timers, text=timer_note, style="Muted.TLabel", wraplength=660).grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 20))
        timers.columnconfigure(0, weight=1)
        self.timer_values, self.timer_sliders, self.timer_details = {}, {}, {}
        for index, (key, (label, _)) in enumerate(item_rules.TIMERS.items()):
            row = 1 + index * 3
            ttk.Label(timers, text=label, style="App.TLabel").grid(row=row, column=0, columnspan=3, sticky="w", pady=(8, 4))
            value = tk.StringVar(self, value=str(self.rules["timers"].get(key, defaults.get(key, "Stock"))))
            self.timer_values[key] = value
            slider = IntegerScale(timers, value, 1, 3600, length=360,
                                  state="normal" if defaults else "disabled")
            slider.grid(row=row + 1, column=0, sticky="ew", padx=(0, 16), pady=(0, 4))
            self.timer_sliders[key] = slider
            entry = ttk.Entry(timers, textvariable=value, width=7, justify="right", style="ItemRules.TEntry",
                              state="normal" if defaults else "disabled")
            entry.grid(row=row + 1, column=1)
            ttk.Label(timers, text="frames", style="Muted.TLabel").grid(row=row + 1, column=2, padx=(8, 0))
            detail = ttk.Label(timers, style="Muted.TLabel")
            detail.grid(row=row + 2, column=0, columnspan=3, sticky="w", pady=(0, 12))
            self.timer_details[key] = detail
            value.trace_add("write", lambda *_, key=key: self._timer_preview(key))
            self._timer_preview(key)
        ttk.Button(timers, text="RESTORE STOCK TIMERS", style="Secondary.TButton",
                   command=self._reset_timers).grid(row=13, column=0, columnspan=3, sticky="w", pady=20)
        actions = ttk.Frame(outer, style="App.TFrame")
        actions.pack(fill="x", pady=(12, 0))
        ttk.Button(actions, text="RESTORE ALL STOCK", style="Secondary.TButton", command=self._reset_all).pack(side="left")
        ttk.Button(actions, text="SAVE", style="Primary.TButton", command=self.save).pack(side="right")
        ttk.Button(actions, text="CANCEL", style="Secondary.TButton", command=self.destroy).pack(side="right", padx=8)
        self._columns()
        self._render_column()
        app.window_positions.remember(self, "item_properties")

    def _configure_styles(self):
        style = ttk.Style(self)
        style.configure("ItemRules.TNotebook", background="#07152d", borderwidth=0,
                        bordercolor="#07152d", lightcolor="#07152d", darkcolor="#07152d", tabmargins=0)
        style.configure("ItemRules.TNotebook.Tab", background="#1a355a", foreground="#f7f6f8",
                        padding=(18, 10), font=("Segoe UI", 10, "bold"), borderwidth=0,
                        lightcolor="#1a355a", darkcolor="#1a355a")
        style.map("ItemRules.TNotebook.Tab", background=[("selected", "#ffda45"), ("active", "#285b91")],
                  foreground=[("selected", "#171717")],
                  lightcolor=[("selected", "#ffda45")], darkcolor=[("selected", "#ffda45")])
        style.configure("ItemRules.Header.TLabel", background="#07152d", foreground="#c2d6ee",
                        font=("Segoe UI", 9, "bold"))
        style.configure("ItemRules.TEntry", fieldbackground="#1a355a", foreground="#f7f6f8",
                        insertcolor="#f7f6f8", bordercolor="#4c79aa", lightcolor="#1a355a",
                        darkcolor="#1a355a", padding=(6, 4))
        style.map("ItemRules.TEntry", fieldbackground=[("disabled", "#102444")],
                  foreground=[("disabled", "#c2d6ee")])
        style.configure("ItemRules.Horizontal.TScale", background="#ffda45", troughcolor="#28466e",
                        bordercolor="#28466e", lightcolor="#ffda45", darkcolor="#ffda45")
        style.map("ItemRules.Horizontal.TScale", background=[("disabled", "#53647a"), ("active", "#ffe989")],
                  lightcolor=[("disabled", "#53647a")], darkcolor=[("disabled", "#53647a")])

    @staticmethod
    def _scroll_weights(canvas, event):
        if event.delta:
            canvas.yview_scroll(-int(event.delta / 120) or (-1 if event.delta > 0 else 1), "units")
        return "break"

    def _timer_preview(self, key):
        if key not in self.defaults:
            self.timer_details[key].configure(text="Unavailable for this import")
            return
        original = f"Stock: {self.defaults[key] / 60:g} seconds"
        try:
            frames = int(self.timer_values[key].get())
            if not 1 <= frames <= 3600:
                raise ValueError()
            text = f"{frames / 60:.2f} seconds   ·   {original}"
            if frames < 60:
                text += "   ·   Experimental: under 1 second"
        except ValueError:
            text = f"Enter 1–3600 whole frames   ·   {original}"
        self.timer_details[key].configure(text=text)

    def _columns(self):
        table, _ = self.current
        if table == 5:
            labels = [f"Special box ID {i}" + (" (unused)" if i >= 12 else "") for i in range(16)]
        elif table >= 6:
            labels = [f"Score/coin deficit band {i + 1}" for i in range(3)]
        else:
            labels = [f"Position {i + 1}" for i in range(12)] + ["All positions"]
        self.column.configure(values=labels)
        self.column.current(12 if self.current[1] == -1 else self.current[1])

    def _render_column(self):
        table, column = self.current
        if column == -1:
            weights = self.bulk_weights
        else:
            stock = item_rules.column_weights(self.tables, table, column)
            weights = self.rules["probabilities"].get(f"{table}:{column}", stock)
        unused = table == 5 and column >= 12
        for row, (value, spin) in enumerate(zip(self.weights, self.spins)):
            value.set(str(weights[row]))
            spin.configure(state="disabled" if unused or (table >= 6 and row == 15) else "normal")
            self.sliders[row].configure(state="disabled" if unused or (table >= 6 and row == 15) else "normal")
        note = ("Unused stock column; preserved unchanged." if unused else
                "Bullet Bill is unavailable in Battle because arenas may lack item routes." if table >= 6 else
                "These rules apply to all users of the selected table. Smaller rooms can remap positions.")
        if table in (4, 10, 11):
            note += " Online gameplay requires matching rules and compatibility testing."
        if column == -1:
            note = (f"Starting from Position {self.bulk_source + 1}. These weights apply to all 12 positions "
                    "in this table when saved. Other modes and tables keep their own settings.")
            if table == 4:
                note += " Online gameplay requires matching rules and compatibility testing."
        self.reset_column_button.configure(text="RESTORE ALL POSITIONS" if column == -1 else "RESTORE THIS COLUMN")
        self.probability_note.configure(text=note)
        self._preview()

    def _preview(self):
        if len(self.weights) != 19:
            return
        try:
            weights = [int(value.get()) for value in self.weights]
            if any(not 0 <= value <= 255 for value in weights):
                raise ValueError()
            total = sum(weights)
            if total:
                weights = item_rules.game_weights(weights)
                total = 200
            for label, weight in zip(self.shares, weights):
                label.configure(text=f"{weight / total:.1%}" if total else "Unused")
        except ValueError:
            for label in self.shares:
                label.configure(text="Invalid weight")

    def _capture_column(self):
        table, column = self.current
        if table == 5 and column >= 12:
            return
        try:
            weights = [int(value.get()) for value in self.weights]
        except ValueError:
            raise ValueError("Enter whole-number weights from 0 to 255") from None
        candidate = item_rules.validate(self.rules)
        columns = range(12) if column == -1 else (column,)
        for target in columns:
            key = f"{table}:{target}"
            if weights == item_rules.column_weights(self.tables, table, target):
                candidate["probabilities"].pop(key, None)
            else:
                candidate["probabilities"][key] = weights.copy()
        self.rules = item_rules.validate(candidate)
        if column == -1:
            self.bulk_weights = weights.copy()

    def _switch(self, table_changed):
        try:
            self._capture_column()
        except ValueError as err:
            self.table.current(self.current[0])
            self._columns()
            messagebox.showerror("Item probabilities", str(err), parent=self)
            return
        table = self.table.current()
        column = 0 if table_changed else self.column.current()
        if table < 5 and column == 12:
            if self.current[1] != -1:
                self.bulk_source = self.current[1]
                self.bulk_weights = [int(value.get()) for value in self.weights]
            column = -1
        self.current = (table, column)
        self._columns()
        self._render_column()

    def _reset_column(self):
        table, column = self.current
        if column == -1:
            for target in range(12):
                self.rules["probabilities"].pop(f"{table}:{target}", None)
            self.current = (table, self.bulk_source)
            self._columns()
        else:
            self.rules["probabilities"].pop(f"{table}:{column}", None)
        self._render_column()

    def _reset_timers(self):
        self.rules["timers"] = {}
        for key, value in self.timer_values.items():
            value.set(str(self.defaults.get(key, "Stock")))

    def _reset_all(self):
        self.rules = item_rules.empty()
        self._reset_timers()
        if self.current[1] == -1:
            self.current = (self.current[0], self.bulk_source)
            self._columns()
        self._render_column()

    def save(self):
        try:
            self._capture_column()
            candidate = item_rules.validate(self.rules)
            if self.defaults:
                try:
                    frames = {key: int(value.get()) for key, value in self.timer_values.items()}
                except ValueError:
                    raise ValueError("Enter whole-number timer frames from 1 to 3600") from None
                candidate["timers"] = {key: value for key, value in frames.items() if value != self.defaults[key]}
            self.app.garages.replace_item_rules(self.garage_id, self.expected, candidate)
        except (ValueError, OSError) as err:
            messagebox.showerror("Save item properties", str(err), parent=self)
            return
        self.changed()
        self.destroy()
