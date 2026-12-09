"""Real unprivileged Waitress HTTP regression tests with persistent session state."""
from concurrent.futures import ProcessPoolExecutor
import http.cookiejar
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import unittest
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import build_opener, HTTPCookieProcessor

LIB = Path("/project/stage-churchpi/00-install/files/usr/local/lib/churchpi")
sys.path.insert(0, str(LIB))
import portal


def initialize_key(state):
    return portal.create_app(Path(state)).secret_key


class PortalRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.assertNotEqual(os.geteuid(), 0, "Run this test as churchpi, not root")
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.state = self.home / ".local/state/churchpi"
        self.state.mkdir(parents=True)
        self.key = self.state / "portal.key"
        self.client = build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.process = None
        self.log = tempfile.TemporaryFile(mode="w+")
        self.addCleanup(self.log.close)
        self.addCleanup(self.stop)

    def stop(self):
        if self.process is not None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=5)
            self.process = None

    def start(self):
        self.process = subprocess.Popen(
            ["/usr/bin/python3", str(LIB / "portal.py")],
            env={**os.environ, "HOME": str(self.home)},
            stdout=self.log, stderr=self.log)
        for _ in range(200):
            try:
                with self.client.open("http://127.0.0.1:8080/", timeout=1) as response:
                    self.assertEqual(response.status, 200)
                    page = response.read()
                break
            except HTTPError as error:
                self.fail(f"Portal returned HTTP {error.code}")
            except URLError:
                if self.process.poll() is not None:
                    self.log.seek(0)
                    self.fail("Portal exited: " + self.log.read())
                time.sleep(0.05)
        else:
            self.fail("Portal did not start")
        token = re.search(rb'name="csrf" value="([^"]+)"', page)[1].decode()
        # A valid session must reach validation, without invoking the Wi-Fi helper.
        with self.assertRaises(HTTPError) as caught:
            self.client.open("http://127.0.0.1:8080/wifi",
                             data=urlencode({"csrf": token}).encode(), timeout=3)
        self.assertEqual(caught.exception.code, 400)
        caught.exception.close()
        with self.assertRaises(HTTPError) as caught:
            self.client.open("http://127.0.0.1:8080/wifi",
                             data=urlencode({"csrf": "invalid"}).encode(), timeout=3)
        self.assertEqual(caught.exception.code, 403)
        caught.exception.close()
        self.assertEqual(self.key.stat().st_size, 32)
        self.assertEqual(self.key.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.state.stat().st_mode & 0o777, 0o700)
        return token

    def test_fresh_start_and_persistent_session(self):
        token = self.start()
        original = self.key.read_bytes()
        self.stop()
        self.assertEqual(self.start(), token)
        self.assertEqual(self.key.read_bytes(), original)

    def test_existing_valid_key_is_preserved(self):
        original = os.urandom(32)
        self.key.write_bytes(original)
        self.key.chmod(0o644)
        self.start()
        self.assertEqual(self.key.read_bytes(), original)

    def test_empty_truncated_and_oversized_keys_are_repaired(self):
        for invalid in (b"", b"truncated", b"x" * 33):
            with self.subTest(length=len(invalid)):
                self.key.write_bytes(invalid)
                self.start()
                self.assertNotEqual(self.key.read_bytes(), invalid)
                self.stop()

    def test_concurrent_initialization_uses_one_key(self):
        self.key.write_bytes(b"")
        with ProcessPoolExecutor(max_workers=8) as pool:
            keys = list(pool.map(initialize_key, [str(self.state)] * 16))
        self.assertEqual(len(set(keys)), 1)
        self.assertEqual(keys[0], self.key.read_bytes())
        self.assertFalse(list(self.state.glob(".portal-key-*")))
        self.assertEqual((self.state / "portal.key.lock").stat().st_mode & 0o777, 0o600)
        self.start()


if __name__ == "__main__":
    unittest.main(verbosity=2)
