"""Boot the actual immutable Pi image on QEMU's Raspberry Pi 3B."""
import json
import lzma
from pathlib import Path
import re
import selectors
import subprocess
import sys
import time

from qemu_dtb import prepare_dtb


source = Path("/input/image")
work = Path("/output")
image = work / "churchpi-emulation.img"
with source.open("rb") as stream:
    compressed = stream.read(6) == b"\xfd7zXZ\x00"
opener = lzma.open if compressed else open
with opener(source, "rb") as src, image.open("wb") as dst:
    # Seeking over zero blocks avoids storing every unused filesystem block.
    while block := src.read(4 * 1024 * 1024):
        if not block.strip(b"\0"):
            dst.seek(len(block), 1)
        else:
            dst.write(block)
    dst.truncate()
# QEMU's SD card emulation requires a power-of-two image size.
size = image.stat().st_size
with image.open("r+b") as stream:
    stream.truncate(1 << (size - 1).bit_length())
table = json.loads(subprocess.check_output(["sfdisk", "--json", str(image)]))["partitiontable"]
boot = table["partitions"][0]
fat = f"{image}@@{boot['start'] * table.get('sectorsize', 512)}"
for name in ("kernel8.img", "bcm2710-rpi-3-b.dtb"):
    subprocess.run(["mcopy", "-o", "-i", fat, f"::{name}", str(work / name)], check=True)
emulator_dtb = work / "bcm2710-rpi-3-b-qemu.dtb"
prepare_dtb(work / "bcm2710-rpi-3-b.dtb", emulator_dtb)
command = [
    "qemu-system-aarch64", "-machine", "raspi3b", "-m", "1G", "-smp", "4",
    "-kernel", str(work / "kernel8.img"),
    "-dtb", str(emulator_dtb),
    "-drive", f"file={image},if=sd,format=raw,snapshot=on",
    "-append", "earlycon=pl011,mmio32,0x3f201000 console=ttyAMA0,115200 "
                "root=/dev/mmcblk0p2 boot=churchpi rootwait watchdog_disarm=0 "
               "systemd.unit=multi-user.target systemd.log_target=console "
               "systemd.show_status=1",
    "-display", "none", "-serial", "stdio", "-no-reboot",
]
initrd = work / "initramfs8"
if subprocess.run(["mcopy", "-o", "-i", fat, "::initramfs8", str(initrd)],
                  capture_output=True).returncode == 0:
    command += ["-initrd", str(initrd)]
print("Running:", " ".join(command), flush=True)
log = work / "raspi3b-boot.log"
process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT)
# Units that cannot work in the emulator (no Wi-Fi radio, no EEPROM, no real NIC setup).
EMULATOR_ONLY = ("EEPROM", "Network Configuration", "Access point and authentication",
                 "Persistent Storage in systemd-networkd", "hostapd")


def clean(data):
    return re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", data.decode(errors="replace"))


def unexpected_failures(text):
    found = []
    for line in text.splitlines():
        if ("FAILED" in line and "Failed to start" in line) or "Dependency failed for" in line:
            if not any(item in line for item in EMULATOR_ONLY):
                found.append(line.strip())
    return found
selector = selectors.DefaultSelector()
selector.register(process.stdout, selectors.EVENT_READ)
deadline = time.monotonic() + 300
booted = False
reason = "deadline"
collected = bytearray()
try:
    with log.open("wb") as stream:
        while time.monotonic() < deadline:
            for key, _ in selector.select(timeout=1):
                block = key.fileobj.read1(65536)
                if not block:
                    continue
                stream.write(block)
                stream.flush()
                collected.extend(block)
            text = clean(collected)
            if "Kernel panic" in text:
                reason = "kernel panic"
                break
            if "churchpi login:" in text:
                if "ChurchPi: immutable system and persistent storage mounted" not in text:
                    reason = "boot reached without immutable-root confirmation"
                    break
                failures = unexpected_failures(text)
                if failures:
                    reason = "unexpected failed units: " + " | ".join(failures)
                    break
                # Log in on the serial console and check the service that failed before.
                def send(value):
                    process.stdin.write(value.encode() + b"\n")
                    process.stdin.flush()
                def read_until(pattern, seconds):
                    stop = time.monotonic() + seconds
                    while time.monotonic() < stop:
                        for key, _ in selector.select(timeout=1):
                            block = key.fileobj.read1(65536)
                            if block:
                                stream.write(block)
                                stream.flush()
                                collected.extend(block)
                        if re.search(pattern, clean(collected)):
                            return True
                    return False
                time.sleep(3)
                send("churchpi")
                read_until(r"Password:", 30)
                time.sleep(1)
                send("churchpi")
                read_until(r"\$ $", 60)
                send('echo "SSH_STATE=$(systemctl is-active ssh) '
                     'HOSTKEYS=$(ls /etc/ssh/ssh_host_*_key | wc -l)"')
                if not read_until(r"SSH_STATE=active HOSTKEYS=[1-9]", 60):
                    reason = "ssh.service is not active with host keys after boot"
                    break
                booted = True
                reason = "boot milestone reached; ssh active with host keys"
                break
            if process.poll() is not None:
                reason = f"QEMU exited with status {process.returncode}"
                break
finally:
    selector.close()
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
    process.stdout.close()
print(f"QEMU verification stopped: {reason}")
text = log.read_text(errors="replace")
print(text[-16000:])
print(f"ACTUAL_PI_IMAGE_BOOT_MILESTONE={'PASSED' if booted else 'NOT_VERIFIED'}")
print("QEMU Raspberry Pi 3B OS startup check completed.")
sys.exit(0 if booted else 1)
