"""Remember application window geometry and keep it on an available monitor."""

import ctypes
import os
import tkinter as tk
from ctypes import wintypes
from pathlib import Path
from tkinter import messagebox, simpledialog, ttk

from vehiclegarage.settings import Settings


def monitor_work_areas(window: tk.Misc) -> list[tuple[int, int, int, int]]:
    if os.name != "nt":
        return [(0, 0, window.winfo_screenwidth(), window.winfo_screenheight())]

    class MonitorInfo(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC,
                                       ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)
    user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MonitorInfo)]
    user32.GetMonitorInfoW.restype = wintypes.BOOL
    user32.EnumDisplayMonitors.argtypes = [wintypes.HDC, ctypes.POINTER(wintypes.RECT),
                                           callback_type, wintypes.LPARAM]
    user32.EnumDisplayMonitors.restype = wintypes.BOOL
    areas: list[tuple[int, int, int, int]] = []
    errors: list[OSError] = []

    @callback_type
    def collect(monitor, _dc, _rect, _data):
        info = MonitorInfo()
        info.cbSize = ctypes.sizeof(info)
        if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            errors.append(ctypes.WinError(ctypes.get_last_error()))
            return False
        area = (info.rcWork.left, info.rcWork.top, info.rcWork.right, info.rcWork.bottom)
        if info.dwFlags & 1:
            areas.insert(0, area)
        else:
            areas.append(area)
        return True

    if not user32.EnumDisplayMonitors(None, None, collect, 0):
        raise errors[0] if errors else ctypes.WinError(ctypes.get_last_error())
    if not areas:
        raise OSError("No monitor work areas were returned")
    return areas


def fit_geometry(geometry: list[int], areas: list[tuple[int, int, int, int]]) -> list[int]:
    if (not isinstance(geometry, list) or len(geometry) != 4
            or any(type(value) is not int for value in geometry)
            or geometry[0] <= 0 or geometry[1] <= 0):
        raise ValueError("Invalid saved window geometry")
    if not areas or any(right <= left or bottom <= top for left, top, right, bottom in areas):
        raise ValueError("No valid monitor work areas")
    width, height, x, y = geometry

    def overlap(area):
        left, top, right, bottom = area
        return max(0, min(x + width, right) - max(x, left)) * max(0, min(y + height, bottom) - max(y, top))

    edges = sorted({x, x + width, *(max(x, min(x + width, edge))
                                    for left, _, right, _ in areas for edge in (left, right))})
    visible = 0
    for start, end in zip(edges, edges[1:]):
        intervals = sorted((max(y, top), min(y + height, bottom))
                           for left, top, right, bottom in areas if left < end and right > start
                           and top < y + height and bottom > y)
        covered = 0
        last = y
        for top, bottom in intervals:
            covered += max(0, bottom - max(last, top))
            last = max(last, bottom)
        visible += (end - start) * covered
    if visible == width * height:
        return geometry.copy()
    left, top, right, bottom = max(areas, key=overlap)
    width, height = min(width, right - left), min(height, bottom - top)
    return [width, height, max(left, min(x, right - width)), max(top, min(y, bottom - height))]


class WindowGeometry:
    def __init__(self, settings: Settings, root: Path):
        self.settings = settings
        self.root = root

    def remember(self, window: tk.Tk | tk.Toplevel, key: str) -> None:
        geometries = self.settings.window_geometries
        if not isinstance(geometries, dict):
            messagebox.showwarning("Window positions", "Saved window positions are invalid; they will be reset.",
                                   parent=window)
            geometries = self.settings.window_geometries = {}
        saved = geometries.get(key)
        if saved is not None:
            try:
                try:
                    areas = monitor_work_areas(window)
                except OSError as err:
                    messagebox.showwarning("Window positions", f"Could not check connected monitors: {err}",
                                           parent=window)
                    areas = [(0, 0, window.winfo_screenwidth(), window.winfo_screenheight())]
                width, height, x, y = fit_geometry(saved, areas)
                window.geometry(f"{width}x{height}+{x}+{y}")
            except ValueError as err:
                messagebox.showwarning("Window positions", f"{err}; using the default position.", parent=window)

        latest: list[int] | None = None

        def changed(event):
            nonlocal latest
            if event.widget is window and window.winfo_ismapped() and window.state() == "normal":
                latest = [event.width, event.height, window.winfo_x(), window.winfo_y()]

        def closed(event):
            if event.widget is not window or latest is None or latest == geometries.get(key):
                return
            geometries[key] = latest
            try:
                self.settings.save(self.root)
            except OSError as err:
                messagebox.showwarning("Window positions", f"Could not save window positions: {err}")

        window.bind("<Configure>", changed, add="+")
        window.bind("<Destroy>", closed, add="+")


class StringDialog(simpledialog.Dialog):
    def __init__(self, parent, positions: WindowGeometry, key: str, title: str,
                 prompt: str, initialvalue: str):
        self.positions, self.key = positions, key
        self.prompt, self.initialvalue = prompt, initialvalue
        self._geometry_attached = False
        super().__init__(parent, title)

    def body(self, master):
        self.configure(background="#07152d")
        master.configure(background="#07152d")
        master.columnconfigure(0, weight=1)
        ttk.Label(master, text=self.prompt, justify="left", style="Muted.TLabel").grid(
            row=0, padx=10, pady=(10, 8), sticky="w"
        )
        self.entry = ttk.Entry(master, name="entry")
        self.entry.grid(row=1, padx=10, pady=(0, 5), sticky="ew")
        self.entry.insert(0, self.initialvalue)
        self.entry.select_range(0, "end")
        self.bind("<Map>", self._mapped, add="+")
        return self.entry

    def buttonbox(self):
        box = ttk.Frame(self, style="App.TFrame")
        ttk.Button(box, text="OK", style="Primary.TButton", command=self.ok).pack(side="left", padx=5, pady=8)
        ttk.Button(box, text="CANCEL", style="Secondary.TButton", command=self.cancel).pack(side="left", padx=5, pady=8)
        self.bind("<Return>", self.ok)
        self.bind("<Escape>", self.cancel)
        box.pack()

    def _mapped(self, event):
        if event.widget is self and not self._geometry_attached:
            self._geometry_attached = True
            self.after_idle(lambda: self.positions.remember(self, self.key) if self.winfo_exists() else None)

    def apply(self):
        self.result = self.entry.get()


class ConfirmDialog(simpledialog.Dialog):
    def __init__(self, parent, title: str, prompt: str, confirm: str):
        self.prompt, self.confirm = prompt, confirm
        super().__init__(parent, title)

    def body(self, master):
        self.configure(background="#07152d")
        master.configure(background="#07152d")
        ttk.Label(master, text=self.prompt, justify="left", wraplength=460, style="Muted.TLabel").pack(
            padx=12, pady=(12, 4), anchor="w"
        )

    def buttonbox(self):
        box = ttk.Frame(self, style="App.TFrame")
        ttk.Button(box, text=self.confirm, style="Primary.TButton", command=self.ok).pack(side="left", padx=5, pady=8)
        cancel = ttk.Button(box, text="CANCEL", style="Secondary.TButton", command=self.cancel)
        cancel.pack(side="left", padx=5, pady=8)
        self.bind("<Escape>", self.cancel)
        box.pack()
        self.initial_focus = cancel

    def apply(self):
        self.result = True
