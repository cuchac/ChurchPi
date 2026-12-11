"""Offline portal, service-archive and privileged-helper unit tests."""
import importlib.util
import io
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

LIB = Path("/project/stage-churchpi/00-install/files/usr/local/lib/churchpi")
sys.path.insert(0, str(LIB))
import portal
import uploads
import wifi


def service_bytes(extra=None, core=None):
    output = io.BytesIO()
    with ZipFile(output, "w") as archive:
        archive.writestr("service_data.osj", json.dumps([{"openlp_core": core or {
            "openlp-servicefile-version": 3, "lite-service": False}}]))
        for name, value in (extra or {}).items():
            archive.writestr(name, value)
    return output.getvalue()


class PortalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.app = portal.create_app(self.root / "state")
        self.app.testing = True
        self.app.config["SERVER_NAME"] = "192.168.50.1"
        self.client = self.app.test_client()
        self.uploads_patch = patch.object(portal, "UPLOADS", self.root / "uploads")
        self.uploads_patch.start()
        self.addCleanup(self.uploads_patch.stop)
        page = self.client.get("/", headers={"Host": "192.168.50.1"})
        self.assertIn(b'http://192.168.50.1:4316/', page.data)
        self.assertIn(b'target="_blank"', page.data)
        self.csrf = re.search(rb'name="csrf" value="([^"]+)"', page.data)[1].decode()

    def upload(self, data, kind="service"):
        name = {"service": "test.osz", "settings": "test.conf", "theme": "test.otz"}[kind]
        return self.client.post(f"/upload/{kind}", data={
            "csrf": self.csrf, "file": (io.BytesIO(data), name)})

    def test_csrf_required(self):
        self.assertEqual(self.client.post("/wifi", data={"mode": "open"}).status_code, 403)

    def test_service_success_retains_file(self):
        with patch.object(portal, "bridge", return_value="Service opened") as bridge:
            response = self.upload(service_bytes())
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Service opened", response.data)
        self.assertEqual(bridge.call_args.args[0], "service")
        self.assertEqual(len(list(portal.UPLOADS.iterdir())), 1)

    def test_large_multipart_file_streams(self):
        with patch.object(portal, "bridge", return_value="Service opened"):
            response = self.upload(service_bytes({"media.dat": b"x" * (2 * 1024 * 1024)}))
        self.assertEqual(response.status_code, 200)

    def test_invalid_archive_never_calls_bridge(self):
        with patch.object(portal, "bridge") as bridge:
            for value in (b"not a zip", service_bytes({"../outside": "bad"}),
                          service_bytes(core={"openlp-servicefile-version": 3, "lite-service": True})):
                self.assertEqual(self.upload(value).status_code, 400)
        bridge.assert_not_called()
        self.assertFalse(list(portal.UPLOADS.iterdir()))

    def test_no_confirmation_controls(self):
        page = self.client.get("/", headers={"Host": "192.168.50.1"}).data
        self.assertNotIn(b'type="checkbox"', page)
        self.assertNotIn(b'name="confirm"', page)
        self.assertIn(b'<option value="open">', page)
        self.assertIn(b'/upload/theme', page)

    def test_theme_import_multiple_files(self):
        def theme(name):
            output = io.BytesIO()
            with ZipFile(output, "w") as archive:
                archive.writestr(f"{name}/{name}.json", json.dumps({"theme_name": name}))
            return output.getvalue()
        with patch.object(portal, "bridge", side_effect=lambda kind, path: f"{kind} ok") as bridge:
            response = self.client.post("/upload/theme", data={
                "csrf": self.csrf, "file": [(io.BytesIO(theme("A")), "a.otz"),
                                            (io.BytesIO(theme("B")), "b.otz")]})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(bridge.call_count, 2)
        self.assertFalse(list(portal.UPLOADS.iterdir()))

    def test_invalid_theme_never_calls_bridge(self):
        def zipped(entries):
            output = io.BytesIO()
            with ZipFile(output, "w") as archive:
                for name, value in entries.items():
                    archive.writestr(name, value)
            return output.getvalue()
        with patch.object(portal, "bridge") as bridge:
            for value in (b"not a zip", zipped({"../x.json": "{}"}), zipped({"a.txt": "x"}),
                          zipped({"a.json": "{}", "b.json": "{}"})):
                self.assertEqual(self.upload(value, "theme").status_code, 400)
        bridge.assert_not_called()
        self.assertFalse(list(portal.UPLOADS.iterdir()))

    def test_wrong_extension_rejected(self):
        self.assertEqual(self.client.post("/upload/theme", data={
            "csrf": self.csrf, "file": (io.BytesIO(b"x"), "theme.zip")}).status_code, 400)

    def test_unavailable_openlp(self):
        with patch.object(portal, "bridge", side_effect=ConnectionRefusedError):
            self.assertEqual(self.upload(service_bytes()).status_code, 503)
        self.assertFalse(list(portal.UPLOADS.iterdir()))

    def test_settings_cleanup_and_escaping(self):
        with patch.object(portal, "bridge", side_effect=ValueError("<bad export>")):
            response = self.upload(b"invalid", "settings")
        self.assertIn(b"&lt;bad export&gt;", response.data)
        self.assertFalse(list(portal.UPLOADS.iterdir()))

    def test_wifi_applies_immediately_and_secret_not_reflected(self):
        password = "testSecret123"
        data = {"csrf": self.csrf, "mode": "secure", "password": password}
        with patch.object(portal.subprocess, "run") as run:
            response = self.client.post("/wifi", data=data)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(password.encode(), response.data)
        self.assertNotIn(password, " ".join(run.call_args.args[0]))
        self.assertIn(password, run.call_args.kwargs["input"])

    def test_wifi_invalid(self):
        with patch.object(portal.subprocess, "run") as run:
            response = self.client.post("/wifi", data={
                "csrf": self.csrf, "mode": "secure", "password": "short"})
        self.assertEqual(response.status_code, 400)
        run.assert_not_called()


