#!/bin/bash -e
# ChurchPi artifact export hook
install -m 644 "${EXPORT_ROOTFS_DIR}/etc/churchpi/packages.tsv" \
    "${DEPLOY_DIR}/churchpi-packages.tsv"
