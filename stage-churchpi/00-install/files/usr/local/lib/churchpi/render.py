#!/usr/bin/python3
"""Render explicitly marked templates using the central settings file."""
import os
from pathlib import Path
import re
import subprocess
import sys


def render(root):
    root = Path(root)
    data = subprocess.check_output(
        ["bash", "-c", 'set -a; source "$1"; env -0', "bash",
         str(root / "etc/churchpi/settings.env")]
    )
    settings = dict(entry.decode().split("=", 1) for entry in data.split(b"\0") if b"=" in entry)
    # Never walk /proc, /sys, /dev or mounted build volumes when root is "/".
    for path in (root / "etc").rglob("*.churchpi-template"):
        def replace(match):
            key = match.group(1)
            if key not in settings:
                raise ValueError(f"Unknown template variable: {key!r}")
            return settings[key]
        result = re.sub(r"@([A-Z][A-Z0-9_]*)@", replace, path.read_text())
        target = path.with_suffix("")
        target.write_text(result)
        os.chmod(target, path.stat().st_mode & 0o777)
        path.unlink()


if __name__ == "__main__":
    render(sys.argv[1])
