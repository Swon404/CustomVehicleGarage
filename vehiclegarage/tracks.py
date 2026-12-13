"""Saved community race tracks and their stock-course replacements."""

import hashlib
import json
import os
import re
import struct
import tempfile
import threading
import time
import urllib.parse
import uuid
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath

from vehiclegarage import bmg, kmp, textures, u8, yaz0

COURSES = (
    ("Mushroom Cup", "Luigi Circuit", "beginner_course"),
    ("Mushroom Cup", "Moo Moo Meadows", "farm_course"),
    ("Mushroom Cup", "Mushroom Gorge", "kinoko_course"),
    ("Mushroom Cup", "Toad's Factory", "factory_course"),
    ("Flower Cup", "Mario Circuit", "castle_course"),
    ("Flower Cup", "Coconut Mall", "shopping_course"),
    ("Flower Cup", "DK Summit", "boardcross_course"),
    ("Flower Cup", "Wario's Gold Mine", "truck_course"),
    ("Star Cup", "Daisy Circuit", "senior_course"),
    ("Star Cup", "Koopa Cape", "water_course"),
    ("Star Cup", "Maple Treeway", "treehouse_course"),
    ("Star Cup", "Grumble Volcano", "volcano_course"),
    ("Special Cup", "Dry Dry Ruins", "desert_course"),
    ("Special Cup", "Moonview Highway", "ridgehighway_course"),
    ("Special Cup", "Bowser's Castle", "koopa_course"),
    ("Special Cup", "Rainbow Road", "rainbow_course"),
    ("Shell Cup", "GCN Peach Beach", "old_peach_gc"),
    ("Shell Cup", "DS Yoshi Falls", "old_falls_ds"),
    ("Shell Cup", "SNES Ghost Valley 2", "old_obake_sfc"),
    ("Shell Cup", "N64 Mario Raceway", "old_mario_64"),
    ("Banana Cup", "N64 Sherbet Land", "old_sherbet_64"),
    ("Banana Cup", "GBA Shy Guy Beach", "old_heyho_gba"),
    ("Banana Cup", "DS Delfino Square", "old_town_ds"),
    ("Banana Cup", "GCN Waluigi Stadium", "old_waluigi_gc"),
    ("Leaf Cup", "DS Desert Hills", "old_desert_ds"),
    ("Leaf Cup", "GBA Bowser Castle 3", "old_koopa_gba"),
    ("Leaf Cup", "N64 DK's Jungle Parkway", "old_donkey_64"),
    ("Leaf Cup", "GCN Mario Circuit", "old_mario_gc"),
    ("Lightning Cup", "SNES Mario Circuit 3", "old_mario_sfc"),
    ("Lightning Cup", "DS Peach Gardens", "old_garden_ds"),
    ("Lightning Cup", "GCN DK Mountain", "old_donkey_gc"),
    ("Lightning Cup", "N64 Bowser's Castle", "old_koopa_64"),
)


def catalogue(cache: Path, refresh: bool = False) -> dict[str, list[str]]:
    path = cache / "track-catalogue.json"
    if not refresh and path.is_file():
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and all(isinstance(k, str) and isinstance(v, list)
                                          and all(isinstance(t, str) for t in v) for k, v in data.items()):
            return data
        raise ValueError("Invalid cached track catalogue; refresh it")
    result: dict[str, list[str]] = {}
    for category, tag in (("Track/Custom", "Custom"), ("Track/Retro", "Retro"),
                          ("Track/Edit", "Edit"), ("Track/Texture", "Texture")):
        continuation = {}
        while True:
            response = textures._api({
                "action": "query", "list": "categorymembers", "cmtitle": "Category:" + category,
                "cmlimit": 500, "cmtype": "page", **continuation,
            })
            for entry in response["query"]["categorymembers"]:
                title = entry["title"]
                result.setdefault(title, []).append(tag)
            continuation = response.get("continue", {})
            if not continuation:
                break
    cache.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    return result


def search_terms(query: str) -> list[str]:
    text = query.casefold().strip()
    if text in ("mario kart 7", "mk7", "3ds"):
        return ["3ds"]
    return text.split()


def matches_search(text: str, query: str) -> bool:
    text = text.casefold()
    literal = query.casefold().split()
    return all(word in text for word in literal) or all(word in text for word in search_terms(query))


def wiki_search(query: str) -> set[str]:
    response = textures._api({
        "action": "query", "list": "search", "srsearch": query,
        "srnamespace": 0, "srlimit": 500,
    })
    return {entry["title"] for entry in response["query"]["search"]}


