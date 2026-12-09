#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
docker build -f "$ROOT/docker/validation.Dockerfile" -t churchpi-validation "$ROOT"
docker run --rm --network none churchpi-validation
docker run --rm --privileged --network none churchpi-validation bash tests/immutable.sh
