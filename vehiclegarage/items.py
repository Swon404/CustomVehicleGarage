"""Saved cosmetic item replacements, catalogue discovery and archive merging."""

import hashlib
import json
import re
import struct
import threading
import time
import urllib.parse
import uuid
from html.parser import HTMLParser
from pathlib import Path

from vehiclegarage import textures, u8, yaz0
from vehiclegarage.garages import _write_json

PAGE = "List of Common.szs Hacks"
URL = textures.WIKI + "/wiki/List_of_Common.szs_Hacks"
# Cosmetic subfiles verified against the stock Common.szs and Wiiki catalogue.
SLOTS = {
    'balloon.brres': 'Balloon',
    'banana.brres': 'Banana',
    'banana_s.brres': 'Banana Shadow',
    'big_kinoko.brres': 'Mega Mushroom',
    'bomb.brres': 'Bob-omb',
    'bombCore.brres': 'Explosion',
    'driver.brres': 'Driver Animations',
    'gesso.brres': 'Blooper',
    'icon_mii.brres': 'Mii Placeholder',
    'item_killer.brres': 'Bullet Bill',
    'item_light.brres': 'Item Glow',
    'itemBoxNiseRtpa.brres': 'Fake Item Box',
    'jugem_battle.brres': "Lakitu's X Sign",
    'jugem_flag.brres': "Lakitu's Flag",
    'jugem_lamp.brres': "Lakitu's Reverse Light",
    'jugem_reverse.brres': "Lakitu's Wrong Way Sign",
    'jugemu.brres': 'Lakitu',
    'jugemu_lap.brres': "Lakitu's Lap Sign",
    'jugemu_lapf.brres': "Lakitu's Final Lap Sign",
    'jugemu_signal.brres': "Lakitu's Countdown Lights",
    'kart_killer.brres': 'Bullet Bill (in use)',
    'kinoko.brres': 'Mushroom',
    'kinoko_p.brres': 'Golden Mushroom',
    'koura_green.brres': 'Green Shell',
    'koura_red.brres': 'Red Shell',
    'koura_s.brres': 'Shell Shadow',
    'kumo.brres': 'Thunder Cloud',
    'kumo_s.brres': 'Thunder Cloud Shadow',
    'lensflare.brres': 'Lens Flare',
    'pow_bloc.brres': 'POW Block',
    'pow_bloc_plane.brres': 'POW Block (in use)',
    'rod.brres': "Lakitu's Fishing Pole",
    'star.brres': 'Star',
    'thunder.brres': 'Lightning',
    'tico.brres': "Rosalina's Luma",
    'togezo_koura.brres': 'Blue Shell',
}
SLOTS.update({"RKRace.breff": "Race effects (BREFF)", "RKRace.breft": "Race effect textures (BREFT)"})
CATALOGUE_GROUPS = {"packs": "Item packs", "effects": "Effects"}
LOCALIZED_MODELS = {"jugemu_lap.brres", "jugemu_lapf.brres"}
IMPORT_EXTENSIONS = "*.brres *.breff *.breft *.szs *.zip *.rar"


def slot_label(slot):
    return SLOTS.get(slot, CATALOGUE_GROUPS.get(slot, slot))


class CatalogueParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.heading = None
        self.slot = None
        self.section = ""
        self.row = None
        self.cell = None
        self.spans = {}
        self.entries = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ("h2", "h3", "h4", "h5"):
            self.heading = []
        if tag == "table":
            self.spans = {}
        if tag == "tr":
            self.row = []
        if tag in ("td", "th") and self.row is not None:
            try:
                span = max(1, min(100, int(attrs.get("rowspan", "1"))))
            except ValueError:
                span = 1
            self.cell = {"text": "", "links": [], "preview": "", "span": span, "header": tag == "th"}
        if tag == "img" and self.cell is not None:
            self.cell["preview"] = urllib.parse.urljoin(textures.WIKI, attrs.get("src", ""))
        if tag == "a" and self.cell is not None:
            url = urllib.parse.urljoin(textures.WIKI, attrs.get("href", ""))
            if urllib.parse.urlsplit(url).scheme in ("http", "https"):
                self.cell["links"].append(url)

    def handle_data(self, data):
        if self.heading is not None:
            self.heading.append(data)
        if self.cell is not None:
            self.cell["text"] += data

    def handle_endtag(self, tag):
        if tag in ("h2", "h3", "h4", "h5") and self.heading is not None:
            text = "".join(self.heading).replace("[edit]", "").strip()
            self.section = text
            match = re.search(r"\b([A-Za-z0-9_]+\.brres)\b", text)
            self.slot = match[1] if match and match[1] in SLOTS else {
                "Item Distributions": "packs", "Effect Hacks": "effects"}.get(text)
            self.heading = None
        if tag in ("td", "th") and self.cell is not None:
            self.row.append(self.cell)
            self.cell = None
        if tag == "tr" and self.row is not None:
            cells, pending = [], iter(self.row)
            new_spans = {}
            for column in range(8):
                if column in self.spans:
                    cell, remaining = self.spans[column]
                    if remaining > 1:
                        new_spans[column] = (cell, remaining - 1)
                else:
                    cell = next(pending, None)
                    if cell is None:
                        break
                    if cell["span"] > 1:
                        new_spans[column] = (cell, cell["span"] - 1)
                cells.append(cell)
            self.spans = new_spans
            self._entry(cells)
            self.row = None

    def _entry(self, cells):
        expected = 3 if self.slot == "packs" else 4
        if not self.slot or len(cells) < expected or any(c["header"] for c in cells):
            return
        if self.slot == "packs":
            title, author, download = cells[:3]
            kind = "Item pack"
        else:
            title, kind_cell, author, download = cells[:4]
            kind = kind_cell["text"].strip()
        name = title["text"].strip()
        if name in ("", "\u2014", "\u2013", "-"):
            return
        self.entries.append(dict(name=name, slot=self.slot, section=self.section,
                                 author=author["text"].strip(), kind=kind,
                                 download=download["links"][0] if download["links"] else "",
                                 page=next((url for url in title["links"]
                                            if urllib.parse.urlsplit(url).hostname == "mkwiiki.org"
                                            and "/wiki/" in url and "/wiki/File:" not in url), ""),
                                 preview=title["preview"]))


def catalogue(cache: Path, refresh=False):
    path = cache / "item-catalogue-v3.json"
    if not refresh and path.is_file() and time.time() - path.stat().st_mtime < textures.CATALOGUE_AGE:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, list) and all(isinstance(e, dict) and e.get("slot") in {*SLOTS, *CATALOGUE_GROUPS}
                and all(isinstance(e.get(k), str) for k in ("name", "author", "kind", "download"))
                and all(isinstance(e.get(k, ""), str) for k in ("page", "preview"))
                and (not e["download"] or urllib.parse.urlsplit(e["download"]).scheme in ("https", "http")) for e in data):
            return data
    response = textures._api({"action": "parse", "page": PAGE, "prop": "text"})
    parser = CatalogueParser()
    parser.feed(response["parse"]["text"]["*"])
    if not parser.entries:
        raise ValueError("The wiki item list has no supported entries. Try opening the Wiiki directly.")
    cache.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(parser.entries, ensure_ascii=False), encoding="utf-8")
    return parser.entries


def validate_model(name, data):
    if name not in SLOTS:
        raise ValueError(f"Unsupported item model: {name}")
    magic = {".brres": b"bres", ".breff": b"REFF", ".breft": b"REFT"}[Path(name).suffix]
    if (len(data) < 16 or len(data) > textures.MAX_DOWNLOAD or data[:4] != magic
            or data[4:6] != b"\xfe\xff" or int.from_bytes(data[8:12], "big") != len(data)):
        raise ValueError(f"{name}: expected a complete big-endian {Path(name).suffix[1:].upper()} file")


