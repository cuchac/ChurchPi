"""Test emulator-only DTB edits with synthetic, non-vendored device trees."""
import ctypes
from pathlib import Path
import struct
import tempfile
import unittest

from qemu_dtb import prepare_dtb


class DeviceTreeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.lib = ctypes.CDLL("libfdt.so.1")
        self.lib.fdt_create_empty_tree.argtypes = [ctypes.c_void_p, ctypes.c_int]
        self.lib.fdt_path_offset.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        self.lib.fdt_add_subnode.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p]
        self.lib.fdt_setprop.argtypes = [
            ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_void_p, ctypes.c_int
        ]
        self.lib.fdt_getprop.argtypes = [
            ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p, ctypes.POINTER(ctypes.c_int)
        ]
        self.lib.fdt_getprop.restype = ctypes.c_void_p
        self.lib.fdt_pack.argtypes = [ctypes.c_void_p]
        self.buffer = ctypes.create_string_buffer(4096)
        self.assertEqual(self.lib.fdt_create_empty_tree(self.buffer, len(self.buffer)), 0)

    def create_fixture(self, include_watchdog=True):
        paths = ["/aliases", "/chosen", "/soc", "/soc/serial@7e201000",
                 "/soc/serial@7e201000/bluetooth"]
        if include_watchdog:
            paths.append("/soc/watchdog@7e100000")
        for path in paths:
            parent, name = path.rsplit("/", 1)
            node = self.lib.fdt_path_offset(self.buffer, (parent or "/").encode())
            self.assertGreaterEqual(self.lib.fdt_add_subnode(self.buffer, node, name.encode()), 0)
        self.assertEqual(self.lib.fdt_pack(self.buffer), 0)
        size = struct.unpack_from(">I", self.buffer.raw, 4)[0]
        source = self.root / "source.dtb"
        source.write_bytes(self.buffer.raw[:size])
        return source

    def test_emulator_changes_preserve_original(self):
        source = self.create_fixture()
        original = source.read_bytes()
        target = self.root / "qemu.dtb"
        prepare_dtb(source, target)
        self.assertEqual(source.read_bytes(), original)
        buffer = ctypes.create_string_buffer(target.read_bytes())
        expected = [
            ("/aliases", "serial0", b"/soc/serial@7e201000\0"),
            ("/aliases", "serial1", b"/soc/serial@7e215040\0"),
            ("/chosen", "stdout-path", b"serial0:115200n8\0"),
            ("/soc/serial@7e201000/bluetooth", "status", b"disabled\0"),
            ("/soc/watchdog@7e100000", "status", b"disabled\0"),
        ]
        for path, name, value in expected:
            node = self.lib.fdt_path_offset(buffer, path.encode())
            size = ctypes.c_int()
            pointer = self.lib.fdt_getprop(buffer, node, name.encode(), ctypes.byref(size))
            self.assertTrue(pointer)
            self.assertEqual(ctypes.string_at(pointer, size.value), value)

    def test_missing_node_fails_clearly(self):
        source = self.create_fixture(include_watchdog=False)
        with self.assertRaisesRegex(ValueError, "watchdog"):
            prepare_dtb(source, self.root / "qemu.dtb")


if __name__ == "__main__":
    unittest.main(verbosity=2)
