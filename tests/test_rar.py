import struct
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

from tests.test_characters import character_archive
from tests.test_tracks import course
from vehiclegarage import characters, rar, textures, tracks


def stored_rar(files):
    def header(kind, flags, body=b""):
        payload = struct.pack("<BHH", kind, flags, len(body) + 7) + body
        return struct.pack("<H", zlib.crc32(payload) & 0xFFFF) + payload

    result = b"Rar!\x1a\x07\x00" + header(0x73, 0, bytes(6))
    for name, data in files:
        encoded = name.encode("ascii")
        info = struct.pack("<IIBIIBBHI", len(data), len(data), 2, zlib.crc32(data), 0,
                           20, 0x30, len(encoded), 0x20)
        result += header(0x74, 0x8000, info + encoded) + data
    return result + header(0x7B, 0)


class RarImportTests(unittest.TestCase):
    def setUp(self):
        try:
            rar._decoder()
        except ValueError as error:
            self.skipTest(str(error))

    def test_character_variants_and_vehicle_pack(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "Moonlight_Mario.rar"
            source.write_bytes(stored_rar([
                ("one/mdf_kart-mr.szs", character_archive(b"one")),
                ("two/mdf_kart-mr.szs", character_archive(b"two")),
            ]))
            library = characters.Library(root / "characters")
            with self.assertRaises(textures.PackVariants) as variants:
                library.import_file(source, 0)
            self.assertEqual(variants.exception.folders, ("one", "two"))
            pack = library.import_file(source, 0, variant="one")
            self.assertEqual((pack.name, set(pack.files)), ("Moonlight Mario", {"mdf_kart-mr.szs"}))
            with self.assertRaisesRegex(ValueError, "more than one"):
                textures.import_pack(source, 1, root / "textures")
            source.write_bytes(stored_rar([("race/mdf_kart-mr.szs", character_archive())]))
            vehicle = textures.import_pack(source, 1, root / "textures")
            self.assertEqual(set(vehicle.files), {"mdf_kart-mr.szs"})

    def test_tracks_import_all_courses_and_pair_multiplayer(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "tracks.rar"
            source.write_bytes(stored_rar([
                ("first.szs", course(b"first")), ("first_d.szs", course(b"split")),
                ("second.szs", course(b"second")),
            ]))
            items = tracks.Library(root / "data").import_files(source)
            self.assertEqual([item.name for item in items], ["first", "second"])
            self.assertTrue(items[0].multiplayer_digest)
            self.assertFalse(items[1].multiplayer_digest)

    def test_rejects_unsafe_paths_oversized_data_and_invalid_rar(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "bad.rar"
            source.write_bytes(stored_rar([("../mdf_kart-mr.szs", character_archive())]))
            with self.assertRaisesRegex(ValueError, "unsafe path"):
                characters.Library(root).import_file(source, 0)
            source.write_bytes(stored_rar([("mdf_kart-mr.szs", b"x" * 10)]))
            with tempfile.TemporaryFile() as output:
                with self.assertRaisesRegex(ValueError, "too large"):
                    rar.write_zip(source, output, max_entries=10, max_file=9, max_total=100)
            source.write_bytes(stored_rar([("ignored.txt", b"x" * 6), ("another.txt", b"x" * 6)]))
            with tempfile.TemporaryFile() as output:
                with self.assertRaisesRegex(ValueError, "too many"):
                    rar.write_zip(source, output, max_entries=1, max_file=10, max_total=100)
            with tempfile.TemporaryFile() as output:
                with self.assertRaisesRegex(ValueError, "too large"):
                    rar.write_zip(source, output, max_entries=10, max_file=10, max_total=10)
            source.write_bytes(b"not a RAR")
            with self.assertRaisesRegex(ValueError, "Cannot read RAR"):
                characters.Library(root).import_file(source, 0)


class RarUnavailableTests(unittest.TestCase):
    def test_reports_when_windows_decoder_is_unavailable(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "pack.rar"
            source.write_bytes(b"RAR")
            with patch("vehiclegarage.rar._decoder", side_effect=ValueError("extract the RAR first")):
                with self.assertRaisesRegex(ValueError, "extract the RAR first"):
                    textures.read_pack_files(source, lambda _: True)


if __name__ == "__main__":
    unittest.main()