def archive_files(data: bytes) -> dict[str, bytes]:
    if len(data) > textures.MAX_DOWNLOAD:
        raise ValueError("Appearance archive is too large")
    if data.startswith(b"Yaz0"):
        if int.from_bytes(data[4:8], "big") > textures.MAX_UNPACKED:
            raise ValueError("Appearance archive expands beyond the size limit")
        data = yaz0.decompress(data)
    paths = u8.find_files(data)
    result = {}
    for path, (offset, size) in paths.items():
        name = path.rsplit("/", 1)[-1]
        if offset < 0 or size < 0 or offset + size > len(data):
            raise ValueError("Invalid appearance archive bounds")
        if name in SLOTS:
            if name in result:
                raise ValueError(f"Archive contains multiple {name}; extract the desired version first")
            result[name] = data[offset:offset + size]
    return result


def read_appearance_pack(path: Path):
    if path.stat().st_size > textures.MAX_PACK:
        raise ValueError("Appearance download is too large")
    if path.suffix.lower() in (".brres", ".breff", ".breft"):
        if path.stat().st_size > textures.MAX_DOWNLOAD:
            raise ValueError("Appearance file is too large")
        return {path.name: path.read_bytes()}
    if path.suffix.lower() == ".szs":
        return archive_files(path.read_bytes())
    # Read only supported cosmetic subfiles and explicitly named Common archives.
    candidates = textures.read_pack_files(path, lambda n: n in SLOTS or
                                          bool(re.fullmatch(r"Common(?:_[A-Z])?\.szs", n)))
    result = {}
    for name, data in candidates.items():
        subfiles = archive_files(data) if name.endswith(".szs") else {name: data}
        for filename, content in subfiles.items():
            if filename in result and result[filename] != content:
                raise ValueError(f"Pack has conflicting versions of {filename}. Extract and import one version.")
            result[filename] = content
    return result



class Library:
    def __init__(self, root: Path):
        self.root = root
        self.index = root / "items.json"
        self.files = root / "item-files"
        self.lock = threading.RLock()

    def all(self):
        if not self.index.exists():
            return []
        data = json.loads(self.index.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("packs"), list):
            raise ValueError("Invalid saved item library")
        packs = data["packs"]
        ids = set()
        for pack in packs:
            if (not isinstance(pack, dict) or not isinstance(pack.get("id"), str)
                    or not re.fullmatch(r"[0-9a-f]{32}", pack["id"]) or pack["id"] in ids
                    or not isinstance(pack.get("name"), str) or not pack["name"].strip()
                    or not isinstance(pack.get("files"), dict) or not pack["files"]):
                raise ValueError("Invalid saved item pack")
            ids.add(pack["id"])
            if any(not isinstance(pack.get(key, ""), str) for key in ("author", "source")):
                raise ValueError("Invalid item creator or source")
            for name, digest in pack["files"].items():
                if name not in SLOTS or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
                    raise ValueError("Invalid item model reference")
        return packs

    def import_file(self, path: Path, name="", author="", source=""):
        if any(not isinstance(value, str) for value in (name, author, source)):
            raise ValueError("Invalid item pack description")
        try:
            files = read_appearance_pack(path)
        except (IndexError, KeyError, struct.error) as err:
            raise ValueError("Invalid appearance archive") from err
        if not files:
            raise ValueError("No supported appearance files found. Import BRRES models, RKRace.breff/breft, "
                             "Common.szs or a ZIP/RAR pack. Extract alternative versions first. "
                             "Gameplay code, item odds, icons and unrelated files are not imported.")
        for filename, data in files.items():
            validate_model(filename, data)
        digests = {}
        self.files.mkdir(parents=True, exist_ok=True)
        for filename, data in files.items():
            digest = hashlib.sha256(data).hexdigest()
            (self.files / digest).write_bytes(data)
            digests[filename] = digest
        pack = {"id": uuid.uuid4().hex, "name": name.strip() or path.stem, "files": digests,
                "author": author, "source": source}
        with self.lock:
            _write_json(self.index, {"packs": [*self.all(), pack]})
        return pack

    def conflicts(self, garages, pack_id, garage_id=None):
        packs = {pack["id"]: pack for pack in self.all()}
        if pack_id not in packs:
            raise ValueError("This saved item pack no longer exists")
        current = garages.selections("items", garage_id)
        if current.keys() - packs.keys():
            raise ValueError("An active item pack is missing. Restore stock items first.")
        return current, [ident for ident in current if ident != pack_id
                         and set(packs[ident]["files"]) & set(packs[pack_id]["files"])]

    def activate(self, garages, pack_id, expected, garage_id=None):
        with self.lock:
            current, conflicts = self.conflicts(garages, pack_id, garage_id)
            if current != expected:
                raise ValueError("The item selection changed. Please try again.")
            selected = {ident: slot for ident, slot in current.items() if ident not in conflicts}
            selected[pack_id] = 0
            garages.replace_item_selection(garage_id or garages.active_id, current, selected)

    def deactivate(self, garages, pack_id, garage_id=None):
        with self.lock:
            current = garages.selections("items", garage_id)
            selected = {ident: slot for ident, slot in current.items() if ident != pack_id}
            garages.replace_item_selection(garage_id or garages.active_id, current, selected)

    def remove(self, garages, pack_id):
        with self.lock:
            packs = self.all()
            if not any(pack["id"] == pack_id for pack in packs):
                raise ValueError("This saved item pack no longer exists")
            used = garages.garages_using("items", pack_id)
            if used:
                raise ValueError("This pack is active in: " + ", ".join(used) + ". Deactivate it in those garages first.")
            _write_json(self.index, {"packs": [pack for pack in packs if pack["id"] != pack_id]})

    def selected_models(self, garages, garage_id=None):
        selection = garages.selections("items", garage_id)
        packs = {pack["id"]: pack for pack in self.all()}
        if selection.keys() - packs.keys():
            raise ValueError("This garage's item pack is missing. Restore stock items or re-import it.")
        result = {}
        for ident in selection:
            for name, digest in packs[ident]["files"].items():
                path = self.files / digest
                if not path.is_file() or path.stat().st_size > textures.MAX_DOWNLOAD:
                    raise ValueError(f"Item file missing or too large: {name}. Import the pack again.")
                data = path.read_bytes()
                if hashlib.sha256(data).hexdigest() != digest:
                    raise ValueError(f"Item model checksum failed: {name}. Import it again.")
                validate_model(name, data)
                if name in result:
                    raise ValueError(f"Active appearance packs both replace {name}; deactivate one first")
                result[name] = data
        return result


