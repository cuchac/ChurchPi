#!/usr/bin/python3
"""Build-time configuration checks inside the generated root filesystem."""
from pathlib import Path
import ctypes
import os
import pwd
import subprocess


def setting(name):
    return subprocess.check_output(
        ["bash", "-c", 'source /etc/churchpi/settings.env; printf "%s" "${!1}"',
         "bash", name], text=True
    )


user = setting("CHURCHPI_USER")
home = Path(pwd.getpwnam(user).pw_dir)
shadow = subprocess.check_output(["getent", "shadow", user], text=True).split(":")[1]
libcrypt = ctypes.CDLL("libcrypt.so.1")
libcrypt.crypt.argtypes = [ctypes.c_char_p, ctypes.c_char_p]
libcrypt.crypt.restype = ctypes.c_char_p
assert libcrypt.crypt(setting("CHURCHPI_PASSWORD").encode(), shadow.encode()) == shadow.encode(), \
    "Default SSH account password does not match"
assert subprocess.run(
    ["runuser", "-u", user, "--", "sudo", "-n", "true"],
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
).returncode != 0, "Graphical user unexpectedly has passwordless sudo"
for path in (Path("/etc/hostapd/hostapd.conf"),
             Path("/etc/nginx/sites-available/churchpi"),
             Path("/usr/local/lib/churchpi/session.sh")):
    assert path.is_file(), path
    assert path.stat().st_uid == 0, f"System file not owned by root: {path}"
assert os.access("/usr/local/lib/churchpi/session.sh", os.X_OK)
remote = home / ".local/share/openlp/remotes"
assert (remote / "index.html").is_file(), "Missing offline Web Remote entry point"
assert (remote / "assets/version.js").is_file(), "Missing offline Web Remote version"
assert (home / ".config/OpenLP/OpenLP.conf").is_file(), "Missing preseeded OpenLP settings"
assert not list(Path("/etc/ssh").glob("ssh_host_*_key")), "Shared SSH host keys"
for unit in ("hostapd", "dnsmasq", "nginx", "ssh", "lightdm",
              "systemd-networkd", "churchpi-resolver", "churchpi-portal", "smbd",
              "churchpi-grow-storage"):
    result = subprocess.check_output(["systemctl", "is-enabled", unit], text=True).strip()
    assert result == "enabled", f"{unit}: {result}"
for unit in ("NetworkManager", "networking", "systemd-resolved",
             "systemd-networkd-wait-online"):
    result = subprocess.run(["systemctl", "is-enabled", unit], capture_output=True, text=True)
    assert result.stdout.strip() == "masked", f"{unit} is not masked"
print("ROOTFS_CONFIGURATION_CHECKS=PASSED")