class WifiTests(unittest.TestCase):
    def test_validation(self):
        for password in ("1234567", "a" * 64, "1234567\n", "1234567č"):
            with self.assertRaises(ValueError):
                wifi.validate({"enabled": True, "password": password})
        wifi.validate({"enabled": True, "password": "a" * 63})
        wifi.validate({"enabled": False, "password": ""})
        with self.assertRaises(ValueError):
            wifi.validate({"enabled": 1, "password": "12345678"})

    def test_render_secure_and_reset(self):
        base = "ssid=churchpi\nwpa=0\nchannel=6\n"
        secure = wifi.render(base, {"enabled": True, "password": "testSecret123"})
        self.assertIn("wpa=2\n", secure)
        self.assertIn("rsn_pairwise=CCMP", secure)
        self.assertNotIn("testSecret123", secure)
        self.assertNotIn("wpa=0", secure)
        self.assertEqual(wifi.render(secure, {"enabled": False, "password": ""}),
                         "ssid=churchpi\nchannel=6\nwpa=0\n")

    def test_root_only_atomic_state(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "wifi.json"
            wifi.atomic_write(path, '{"enabled": true}')
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            wifi.atomic_write(path, '{"enabled": false}')
            self.assertEqual(json.loads(path.read_text()), {"enabled": False})

    def test_apply_prepare_and_reset_persist(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            base, state, runtime = (root / name for name in ("base", "state", "runtime"))
            base.write_text("ssid=churchpi\nwpa=0\n")
            value = {"enabled": True, "password": "a secure password"}
            with patch.object(wifi, "BASE", base), patch.object(wifi, "STATE", state), \
                    patch.object(wifi, "RUNTIME", runtime), \
                    patch.object(wifi.subprocess, "run") as run:
                with patch.object(sys, "argv", ["wifi.py", "--apply"]), \
                        patch.object(sys, "stdin", io.StringIO(json.dumps(value))):
                    wifi.main()
                self.assertEqual(json.loads(state.read_text()), value)
                self.assertIn("wpa=2\n", runtime.read_text())
                self.assertEqual(state.stat().st_mode & 0o777, 0o600)
                self.assertIn("--on-active=3s", run.call_args.args[0])
                runtime.unlink()
                with patch.object(sys, "argv", ["wifi.py", "--prepare"]):
                    wifi.main()
                self.assertIn("wpa=2\n", runtime.read_text())
                with patch.object(sys, "argv", ["wifi.py", "--reset"]):
                    wifi.main()
                self.assertEqual(json.loads(state.read_text()), {"enabled": False, "password": ""})
                self.assertIn("wpa=0\n", runtime.read_text())


class ImportAdapterTests(unittest.TestCase):
    def test_fail_closed_and_idempotent(self):
        spec = importlib.util.spec_from_file_location("adapter", LIB / "patch-openlp.py")
        adapter = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(adapter)
        with self.assertRaises(ValueError):
            adapter.transform("unsupported source")
        source = adapter.SOURCE.read_text()
        original = adapter.SOURCE.with_suffix(".py.churchpi-original").read_text()
        self.assertEqual(source, adapter.transform(original))
        service_source = adapter.SERVICE.read_text()
        service_original = adapter.SERVICE.with_suffix(".py.churchpi-original").read_text()
        self.assertEqual(service_source, adapter.transform_service(service_original))
        adapter.main()


if __name__ == "__main__":
    unittest.main(verbosity=2)
