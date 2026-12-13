"""Shared community libraries viewed through one garage's selections."""

from dataclasses import replace

from vehiclegarage import characters, tracks
from vehiclegarage.garages import Garages


class GarageTracks:
    def __init__(self, library: tracks.Library, garages: Garages, garage_id: str):
        self.library, self.garages, self.garage_id = library, garages, garage_id
        self.files = library.files

    def all(self) -> list[tracks.Track]:
        selections = self.garages.selections("tracks", self.garage_id)
        items = self.library.all()
        if selections.keys() - {item.id for item in items}:
            raise ValueError("A track selected by this garage is missing from the shared library.")
        return [replace(item, slot=selections.get(item.id), enabled=item.id in selections) for item in items]

    def put(self, item: tracks.Track) -> None:
        with self.library.lock:
            original = next((entry for entry in self.library.all() if entry.id == item.id), None)
            current = next((entry for entry in self.all() if entry.id == item.id), None)
            if original is None or current is None:
                raise ValueError("This saved track no longer exists")
            metadata = replace(item, slot=original.slot, enabled=original.enabled)
            selection_changed = (item.slot, item.enabled) != (current.slot, current.enabled)
            if metadata != original and selection_changed:
                raise ValueError("Edit track details and its assignment separately.")
            if metadata != original:
                self.library.put(metadata)
            elif selection_changed:
                self.garages.set_selection("tracks", self.garage_id, item.id, item.slot if item.enabled else None)

    def activate(self, track_id: str, slot: int, expected_replacement: str | None) -> None:
        with self.library.lock:
            item = next((entry for entry in self.all() if entry.id == track_id), None)
            if item is None:
                raise ValueError("This saved track no longer exists")
            if item.enabled and item.slot != slot:
                raise ValueError("Deactivate this track before assigning it to a different slot.")
            self.garages.set_selection("tracks", self.garage_id, track_id, slot, expected_replacement)

    def restore_stock(self, slot: int) -> bool:
        with self.library.lock:
            current = next((item for item in self.all() if item.enabled and item.slot == slot), None)
            if current is None:
                return False
            self.garages.set_selection("tracks", self.garage_id, current.id, None)
            return True

    def remove(self, item: tracks.Track) -> None:
        with self.library.lock:
            used = self.garages.garages_using("tracks", item.id)
            if used:
                raise ValueError("This track is active in: " + ", ".join(used) + ". Restore those slots first.")
            self.library.remove(item)

    def import_files(self, *args, **kwargs):
        return self.library.import_files(*args, **kwargs)

    def import_file(self, *args, **kwargs):
        return self.library.import_file(*args, **kwargs)

    def outputs(self, items: list[tracks.Track] | None = None) -> list[tuple[str, bytes]]:
        return self.library.outputs(self.all() if items is None else items)


class GarageCharacters:
    def __init__(self, library: characters.Library, garages: Garages, garage_id: str):
        self.library, self.garages, self.garage_id = library, garages, garage_id
        self.files = library.files

    def all(self) -> list[characters.CharacterPack]:
        selections = self.garages.selections("characters", self.garage_id)
        items = self.library.all()
        known = {item.id: item.slot for item in items}
        if any(known.get(ident) != slot for ident, slot in selections.items()):
            raise ValueError("A character selected by this garage is missing or has an invalid slot.")
        return [replace(item, enabled=item.id in selections) for item in items]

    def put(self, item: characters.CharacterPack) -> None:
        with self.library.lock:
            original = next((entry for entry in self.library.all() if entry.id == item.id), None)
            current = next((entry for entry in self.all() if entry.id == item.id), None)
            if original is None or current is None:
                raise ValueError("This character pack no longer exists")
            metadata = replace(item, enabled=original.enabled)
            selection_changed = item.enabled != current.enabled
            if metadata != original and selection_changed:
                raise ValueError("Edit character details and its activation separately.")
            if metadata != original:
                self.library.put(metadata)
            elif selection_changed:
                self.garages.set_selection("characters", self.garage_id, item.id,
                                           item.slot if item.enabled else None)

    def activate(self, pack_id: str, slot: int, expected_replacement: str | None) -> None:
        with self.library.lock:
            item = next((entry for entry in self.all() if entry.id == pack_id), None)
            if item is None:
                raise ValueError("This character pack no longer exists")
            if item.slot != slot:
                raise ValueError(f"This pack is for {characters.CHARACTERS[item.slot][0]}; select that character.")
            self.garages.set_selection("characters", self.garage_id, pack_id, slot, expected_replacement)

    def restore_stock(self, slot: int) -> bool:
        with self.library.lock:
            current = next((item for item in self.all() if item.enabled and item.slot == slot), None)
            if current is None:
                return False
            self.garages.set_selection("characters", self.garage_id, current.id, None)
            return True

    def remove(self, item: characters.CharacterPack) -> None:
        with self.library.lock:
            used = self.garages.garages_using("characters", item.id)
            if used:
                raise ValueError("This character is active in: " + ", ".join(used) + ". Restore those slots first.")
            self.library.remove(item)

    def import_file(self, *args, **kwargs):
        return self.library.import_file(*args, **kwargs)

    def outputs(self, items: list[characters.CharacterPack] | None = None) -> list[tuple[str, bytes]]:
        return self.library.outputs(self.all() if items is None else items)
