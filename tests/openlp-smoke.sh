#!/usr/bin/env bash
# Application/API smoke test only, not the deployed native monitor arrangement.
set -euo pipefail
set -a
source config/settings.env
source config/sources.env
set +a
home=/home/churchpi
install -d -o churchpi -g churchpi "$home/.local/share/openlp/remotes" /tmp/churchpi-smoke-runtime
chmod 700 /tmp/churchpi-smoke-runtime
cp -a /opt/churchpi-web-remote/. "$home/.local/share/openlp/remotes/"
chown -R churchpi:churchpi "$home/.local"
runuser -u churchpi -- env QT_QPA_PLATFORM=offscreen \
    OPENLP_PORT="$OPENLP_PORT" OPENLP_WEBSOCKET_PORT="$OPENLP_WEBSOCKET_PORT" \
    WEB_REMOTE_VERSION="$WEB_REMOTE_VERSION" \
    python3 /usr/local/lib/churchpi/configure-openlp.py --defaults-only
Xvfb :98 -screen 0 1280x720x24 -nolisten tcp >/tmp/churchpi-smoke-xvfb.log 2>&1 &
xvfb_pid=$!
app_pid=
cleanup() {
    [[ -z "$app_pid" ]] || kill "$app_pid" 2>/dev/null || true
    kill "$xvfb_pid" 2>/dev/null || true
}
trap cleanup EXIT
export DISPLAY=:98
for attempt in {1..30}; do
    if xrandr --query >/dev/null 2>&1; then break; fi
    sleep 1
done
# Sandbox overrides are for this unprivileged-container test only, never the image.
runuser -u churchpi -- env DISPLAY=:98 XDG_RUNTIME_DIR=/tmp/churchpi-smoke-runtime \
    QTWEBENGINE_DISABLE_SANDBOX=1 QTWEBENGINE_CHROMIUM_FLAGS="--disable-gpu --disable-dev-shm-usage" \
    python3 /usr/local/lib/churchpi/openlp-launch.py \
    --no-error-form --log-level debug >/tmp/churchpi-smoke.log 2>&1 &
app_pid=$!
for attempt in {1..90}; do
    if curl --fail --silent "http://127.0.0.1:$OPENLP_PORT/api/v2/core/system" \
        -o /tmp/churchpi-api.json; then
        break
    fi
    sleep 1
done
if [[ ! -s /tmp/churchpi-api.json ]]; then
    cat /tmp/churchpi-smoke.log
    cat "$home/.cache/openlp/openlp.log" 2>/dev/null || true
    echo "OPENLP_OFFLINE_SMOKE=FAILED"
    exit 1
fi
python3 tests/test_api.py
echo "OPENLP_OFFLINE_SMOKE=PASSED (application/API)"