class _TrackPageParser(textures._PageParser):
    def __init__(self):
        super().__init__()
        self.in_infobox = False

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "table" and "textbox" in attributes.get("class", "").split():
            self.in_infobox = True
        if tag == "img" and self.in_infobox and not self.preview:
            self.preview = urllib.parse.urljoin(textures.WIKI, attributes.get("src", ""))
        super().handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if tag == "tr" and self.heading.strip().lower().rstrip(":") == "creator":
            self.author = " ".join(self.cell.split())
        super().handle_endtag(tag)
        if tag == "table":
            self.in_infobox = False


def page_details(title: str, cache: Path) -> dict:
    key = hashlib.sha256(title.encode("utf-8")).hexdigest()
    path = cache / "track-pages" / (key + ".json")
    if path.is_file() and time.time() - path.stat().st_mtime < textures.CATALOGUE_AGE:
        return json.loads(path.read_text(encoding="utf-8"))
    data = textures._api({"action": "parse", "page": title, "prop": "text"})
    parser = _TrackPageParser()
    parser.feed(data["parse"]["text"]["*"])
    details = {
        "title": title, "author": parser.author, "downloads": parser.downloads, "preview": parser.preview,
        "url": textures.WIKI + "/wiki/" + urllib.parse.quote(title.replace(" ", "_"), safe="()"),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(details, ensure_ascii=False), encoding="utf-8")
    return details


def preview_bytes(url: str, cache: Path) -> bytes:
    hosts = frozenset(("mkwiiki.org", "library.mkwiiki.org"))
    key = hashlib.sha256(url.encode("utf-8")).hexdigest()
    path = cache / "track-previews" / key
    if path.is_file():
        return path.read_bytes()
    data = textures._get(url, 4 * 1024 * 1024, hosts)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return data


@dataclass
class Track:
    id: str
    name: str
    digest: str
    multiplayer_digest: str = ""
    author: str = ""
    source: str = ""
    tags: str = ""
    slot: int | None = None
    enabled: bool = False
    game_name: str = ""
    laps: int | None = None

    @classmethod
    def from_json(cls, data: dict) -> "Track":
        track = cls(**data)
        if not isinstance(track.id, str) or not re.fullmatch(r"[0-9a-f]{32}", track.id):
            raise ValueError("Invalid track ID")
        for value in (track.name, track.author, track.source, track.tags, track.game_name):
            if not isinstance(value, str):
                raise ValueError("Invalid track description")
        if not track.name.strip():
            raise ValueError("Track name cannot be empty")
        if track.game_name and not bmg.valid_vehicle_name(track.game_name):
            raise ValueError("In-game track names must contain printable UTF-16 text")
        for digest in (track.digest, track.multiplayer_digest):
            if not isinstance(digest, str) or (digest and not re.fullmatch(r"[0-9a-f]{64}", digest)):
                raise ValueError("Invalid track checksum")
        if not track.digest:
            raise ValueError("Track has no course archive")
        if track.slot is not None and (type(track.slot) is not int or not 0 <= track.slot < len(COURSES)):
            raise ValueError("Invalid track slot")
        if type(track.enabled) is not bool or (track.enabled and track.slot is None):
            raise ValueError("Invalid track activation")
        if track.laps is not None and (type(track.laps) is not int or not 1 <= track.laps <= 9):
            raise ValueError("Lap count must be between 1 and 9")
        return track


def _validate_archive(data: bytes, filename: str) -> None:
    if len(data) < 16 or len(data) > textures.MAX_DOWNLOAD or data[:4] != b"Yaz0":
        raise ValueError(f"{filename}: expected a Yaz0-compressed SZS file")
    size = int.from_bytes(data[4:8], "big")
    if not 0 < size <= textures.MAX_UNPACKED:
        raise ValueError(f"{filename}: invalid uncompressed size")
    try:
        raw = yaz0.decompress(data)
        root = int.from_bytes(raw[4:8], "big")
        if raw[:4] != u8.MAGIC or root < 16 or root + 12 > len(raw) or raw[root] != 1:
            raise ValueError("invalid U8 header")
        count = int.from_bytes(raw[root + 8:root + 12], "big")
        if not 1 <= count <= 10000 or root + count * 12 > len(raw):
            raise ValueError("invalid U8 file table")
        files = u8.find_files(raw)
        if any(offset < 0 or length < 0 or offset + length > len(raw) for offset, length in files.values()):
            raise ValueError("file extends outside archive")
        if not {"course.kmp", "course.kcl", "course_model.brres"} <= files.keys():
            raise ValueError("missing course.kmp, course.kcl or course_model.brres")
    except (ValueError, IndexError, KeyError, struct.error, UnicodeError) as error:
        raise ValueError(f"{filename}: invalid track archive ({error})") from error


