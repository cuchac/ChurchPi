#!/usr/bin/python3
"""Stage a trusted whole-system archive; initramfs replaces files while inactive."""
import argparse
import fcntl
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from system_image import RESERVE_BYTES, unpack


def stage_update(archive, storage=Path("/storage"), boot=Path("/boot/firmware")):
    directory = storage / ".churchpi-update"
    directory.mkdir(mode=0o700, exist_ok=True)
    directory.chmod(0o700)
    pending = directory / "pending"
    with (directory / "lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if pending.exists():
            raise ValueError("An update is already pending; reboot before staging another")
        # mkdtemp confines incomplete work to our root-only data directory.
        work = Path(tempfile.mkdtemp(dir=directory, prefix="staging-"))
        try:
            payload = work / "boot"
            payload.mkdir()
            value = unpack(archive, payload)
            stat = os.statvfs(boot)
            block = stat.f_frsize
            delta = 0
            peak_growth = 0
            for name, info in value["files"].items():
                target = boot / name
                old = target.stat().st_size if target.is_file() else 0
                growth = (math.ceil(info["size"] / block) - math.ceil(old / block)) * block
                delta += growth
                peak_growth += max(0, growth)
            if stat.f_bavail * block - delta < RESERVE_BYTES + 16 * 1024**2:
                raise ValueError("Update would leave less than 1 GiB free on BOOT")
            if stat.f_bavail * block < peak_growth + 16 * 1024**2:
                raise ValueError("Insufficient BOOT space during replacement")
            checksums = "".join(f'{info["sha256"]}  {name}\n'
                                for name, info in value["files"].items())
            (payload / "SHA256SUMS").write_text(checksums)
            (work / "manifest.json").write_text(json.dumps(value) + "\n")
            (work / "READY").write_text("1\n")
            os.sync()
            os.rename(work, pending)
            os.sync()
        finally:
            if work.exists():
                shutil.rmtree(work)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--no-reboot", action="store_true",
                        help="Stage only; apply on the next reboot")
    args = parser.parse_args()
    if os.geteuid() != 0:
        parser.error("Run as root")
    if Path("/etc/churchpi/layout-version").read_text().strip() != "1":
        parser.error("Unsupported installed layout")
    for path, filesystem in (("/storage", "ext4"), ("/boot/firmware", "vfat")):
        actual = subprocess.check_output(
            ["findmnt", "-nro", "FSTYPE", "--mountpoint", path], text=True).strip()
        if actual != filesystem:
            parser.error(f"{path} is not the expected mounted filesystem")
    stage_update(args.archive.resolve(strict=True))
    print("System update verified and staged. Files will be replaced at the next boot, "
          "followed by a second restart into the new system.", flush=True)
    if not args.no_reboot:
        subprocess.run(["systemctl", "reboot"], check=True)


if __name__ == "__main__":
    main()
