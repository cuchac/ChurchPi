#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ $# != 1 || ! -f "$1" ]]; then
    echo "Usage: bash scripts/emulate.sh path/to/churchpi.img[.xz]" >&2
    exit 2
fi
image="$(realpath "$1")"
mkdir -p "$ROOT/.cache/emulation"
docker build -f "$ROOT/docker/validation.Dockerfile" -t churchpi-validation "$ROOT"
docker run --rm --network none \
    -v "$image:/input/image:ro" \
    -v "$ROOT/.cache/emulation:/output" \
    churchpi-validation python3 tests/emulate.py
