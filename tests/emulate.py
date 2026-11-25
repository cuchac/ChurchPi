"""Best-effort boot of the actual Pi image; never claims Wi-Fi/HDMI verification."""
import json
import lzma
from pathlib import Path
import shutil
import subprocess
import sys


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
command = [
    "qemu-system-aarch64", "-machine", "raspi3b", "-m", "1G", "-smp", "4",
    "-kernel", str(work / "kernel8.img"),
    "-dtb", str(work / "bcm2710-rpi-3-b.dtb"),
    "-drive", f"file={image},if=sd,format=raw,snapshot=on",
    "-append", "console=ttyAMA0,115200 root=/dev/mmcblk0p2 rootwait rw "
               "systemd.unit=multi-user.target systemd.log_target=console",
    "-display", "none", "-serial", "stdio", "-no-reboot",
]
initrd = work / "initramfs8"
if subprocess.run(["mcopy", "-o", "-i", fat, "::initramfs8", str(initrd)],
                  capture_output=True).returncode == 0:
    command += ["-initrd", str(initrd)]
print("Running:", " ".join(command), flush=True)
log = work / "raspi3b-boot.log"
with log.open("w") as stream:
    try:
        result = subprocess.run(command, stdout=stream, stderr=subprocess.STDOUT, timeout=180)
        print(f"QEMU exited with status {result.returncode}")
    except subprocess.TimeoutExpired:
        print("QEMU stopped after the 180-second verification window")
text = log.read_text(errors="replace")
print(text[-16000:])
booted = "churchpi login:" in text or "Reached target" in text and "Multi-User" in text
print(f"ACTUAL_PI_IMAGE_MULTIUSER_BOOT={'PASSED' if booted else 'NOT_VERIFIED'}")
print("Wi-Fi, native HDMI, VNC positioning and Pi graphics remain unverified.")
sys.exit(0 if booted else 1)
