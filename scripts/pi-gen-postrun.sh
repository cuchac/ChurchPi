#!/bin/bash -e
# ChurchPi artifact export hook
install -m 644 "${EXPORT_ROOTFS_DIR}/etc/churchpi/packages.tsv" \
    "${DEPLOY_DIR}/churchpi-packages.tsv"
if ! command -v mksquashfs >/dev/null || ! command -v python3 >/dev/null; then
    apt-get update
    apt-get install -y --no-install-recommends squashfs-tools python3
fi
shopt -s nullglob
images=("${WORK_DIR}/export-image/"*.img)
metadata=("${DEPLOY_DIR}/"*.os.json)
downloads=("${DEPLOY_DIR}/"*.img.xz)
if ((${#images[@]} != 1 || ${#metadata[@]} != 1 || ${#downloads[@]} != 1)); then
    echo "Expected exactly one completed upstream image and metadata" >&2
    exit 1
fi
bash /pi-gen/churchpi/convert-image.sh "${images[0]}" "${downloads[0]}" "${metadata[0]}" \
    /pi-gen/stage-churchpi/00-install/files/usr/local/lib/churchpi