def patch_common(source: bytes, models: dict[str, bytes], check=lambda: None,
                 rules: dict | None = None) -> bytes:
    if not source.startswith(b"Yaz0") or int.from_bytes(source[4:8], "big") > textures.MAX_UNPACKED:
        raise ValueError("Invalid or oversized Common.szs")
    for name, data in models.items():
        validate_model(name, data)
    try:
        raw = yaz0.decompress(source)
        paths = u8.find_files(raw)
        replacements = {}
        for name, data in models.items():
            matches = [path for path in paths if path.rsplit("/", 1)[-1] == name]
            if len(matches) != 1:
                raise ValueError(f"Common.szs must contain exactly one {name}; re-import game data")
            replacements[matches[0]] = data
        check()
        raw = u8.replace_files(raw, replacements)
        if rules is not None:
            from vehiclegarage import item_rules
            original = u8.read_file(raw, "ItemSlot.bin")
            raw = u8.replace_file(raw, "ItemSlot.bin", item_rules.patch_slots(original, rules))
        if len(raw) > textures.MAX_UNPACKED:
            raise ValueError("Combined item models exceed the archive size limit")
        return yaz0.compress(raw, progress=lambda _fraction: check())
    except (IndexError, KeyError, struct.error) as err:
        raise ValueError("Invalid Common.szs archive") from err


def localized_outputs(cache_game, game_id, models, check=lambda: None):
    from vehiclegarage.disc import localized_common_archives
    selected = {name: data for name, data in models.items() if name in LOCALIZED_MODELS}
    if not selected:
        return []
    outputs = []
    for archive in localized_common_archives(game_id):
        path = cache_game / archive
        if not path.is_file():
            raise ValueError("Re-import game data on Setup to load the language-specific Lakitu sign archives")
        outputs.append((archive, patch_common(path.read_bytes(), selected, check)))
    return outputs
