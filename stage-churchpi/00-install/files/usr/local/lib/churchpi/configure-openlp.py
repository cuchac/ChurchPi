#!/usr/bin/python3
"""Set supported OpenLP preferences and validate Qt's native screen layout."""
import json
import os
import sys
import argparse
from pathlib import Path

from PyQt5 import QtCore, QtWidgets
from openlp.core.version import get_version
from openlp.core.common.json import OpenLPJSONEncoder


parser = argparse.ArgumentParser()
parser.add_argument("--defaults-only", action="store_true",
                    help="Seed preferences without configuring native display geometry")
args = parser.parse_args()
app = QtWidgets.QApplication([sys.argv[0]])
QtCore.QCoreApplication.setOrganizationName("OpenLP")
QtCore.QCoreApplication.setApplicationName("OpenLP")
settings = QtCore.QSettings()
defaults = {
    "settings/version": 3,
    "core/has run wizard": True,
    # Mark this preseeded, empty installation as current, avoiding an upgrade
    # backup dialog on the very first boot.
    "core/application version": get_version()["version"],
    "core/language": "[en]",
    "core/show splash": False,
    "core/update check": False,
    "api/update check": False,
    "api/ip address": "0.0.0.0",
    "api/port": int(os.environ["OPENLP_PORT"]),
    "api/websocket port": int(os.environ["OPENLP_WEBSOCKET_PORT"]),
    "api/authentication enabled": False,
    "api/download version": os.environ["WEB_REMOTE_VERSION"],
    "songs/status": 1,
    "custom/status": 1,
    "images/status": 1,
    "presentations/status": 1,
    "media/status": 1,
}
for key, value in defaults.items():
    if not settings.contains(key):
        settings.setValue(key, value)
# These are appliance invariants, not user preferences. Restore them after import.
for key in ("core/has run wizard", "core/application version", "core/show splash",
            "core/update check", "api/update check", "api/ip address", "api/port",
            "api/websocket port", "api/authentication enabled", "api/download version"):
    settings.setValue(key, defaults[key])
settings.setValue("advanced/data path", json.dumps(
    Path.home() / ".local/share/openlp", cls=OpenLPJSONEncoder))
settings.sync()
if args.defaults_only:
    if settings.status() != QtCore.QSettings.NoError:
        sys.exit("Failed to save OpenLP defaults")
    sys.exit(0)

screens = sorted(app.screens(), key=lambda s: (s.geometry().x(), s.geometry().y()))
for screen in screens:
    print(f"Qt screen: {screen.name()} {screen.geometry().getRect()}", flush=True)
physical = next((s for s in screens if s.geometry().x() == 0), None)
control = next((s for s in screens
                if s.geometry().x() == int(os.environ["CONTROL_X"])), None)
if physical is None or control is None or physical is control:
    sys.exit("Qt does not recognize separate physical/control screens. "
             "Native-display validation failed; no alternative architecture was enabled.")
# Screen geometry must be refreshed for the connected monitor, not just on first boot.
screen_settings = {}
for number, screen in enumerate(screens):
    x, y, width, height = screen.geometry().getRect()
    screen_settings[str(number)] = {
        "number": number, "geometry": {
            "x": x, "y": y, "width": width, "height": height
        },
        "is_primary": screen == app.primaryScreen(),
        "is_display": screen == physical,
    }
settings.setValue("core/screens", json.dumps(screen_settings))
settings.setValue("user interface/main window position",
                  QtCore.QPoint(int(os.environ["CONTROL_X"]) + 10, 10))
settings.sync()
if settings.status() != QtCore.QSettings.NoError:
    sys.exit("Failed to save OpenLP configuration")
