#!/usr/bin/python3
"""Offline ChurchPi portal. No shell execution or network-facing privileged API."""
import hmac
import fcntl
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import tempfile
import threading
from urllib.parse import urlsplit
from zipfile import BadZipFile

from flask import Flask, abort, render_template, request, session
from werkzeug.exceptions import RequestEntityTooLarge
from uploads import MAX_UPLOAD, validate_service, validate_theme
from wifi import validate as validate_wifi

HOME = Path.home()
STATE = HOME / ".local/state/churchpi"
SOCKET = STATE / "bridge.sock"
UPLOADS = STATE / "uploads"
operation_lock = threading.Lock()


def session_key(state):
    """Reuse a valid key; publish new keys atomically under a process-safe lock."""
    key = state / "portal.key"
    with (state / "portal.key.lock").open("a+b") as lock:
        os.fchmod(lock.fileno(), 0o600)
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            with key.open("rb") as stream:
                value = stream.read(33)
        except FileNotFoundError:
            value = b""
        if len(value) == 32:
            key.chmod(0o600)
            return value
        value = secrets.token_bytes(32)
        fd, name = tempfile.mkstemp(dir=state, prefix=".portal-key-")
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(value)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, key)
            directory = os.open(state, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            Path(name).unlink(missing_ok=True)
        return value


def bridge(command, path):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(150)
        client.connect(str(SOCKET))
        client.sendall(json.dumps({"command": command, "path": str(path)}).encode() + b"\n")
        response = b""
        while b"\n" not in response:
            data = client.recv(4096)
            if not data or len(response) + len(data) > 16384:
                raise ValueError("Invalid response from OpenLP")
            response += data
        result = json.loads(response.split(b"\n", 1)[0])
        if not result.get("ok"):
            raise ValueError(result.get("message", "OpenLP operation failed"))
        return result["message"]


def create_app(state=STATE):
    state.mkdir(parents=True, exist_ok=True, mode=0o700)
    state.chmod(0o700)
    app = Flask(__name__)
    app.config.update(SECRET_KEY=session_key(state), MAX_CONTENT_LENGTH=MAX_UPLOAD + 1024 * 1024,
                      SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Strict",
                      MAX_FORM_MEMORY_SIZE=512 * 1024)

    @app.before_request
    def csrf():
        if "csrf" not in session:
            session["csrf"] = secrets.token_hex(32)
        if request.method == "POST":
            token = request.form.get("csrf", "")
            if not hmac.compare_digest(token, session["csrf"]):
                abort(403)

    @app.after_request
    def headers(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; "
            "frame-ancestors 'none'; base-uri 'none'")
        return response

    def page(message=None, status=200):
        host = urlsplit(request.host_url).hostname
        if ":" in host:
            host = f"[{host}]"
        return render_template("index.html", remote=f"http://{host}:4316/",
                               message=message), status

    @app.get("/")
    def index():
        return page()

    @app.post("/upload/<kind>")
    def upload(kind):
        extensions = {"service": ".osz", "settings": ".conf", "theme": ".otz"}
        if kind not in extensions:
            abort(404)
        if not operation_lock.acquire(blocking=False):
            return page("Another operation is in progress. Try again shortly.", 409)
        extension = extensions[kind]
        paths = []
        keep = False
        try:
            uploads = [f for f in request.files.getlist("file") if f and f.filename]
            if not uploads or (kind != "theme" and len(uploads) != 1) or \
                    not all(f.filename.lower().endswith(extension) for f in uploads):
                raise ValueError(f"Choose an {extension} file")
            UPLOADS.mkdir(parents=True, exist_ok=True, mode=0o700)
            if shutil.disk_usage(UPLOADS).free < MAX_UPLOAD + 64 * 1024 * 1024:
                raise ValueError("Insufficient disk space")
            messages = []
            for uploaded in uploads:
                fd, name = tempfile.mkstemp(dir=UPLOADS, suffix=extension)
                path = Path(name)
                paths.append(path)
                with os.fdopen(fd, "wb") as output:
                    size = 0
                    while chunk := uploaded.stream.read(1024 * 1024):
                        size += len(chunk)
                        if size > MAX_UPLOAD:
                            raise ValueError("Maximum upload size is 512 MiB")
                        output.write(chunk)
                if kind == "service":
                    validate_service(path)
                elif kind == "theme":
                    validate_theme(path)
                elif size > 4 * 1024 * 1024:
                    raise ValueError("Settings export exceeds 4 MiB")
                messages.append(bridge(kind, path))
            # OpenLP keeps the service path for subsequent saves/recent files.
            keep = kind == "service"
            return page(" ".join(messages))
        except (ValueError, BadZipFile) as error:
            return page(str(error), 400)
        except (OSError, TimeoutError):
            return page("OpenLP is unavailable or the operation did not complete. "
                        "Check the operator desktop before trying again.", 503)
        finally:
            if not keep:
                for path in paths:
                    path.unlink(missing_ok=True)
            operation_lock.release()

    @app.post("/wifi")
    def wifi():
        if request.form.get("mode") not in ("secure", "open"):
            return page("Choose WPA2-Personal or open mode.", 400)
        value = {"enabled": request.form.get("mode") == "secure",
                 "password": request.form.get("password", "")}
        try:
            validate_wifi(value)
            subprocess.run(["sudo", "-n", "/usr/bin/python3",
                            "/usr/local/lib/churchpi/wifi.py", "--apply"],
                           input=json.dumps(value), text=True, timeout=15, check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except ValueError as error:
            return page(str(error), 400)
        except (OSError, subprocess.SubprocessError):
            return page("Wi-Fi change failed. Check system services.", 503)
        return page("Wi-Fi will restart in a few seconds. Reconnect using the new settings.")

    @app.errorhandler(RequestEntityTooLarge)
    def too_large(_error):
        return page("Maximum upload size is 512 MiB.", 413)

    return app


if __name__ == "__main__":
    from waitress import serve
    serve(create_app(), host="127.0.0.1", port=8080, threads=4,
          max_request_body_size=MAX_UPLOAD + 1024 * 1024)
