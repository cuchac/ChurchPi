#!/usr/bin/env bash
set -euo pipefail
if [[ "${GITHUB_ACTIONS:-}" != true || "${RUNNER_ENVIRONMENT:-}" != github-hosted ||
      "${RUNNER_OS:-}" != Linux ]]; then
    echo "Runner preparation is restricted to GitHub-hosted Linux runners." >&2
    exit 1
fi
required=$((40 * 1024 * 1024 * 1024))
free_bytes() {
    df --output=avail -B1 "$GITHUB_WORKSPACE" | tail -n 1 | tr -d ' '
}
# Fixed SDK allowlist only. Never clean project files, Docker or runner internals.
for sdk in /usr/local/lib/android /usr/share/dotnet /opt/ghc \
    /opt/hostedtoolcache/CodeQL /usr/share/swift; do
    if (( $(free_bytes) >= required )); then break; fi
    if [[ -d "$sdk" ]]; then
        echo "Removing unused hosted-runner SDK: $sdk"
        sudo rm -rf -- "$sdk"
    fi
done
if (( $(free_bytes) < required )); then
    echo "At least 40 GiB free disk space is required for build and boot validation." >&2
    df -h "$GITHUB_WORKSPACE"
    exit 1
fi
if [[ ! -c /dev/loop-control ]]; then
    sudo modprobe loop
fi
test -c /dev/loop-control
docker info --format '{{.Architecture}}'
df -h "$GITHUB_WORKSPACE"
