#!/usr/bin/env bash
# Privileged, isolated filesystem test: synthetic system, real 4 GiB BOOT layout.
set -euo pipefail
work="$(mktemp -d)"
# Hosted runners may not expose loop nodes created after container start; mount -o loop
# (used by the initramfs script) and losetup need them. Create any that are missing.
[[ -e /dev/loop-control ]] || mknod /dev/loop-control c 10 237
for n in $(seq 0 31); do [[ -b /dev/loop$n ]] || mknod /dev/loop$n b 7 "$n"; done
loop=
source_loop=
cleanup_mounts() {
    if mountpoint -q "$work/root"; then umount -R "$work/root"; fi
    for path in lower volatile boot storage; do
        if mountpoint -q "/run/churchpi/$path"; then umount "/run/churchpi/$path"; fi
    done
}
cleanup() {
    cleanup_mounts
    for path in source-root source-boot; do
        if mountpoint -q "$work/$path"; then umount "$work/$path"; fi
    done
    [[ -z "$source_loop" ]] || losetup -d "$source_loop"
    [[ -z "$loop" ]] || losetup -d "$loop"
    rm -rf "$work"
}
diagnose() {
    echo "IMMUTABLE_TEST_FAILED at line $1 (exit $2)" >&2
    uname -r >&2; losetup -a >&2 || true; grep -E 'squashfs|overlay|ext4|vfat' /proc/filesystems >&2 || true
    dmesg 2>/dev/null | tail -15 >&2 || true
}
trap 'diagnose "$LINENO" "$?"' ERR
trap cleanup EXIT
attach() {
    local name="$1" file="$2" device part major minor free
    free="$(losetup -f)"
    free="${free%% *}"
    [[ "$free" =~ ^/dev/loop[0-9]+$ ]] || return 1
    if [[ ! -b "$free" ]]; then mknod "$free" b 7 "${free#/dev/loop}"; fi
    device="$(losetup --find --show --partscan "$file")"
    printf -v "$name" '%s' "$device"
    for part in 1 2; do
        if [[ ! -b "${device}p$part" ]]; then
            IFS=: read -r major minor < "/sys/class/block/$(basename "$device")p$part/dev"
            mknod "${device}p$part" b "$major" "$minor"
        fi
    done
}
seed="$work/seed"
mkdir -p "$seed"/{etc/ssh,boot/firmware,home/churchpi,run,storage,var/lib/churchpi,var/lib/samba,var/log}
mkdir -p "$seed/etc/churchpi" "$seed/home/churchpi/.local/share/openlp/remotes"
cp config/settings.env "$seed/etc/churchpi/settings.env"
printf 'remote-one\n' > "$seed/home/churchpi/.local/share/openlp/remotes/version"
printf 'uninitialized\n' > "$seed/etc/machine-id"
printf 'version-one\n' > "$seed/etc/system-version"
printf 'factory media\n' > "$seed/home/churchpi/media.txt"
cp config/settings.env "$work/settings.env"
for name in kernel8.img initramfs8 bcm2710-rpi-3-b.dtb; do
    printf 'synthetic boot fixture\n' > "$seed/boot/firmware/$name"
done
printf '[all]\nauto_initramfs=1\n' > "$seed/boot/firmware/config.txt"
printf 'console=serial0,115200 root=PARTUUID=old-02 init=/old/firstboot\n' \
    > "$seed/boot/firmware/cmdline.txt"
raw="$work/conventional.img"
truncate -s 136M "$raw"
sfdisk "$raw" <<'EOF'
label: dos
unit: sectors

