"""Read RAR files with the Windows system archive decoder, when available."""

import ctypes
import os
import zipfile
from functools import lru_cache
from pathlib import Path, PurePosixPath


@lru_cache(maxsize=1)
def _decoder():
    if os.name != "nt":
        raise ValueError("RAR import needs Windows 11's built-in archive support; extract the RAR first.")
    system_directory = ctypes.create_unicode_buffer(32768)
    if not ctypes.windll.kernel32.GetSystemDirectoryW(system_directory, len(system_directory)):
        raise OSError("Could not locate the Windows system directory")
    try:
        library = ctypes.CDLL(str(Path(system_directory.value) / "archiveint.dll"), winmode=0x800)
        signatures = {
            "archive_read_new": (ctypes.c_void_p, []),
            "archive_read_support_format_rar": (ctypes.c_int, [ctypes.c_void_p]),
            "archive_read_support_format_rar5": (ctypes.c_int, [ctypes.c_void_p]),
            "archive_read_open_filename_w": (ctypes.c_int, [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_size_t]),
            "archive_read_next_header": (ctypes.c_int, [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]),
            "archive_read_data": (ctypes.c_ssize_t, [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]),
            "archive_read_data_skip": (ctypes.c_int, [ctypes.c_void_p]),
            "archive_read_free": (ctypes.c_int, [ctypes.c_void_p]),
            "archive_error_string": (ctypes.c_char_p, [ctypes.c_void_p]),
            "archive_entry_pathname_w": (ctypes.c_wchar_p, [ctypes.c_void_p]),
            "archive_entry_filetype": (ctypes.c_uint, [ctypes.c_void_p]),
            "archive_entry_size": (ctypes.c_int64, [ctypes.c_void_p]),
            "archive_entry_is_encrypted": (ctypes.c_int, [ctypes.c_void_p]),
        }
        for name, (result, arguments) in signatures.items():
            function = getattr(library, name)
            function.restype, function.argtypes = result, arguments
    except (OSError, AttributeError) as error:
        raise ValueError("Windows RAR support is unavailable; extract the RAR first.") from error
    return library


def write_zip(path: Path, destination, *, max_entries: int, max_file: int, max_total: int) -> None:
    library = _decoder()
    reader = library.archive_read_new()
    if not reader:
        raise MemoryError("Could not create the RAR reader")

    def check(result: int) -> None:
        if result != 0:
            detail = library.archive_error_string(reader)
            message = detail.decode("utf-8", errors="replace") if detail else f"error {result}"
            raise ValueError(f"Cannot read RAR: {message}")

    try:
        check(library.archive_read_support_format_rar(reader))
        check(library.archive_read_support_format_rar5(reader))
        check(library.archive_read_open_filename_w(reader, str(path), 65536))
        entry = ctypes.c_void_p()
        buffer = ctypes.create_string_buffer(65536)
        count = total = declared_total = 0
        with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_STORED) as output:
            while True:
                status = library.archive_read_next_header(reader, ctypes.byref(entry))
                if status == 1:
                    break
                check(status)
                count += 1
                if count > max_entries:
                    raise ValueError("RAR contains too many files")
                name = library.archive_entry_pathname_w(entry)
                if not name:
                    raise ValueError("RAR contains a file with an unreadable name")
                parts = PurePosixPath(name.replace("\\", "/"))
                if parts.is_absolute() or ".." in parts.parts or ":" in name:
                    raise ValueError("RAR contains an unsafe path")
                kind = library.archive_entry_filetype(entry)
                if kind not in (0o100000, 0o040000):
                    raise ValueError("RAR contains an unsupported file type")
                size = library.archive_entry_size(entry)
                if kind == 0o100000:
                    if size < 0 or declared_total + size > max_total:
                        raise ValueError("RAR contains files that are too large")
                    declared_total += size
                if kind == 0o040000 or parts.suffix.lower() != ".szs":
                    check(library.archive_read_data_skip(reader))
                    continue
                if library.archive_entry_is_encrypted(entry) > 0:
                    raise ValueError("Password-protected RAR files are not supported; extract the RAR first.")
                if size > max_file or total + size > max_total:
                    raise ValueError("RAR contains files that are too large")
                written = 0
                with output.open(str(parts), "w") as target:
                    while True:
                        length = library.archive_read_data(reader, buffer, len(buffer))
                        if length < 0:
                            check(length)
                        if not length:
                            break
                        written += length
                        if written > max_file or total + written > max_total:
                            raise ValueError("RAR contains files that are too large")
                        target.write(buffer.raw[:length])
                if written != size:
                    raise ValueError(f"RAR entry {parts.name} has an unexpected size")
                total += written
    finally:
        library.archive_read_free(reader)
