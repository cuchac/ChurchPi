#!/usr/bin/python3
"""Start the pinned OpenLP with a user-private, GUI-thread command bridge."""
import json
import os
from pathlib import Path
import shutil
import tempfile

# Import app first: it initializes QtWebEngine before QApplication is created.
from openlp.core import app as openlp_app
from PyQt5 import QtCore, QtNetwork
from uploads import validate_service, validate_theme

STATE = Path.home() / ".local/state/churchpi"
SOCKET = STATE / "bridge.sock"
UPLOADS = STATE / "uploads"


class Bridge(QtCore.QObject):
    def __init__(self, application):
        super().__init__()
        self.application = application
        self.busy = False
        self.restarting = False
        STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
        STATE.chmod(0o700)
        self.server = QtNetwork.QLocalServer(self)
        self.server.setSocketOptions(QtNetwork.QLocalServer.UserAccessOption)
        QtNetwork.QLocalServer.removeServer(str(SOCKET))
        if not self.server.listen(str(SOCKET)):
            raise RuntimeError("Cannot create ChurchPi bridge socket")
        self.server.newConnection.connect(self.accept)

    def accept(self):
        while self.server.hasPendingConnections():
            client = self.server.nextPendingConnection()
            client.setReadBufferSize(8193)
            client.buffer = b""
            timer = QtCore.QTimer(client)
            timer.setSingleShot(True)
            timer.timeout.connect(client.abort)
            timer.start(5000)
            client.disconnected.connect(client.deleteLater)
            client.readyRead.connect(lambda c=client, t=timer: self.read(c, t))

    def read(self, client, timer):
        client.buffer += bytes(client.readAll())
        if len(client.buffer) > 8192:
            client.abort()
            return
        if b"\n" not in client.buffer:
            return
        timer.stop()
        client.readyRead.disconnect()
        if self.busy or self.restarting:
            self.reply(client, False, "OpenLP is busy")
            return
        self.busy = True
        try:
            request = json.loads(client.buffer)
            path = Path(request["path"]).resolve(strict=True)
            if path.parent != UPLOADS.resolve() or not path.is_file():
                raise ValueError("Invalid upload path")
            window = self.application.main_window
            if request["command"] == "service":
                validate_service(path)
                # load_file itself has no save prompt; new_file discards the old service.
                if not window.service_manager.load_file(path, churchpi=True):
                    raise ValueError("Unable to load service")
                self.reply(client, True, "Service opened. Unsaved changes were discarded.")
            elif request["command"] == "theme":
                validate_theme(path)
                self.reply(client, True, self.import_theme(window, path))
            elif request["command"] == "settings":
                if path.stat().st_size > 4 * 1024 * 1024:
                    raise ValueError("Settings export exceeds 4 MiB")
                settings = Path(window.settings.fileName())
                backup_dir = STATE / "backups"
                backup_dir.mkdir(mode=0o700, exist_ok=True)
                fd, name = tempfile.mkstemp(dir=backup_dir, suffix=".conf")
                os.close(fd)
                window.save_settings()
                window.settings.sync()
                shutil.copyfile(settings, name)
                if not window.import_settings_file(path, interactive=False):
                    raise ValueError("Settings were not imported")
                self.restarting = True
                self.reply(client, True, "Settings imported. OpenLP is restarting.")
                QtCore.QTimer.singleShot(100, self.shutdown)
            else:
                raise ValueError("Unknown command")
        except Exception as error:
            # Plugin/data errors must not escape a Qt slot into the GUI error form.
            self.reply(client, False, str(error))
        finally:
            self.busy = False

    @staticmethod
    def import_theme(window, path):
        """Use OpenLP's importer with prompts replaced: overwrite silently, report errors."""
        from openlp.core.ui import thememanager
        manager = window.theme_manager
        errors = []
        saved_overwrite = manager.over_write_message_box
        saved_error = thememanager.critical_error_message_box
        manager.over_write_message_box = lambda theme_name: True
        thememanager.critical_error_message_box = \
            lambda title=None, message=None, *args, **kwargs: errors.append(message or title)
        try:
            name = manager.unzip_theme(path)
        finally:
            manager.over_write_message_box = saved_overwrite
            thememanager.critical_error_message_box = saved_error
        if not name:
            raise ValueError(errors[0] if errors else "Theme was not imported")
        manager.update_preview_images([name])
        return f"Theme \"{name}\" imported."

    @staticmethod
    def reply(client, ok, message):
        client.write(json.dumps({"ok": ok, "message": message}).encode() + b"\n")
        client.flush()
        client.disconnectFromServer()

    def shutdown(self):
        self.application.main_window.clean_up(save_settings=False)
        QtCore.QCoreApplication.exit()


original_exec = openlp_app.OpenLP.exec


def exec_with_bridge(application):
    application.churchpi_bridge = Bridge(application)
    return original_exec(application)


if __name__ == "__main__":
    openlp_app.OpenLP.exec = exec_with_bridge
    openlp_app.main()
