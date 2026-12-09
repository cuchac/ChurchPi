#!/usr/bin/python3
"""Narrow privileged Wi-Fi configuration helper; never log secrets."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import uuid

STATE = Path("/var/lib/churchpi/wifi.json")
BASE = Path("/etc/hostapd/hostapd.conf")
RUNTIME = Path("/run/churchpi-hostapd.conf")


def validate(value):
    if not isinstance(value, dict) or set(value) != {"enabled", "password"}:
        raise ValueError("Invalid Wi-Fi request")
    enabled, password = value["enabled"], value["password"]
    if type(enabled) is not bool or not isinstance(password, str):
        raise ValueError("Invalid Wi-Fi request")
    if enabled and (not 8 <= len(password) <= 63
                    or any(ord(c) < 32 or ord(c) > 126 for c in password)):
        raise ValueError("Use 8–63 printable ASCII characters for the password")
    if not enabled and password:
        raise ValueError("Do not supply a password when disabling security")
    return value


def atomic_write(path, text):
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".churchpi-")
    try:
        with os.fdopen(fd, "w") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def render(base, value):
    lines = [line for line in base.splitlines()
             if not line.startswith(("wpa=", "wpa_passphrase=", "wpa_psk=",
                                     "wpa_key_mgmt=", "rsn_pairwise="))]
    if value["enabled"]:
        ssid = next(line.split("=", 1)[1] for line in lines if line.startswith("ssid="))
        psk = hashlib.pbkdf2_hmac("sha1", value["password"].encode(),
                                 ssid.encode(), 4096, 32).hex()
        lines += ["wpa=2", "wpa_key_mgmt=WPA-PSK", "rsn_pairwise=CCMP", f"wpa_psk={psk}"]
    else:
        lines += ["wpa=0"]
    return "\n".join(lines) + "\n"


def main():
    if os.geteuid() != 0:
        raise ValueError("This helper must run as root")
    if len(sys.argv) != 2 or sys.argv[1] not in ("--prepare", "--apply", "--reset"):
        raise ValueError("Use --prepare, --apply or --reset")
    with open("/run/churchpi-wifi.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if sys.argv[1] == "--prepare":
            value = validate(json.loads(STATE.read_text())) if STATE.exists() else {
                "enabled": False, "password": ""}
            atomic_write(RUNTIME, render(BASE.read_text(), value))
            return
        value = {"enabled": False, "password": ""} if sys.argv[1] == "--reset" else validate(
            json.loads(sys.stdin.read(1025)))
        # Schedule before committing: a failed systemd request must not change state.
        config = render(BASE.read_text(), value)
        subprocess.run(["systemd-run", "--quiet", "--on-active=3s",
                        f"--unit=churchpi-wifi-{uuid.uuid4().hex}",
                        "/usr/bin/systemctl", "restart", "hostapd.service"], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        atomic_write(STATE, json.dumps(value) + "\n")
        atomic_write(RUNTIME, config)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.SubprocessError):
        sys.exit("Wi-Fi change failed. Check the password and system services.")
