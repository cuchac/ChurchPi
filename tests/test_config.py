"""Offline configuration and source checks."""
import importlib.util
import http.client
import ipaddress
from pathlib import Path
import shutil
import subprocess
import socket
import struct
import tempfile
import time
import unittest


ROOT = Path("/project")
FILES = ROOT / "stage-churchpi/00-install/files"
spec = importlib.util.spec_from_file_location(
    "renderer", FILES / "usr/local/lib/churchpi/render.py"
)
renderer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(renderer)


class ConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        shutil.copytree(FILES / "etc", self.root / "etc")
        (self.root / "etc/churchpi").mkdir(exist_ok=True)
        shutil.copy(ROOT / "config/settings.env", self.root / "etc/churchpi/settings.env")

    def test_templates_and_values(self):
        renderer.render(self.root)
        self.assertFalse(list(self.root.rglob("*.churchpi-template")))
        nginx = (self.root / "etc/nginx/sites-available/churchpi").read_text()
        self.assertIn("proxy_pass http://127.0.0.1:8080", nginx)
        self.assertIn("listen [::]:80", nginx)
        ap = (self.root / "etc/hostapd/hostapd.conf").read_text()
        self.assertIn("ssid=churchpi\n", ap)
        self.assertIn("wpa=0\n", ap)
        self.assertNotIn("wpa_passphrase", ap)
        dns = (self.root / "etc/dnsmasq.d/churchpi.conf").read_text()
        self.assertIn("dhcp-range=tag:wlan0,", dns)
        self.assertIn("host-record=churchpi,192.168.50.1", dns)
        self.assertNotIn("interface=wlan0", dns)
        subprocess.run(["dnsmasq", "--test", f"--conf-file={self.root}/etc/dnsmasq.d/churchpi.conf"],
                       check=True)
        config = self.root / "nginx-test.conf"
        config.write_text(f"events {{}} http {{ include {self.root}/etc/nginx/sites-available/churchpi; }}")
        subprocess.run(["nginx", "-t", "-c", str(config)], check=True)

    def test_unknown_variable_rejected(self):
        (self.root / "etc/bad.churchpi-template").write_text("@UNKNOWN_VARIABLE@")
        with self.assertRaises(ValueError):
            renderer.render(self.root)

    def test_live_http_proxy(self):
        renderer.render(self.root)
        config = self.root / "nginx-runtime.conf"
        config.write_text(
            f"pid {self.root}/nginx.pid; events {{}} "
            f"http {{ include {self.root}/etc/nginx/sites-available/churchpi; }}"
        )
        process = subprocess.Popen(
            ["nginx", "-c", str(config), "-g", "daemon off;"],
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE
        )
        self.addCleanup(self.stop_process, process)
        # A tiny backend verifies that nginx preserves path and Host.
        import http.server
        import threading

        class Backend(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(f"{self.path} {self.headers['Host']}".encode())

        backend = http.server.HTTPServer(("127.0.0.1", 8080), Backend)
        thread = threading.Thread(target=backend.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(backend.server_close)
        self.addCleanup(backend.shutdown)
        response = None
        for _ in range(50):
            try:
                connection = http.client.HTTPConnection("127.0.0.1", 80, timeout=1)
                connection.request("GET", "/stage?test=1", headers={"Host": "192.168.50.1"})
                response = connection.getresponse()
                self.assertEqual(response.status, 200)
                self.assertEqual(response.read(), b"/stage?test=1 192.168.50.1")
                connection.close()
                break
            except OSError:
                time.sleep(0.1)
        self.assertIsNotNone(response, "nginx did not start")

    def test_live_dns(self):
        renderer.render(self.root)
        # DHCP lease allocation needs an AP: test the exact DNS directives alone.
        full = (self.root / "etc/dnsmasq.d/churchpi.conf").read_text().splitlines()
        config = self.root / "dns-runtime.conf"
        config.write_text("\n".join(line for line in full
                                   if line.startswith(("host-record=", "domain-needed",
                                                       "bogus-priv", "no-resolv", "no-hosts"))) + "\n")
        # Model pi-gen's real hosts entry, restoring the container's file afterwards.
        hosts = Path("/etc/hosts")
        original_hosts = hosts.read_text()
        hosts.write_text(original_hosts + "\n127.0.1.1 churchpi\n")
        self.addCleanup(hosts.write_text, original_hosts)
        process = subprocess.Popen(
            ["dnsmasq", "--no-daemon", "--port=1053", f"--conf-file={config}"],
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE
        )
        self.addCleanup(self.stop_process, process)
        query = struct.pack("!6H", 0x1234, 0x0100, 1, 0, 0, 0)
        query += b"\x08churchpi\x00" + struct.pack("!2H", 1, 1)
        response = None
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
            client.settimeout(0.2)
            for _ in range(30):
                client.sendto(query, ("127.0.0.1", 1053))
                try:
                    response, _ = client.recvfrom(2048)
                    break
                except TimeoutError:
                    continue
        self.assertIsNotNone(response, "dnsmasq did not answer")
        transaction, flags, questions, answers, _, _ = struct.unpack("!6H", response[:12])
        self.assertEqual(transaction, 0x1234)
        self.assertEqual(flags & 15, 0)
        self.assertEqual(answers, 1)
        self.assertEqual(response[-4:], socket.inet_aton("192.168.50.1"))

    @staticmethod
    def stop_process(process):
        if process.poll() is None:
            process.terminate()
        try:
            process.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()

    def test_does_not_scan_other_mounts(self):
        (self.root / "proc").mkdir()
        outside = self.root / "proc/untouched.churchpi-template"
        outside.write_text("@UNKNOWN_VARIABLE@")
        renderer.render(self.root)
        self.assertTrue(outside.exists())

    def test_network_range(self):
        output = subprocess.check_output(
            ["bash", "-c", 'source config/settings.env; printf "%s\\n" "$AP_ADDRESS/$AP_PREFIX" "$AP_NETMASK" "$AP_DHCP_START" "$AP_DHCP_END"'],
            cwd=ROOT, text=True
        ).splitlines()
        network = ipaddress.ip_network(output[0], strict=False)
        self.assertEqual(str(network.netmask), output[1])
        self.assertIn(ipaddress.ip_address(output[2]), network)
        self.assertIn(ipaddress.ip_address(output[3]), network)

    def test_python_syntax(self):
        for source in ROOT.rglob("*.py"):
            compile(source.read_text(), str(source), "exec")


if __name__ == "__main__":
    unittest.main(verbosity=2)
