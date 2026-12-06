#!/usr/bin/env bash
# Run the actual target session on dummy Xorg.
set -euo pipefail
home=/home/churchpi
runtime=/tmp/churchpi-native-runtime
install -d -o churchpi -g churchpi "$home/.local/share/openlp/remotes" "$runtime"
chmod 700 "$runtime"
cp -a /opt/churchpi-web-remote/. "$home/.local/share/openlp/remotes/"
chown -R churchpi:churchpi "$home/.local"
setsid runuser -u churchpi -- env \
    DISPLAY="$DISPLAY" XDG_RUNTIME_DIR="$runtime" \
    QTWEBENGINE_DISABLE_SANDBOX=1 \
    QTWEBENGINE_CHROMIUM_FLAGS="--disable-gpu --disable-dev-shm-usage" \
    /usr/local/lib/churchpi/session.sh >/tmp/churchpi-native-launcher.log 2>&1 &
session_pid=$!
cleanup() {
    kill -- "-$session_pid" 2>/dev/null || true
    wait "$session_pid" 2>/dev/null || true
}
trap cleanup EXIT
ready=0
for attempt in {1..60}; do
    if curl --fail --silent "http://127.0.0.1:$OPENLP_PORT/api/v2/core/system" >/dev/null; then
        ready=1
        break
    fi
    if ! kill -0 "$session_pid" 2>/dev/null; then break; fi
    sleep 1
done
if ((ready == 0)); then
    cat "$home/.local/state/churchpi/session.log" 2>/dev/null || true
    cat "$home/.cache/openlp/openlp.log" 2>/dev/null || true
    echo "NATIVE_OPENLP_SESSION=FAILED (API did not start)"
    exit 1
fi
python3 tests/test_api.py
python3 tests/test_native_windows.py
runuser -u churchpi -- env OPENLP_PORT="$OPENLP_PORT" python3 tests/test_bridge.py
echo "NATIVE_OPENLP_SESSION=PASSED (unprivileged target session on dummy Xorg)"