def _import_files(path: Path) -> list[tuple[str, bytes, bytes | None]]:
    if path.stat().st_size > textures.MAX_PACK:
        raise ValueError("Track download is too large")
    if path.suffix.lower() == ".szs":
        if path.stem.lower().endswith("_d"):
            raise ValueError("Choose the main course SZS, not the _d multiplayer file")
        main = path.read_bytes()
        sibling = path.with_name(path.stem + "_d" + path.suffix)
        if sibling.is_file() and sibling.stat().st_size > textures.MAX_DOWNLOAD:
            raise ValueError("Multiplayer track archive is too large")
        multiplayer = sibling.read_bytes() if sibling.is_file() else None
        files = [(path.stem, main, multiplayer)]
    elif path.suffix.lower() in (".zip", ".rar"):
        archive_type = path.suffix[1:].upper()
        try:
            with textures.open_pack_archive(path) as archive:
                entries = archive.infolist()
                if len(entries) > textures.MAX_ENTRIES:
                    raise ValueError(f"{archive_type} contains too many files")
                candidates = []
                seen = set()
                for entry in entries:
                    parts = PurePosixPath(entry.filename.replace("\\", "/"))
                    if parts.is_absolute() or ".." in parts.parts or ":" in entry.filename:
                        raise ValueError(f"{archive_type} contains an unsafe path")
                    if not entry.is_dir() and parts.suffix.lower() == ".szs":
                        if entry.file_size > textures.MAX_DOWNLOAD:
                            raise ValueError("Track archive is too large")
                        key = str(parts).casefold()
                        if key in seen:
                            raise ValueError(f"{archive_type} contains duplicate track path: {parts}")
                        seen.add(key)
                        candidates.append((parts, entry))
                if sum(entry.file_size for _, entry in candidates) > textures.MAX_PACK:
                    raise ValueError(f"Track archives in {archive_type} are too large")
                mains = [(p, e) for p, e in candidates if not p.stem.lower().endswith("_d")]
                if not mains:
                    raise ValueError(f"{archive_type} contains no main track SZS")
                entries_by_path = {str(p).casefold(): e for p, e in candidates}
                expected_variants = {
                    str(p.with_name(p.stem + "_d" + p.suffix)).casefold() for p, _ in mains
                }
                for p, _ in candidates:
                    if p.stem.lower().endswith("_d") and str(p).casefold() not in expected_variants:
                        raise ValueError(f"{archive_type} contains a multiplayer SZS without its main track: {p}")
                names = [p.stem.casefold() for p, _ in mains]
                files = []
                for main_path, main_entry in mains:
                    variant = entries_by_path.get(str(main_path.with_name(
                        main_path.stem + "_d" + main_path.suffix)).casefold())
                    title = str(main_path.with_suffix("")) if names.count(main_path.stem.casefold()) > 1 else main_path.stem
                    files.append((title, archive.read(main_entry), archive.read(variant) if variant else None))
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError) as error:
            raise ValueError(f"Cannot read track {archive_type}: {error}") from error
    else:
        raise ValueError("Choose an SZS, ZIP or RAR file; extract other formats first")
    for title, main, multiplayer in files:
        _validate_archive(main, title)
        if multiplayer is not None:
            _validate_archive(multiplayer, f"{title} multiplayer SZS")
    return files


