"""Update format checks without block devices or changing any host filesystem."""
import copy
import importlib.util
import io
import json
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

LIB = Path("/project/stage-churchpi/00-install/files/usr/local/lib/churchpi")
sys.path.insert(0, str(LIB))
import system_image as image
spec = importlib.util.spec_from_file_location("updater", LIB / "update-system.py")
updater = importlib.util.module_from_spec(spec)
spec.loader.exec_module(updater)


class SystemImageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.boot = self.root / "boot"
        self.boot.mkdir()
        for name in image.REQUIRED:
            (self.boot / name).write_bytes(b"hsqs synthetic filesystem" if name == "SYSTEM.squashfs"
                                          else b"synthetic boot file")
        (self.boot / "cmdline.txt").write_text("root=PARTUUID=device-02 boot=churchpi\n")
        self.archive = self.root / "update.tar.xz"

    def test_roundtrip_preserves_device_commandline(self):
        image.pack(self.boot, self.archive)
        output = self.root / "unpacked"
        output.mkdir()
        value = image.unpack(self.archive, output)
        self.assertNotIn("cmdline.txt", value["files"])
        self.assertFalse((output / "cmdline.txt").exists())
        self.assertEqual((output / "SYSTEM.squashfs").read_bytes(),
                         (self.boot / "SYSTEM.squashfs").read_bytes())

    def test_missing_boot_pair_rejected(self):
        (self.boot / "initramfs8").unlink()
        with self.assertRaises(ValueError):
            image.pack(self.boot, self.archive)

    def test_pi5_kernel_requires_matching_initramfs(self):
        (self.boot / "kernel_2712.img").write_bytes(b"synthetic Pi 5 kernel")
        with self.assertRaises(ValueError):
            image.pack(self.boot, self.archive)
        (self.boot / "initramfs_2712").write_bytes(b"matching initramfs")
        image.pack(self.boot, self.archive)

    def test_size_reserve_fat_limit_and_architecture(self):
        value = image.manifest(self.boot)
        for field, invalid in (("architecture", "amd64"), ("format", 2),
                               ("boot_bytes", 512 * 1024**2)):
            bad = copy.deepcopy(value)
            bad[field] = invalid
            with self.assertRaises(ValueError):
                image.validate_manifest(bad)
        for size in (3 * 1024**3, 2**32):
            bad = copy.deepcopy(value)
            bad["files"]["SYSTEM.squashfs"]["size"] = size
            with self.assertRaises(ValueError):
                image.validate_manifest(bad)

    def test_unsafe_paths(self):
        for name in ("../escape", "/absolute", "overlays/../../escape", "a\\b", "a//b"):
            with self.assertRaises(ValueError):
                image.safe_name(name)

    def test_corrupt_content_and_special_file_rejected(self):
        value = image.manifest(self.boot)
        for special in (False, True):
            with tarfile.open(self.archive, "w:xz") as archive:
                data = json.dumps(value).encode()
                meta = tarfile.TarInfo("manifest.json")
                meta.size = len(data)
                archive.addfile(meta, io.BytesIO(data))
                for name in value["files"]:
                    data = (self.boot / name).read_bytes()
                    entry = tarfile.TarInfo("boot/" + name)
                    entry.size = len(data)
                    if name == "SYSTEM.squashfs":
                        if special:
                            entry.type = tarfile.SYMTYPE
                            entry.linkname = "/etc/shadow"
                            entry.size = 0
                        else:
                            data = b"x" * len(data)
                    archive.addfile(entry, io.BytesIO(data))
            output = self.root / f"bad-{special}"
            output.mkdir()
            with self.assertRaises(ValueError):
                image.unpack(self.archive, output)

    def test_stage_never_changes_live_boot_or_data(self):
        image.pack(self.boot, self.archive)
        storage = self.root / "storage"
        storage.mkdir()
        marker = storage / "user-data"
        marker.write_text("persistent")
        original = {p.name: p.read_bytes() for p in self.boot.iterdir()}
        updater.stage_update(self.archive, storage, self.boot)
        self.assertTrue((storage / ".churchpi-update/pending/READY").is_file())
        self.assertEqual(marker.read_text(), "persistent")
        self.assertEqual({p.name: p.read_bytes() for p in self.boot.iterdir()}, original)
        with self.assertRaises(ValueError):
            updater.stage_update(self.archive, storage, self.boot)

    def test_no_ready_marker_after_failed_validation(self):
        self.archive.write_bytes(b"invalid archive")
        storage = self.root / "storage"
        storage.mkdir()
        with self.assertRaises(tarfile.TarError):
            updater.stage_update(self.archive, storage, self.boot)
        self.assertFalse((storage / ".churchpi-update/pending").exists())
        self.assertFalse(list((storage / ".churchpi-update").glob("staging-*")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
