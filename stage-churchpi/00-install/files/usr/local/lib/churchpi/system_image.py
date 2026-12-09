"""Immutable image/update format shared by export and the maintenance updater."""
import hashlib
import json
import math
from pathlib import Path, PurePosixPath
import re
import tarfile

BOOT_BYTES = 4 * 1024**3
RESERVE_BYTES = 1024**3
FAT_FILE_LIMIT = 2**32 - 1
REQUIRED = {"SYSTEM.squashfs", "kernel8.img", "initramfs8", "config.txt",
            "bcm2710-rpi-3-b.dtb"}


def safe_name(name):
    path = PurePosixPath(name)
    if (not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]*", name)
            or path.is_absolute() or ".." in path.parts or path.as_posix() != name):
        raise ValueError(f"Unsafe boot file path: {name}")
    return name


def digest(path):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for data in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(data)
    return result.hexdigest()


def manifest(boot):
    files = {}
    for path in sorted(boot.rglob("*")):
        if path.is_symlink() or not (path.is_dir() or path.is_file()):
            raise ValueError("Boot payload contains a special file")
        if path.is_file() and path.name != "cmdline.txt":
            name = safe_name(path.relative_to(boot).as_posix())
            files[name] = {"size": path.stat().st_size, "sha256": digest(path)}
    value = {"format": 1, "architecture": "arm64", "boot_bytes": BOOT_BYTES, "files": files}
    validate_manifest(value)
    return value


def validate_manifest(value):
    if (value.get("format") != 1 or value.get("architecture") != "arm64"
            or value.get("boot_bytes") != BOOT_BYTES):
        raise ValueError("Incompatible ChurchPi update format")
    files = value.get("files")
    if (not isinstance(files, dict) or not REQUIRED <= files.keys()
            or {"cmdline.txt", "SHA256SUMS"} & files.keys()):
        raise ValueError("Incomplete boot payload or attempted replacement of device cmdline")
    total = 0
    for name, info in files.items():
        safe_name(name)
        if (not isinstance(info, dict) or type(info.get("size")) is not int
                or not 0 <= info["size"] <= FAT_FILE_LIMIT
                or not re.fullmatch(r"[0-9a-f]{64}", info.get("sha256", ""))):
            raise ValueError("Invalid boot file metadata")
        total += math.ceil(info["size"] / 4096) * 4096
    if any(not files[name]["size"] for name in REQUIRED):
        raise ValueError("Required boot files must not be empty")
    for name in files:
        match = re.fullmatch(r"kernel([A-Za-z0-9_]+)\.img", name)
        if match and "initramfs" + match[1] not in files:
            raise ValueError(f"Missing matching initramfs for {name}")
    if total > BOOT_BYTES - RESERVE_BYTES - 16 * 1024**2:
        raise ValueError("Boot payload cannot retain the required 1 GiB reserve")
    return value


def pack(boot, destination):
    value = manifest(boot)
    with tarfile.open(destination, "w:xz", preset=0) as archive:
        import io
        data = (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()
        entry = tarfile.TarInfo("manifest.json")
        entry.size = len(data)
        entry.mode = 0o644
        archive.addfile(entry, io.BytesIO(data))
        for name in value["files"]:
            archive.add(boot / name, arcname="boot/" + name, recursive=False)


def unpack(source, destination):
    """Validate all archive metadata before writing only explicitly named files."""
    with tarfile.open(source, "r:xz") as archive:
        entries = archive.getmembers()
        names = [entry.name for entry in entries]
        if len(entries) > 20000 or len(names) != len(set(names)):
            raise ValueError("Duplicate or excessive archive members")
        if "manifest.json" not in names:
            raise ValueError("Missing update manifest")
        meta = archive.getmember("manifest.json")
        if not meta.isfile() or meta.size > 1024 * 1024:
            raise ValueError("Invalid update manifest")
        value = validate_manifest(json.load(archive.extractfile(meta)))
        expected = {"manifest.json"} | {"boot/" + name for name in value["files"]}
        if set(names) != expected or not all(entry.isfile() for entry in entries):
            raise ValueError("Unexpected update archive members or file types")
        for name, info in value["files"].items():
            if archive.getmember("boot/" + name).size != info["size"]:
                raise ValueError("Archive size does not match manifest")
        import shutil
        if sum(info["size"] for info in value["files"].values()) + 64 * 1024**2 > \
                shutil.disk_usage(destination).free:
            raise ValueError("Insufficient persistent storage to stage update")
        for name, info in value["files"].items():
            output = destination / name
            output.parent.mkdir(parents=True, exist_ok=True)
            with archive.extractfile("boot/" + name) as src, output.open("xb") as dst:
                shutil.copyfileobj(src, dst, 1024 * 1024)
            if digest(output) != info["sha256"]:
                raise ValueError(f"Checksum mismatch: {name}")
    with (destination / "SYSTEM.squashfs").open("rb") as stream:
        if stream.read(4) != b"hsqs":
            raise ValueError("Invalid SquashFS system image")
    return value
