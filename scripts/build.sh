#!/usr/bin/env bash
set -euo pipefail
if (($#)); then
    echo "Usage: CONTINUE=1 bash scripts/build.sh (CONTINUE is optional)" >&2
    exit 2
fi
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
source "$ROOT/config/sources.env"
BUILD_CONTAINER="${CHURCHPI_BUILD_CONTAINER:-churchpi-pigen}"
UPSTREAM="$ROOT/.cache/pi-gen"

command -v docker >/dev/null
command -v git >/dev/null
docker info --format '{{.Architecture}}'
if [[ "$ROOT" == *" "* ]]; then
    echo "pi-gen requires a project path without spaces." >&2
    exit 1
fi
mkdir -p "$ROOT/.cache" "$ROOT/deploy"
for stage in stage0 stage1 stage2; do
    marker="$UPSTREAM/$stage/SKIP"
    if [[ -f "$marker" ]] && grep -qx '# ChurchPi generated resume marker' "$marker"; then
        rm "$marker"
    fi
done
if [[ ! -d "$UPSTREAM/.git" ]]; then
    git clone --branch arm64 --single-branch "$PI_GEN_URL" "$UPSTREAM"
fi
if [[ "$(git -C "$UPSTREAM" rev-parse HEAD)" != "$PI_GEN_REVISION" ]]; then
    if [[ -n "$(git -C "$UPSTREAM" status --porcelain)" ]]; then
        echo "Upstream checkout has local changes; refusing to change its revision." >&2
        exit 1
    fi
    git -C "$UPSTREAM" fetch origin "$PI_GEN_REVISION"
    git -C "$UPSTREAM" checkout --detach "$PI_GEN_REVISION"
fi
if [[ "${CONTINUE:-0}" == 1 ]]; then
    if [[ "$(docker inspect -f '{{.State.Running}}' "$BUILD_CONTAINER")" != false ]]; then
        echo "Refusing to resume a running build." >&2
        exit 1
    fi
    current_inputs="$(cat "$ROOT/config/pi-gen" "$ROOT/config/settings.env" "$ROOT/config/sources.env" | sha256sum)"
    previous_inputs="$(cat "$UPSTREAM/churchpi/pi-gen" "$UPSTREAM/churchpi/settings.env" "$UPSTREAM/churchpi/sources.env" | sha256sum)"
    if [[ "$current_inputs" != "$previous_inputs" ]]; then
        echo "Build inputs changed. A fresh build is required; refusing to reuse base stages." >&2
        exit 1
    fi
    # Reuse only fully completed base stages. Never skip the ChurchPi stage.
    completed="$(docker run --rm --volumes-from "$BUILD_CONTAINER" --entrypoint bash pi-gen -ec '
        for stage in stage0 stage1 stage2; do
            if [ -d "/pi-gen/work/churchpi/$stage/rootfs" ] &&
               grep -Eq " End /pi-gen/${stage}$" /pi-gen/work/churchpi/build.log; then
                echo "$stage"
            fi
        done
    ')"
    while IFS= read -r stage; do
        [[ -z "$stage" ]] && continue
        if [[ -e "$UPSTREAM/$stage/SKIP" ]]; then
            echo "Preserving existing $stage/SKIP"
        else
            printf '%s\n' '# ChurchPi generated resume marker' > "$UPSTREAM/$stage/SKIP"
        fi
    done <<< "$completed"
fi
mkdir -p "$UPSTREAM/churchpi" "$UPSTREAM/stage-churchpi"
cp "$ROOT/config/"*.env "$UPSTREAM/churchpi/"
install -m 755 "$ROOT/scripts/convert-image.sh" "$UPSTREAM/churchpi/convert-image.sh"
cp -a "$ROOT/stage-churchpi/." "$UPSTREAM/stage-churchpi/"
chmod +x "$UPSTREAM/stage-churchpi/prerun.sh" \
    "$UPSTREAM/stage-churchpi/00-install/"*-run.sh
# Export only the customized image, not the intermediate Lite image.
touch "$UPSTREAM/stage2/SKIP_IMAGES"
# Upstream installs cloud-init packages even with ENABLE_CLOUD_INIT=0.
touch "$UPSTREAM/stage2/04-cloud-init/SKIP"
# build-docker.sh sources this on the host too, so use a host-readable wrapper.
cat > "$UPSTREAM/config" <<'EOF'
IMG_NAME=churchpi
if [ -d /pi-gen/churchpi ]; then
    source /pi-gen/churchpi/pi-gen
fi
EOF
cp "$ROOT/config/pi-gen" "$UPSTREAM/churchpi/pi-gen"
if [[ -e "$UPSTREAM/postrun.sh" ]] && \
    ! grep -q '^# ChurchPi artifact export hook$' "$UPSTREAM/postrun.sh"; then
    echo "Refusing to overwrite an unfamiliar upstream postrun.sh" >&2
    exit 1
fi
install -m 755 "$ROOT/scripts/pi-gen-postrun.sh" "$UPSTREAM/postrun.sh"
export CONTAINER_NAME="$BUILD_CONTAINER"
export PRESERVE_CONTAINER=1
export GIT_HASH="$PI_GEN_REVISION"
# Keep runtime code in the current project rather than a stale image layer on resume.
export PIGEN_DOCKER_OPTS="${PIGEN_DOCKER_OPTS:-} --volume $UPSTREAM/stage-churchpi:/pi-gen/stage-churchpi:ro --volume $UPSTREAM/churchpi:/pi-gen/churchpi:ro"
echo "Building with privileged Docker containers; no host packages will be installed."
(
    cd "$UPSTREAM"
    bash ./build-docker.sh -c "$UPSTREAM/config"
)
cp -a "$UPSTREAM/deploy/." "$ROOT/deploy/"
(
    cd "$ROOT/deploy"
    sha256sum ./*.img.xz > SHA256SUMS
    sha256sum churchpi-update.tar.xz >> SHA256SUMS
)
cp "$ROOT/config/sources.env" "$ROOT/deploy/sources.env"
echo "Artifacts: $ROOT/deploy"
