"""Saved character replacements for stock Mario Kart Wii characters."""

import hashlib
import json
import os
import re
import tempfile
import threading
import time
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path

from vehiclegarage import bmg, textures, u8, yaz0

CHARACTERS = (
    ("Mario", "mr"), ("Baby Peach", "bpc"), ("Waluigi", "wl"), ("Bowser", "kp"),
    ("Baby Daisy", "bds"), ("Dry Bones", "ka"), ("Baby Mario", "bmr"), ("Luigi", "lg"),
    ("Toad", "ko"), ("Donkey Kong", "dk"), ("Yoshi", "ys"), ("Wario", "wr"),
    ("Baby Luigi", "blg"), ("Toadette", "kk"), ("Koopa Troopa", "nk"), ("Daisy", "ds"),
    ("Peach", "pc"), ("Birdo", "ca"), ("Diddy Kong", "dd"), ("King Boo", "kt"),
    ("Bowser Jr.", "jr"), ("Dry Bowser", "bk"), ("Funky Kong", "fk"), ("Rosalina", "rs"),
)
CATEGORIES = (("Character/Custom", "Custom"), ("Character/Edit", "Edit"),
              ("Character/Import", "Import"), ("Character/Model Swap", "Model Swap"),
              ("Character/Retro", "Retro"), ("Character/Texture", "Texture"))


def catalogue(cache: Path, refresh: bool = False) -> dict[str, list[str]]:
    path = cache / "character-catalogue.json"
    if not refresh and path.is_file():
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and all(isinstance(k, str) and isinstance(v, list)
                                          and all(isinstance(t, str) for t in v) for k, v in data.items()):
            return data
        raise ValueError("Invalid cached character catalogue; refresh it")
    result: dict[str, list[str]] = {}
    for category, tag in CATEGORIES:
        continuation = {}
        while True:
            response = textures._api({"action": "query", "list": "categorymembers",
                                      "cmtitle": "Category:" + category, "cmlimit": 500,
                                      "cmtype": "page", **continuation})
            for entry in response["query"]["categorymembers"]:
                result.setdefault(entry["title"], []).append(tag)
            continuation = response.get("continue", {})
            if not continuation:
                break
    cache.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    return result


def character_index(cache: Path, refresh: bool = False) -> dict[str, list[str]]:
    path = cache / "character-index.json"
    if not refresh and path.is_file() and time.time() - path.stat().st_mtime < textures.CATALOGUE_AGE:
        result = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(result, dict) or not result or not all(
            name in {character for character, _ in CHARACTERS}
            and isinstance(titles, list) and titles
            and all(isinstance(title, str) and title for title in titles)
            for name, titles in result.items()
        ):
            raise ValueError("Cached character list is invalid; refresh the catalogue")
        return result
    data = textures._api({"action": "parse", "page": textures.VEHICLE_INDEX_PAGE, "prop": "text"})
    parser = textures._WikiIndexParser("character", [name for name, _ in CHARACTERS])
    parser.feed(data["parse"]["text"]["*"])
    parser.close()
    if not parser.matching_tables or not parser.index:
        raise ValueError("The wiki character list has no recognised character entries")
    result = {name: sorted(titles) for name, titles in parser.index.items()}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    return result


def matches_character(filename: str, slot: int) -> bool:
    if type(slot) is not int or not 0 <= slot < len(CHARACTERS):
        return False
    code = CHARACTERS[slot][1]
    return any(textures.matches_slot(filename, vehicle)
               and filename in (f"{prefix}-{code}.szs", f"{prefix}-{code}_4.szs")
               for vehicle, prefix in enumerate(textures.VEHICLE_PREFIXES))


def _validate_character(data: bytes, filename: str) -> None:
    textures._validate_szs(data, filename)
    raw = yaz0.decompress(data)
    try:
        driver = u8.read_file(raw, "driver_model.brres")
    except KeyError as err:
        raise ValueError(f"{filename} does not contain a driver_model.brres character model") from err
    if not driver.startswith(b"bres"):
        raise ValueError(f"{filename} has an invalid character model")


@dataclass
class CharacterPack:
    id: str
    name: str
    slot: int
    files: dict[str, str]
    source: str = ""
    author: str = ""
    tags: str = ""
    enabled: bool = False
    game_name: str = ""

    @classmethod
    def from_json(cls, data: dict) -> "CharacterPack":
        try:
            pack = cls(**data)
        except TypeError as err:
            raise ValueError("Invalid saved character pack") from err
        if not isinstance(pack.id, str) or not re.fullmatch(r"[0-9a-f]{32}", pack.id):
            raise ValueError("Invalid character pack ID")
        if any(not isinstance(value, str) for value in (pack.name, pack.source, pack.author, pack.tags, pack.game_name)) or not pack.name.strip():
            raise ValueError("Invalid character pack description")
        if pack.game_name and not bmg.valid_vehicle_name(pack.game_name):
            raise ValueError("Character in-game name must contain printable characters")
        if type(pack.slot) is not int or not 0 <= pack.slot < len(CHARACTERS):
            raise ValueError("Invalid character slot")
        if type(pack.enabled) is not bool or not isinstance(pack.files, dict) or not pack.files:
            raise ValueError("Invalid character pack")
        for filename, digest in pack.files.items():
            if not isinstance(filename, str) or not matches_character(filename, pack.slot):
                raise ValueError("Invalid character archive filename")
            if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
                raise ValueError("Invalid character archive checksum")
        return pack


