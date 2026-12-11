#!/usr/bin/env bash
# Runs inside pi-gen's privileged build container, after upstream export.
set -euo pipefail
raw="$(realpath "$1")"
download="$(realpath "$2")"
metadata="$(realpath "$3")"
library="$(realpath "$4")"
work="$(mktemp -d "$(dirname "$raw")/churchpi-ro.XXXXXX")"
source_loop=
target_loop=
cleanup() {
    for path in target-boot target-storage source-boot source-root; do
        if mountpoint -q "$work/$path"; then umount "$work/$path"; fi
    done
    [[ -z "$target_loop" ]] || losetup -d "$target_loop"
    [[ -z "$source_loop" ]] || losetup -d "$source_loop"
    rm -rf "$work"
}
trap cleanup EXIT
attach() {
    local name="$1" device part major minor free
    shift
    free="$(losetup -f)"
    free="${free%% *}"
    [[ "$free" =~ ^/dev/loop[0-9]+$ ]] || return 1
    if [[ ! -b "$free" ]]; then mknod "$free" b 7 "${free#/dev/loop}"; fi
    device="$(losetup --find --show --partscan "$@")"
    printf -v "$name" '%s' "$device"
    for part in 1 2; do
        if [[ ! -b "${device}p$part" ]]; then
            IFS=: read -r major minor < "/sys/class/block/$(basename "$device")p$part/dev"
            mknod "${device}p$part" b "$major" "$minor"
        fi
    done
}
mkdir -p "$work"/{source-root,source-boot,target-boot,target-storage,payload}
attach source_loop --read-only "$raw"
mount -t ext4 -o ro,noload "${source_loop}p2" "$work/source-root"
mount -t vfat -o ro "${source_loop}p1" "$work/source-boot"
rsync -rt "$work/source-boot/" "$work/payload/"
printf '\n[all]\nauto_initramfs=1\n' >> "$work/payload/config.txt"
mksquashfs "$work/source-root" "$work/payload/SYSTEM.squashfs" \
    -comp xz -b 1M -noappend -processors 2 -wildcards -e 'boot/firmware/*'
# Manifest creation performs the size/format checks before allocating a new image.
PYTHONPATH="$library" python3 - "$work/payload" "$work/update.tar.xz" <<'PY'
from pathlib import Path
import sys
from system_image import pack
pack(Path(sys.argv[1]), Path(sys.argv[2]))
PY
image="$work/image.img"
truncate -s $((8 * 1024 * 1024 + 4 * 1024 * 1024 * 1024 + 512 * 1024 * 1024)) "$image"
sfdisk "$image" <<'EOF'
label: dos
unit: sectors

start=16384, size=8388608, type=c
start=8404992, size=1048576, type=83
EOF
# Preserve a non-zero MBR boot-code byte so older partition tools retain the disk ID.
printf '\xfa\xf4\xeb\xfd' | dd of="$image" conv=notrunc status=none
diskid="$(sfdisk --disk-id "$image")"
PYTHONPATH="$library" python3 - "$work/payload/cmdline.txt" "$diskid" <<'PY'
from pathlib import Path
import sys
path = Path(sys.argv[1])
tokens = path.read_text().split()
tokens = [token for token in tokens if token != "resize" and not token.startswith(
    ("fsck.repair=", "root=", "rootfstype=", "rootflags=", "init=", "boot=", "systemd.run=",
     "systemd.run_success_action=", "systemd.run_failure_action="))]
tokens += [f"root=PARTUUID={sys.argv[2].removeprefix('0x')}-02", "boot=churchpi", "rootwait"]
path.write_text(" ".join(dict.fromkeys(tokens)) + "\n")
PY
attach target_loop "$image"
mkfs.vfat -F 32 -n BOOT "${target_loop}p1"
mkfs.ext4 -q -L STORAGE -O '^64bit' "${target_loop}p2"
mount "${target_loop}p1" "$work/target-boot"
mount "${target_loop}p2" "$work/target-storage"
rsync -rt "$work/payload/" "$work/target-boot/"
python3 - "$work/target-boot" <<'PY'
import os
import sys
stat = os.statvfs(sys.argv[1])
if stat.f_bavail * stat.f_frsize < 1024**3:
    sys.exit("BOOT has less than 1 GiB free")
PY
sync
umount "$work/target-boot" "$work/target-storage"
losetup -d "$target_loop"
target_loop=
raw_sha="$(sha256sum "$image" | cut -d' ' -f1)"
raw_size="$(stat -c %s "$image")"
xz -3 -T2 -c "$image" > "$work/image.img.xz"
mv "$work/image.img.xz" "$download"
mv "$work/update.tar.xz" "$(dirname "$download")/churchpi-update.tar.xz"
python3 - "$metadata" "$download" "$raw_sha" "$raw_size" <<'PY'
import hashlib
import json
from pathlib import Path
import sys
path, download = Path(sys.argv[1]), Path(sys.argv[2])
value = json.loads(path.read_text())
digest = hashlib.file_digest(download.open("rb"), "sha256").hexdigest()
value.update(extract_sha256=sys.argv[3], extract_size=int(sys.argv[4]),
             image_download_sha256=digest, image_download_size=download.stat().st_size,
             churchpi_layout=1, boot_partition_bytes=4 * 1024**3)
with (download.parent / "churchpi-update.tar.xz").open("rb") as stream:
    value["update_download_sha256"] = hashlib.file_digest(stream, "sha256").hexdigest()
path.write_text(json.dumps(value, indent=2) + "\n")
PY
# Upstream's optional bmap describes its conventional image, not our new layout.
rm -f "${download%.img.xz}.bmap"
echo "IMMUTABLE_IMAGE_EXPORT=PASSED"
