#!/bin/bash -e
install -d "${ROOTFS_DIR}/etc/churchpi" "${ROOTFS_DIR}/usr/local/lib/churchpi"
install -m 644 /pi-gen/churchpi/settings.env "${ROOTFS_DIR}/etc/churchpi/settings.env"
install -m 644 /pi-gen/churchpi/sources.env "${ROOTFS_DIR}/etc/churchpi/sources.env"
# Do not preserve host UID/GID or make system directories user-owned.
cp -r --no-preserve=ownership files/. "${ROOTFS_DIR}/"
on_chroot <<'EOF'
set -eu
python3 /usr/local/lib/churchpi/render.py /
bash /usr/local/lib/churchpi/provision.sh
python3 /usr/local/lib/churchpi/verify-rootfs.py
EOF