class Library:
    def __init__(self, root: Path):
        self.root = root
        self.index = root / "characters.json"
        self.files = root / "character-files"
        self.lock = threading.RLock()

    def all(self) -> list[CharacterPack]:
        if not self.index.exists():
            return []
        data = json.loads(self.index.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            raise ValueError("Invalid saved character library")
        packs = [CharacterPack.from_json(item) for item in data]
        self._check(packs)
        return packs

    @staticmethod
    def _check(packs: list[CharacterPack]) -> None:
        if len({pack.id for pack in packs}) != len(packs):
            raise ValueError("Duplicate character pack IDs")
        active = [pack.slot for pack in packs if pack.enabled]
        if len(active) != len(set(active)):
            raise ValueError("Two active character packs use the same slot; deactivate one first")

    def save(self, packs: list[CharacterPack]) -> None:
        checked = [CharacterPack.from_json(asdict(pack)) for pack in packs]
        self._check(checked)
        self.root.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.root, delete=False) as file:
            temporary = Path(file.name)
            try:
                json.dump([asdict(pack) for pack in checked], file, ensure_ascii=False, indent=2)
            except BaseException:
                temporary.unlink(missing_ok=True)
                raise
        try:
            os.replace(temporary, self.index)
        finally:
            temporary.unlink(missing_ok=True)

    def put(self, pack: CharacterPack) -> None:
        with self.lock:
            packs = self.all()
            if not any(item.id == pack.id for item in packs):
                raise ValueError("This character pack no longer exists")
            self.save([pack if item.id == pack.id else item for item in packs])

    def activate(self, pack_id: str, slot: int, expected_replacement: str | None) -> None:
        with self.lock:
            packs = self.all()
            pack = next((item for item in packs if item.id == pack_id), None)
            if pack is None:
                raise ValueError("This character pack no longer exists")
            if pack.slot != slot:
                raise ValueError(f"This pack is for {CHARACTERS[pack.slot][0]}; select that character.")
            current = next((item for item in packs if item.enabled and item.slot == slot and item.id != pack_id), None)
            if (current.id if current else None) != expected_replacement:
                raise ValueError("The character changed while choosing a replacement. Please try again.")
            if current:
                current.enabled = False
            pack.enabled = True
            self.save(packs)

    def restore_stock(self, slot: int) -> bool:
        with self.lock:
            packs = self.all()
            current = next((item for item in packs if item.enabled and item.slot == slot), None)
            if current is None:
                return False
            current.enabled = False
            self.save(packs)
            return True

    def remove(self, pack: CharacterPack) -> None:
        with self.lock:
            packs = self.all()
            if not any(item.id == pack.id for item in packs):
                raise ValueError("This character pack no longer exists")
            self.save([item for item in packs if item.id != pack.id])

    def import_file(self, path: Path, slot: int, name: str = "", author: str = "",
                    source: str = "", tags: str = "", *, variant: str | None = None) -> CharacterPack:
        if type(slot) is not int or not 0 <= slot < len(CHARACTERS):
            raise ValueError("Choose a stock character first")
        files = textures.read_pack_files(path, lambda filename: matches_character(filename, slot),
                                         allow_variants=True, variant=variant)
        if not files:
            raise ValueError(f"No race archives found for {CHARACTERS[slot][0]}; this pack may target another character")
        for filename, data in files.items():
            _validate_character(data, filename)
        display_name = bmg.imported_name(name if name else path.stem, filename=not bool(name))
        self.files.mkdir(parents=True, exist_ok=True)
        digests = {}
        for filename, data in sorted(files.items()):
            digest = hashlib.sha256(data).hexdigest()
            target = self.files / (digest + ".szs")
            if not target.is_file() or hashlib.sha256(target.read_bytes()).hexdigest() != digest:
                target.write_bytes(data)
            digests[filename] = digest
        pack = CharacterPack(uuid.uuid4().hex, display_name, slot, digests, source, author, tags,
                             game_name=display_name)
        with self.lock:
            packs = self.all()
            self.save([*packs, pack])
        return pack

    def outputs(self, items: list[CharacterPack] | None = None) -> list[tuple[str, bytes]]:
        result = []
        for pack in self.all() if items is None else items:
            if not pack.enabled:
                continue
            for filename, digest in sorted(pack.files.items()):
                path = self.files / (digest + ".szs")
                if not path.is_file():
                    raise ValueError(f"Character archive is missing: {filename}. Import the pack again.")
                data = path.read_bytes()
                if hashlib.sha256(data).hexdigest() != digest:
                    raise ValueError(f"Character archive failed its checksum: {filename}")
                _validate_character(data, filename)
                result.append(("Race/Kart/" + filename, data))
        return result


def active_game_names(items: list[CharacterPack]) -> dict[int, str]:
    return {item.slot: item.game_name for item in items if item.enabled and item.game_name}
