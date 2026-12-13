import hashlib
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from xml.etree import ElementTree

from vehiclegarage import disc, export, lap_patch


def synthetic_module():
    module = bytearray(0x400)
    struct.pack_into(">I", module, 0, 1)
    struct.pack_into(">II", module, 0x0C, 7, 0x80)
    struct.pack_into(">II", module, 0x88, 0x101, 0x100)
    struct.pack_into(">II", module, 0x28, 0x300, 8)
    struct.pack_into(">II", module, 0x300, 1, 0x320)
    module[0x110:0x144] = b"x" * 52
    struct.pack_into(">I", module, 0x150, lap_patch._instruction(32, 4, 30, 0))
    for index, entry in enumerate(((0, 202, 1, 0), (0x12, 6, 6, 0x48),
                                   (8, 4, 6, 0x48), (0x38, 4, 6, 0x48), (0, 203, 0, 0))):
        struct.pack_into(">HBBI", module, 0x320 + index * 8, *entry)
    return bytes(module)


def synthetic_sites():
    module = synthetic_module()
    return tuple((name, relative, 5, hashlib.sha256(module[0x110 + relative:0x110 + relative + 20]).hexdigest())
                 for name, relative in (
        ("allocate", 0x40), ("progress", 0x58), ("finish", 0x70), ("end", 0x88),
    ))


def execute_lap_code(code, laps, loaded=True):
    instructions = list(struct.unpack(">13I", code))
    instructions[2] |= 0x1000
    registers = [0] * 32
    memory = {0x1000: 0x2000 if loaded else 0, 0x203C: 0x3000, 0x3008: 0x4000, 0x4008: laps}
    comparison = 0
    for instruction in instructions:
        op = instruction >> 26
        reg = instruction >> 21 & 31
        base = instruction >> 16 & 31
        immediate = instruction & 0xFFFF
        signed = immediate if immediate < 0x8000 else immediate - 0x10000
        if op == 15:
            registers[reg] = (registers[base] if base else 0) + (signed << 16)
        elif op == 14:
            registers[reg] = ((registers[base] if base else 0) + signed) & 0xFFFFFFFF
        elif op in (32, 34):
            registers[reg] = memory[registers[base] + signed]
        elif op == 11:
            comparison = registers[base] - signed
        elif op == 10:
            comparison = registers[base] - immediate
        elif instruction == 0x4D820020 and comparison == 0:
            return registers[3]
        elif instruction == 0x4D810020 and comparison > 0:
            return registers[3]
        elif op == 31:
            registers[base] = registers[reg]
        elif instruction == 0x4E800020:
            return registers[3]
    raise AssertionError("Lap function did not return")


