#!/usr/bin/env python3
"""Package verified image assets without vendoring third-party build sources."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess


ROOT = Path(__file__).resolve().parents[2]
TAG_PATTERN = re.compile(r"v[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z]+(?:[.-][0-9A-Za-z]+)*)?")
MANAGED_MARKER = "<!-- churchpi-managed-release -->"
ASSET_LIMIT = 2 * 1024**3


def validate_tag(tag):
    if not TAG_PATTERN.fullmatch(tag):
        raise ValueError("Expected vMAJOR.MINOR.PATCH, optionally with a prerelease suffix")
    return tag


def names(tag):
    validate_tag(tag)
    return [f"churchpi-{tag}-arm64.img.xz", f"churchpi-{tag}-packages.tsv",
            f"churchpi-{tag}-build-info.json", "RELEASE_NOTES.md"]


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def source_pins():
    result = {}
    for line in (ROOT / "config/sources.env").read_text().splitlines():
        if not line or line.startswith("#"):
            continue
        key, value = line.split("=", 1)
        parts = shlex.split(value)
        if len(parts) != 1:
            raise ValueError(f"Invalid source pin: {key}")
        result[key] = parts[0]
    return result


def package(tag, image, output):
    validate_tag(tag)
    image, output = Path(image), Path(output)
    match = re.fullmatch(r"image_(.+)\.img\.xz", image.name)
    if not match or not image.is_file():
        raise ValueError("Expected a pi-gen image named image_<build-name>.img.xz")
    if image.stat().st_size >= ASSET_LIMIT:
        raise ValueError("Image exceeds the 2 GiB GitHub Release asset limit")
    metadata = json.loads((image.parent / f"{match[1]}.os.json").read_text())
    actual_digest = digest(image)
    if (metadata["image_download_sha256"] != actual_digest or
            metadata["image_download_size"] != image.stat().st_size):
        raise ValueError("Image does not match pi-gen export metadata")
    commit = os.environ.get("SOURCE_COMMIT") or subprocess.check_output(
        ["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True
    ).strip()
    if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", commit):
        raise ValueError("Invalid source commit")
    if output.exists() and any(output.iterdir()):
        raise ValueError("Refusing to overwrite a non-empty release directory")
    output.mkdir(parents=True, exist_ok=True)
    image_name, packages_name, metadata_name, notes_name = names(tag)
    try:
        os.link(image, output / image_name)
    except OSError:
        shutil.copyfile(image, output / image_name)
    shutil.copyfile(image.parent / "churchpi-packages.tsv", output / packages_name)
    metadata.update(image_filename=image_name, version_tag=tag, source_commit=commit,
                    sources=source_pins())
    (output / metadata_name).write_text(json.dumps(metadata, indent=2) + "\n")
    (output / notes_name).write_text(
        f"{MANAGED_MARKER}\n# ChurchPi {tag}\n\n"
        "Flash the `.img.xz` using Raspberry Pi Imager's custom-image option.\n\n"
        "- Wi-Fi: **churchpi**, open by default; optional WPA2 password in the portal.\n"
        "- Portal: **http://churchpi** (fallback **http://192.168.50.1/**).\n"
        "- VNC: **192.168.50.1:5900**, no password.\n"
        "- SSH: **churchpi / churchpi**.\n\n"
        "**Security:** OpenLP and VNC are unauthenticated on all interfaces; "
        "SSH uses a publicly known password. Do not expose the device to untrusted networks.\n\n"
        "Basic operation has been successfully tested on a Raspberry Pi. "
        "Publication also requires container tests, image checksum verification and "
        "a QEMU boot milestone.\n\n"
        f"Source commit: `{commit}`. Image architecture: ARM64. "
        "See the package manifest and build metadata for dependency versions.\n"
    )
    (output / "SHA256SUMS").write_text(
        "".join(f"{digest(output / name)}  {name}\n" for name in names(tag))
    )
    verify(tag, output)


def verify(tag, directory):
    directory = Path(directory)
    expected = set(names(tag))
    if {path.name for path in directory.iterdir()} != expected | {"SHA256SUMS"}:
        raise ValueError("Unexpected or missing release assets")
    checksums = {}
    for line in (directory / "SHA256SUMS").read_text().splitlines():
        match = re.fullmatch(r"([0-9a-f]{64})  ([A-Za-z0-9_.-]+)", line)
        if not match or match[2] in checksums:
            raise ValueError("Invalid checksum manifest")
        checksums[match[2]] = match[1]
    if set(checksums) != expected:
        raise ValueError("Checksum manifest does not cover exactly the release assets")
    for name, expected_digest in checksums.items():
        path = directory / name
        if path.is_symlink() or not path.is_file() or path.stat().st_size >= ASSET_LIMIT:
            raise ValueError(f"Invalid release asset: {name}")
        if digest(path) != expected_digest:
            raise ValueError(f"Checksum mismatch: {name}")
    metadata = json.loads((directory / names(tag)[2]).read_text())
    if metadata["version_tag"] != tag or metadata["image_filename"] != names(tag)[0]:
        raise ValueError("Release metadata version mismatch")
    if metadata["image_download_sha256"] != checksums[names(tag)[0]]:
        raise ValueError("Release image metadata checksum mismatch")
    if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", metadata["source_commit"]):
        raise ValueError("Invalid source commit in release metadata")
    print(f"Verified ChurchPi release assets: {tag}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("validate-tag").add_argument("tag")
    pack = commands.add_parser("package")
    pack.add_argument("tag")
    pack.add_argument("image")
    pack.add_argument("directory")
    check = commands.add_parser("verify")
    check.add_argument("tag")
    check.add_argument("directory")
    args = parser.parse_args()
    if args.command == "validate-tag":
        print(validate_tag(args.tag))
    elif args.command == "package":
        package(args.tag, args.image, args.directory)
    else:
        verify(args.tag, args.directory)


if __name__ == "__main__":
    main()
