"""Read and update the lap count in a Mario Kart Wii course KMP."""

import struct


def set_laps(data: bytes, laps: int) -> bytes:
    if type(laps) is not int or not 1 <= laps <= 9:
        raise ValueError("Lap count must be between 1 and 9")
    if len(data) < 16 or data[:4] != b"RKMD":
        raise ValueError("Invalid course KMP header")
    size, count, header_size = struct.unpack_from(">IHH", data, 4)
    if size != len(data) or header_size > size or header_size < 16 + count * 4:
        raise ValueError("Invalid course KMP section table")
    table = header_size - count * 4
    offsets = [header_size + struct.unpack_from(">I", data, table + i * 4)[0] for i in range(count)]
    if len(set(offsets)) != count or any(offset < header_size or offset + 8 > size for offset in offsets):
        raise ValueError("Invalid course KMP section offsets")
    sections = sorted(offsets)
    stage = [offset for offset in sections if data[offset:offset + 4] == b"STGI"]
    if len(stage) != 1:
        raise ValueError("Course KMP must contain exactly one STGI section")
    start = stage[0]
    end = next((offset for offset in sections if offset > start), size)
    entries = struct.unpack_from(">H", data, start + 4)[0]
    if entries != 1 or end - start < 20:
        raise ValueError("Invalid course KMP STGI section")
    result = bytearray(data)
    result[start + 8] = laps
    return bytes(result)
