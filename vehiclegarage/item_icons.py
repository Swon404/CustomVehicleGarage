"""Decode original item icons from the user's imported Mario Kart Wii race UI."""

import struct
import zlib

from vehiclegarage import disc, u8, yaz0


# Inventory order matches ItemSlot.bin, not physical item-object identifiers.
TEXTURES = (
    "tt_item_kame_green.tpl", "tt_item_kame_red.tpl", "tt_item_banana.tpl",
    "tt_item_dummybox.tpl", "tt_item_kinoko.tpl", "tt_item_kinoko_3.tpl",
    "tt_item_bomb_hei.tpl", "tt_item_kame_wing.tpl", "tt_item_thunder.tpl",
    "tt_item_star.tpl", "tt_item_GoldenKinoko.tpl", "fm_item_kinoko_l.tpl",
    "fm_item_gesso.tpl", "fm_item_pow.tpl", "fm_item_pikakumo.tpl",
    "tt_item_killer.tpl", "tt_item_kame_green_3.tpl", "tt_item_kame_red_3.tpl",
    "item_banana_3.tpl",
)


def decode_tpl(data: bytes) -> tuple[int, int, bytes]:
    """Decode the RGB5A3 / 4×4-tiled format used by the stock 64px item icons."""
    if len(data) < 20:
        raise ValueError("Truncated item icon texture")
    magic, count, table = struct.unpack_from(">III", data)
    if magic != 0x0020AF30 or not 1 <= count <= 64 or table < 12 or table + count * 8 > len(data):
        raise ValueError("Invalid item icon texture header")
    image, palette = struct.unpack_from(">II", data, table)
    if image < table + count * 8 or image + 12 > len(data) or palette:
        raise ValueError("Invalid item icon image header")
    height, width, fmt, offset = struct.unpack_from(">HHII", data, image)
    if fmt != 5 or not 1 <= width <= 128 or not 1 <= height <= 128:
        raise ValueError("Unsupported item icon texture format or dimensions")
    size = ((width + 3) // 4) * ((height + 3) // 4) * 32
    if offset < image + 12 or offset + size > len(data):
        raise ValueError("Truncated item icon pixels")
    rgba = bytearray(width * height * 4)
    for top in range(0, height, 4):
        for left in range(0, width, 4):
            for y in range(4):
                for x in range(4):
                    value = struct.unpack_from(">H", data, offset)[0]
                    offset += 2
                    if value & 0x8000:
                        r, g, b = (value >> 10) & 31, (value >> 5) & 31, value & 31
                        colour = ((r << 3) | (r >> 2), (g << 3) | (g >> 2), (b << 3) | (b >> 2), 255)
                    else:
                        alpha = (value >> 12) & 7
                        colour = (((value >> 8) & 15) * 17, ((value >> 4) & 15) * 17,
                                  (value & 15) * 17, (alpha << 5) | (alpha << 2) | (alpha >> 1))
                    if top + y < height and left + x < width:
                        target = ((top + y) * width + left + x) * 4
                        rgba[target:target + 4] = bytes(colour)
    return width, height, bytes(rgba)


def png_bytes(width: int, height: int, rgba: bytes, *, dim: bool = False) -> bytes:
    """Create a transparent PNG that Tk can load without an image dependency."""
    if not 1 <= width <= 128 or not 1 <= height <= 128 or len(rgba) != width * height * 4:
        raise ValueError("Invalid item icon pixels")
    pixels = bytearray(rgba)
    if dim:
        for i in range(0, len(pixels), 4):
            for c, background in enumerate((16, 36, 68)):
                pixels[i + c] = (pixels[i + c] * 35 + background * 65) // 100
    scanlines = b"".join(b"\0" + pixels[y * width * 4:(y + 1) * width * 4] for y in range(height))

    def chunk(kind, payload):
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(scanlines)) + chunk(b"IEND", b""))


def load_icons(cache_game, game_id: str) -> dict[int, tuple[bytes, bytes]]:
    """Return enabled/disabled PNGs; original artwork stays in the game cache."""
    path = cache_game / disc.item_icon_archive(game_id)
    if not path.is_file():
        return {}
    raw = yaz0.decompress(path.read_bytes())
    icons = {}
    for row, name in enumerate(TEXTURES):
        try:
            texture = u8.read_file(raw, "game_image/timg/" + name)
        except KeyError:
            raise ValueError(f"Original item icon {name} is missing; re-import game data on Setup") from None
        width, height, rgba = decode_tpl(texture)
        icons[row] = (png_bytes(width, height, rgba), png_bytes(width, height, rgba, dim=True))
    return icons