class Library:
    def __init__(self, root: Path):
        self.root = root
        self.index = root / "tracks.json"
        self.files = root / "track-files"
        self.lock = threading.RLock()

    def all(self) -> list[Track]:
        if not self.index.exists():
            return []
        data = json.loads(self.index.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            raise ValueError("Invalid saved tracks library")
        tracks = [Track.from_json(item) for item in data]
        if len({item.id for item in tracks}) != len(tracks):
            raise ValueError("Duplicate track IDs in saved library")
        active = [item.slot for item in tracks if item.enabled]
        if len(active) != len(set(active)):
            raise ValueError("Two active tracks replace the same slot")
        return tracks

    def save(self, items: list[Track]) -> None:
        checked = [Track.from_json(asdict(item)) for item in items]
        if len({item.id for item in checked}) != len(checked):
            raise ValueError("Duplicate track IDs")
        active = [item.slot for item in checked if item.enabled]
        if len(active) != len(set(active)):
            raise ValueError("Two active tracks cannot replace the same slot; deactivate one first")
        self.root.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.root, delete=False) as file:
            temporary = Path(file.name)
            try:
                json.dump([asdict(item) for item in checked], file, ensure_ascii=False, indent=2)
            except BaseException:
                temporary.unlink(missing_ok=True)
                raise
        try:
            os.replace(temporary, self.index)
        finally:
            temporary.unlink(missing_ok=True)

    def put(self, item: Track) -> None:
        with self.lock:
            items = self.all()
            if not any(existing.id == item.id for existing in items):
                raise ValueError("This saved track no longer exists")
            self.save([item if existing.id == item.id else existing for existing in items])

    def activate(self, track_id: str, slot: int, expected_replacement: str | None) -> None:
        with self.lock:
            items = self.all()
            item = next((entry for entry in items if entry.id == track_id), None)
            if item is None:
                raise ValueError("This saved track no longer exists")
            if item.enabled and item.slot != slot:
                raise ValueError("Deactivate this track before assigning it to a different slot.")
            current = next((entry for entry in items if entry.enabled and entry.slot == slot and entry.id != track_id), None)
            if (current.id if current else None) != expected_replacement:
                raise ValueError("The slot changed while choosing a replacement. Please try again.")
            if current:
                current.enabled = False
            item.slot, item.enabled = slot, True
            self.save(items)

    def restore_stock(self, slot: int) -> bool:
        with self.lock:
            items = self.all()
            current = next((entry for entry in items if entry.enabled and entry.slot == slot), None)
            if current is None:
                return False
            current.enabled = False
            self.save(items)
            return True

    def remove(self, item: Track) -> None:
        with self.lock:
            items = self.all()
            if not any(existing.id == item.id for existing in items):
                raise ValueError("This saved track no longer exists")
            self.save([existing for existing in items if existing.id != item.id])

    def import_file(self, path: Path, name: str = "", author: str = "", source: str = "", tags: str = "") -> Track:
        return self.import_files(path, name, author, source, tags, single=True)[0]

    def import_files(self, path: Path, name: str = "", author: str = "", source: str = "", tags: str = "",
                     *, single: bool = False) -> list[Track]:
        files = _import_files(path)
        if single and len(files) != 1:
            raise ValueError("This archive contains multiple tracks; import it from My Tracks")
        titles = []
        stock_names = {course[2].casefold() for course in COURSES} | {"course"}
        for title, _, _ in files:
            if len(files) == 1 and name:
                display_name = bmg.imported_name(name)
            else:
                if len(files) == 1 and path.suffix.lower() in (".zip", ".rar") and title.casefold() in stock_names:
                    title = path.stem
                display_name = bmg.imported_name(title, filename=True)
            titles.append(display_name)
        self.files.mkdir(parents=True, exist_ok=True)
        def store(data: bytes) -> str:
            digest = hashlib.sha256(data).hexdigest()
            destination = self.files / (digest + ".szs")
            if not destination.is_file() or hashlib.sha256(destination.read_bytes()).hexdigest() != digest:
                destination.write_bytes(data)
            return digest
        imported = [
            Track(uuid.uuid4().hex, title, store(main),
                  store(multiplayer) if multiplayer is not None else "",
                  author if len(files) == 1 else "", source, tags, game_name=title)
            for title, (_, main, multiplayer) in zip(titles, files)
        ]
        with self.lock:
            items = self.all()
            items.extend(imported)
            self.save(items)
        return imported

    def outputs(self, items: list[Track] | None = None) -> list[tuple[str, bytes]]:
        items = self.all() if items is None else items
        patch_laps = needs_lap_patch(items)
        result = []
        for item in items:
            if not item.enabled:
                continue
            assert item.slot is not None
            base = COURSES[item.slot][2]
            for suffix, digest in (("", item.digest), ("_d", item.multiplayer_digest or item.digest)):
                path = self.files / (digest + ".szs")
                if not path.is_file():
                    raise ValueError(f"Track file missing for {item.name}; import it again")
                data = path.read_bytes()
                if hashlib.sha256(data).hexdigest() != digest:
                    raise ValueError(f"Track file checksum failed for {item.name}")
                _validate_archive(data, item.name)
                if patch_laps:
                    try:
                        raw = yaz0.decompress(data)
                        course_map = u8.read_file(raw, "course.kmp")
                        patched = kmp.set_laps(course_map, item.laps if item.laps is not None else 3)
                        if patched != course_map:
                            data = yaz0.compress(u8.replace_file(raw, "course.kmp", patched))
                    except (ValueError, KeyError) as err:
                        raise ValueError(f"{item.name}: cannot set laps: {err}") from err
                result.append((f"Race/Course/{base}{suffix}.szs", data))
        return result


def needs_lap_patch(items: list[Track]) -> bool:
    return any(item.enabled and item.laps is not None and item.laps != 3 for item in items)


def active_game_names(items: list[Track]) -> dict[int, str]:
    return {item.slot: item.game_name for item in items
            if item.enabled and item.slot is not None and item.game_name}
