#!/usr/bin/env bash
set -euo pipefail
set -a
source /etc/churchpi/settings.env
source /etc/churchpi/sources.env
set +a
# Qt 5's RandR backend enumerates outputs, not output-less logical monitors.
export QT_XCB_NO_XRANDR=1
mkdir -p "$HOME/.local/state/churchpi"
exec >> "$HOME/.local/state/churchpi/session.log" 2>&1
echo "Starting ChurchPi session at $(date --iso-8601=seconds)"
children=()
cleanup() {
    if ((${#children[@]})); then
        kill "${children[@]}" 2>/dev/null || true
        wait "${children[@]}" 2>/dev/null || true
    fi
}
trap cleanup EXIT
trap 'exit 0' TERM INT
xset s off
xset -dpms || true
python3 /usr/local/lib/churchpi/supervise.py openbox &
children+=("$!")
if ! /usr/local/lib/churchpi/layout.sh; then
    echo "Native layout failed. Exposing the existing desktop for diagnosis."
    python3 /usr/local/lib/churchpi/supervise.py \
        x11vnc -display "$DISPLAY" -forever -shared -nopw -rfbport "$VNC_PORT" &
    children+=("$!")
    wait -n "${children[@]}"
    exit 1
fi
set -a
source "$XDG_RUNTIME_DIR/churchpi/layout.env"
set +a
python3 /usr/local/lib/churchpi/supervise.py \
    x11vnc -display "$DISPLAY" -forever -shared -nopw -rfbport "$VNC_PORT" \
    -clip "${CONTROL_WIDTH}x${CONTROL_HEIGHT}+${CONTROL_X}+${CONTROL_Y}" &
children+=("$!")
if ! python3 /usr/local/lib/churchpi/configure-openlp.py; then
    echo "Qt screen validation failed; VNC remains available for diagnosis."
    wait -n "${children[@]}"
    exit 1
fi
(
    # A crashing or vanishing application must never end the session (that would
    # restart X and return to the login screen): no errexit inside the restart loop.
    set +e
    while true; do
        python3 /usr/local/lib/churchpi/configure-openlp.py ||
            echo "Screen configuration failed; starting OpenLP anyway."
        python3 /usr/local/lib/churchpi/openlp-launch.py &
        app_pid=$!
        trap 'kill "$app_pid" 2>/dev/null || true; exit' TERM INT
        # Match OpenLP's main window by title; presentation windows are not moved.
        for attempt in {1..60}; do
            window="$(wmctrl -lp | awk -v pid="$app_pid" '$3 == pid && /OpenLP/ {print $1; exit}')"
            if [[ -n "$window" ]]; then
                wmctrl -ir "$window" -b remove,maximized_vert,maximized_horz
                wmctrl -ir "$window" -e \
                    "0,$((CONTROL_X + 10)),10,$((CONTROL_WIDTH - 20)),$((CONTROL_HEIGHT - 40))"
                break
            fi
            sleep 1
        done
        wait "$app_pid"
        echo "OpenLP exited with status $? at $(date --iso-8601=seconds); restarting."
        sleep 3
    done
) &
children+=("$!")
wait -n "${children[@]}"
