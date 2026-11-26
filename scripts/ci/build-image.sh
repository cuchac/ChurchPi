#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"
mkdir -p ci-logs
if bash scripts/build.sh 2>&1 | tee ci-logs/build.log; then
    exit 0
else
    status=${PIPESTATUS[0]}
fi
# Some container/udev combinations lose a loop-device node during provisioning.
# A fresh container can export the already built filesystem without rebuilding it.
if grep -Eq 'mknod: invalid minor device number.*loop[0-9]+ \(lost\)' ci-logs/build.log; then
    echo "Retrying the lost-loop-device export in a fresh container."
    CONTINUE=1 bash scripts/build.sh 2>&1 | tee -a ci-logs/build.log
else
    exit "$status"
fi
