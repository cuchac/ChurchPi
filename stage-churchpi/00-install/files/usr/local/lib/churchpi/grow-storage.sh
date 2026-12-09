#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C
device="$(cat /run/churchpi/storage-device)"
[[ -b "$device" ]] || { echo "STORAGE is not a block device" >&2; exit 1; }
parent="$(lsblk -dnro PKNAME "$device")"
[[ -n "$parent" && -b "/dev/$parent" ]] || exit 1
if ! result="$(growpart "/dev/$parent" 2 2>&1)"; then
    if [[ "$result" != NOCHANGE:* ]]; then
        echo "$result" >&2
        exit 1
    fi
fi
resize2fs "$device"
