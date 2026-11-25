#!/usr/bin/env bash
# Diagnostic experiment only: not installed or enabled in the target image.
# Check whether Xinerama enumeration and constrained panning can make the
# approved single-Xorg/native-HDMI architecture work without a new driver.
set -euo pipefail
mkdir -p /etc/churchpi /usr/local/lib/churchpi /tmp/churchpi-experiment-runtime
chmod 700 /tmp/churchpi-experiment-runtime
cp config/*.env /etc/churchpi/
cp stage-churchpi/00-install/files/usr/local/lib/churchpi/*.py \
    stage-churchpi/00-install/files/usr/local/lib/churchpi/*.sh /usr/local/lib/churchpi/
chmod +x /usr/local/lib/churchpi/*.sh
python3 - <<'PY'
from pathlib import Path
source = Path("tests/graphical.sh").read_text()
Path("/tmp/churchpi-experiment-xorg.conf").write_text(
    source.split("<<'EOF'\n", 1)[1].split("\nEOF", 1)[0] + "\n"
)
PY
Xorg :97 -config /tmp/churchpi-experiment-xorg.conf -noreset -nolisten tcp \
    -logfile /tmp/churchpi-experiment-xorg.log >/tmp/churchpi-experiment-xorg.stderr 2>&1 &
xorg_pid=$!
vnc_pid=
trap '[[ -z "$vnc_pid" ]] || kill "$vnc_pid" 2>/dev/null || true; kill "$xorg_pid" 2>/dev/null || true' EXIT
export DISPLAY=:97 XDG_RUNTIME_DIR=/tmp/churchpi-experiment-runtime
for attempt in {1..30}; do
    if xrandr --query >/dev/null 2>&1; then break; fi
    sleep 1
done
sed -i 's/^HDMI_OUTPUT=.*/HDMI_OUTPUT=DUMMY0/' /etc/churchpi/settings.env
bash /usr/local/lib/churchpi/layout.sh
set -a
source /etc/churchpi/settings.env
source /etc/churchpi/sources.env
source "$XDG_RUNTIME_DIR/churchpi/layout.env"
set +a
echo "Experiment: Qt using Xinerama instead of RandR output enumeration"
QT_XCB_NO_XRANDR=1 python3 /usr/local/lib/churchpi/configure-openlp.py || true
echo "Experiment: permit a wide cursor area but restrict viewport tracking"
xrandr --output DUMMY0 \
    --panning "$((PHYSICAL_WIDTH + CONTROL_WIDTH))x${PHYSICAL_HEIGHT}+0+0/${PHYSICAL_WIDTH}x${PHYSICAL_HEIGHT}+0+0/0/0/0/0"
x11vnc -display "$DISPLAY" -forever -shared -nopw -rfbport 5905 \
    -clip "${CONTROL_WIDTH}x${CONTROL_HEIGHT}+${CONTROL_X}+${CONTROL_Y}" \
    >/tmp/churchpi-experiment-vnc.log 2>&1 &
vnc_pid=$!
python3 tests/test_vnc.py || true
QT_XCB_NO_XRANDR=1 python3 /usr/local/lib/churchpi/configure-openlp.py || true
xrandr --listmonitors
echo "EXPERIMENT_ONLY: this configuration is not deployed."