start=16384,size=131072,type=c
start=147456,size=131072,type=83
EOF
attach source_loop "$raw"
mkfs.vfat -F 32 "${source_loop}p1"
mkfs.ext4 -q -d "$seed" "${source_loop}p2"
mkdir -p "$work/source-boot" "$work/root"
mount "${source_loop}p1" "$work/source-boot"
cp -r "$seed/boot/firmware/." "$work/source-boot/"
umount "$work/source-boot"
losetup -d "$source_loop"
source_loop=
printf '{}\n' > "$work/fixture.os.json"
touch "$work/image_fixture.img.xz"
library=/project/stage-churchpi/00-install/files/usr/local/lib/churchpi
export PYTHONPATH="$library"
bash scripts/convert-image.sh "$raw" "$work/image_fixture.img.xz" "$work/fixture.os.json" "$library"
xz -dc "$work/image_fixture.img.xz" | dd of="$work/immutable.img" conv=sparse bs=1M status=none
# Model a larger physical card to exercise online expansion of the final partition.
truncate -s +256M "$work/immutable.img"
attach loop "$work/immutable.img"
test "$(blockdev --getsize64 "${loop}p1")" = 4294967296
ROOT="PARTUUID=$(blkid -s PARTUUID -o value "${loop}p2")"
rootmnt="$work/root"
export ROOT rootmnt
panic() { echo "$*" >&2; exit 1; }
# shellcheck source=/dev/null
source stage-churchpi/00-install/files/usr/share/initramfs-tools/scripts/churchpi
mountroot
test "$(findmnt -nro FSTYPE --mountpoint "$rootmnt")" = overlay
findmnt -nro OPTIONS --mountpoint "$rootmnt/boot/firmware" | grep -qw ro
test "$(cat "$rootmnt/etc/system-version")" = version-one
printf 'user data\n' > "$rootmnt/home/churchpi/persistent.txt"
printf 'volatile change\n' > "$rootmnt/etc/transient"
identity="$(cat "$rootmnt/etc/machine-id")"
size_before="$(blockdev --getsize64 "${loop}p2")"
bash "$library/grow-storage.sh"
test "$(blockdev --getsize64 "${loop}p2")" -gt "$size_before"
cleanup_mounts
mountroot
test -f "$rootmnt/home/churchpi/persistent.txt"
test ! -e "$rootmnt/etc/transient"
test "$(cat "$rootmnt/etc/machine-id")" = "$identity"

# Stage version two while version one is running; live files must remain unchanged.
mkdir -p "$work/new-boot"
cp -r "$seed/boot/firmware/." "$work/new-boot/"
printf 'version-two\n' > "$seed/etc/system-version"
printf 'remote-two\n' > "$seed/home/churchpi/.local/share/openlp/remotes/version"
mksquashfs "$seed" "$work/new-boot/SYSTEM.squashfs" -noappend -processors 1 \
    -comp xz -wildcards -e 'boot/firmware/*' >/dev/null
python3 - "$work" "$rootmnt" <<'PY'
import importlib.util
from pathlib import Path
import sys
from system_image import pack
spec = importlib.util.spec_from_file_location("updater",
    "/project/stage-churchpi/00-install/files/usr/local/lib/churchpi/update-system.py")
updater = importlib.util.module_from_spec(spec)
spec.loader.exec_module(updater)
work, root = map(Path, sys.argv[1:])
pack(work / "new-boot", work / "new-update.tar.xz")
updater.stage_update(work / "new-update.tar.xz", root / "storage", root / "boot/firmware")
assert (root / "etc/system-version").read_text().strip() == "version-one"
PY
cmdline="$(cat "$rootmnt/boot/firmware/cmdline.txt")"
cleanup_mounts
mkdir -p /run/churchpi/{boot,storage}
mount -o ro "${loop}p1" /run/churchpi/boot
mount "${loop}p2" /run/churchpi/storage
if (
    reboot() { exit 99; }
    base=/run/churchpi
    churchpi_update
); then
    echo "Update failed to request reboot" >&2
    exit 1
else
    test "$?" = 99
fi
cleanup_mounts
mountroot
test "$(cat "$rootmnt/etc/system-version")" = version-two
test "$(cat "$rootmnt/home/churchpi/.local/share/openlp/remotes/version")" = remote-two
test -f "$rootmnt/home/churchpi/persistent.txt"
test "$(cat "$rootmnt/etc/machine-id")" = "$identity"
test "$(cat "$rootmnt/boot/firmware/cmdline.txt")" = "$cmdline"
test ! -e "$rootmnt/storage/.churchpi-update/pending"
findmnt -nro OPTIONS --mountpoint "$rootmnt/boot/firmware" | grep -qw ro
echo "IMMUTABLE_LAYOUT_PERSISTENCE_GROWTH_AND_UPDATE=PASSED"
