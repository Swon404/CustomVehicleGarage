"""Build a region-checked Riivolution patch for reading course lap counts."""

import hashlib
import struct

from vehiclegarage.disc import validate_game_id

_REGIONS = {
    "P": (0x37F04C, 0x232F0),
    "E": (0x37EF9C, 0x22B28),
    "J": (0x37ED38, 0x232F0),
    "K": (0x37F3EC, 0x23328),
}
_ORIGINAL_HASH = "0575e1574c038e918030e0b0c0a3a934b95baf7f122981583e268a4f4bd7ac54"
# The game also inlines the lap rule for timer allocation, progress and race completion.
_INLINE_SITES = (
    ("allocate", -0xE04, 11, "809763188ecd02544db7451b8ef1c37b1331607b7416593d1a7836624ade168a"),
    ("progress", 0xCA4, 9, "5e9b0e8954743b3ca03c64f8a055dedae73d897af70a2ed4a3abe21493d9ea36"),
    ("finish", 0x1510, 9, "f4ba9e43d019e80ed3c67ad3187bffddf46a7e6ca4a72441a75abd1a9df641e0"),
    ("end", 0x1648, 9, "002fc35d530788d9f0536bd86ae28052567f3b89bdab8585847df8e93b09cf30"),
)


def _instruction(opcode: int, register: int, base: int, immediate: int) -> int:
    return opcode << 26 | register << 21 | base << 16 | (immediate & 0xFFFF)


def _lap_code() -> bytes:
    words = (
        _instruction(15, 6, 0, 0),
        _instruction(14, 3, 0, 3),
        _instruction(32, 6, 6, 0),
        _instruction(11, 0, 6, 0),
        0x4D820020,
        _instruction(32, 6, 6, 0x3C),
        _instruction(32, 6, 6, 8),
        _instruction(34, 7, 6, 8),
        _instruction(14, 8, 7, -1),
        _instruction(10, 0, 8, 8),
        0x4D810020,
        31 << 26 | 7 << 21 | 3 << 16 | 7 << 11 | 444 << 1,
        0x4E800020,
    )
    return struct.pack(">13I", *words)


def _inline_code(name: str, offset: int, function: int, count: int) -> bytes:
    def move(destination: int, source: int) -> int:
        return 31 << 26 | source << 21 | destination << 16 | source << 11 | 444 << 1

    before = [_instruction(32, 4, 30, 0), _instruction(36, 3, 1, 8)] if name == "allocate" else []
    after = {
        "allocate": [move(5, 3), _instruction(32, 3, 1, 8)],
        "progress": [move(5, 3), move(3, 30)],
        "finish": [move(4, 3)],
        "end": [move(6, 3), move(3, 31)],
    }[name]
    distance = function - (offset + len(before) * 4)
    if distance % 4 or not -(1 << 25) <= distance < (1 << 25):
        raise ValueError("Lap-count hook is outside branch range")
    words = [*before, 0x48000001 | (distance & 0x03FFFFFC), *after]
    if len(words) > count:
        raise ValueError("Lap-count hook does not fit")
    return struct.pack(f">{count}I", *words, *([0x60000000] * (count - len(words))))


def patch_parts(module: bytes, game_id: str) -> list[tuple[str, int, bytes]]:
    validate_game_id(game_id)

    def uint32(offset: int) -> int:
        if offset < 0 or offset + 4 > len(module):
            raise ValueError("Invalid or truncated StaticR.rel")
        return struct.unpack_from(">I", module, offset)[0]

    if len(module) < 0x50 or uint32(0) != 1 or uint32(0x0C) < 7:
        raise ValueError("Invalid StaticR.rel; re-import the original game")
    table = uint32(0x10)
    text = uint32(table + 8) & ~1
    text_size = uint32(table + 12)
    expected_size, function = _REGIONS[game_id[3]]
    if text_size != expected_size or text + text_size > len(module) or function + 52 > text_size:
        raise ValueError("StaticR.rel does not match the selected game region")
    code = text + function
    if hashlib.sha256(module[code:code + 52]).hexdigest() != _ORIGINAL_HASH:
        raise ValueError("StaticR.rel has an unrecognized lap-count function; cannot safely apply the patch")

    hooks = []
    for name, relative, count, fingerprint in _INLINE_SITES:
        site = function + relative
        if site < 0 or site + count * 4 > text_size:
            raise ValueError("StaticR.rel has an unrecognized race lap-count check")
        original = module[text + site:text + site + count * 4]
        if hashlib.sha256(original).hexdigest() != fingerprint:
            raise ValueError("StaticR.rel has an unrecognized race lap-count check")
        hooks.append((name, site, count))

    imports, imports_size = uint32(0x28), uint32(0x2C)
    if imports_size % 8 or imports + imports_size > len(module):
        raise ValueError("Invalid StaticR.rel relocation table")
    matches = []
    hook_relocations = []
    for entry in range(imports, imports + imports_size, 8):
        owner, cursor = uint32(entry), uint32(entry + 4)
        section = offset = 0
        while True:
            if cursor + 8 > len(module):
                raise ValueError("Truncated StaticR.rel relocation table")
            delta, kind, target, addend = struct.unpack_from(">HBBI", module, cursor)
            address = cursor
            cursor += 8
            if kind == 203:
                break
            if kind == 202:
                section, offset = target, 0
                continue
            offset += delta
            for name, site, count in hooks:
                if kind != 201 and section == 1 and site <= offset < site + count * 4:
                    hook_relocations.append((name, offset - site, owner, kind, target, addend))
            if kind != 201 and section == 1 and function <= offset < function + 52:
                matches.append((owner, offset - function, kind, target, addend, address + 4))
    expected = {(1, 2, 6, 6, 0x48), (1, 10, 4, 6, 0x48)}
    if len(matches) != 2 or {item[:5] for item in matches} != expected:
        raise ValueError("StaticR.rel has unrecognized lap-count relocations")
    if hook_relocations != [("allocate", 2, 1, 4, 6, 0x48)]:
        raise ValueError("StaticR.rel has unrecognized race lap-count relocations")
    return [("laps/code.bin", code, _lap_code()), *[
        ("laps/coursemap.bin", item[5], struct.pack(">I", 8)) for item in matches
    ], *[
        (f"laps/{name}.bin", text + site, _inline_code(name, site, function, count))
        for name, site, count in hooks
    ]]
