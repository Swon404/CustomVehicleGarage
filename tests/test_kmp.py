import struct
import unittest

from vehiclegarage import kmp


def course_kmp(laps=3):
    header = struct.pack(">4sIHHII", b"RKMD", 40, 1, 20, 0x9D8, 0)
    return header + struct.pack(">4sHH", b"STGI", 1, 0) + bytes([laps]) + bytes(11)


class KmpTests(unittest.TestCase):
    def test_only_the_lap_byte_changes(self):
        original = course_kmp()
        for laps in (1, 9):
            with self.subTest(laps=laps):
                result = kmp.set_laps(original, laps)
                self.assertEqual(result[:28], original[:28])
                self.assertEqual(result[28], laps)
                self.assertEqual(result[29:], original[29:])

    def test_rejects_bad_laps_and_malformed_sections(self):
        for laps in (0, 10, True, "3"):
            with self.subTest(laps=laps), self.assertRaises(ValueError):
                kmp.set_laps(course_kmp(), laps)
        for data in (b"", course_kmp()[:-1], course_kmp().replace(b"STGI", b"XXXX"),
                     course_kmp()[:24] + b"\0\0" + course_kmp()[26:]):
            with self.subTest(data=data), self.assertRaises(ValueError):
                kmp.set_laps(data, 4)


if __name__ == "__main__":
    unittest.main()
