"""Exercise the actual private socket and built-in importer in a running session."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.request import Request, urlopen
from zipfile import ZipFile

sys.path.insert(0, "/usr/local/lib/churchpi")
import portal

uploads = portal.UPLOADS
uploads.mkdir(parents=True, exist_ok=True)
base = f"http://127.0.0.1:{os.environ['OPENLP_PORT']}"


def api(path):
    with urlopen(base + path, timeout=5) as response:
        return json.load(response)


def service(path, title):
    header = {"title": title, "name": "custom", "type": 1, "theme": None,
              "footer": [], "audit": "", "notes": "", "from_plugin": False,
              "capabilities": [], "data": {}}
    items = [{"openlp_core": {"openlp-servicefile-version": 3, "lite-service": False}},
             {"serviceitem": {"header": header,
                              "data": [{"raw_slide": "ChurchPi bridge test", "verseTag": "V1"}]}}]
    with ZipFile(path, "w") as archive:
        archive.writestr("service_data.osj", json.dumps(items))


first = uploads / "bridge-first.osz"
service(first, "Bridge first")
assert "Service opened" in portal.bridge("service", first)
assert api("/api/v2/service/items")[0]["title"] == "Bridge first"
# Delete through the real API to leave an unsaved service, then replace it.
with urlopen(Request(base + "/api/v2/service/show/0", data=b"{}",
                     headers={"Content-Type": "application/json"}), timeout=5):
    pass
time.sleep(0.5)
with urlopen(Request(base + "/api/v2/service/delete_item", data=b"{}",
                     headers={"Content-Type": "application/json"}), timeout=5):
    pass
time.sleep(0.5)
assert not api("/api/v2/service/items"), "API deletion did not modify the current service"
assert any("OpenLP" in line and "*" in line for line in
           subprocess.check_output(["wmctrl", "-l"], text=True).splitlines()), \
    "Test must replace an actually modified service"
second = uploads / "bridge-second.osz"
service(second, "Bridge second")
assert "Service opened" in portal.bridge("service", second)
assert api("/api/v2/service/items")[0]["title"] == "Bridge second"

# Theme import through the bridge: real theme, import twice (overwrite without a prompt),
# then an invalid archive must come back as an error and not block OpenLP.
data = {"theme_name": "ChurchPi bridge theme"}  # OpenLP fills in every other attribute
theme_file = uploads / "bridge-theme.otz"
with ZipFile(theme_file, "w") as archive:
    archive.writestr("ChurchPi bridge theme/ChurchPi bridge theme.json", json.dumps(data))
for _ in range(2):
    assert "ChurchPi bridge theme" in portal.bridge("theme", theme_file)
assert (Path.home() / ".local/share/openlp/themes/ChurchPi bridge theme").is_dir()
broken = uploads / "broken.otz"
with ZipFile(broken, "w") as archive:
    archive.writestr("x/x.json", "not json")
try:
    portal.bridge("theme", broken)
except ValueError:
    pass
else:
    raise AssertionError("Broken theme was accepted")
assert api("/api/v2/core/system")["login_required"] is False, "OpenLP stopped responding"

invalid = uploads / "invalid.conf"
invalid.write_text("[SettingsImport]\ntype=not-an-export\n")
try:
    portal.bridge("settings", invalid)
except ValueError as error:
    assert "valid OpenLP settings" in str(error), error
else:
    raise AssertionError("Invalid settings were accepted")
assert api("/api/v2/service/items")[0]["title"] == "Bridge second"

future = uploads / "future.conf"
future.write_text("[settings]\nversion=999\n[SettingsImport]\ntype=OpenLP_settings_export\n")
try:
    portal.bridge("settings", future)
except ValueError as error:
    assert "newer version" in str(error), error
else:
    raise AssertionError("Future settings were accepted")

settings = uploads / "valid.conf"
settings.write_text(
    "[settings]\nversion=3\n[SettingsImport]\ntype=OpenLP_settings_export\n"
    "[advanced]\ndefault%20service%20enabled=true\n"
    "[api]\nport=4999\nauthentication%20enabled=true\n")
old_socket = portal.SOCKET.stat().st_ino
assert "restarting" in portal.bridge("settings", settings)
restarted = False
for _ in range(90):
    time.sleep(1)
    try:
        if portal.SOCKET.stat().st_ino != old_socket:
            info = api("/api/v2/core/system")
            assert info["login_required"] is False
            restarted = True
            break
    except (OSError, socket.error):
        pass
assert restarted, "OpenLP did not restart after built-in import"
from PyQt5 import QtCore
prefs = QtCore.QSettings(str(Path.home() / ".config/OpenLP/OpenLP.conf"), QtCore.QSettings.IniFormat)
assert prefs.value("advanced/default service enabled", type=bool), "Imported setting was not retained"
assert list((portal.STATE / "backups").glob("*.conf")), "No preferences backup"
print("OPENLP_BRIDGE_IMPORT_RESTART=PASSED")