class LapPatchTests(unittest.TestCase):
    def test_game_import_caches_the_module_for_opt_in_laps(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)

            def extract(args):
                output = Path(args[args.index("-o") + 1])
                path = args[args.index("-s") + 1]
                extracted = output / "DATA" / "files" / path
                extracted.parent.mkdir(parents=True, exist_ok=True)
                extracted.write_bytes(b"synthetic")
                return Mock(returncode=0, stderr="", stdout="")

            with patch.object(disc, "read_game_id", return_value="RMCE01"), \
                    patch.object(disc, "_run", side_effect=extract):
                self.assertEqual(disc.import_game(root / "tool", root / "game.rvz", root / "cache"), "RMCE01")
            self.assertEqual((root / "cache" / "RMCE01" / disc.LAP_MODULE).read_bytes(), b"synthetic")

    def test_patch_code_returns_valid_laps_and_defaults_safely(self):
        code = lap_patch._lap_code()
        for laps in (1, 3, 9):
            self.assertEqual(execute_lap_code(code, laps), laps)
        for laps in (0, 10, 255):
            self.assertEqual(execute_lap_code(code, laps), 3)
        self.assertEqual(execute_lap_code(code, 5, loaded=False), 3)

    def test_inline_hooks_use_the_lap_count_and_preserve_required_registers(self):
        for name in ("allocate", "progress", "finish", "end"):
            for laps in (1, 3, 9):
                with self.subTest(name=name, laps=laps):
                    code = lap_patch._inline_code(name, 0x200, 0x100, 11)
                    registers = [0] * 32
                    registers[1], registers[3], registers[5] = 0x1000, 0x1234, 0x5678
                    registers[30] = registers[31] = 0x1234
                    memory = {0x1234: 0x8888}
                    for index, word in enumerate(struct.unpack(">11I", code)):
                        op = word >> 26
                        source, destination = word >> 21 & 31, word >> 16 & 31
                        if word == 0x60000000:
                            continue
                        if op == 36:
                            memory[registers[destination] + (word & 0xFFFF)] = registers[source]
                        elif op == 32:
                            registers[source] = memory[registers[destination] + (word & 0xFFFF)]
                        elif op == 18:
                            displacement = word & 0x03FFFFFC
                            if displacement & 0x02000000:
                                displacement -= 0x04000000
                            self.assertEqual(0x200 + index * 4 + displacement, 0x100)
                            registers[3] = execute_lap_code(lap_patch._lap_code(), laps)
                            registers[6:9] = [0xDEAD] * 3
                        elif op == 31:
                            registers[destination] = registers[source]
                        else:
                            self.fail(f"Unexpected hook instruction {word:#x}")
                    if name in ("allocate", "progress"):
                        self.assertEqual((registers[3], registers[5]), (0x1234, laps))
                    elif name == "finish":
                        self.assertEqual((registers[4], registers[5]), (laps, 0x5678))
                    else:
                        self.assertEqual((registers[3], registers[6]), (0x1234, laps))

    def test_patches_only_recognized_module_and_emits_non_resizing_xml(self):
        module = synthetic_module()
        fingerprint = hashlib.sha256(b"x" * 52).hexdigest()
        with patch.object(lap_patch, "_REGIONS", {"E": (0x100, 0x10), "P": (0x101, 0x10)}), \
                patch.object(lap_patch, "_ORIGINAL_HASH", fingerprint), \
                patch.object(lap_patch, "_INLINE_SITES", synthetic_sites()):
            parts = lap_patch.patch_parts(module, "RMCE01")
            self.assertEqual([(name, offset, len(data)) for name, offset, data in parts],
                             [("laps/code.bin", 0x110, 52), ("laps/coursemap.bin", 0x32C, 4),
                              ("laps/coursemap.bin", 0x334, 4), ("laps/allocate.bin", 0x150, 20),
                              ("laps/progress.bin", 0x168, 20), ("laps/finish.bin", 0x180, 20),
                              ("laps/end.bin", 0x198, 20)])
            for bad in (module[:80], module[:0x110] + b"y" + module[0x111:],
                        module[:0x32B] + b"\x07" + module[0x32C:],
                        module[:0x150] + b"\x01" + module[0x151:]):
                with self.subTest(length=len(bad)), self.assertRaises(ValueError):
                    lap_patch.patch_parts(bad, "RMCE01")
            with self.assertRaises(ValueError):
                lap_patch.patch_parts(module, "RMCP01")
        xml = ElementTree.fromstring(export.riivolution_xml("RMCE01", [], lap_parts=parts))
        entries = xml.findall(".//file")
        self.assertEqual(len(entries), 7)
        self.assertTrue(all(entry.get("disc") == "/rel/StaticR.rel"
                            and entry.get("resize") == "false" and entry.get("create") == "false"
                            for entry in entries))

    def test_build_writes_patch_pieces_and_keeps_old_mod_on_failure(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            game, output = root / "game", root / "out"
            module = game / "rel" / "StaticR.rel"
            module.parent.mkdir(parents=True)
            module.write_bytes(synthetic_module())
            fingerprint = hashlib.sha256(b"x" * 52).hexdigest()
            with patch.object(lap_patch, "_REGIONS", {"E": (0x100, 0x10)}), \
                    patch.object(lap_patch, "_ORIGINAL_HASH", fingerprint), \
                    patch.object(lap_patch, "_INLINE_SITES", synthetic_sites()):
                export.build_mod(game, "RMCE01", [], output, laps_enabled=True)
                xml = output / "riivolution" / "CustomVehicleGarage.xml"
                before = xml.read_bytes()
                entries = ElementTree.fromstring(before).findall(".//file")
                for entry in entries:
                    self.assertTrue((output / entry.get("external").lstrip("/")).is_file())
                self.assertFalse((output / export.MOD_FOLDER / "rel" / "StaticR.rel").exists())
                module.write_bytes(b"invalid")
                with self.assertRaisesRegex(ValueError, "StaticR.rel"):
                    export.build_mod(game, "RMCE01", [], output, laps_enabled=True)
                self.assertEqual(xml.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
