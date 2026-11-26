"""Prepare an emulator-only DTB; never modify device trees in the SD-card image."""
import ctypes
from pathlib import Path
import struct


def prepare_dtb(source, destination):
    library = ctypes.CDLL("libfdt.so.1")
    library.fdt_open_into.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int]
    library.fdt_path_offset.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    library.fdt_setprop.argtypes = [
        ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_void_p, ctypes.c_int
    ]
    library.fdt_pack.argtypes = [ctypes.c_void_p]
    data = Path(source).read_bytes()
    original = ctypes.create_string_buffer(data)
    buffer = ctypes.create_string_buffer(len(data) + 4096)
    if library.fdt_open_into(original, buffer, len(buffer)):
        raise ValueError("Cannot open Raspberry Pi device tree")
    changes = [
        ("/aliases", "serial0", b"/soc/serial@7e201000\0"),
        ("/aliases", "serial1", b"/soc/serial@7e215040\0"),
        ("/chosen", "stdout-path", b"serial0:115200n8\0"),
        ("/soc/serial@7e201000/bluetooth", "status", b"disabled\0"),
        ("/soc/watchdog@7e100000", "status", b"disabled\0"),
    ]
    for path, name, value in changes:
        offset = library.fdt_path_offset(buffer, path.encode())
        if offset < 0:
            raise ValueError(f"Missing emulator device-tree node: {path}")
        if library.fdt_setprop(buffer, offset, name.encode(), value, len(value)):
            raise ValueError(f"Cannot configure emulator device-tree node: {path}")
    if library.fdt_pack(buffer):
        raise ValueError("Cannot pack emulator device tree")
    size = struct.unpack_from(">I", buffer.raw, 4)[0]
    Path(destination).write_bytes(buffer.raw[:size])
