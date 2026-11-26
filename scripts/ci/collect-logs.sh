#!/usr/bin/env bash
set -uo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"
mkdir -p ci-logs
docker logs --timestamps churchpi-pigen > ci-logs/container.log 2>&1 || true
docker ps -a --filter name=churchpi-pigen > ci-logs/containers.txt 2>&1 || true
docker system df > ci-logs/docker-space.txt 2>&1 || true
df -h > ci-logs/disk-space.txt
if [[ -f .cache/emulation/raspi3b-boot.log ]]; then
    cp .cache/emulation/raspi3b-boot.log ci-logs/serial-boot.log
fi
if [[ -f .cache/pi-gen/deploy/build.log ]]; then
    cp .cache/pi-gen/deploy/build.log ci-logs/pi-gen.log
fi
# Preserve partial build logs even when upstream failed before copying deploy/.
docker run --rm --pull never --network none --volumes-from churchpi-pigen --entrypoint cat \
    pi-gen /pi-gen/work/churchpi/build.log > ci-logs/pi-gen-work.log 2>&1 || true
exit 0
