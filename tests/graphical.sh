#!/usr/bin/env bash
# Exercise the approved RandR strategy on a dummy Xorg server.
set -euo pipefail
mkdir -p /etc/churchpi /usr/local/lib/churchpi /tmp/churchpi-runtime
chmod 700 /tmp/churchpi-runtime
cp config/*.env /etc/churchpi/
cp stage-churchpi/00-install/files/usr/local/lib/churchpi/*.py \
    stage-churchpi/00-install/files/usr/local/lib/churchpi/*.sh /usr/local/lib/churchpi/
chmod +x /usr/local/lib/churchpi/*.sh
cp -r stage-churchpi/00-install/files/usr/local/lib/churchpi/templates /usr/local/lib/churchpi/
cat > /tmp/churchpi-xorg.conf <<'EOF'
Section "Device"
    Identifier "Dummy"
    Driver "dummy"
    VideoRam 256000
EndSection
Section "Monitor"
    Identifier "Monitor"
    HorizSync 5.0-1000.0
    VertRefresh 5.0-200.0
    Modeline "1280x720" 74.50 1280 1344 1472 1664 720 723 728 748
EndSection
Section "Screen"
    Identifier "Screen"
    Device "Dummy"
    Monitor "Monitor"
    DefaultDepth 24
    SubSection "Display"
        Depth 24
        Modes "1280x720"
        Virtual 2560 720
    EndSubSection
EndSection
EOF
Xorg :99 -config /tmp/churchpi-xorg.conf -noreset -nolisten tcp \
    -logfile /tmp/churchpi-xorg.log >/tmp/churchpi-xorg.stderr 2>&1 &
xorg_pid=$!
vnc_pid=
trap '[[ -z "$vnc_pid" ]] || kill "$vnc_pid" 2>/dev/null || true; kill "$xorg_pid" 2>/dev/null || true' EXIT
export DISPLAY=:99 XDG_RUNTIME_DIR=/tmp/churchpi-runtime QT_XCB_NO_XRANDR=1
for attempt in {1..30}; do
    if xrandr --query >/dev/null 2>&1; then
        break
    fi
    sleep 1
done
# Override only the physical-output name for this emulated graphics device.
sed -i 's/^HDMI_OUTPUT=.*/HDMI_OUTPUT=DUMMY0/' /etc/churchpi/settings.env
if ! bash /usr/local/lib/churchpi/layout.sh; then
    cat /tmp/churchpi-xorg.log
    echo "DUMMY_XORG_LAYOUT=FAILED"
    exit 1
fi
set -a
source /etc/churchpi/settings.env
source /etc/churchpi/sources.env
source "$XDG_RUNTIME_DIR/churchpi/layout.env"
set +a
x11vnc -display "$DISPLAY" -forever -shared -nopw -rfbport 5905 \
    -clip "${CONTROL_WIDTH}x${CONTROL_HEIGHT}+${CONTROL_X}+${CONTROL_Y}" \
    >/tmp/churchpi-vnc.log 2>&1 &
vnc_pid=$!
native_status=0
if ! python3 tests/test_vnc.py; then
    echo "DUMMY_XORG_VNC_POINTER=FAILED (native-layout gate remains open)"
    native_status=1
fi
if python3 /usr/local/lib/churchpi/configure-openlp.py; then
    echo "DUMMY_XORG_QT_MONITORS=PASSED"
else
    echo "DUMMY_XORG_QT_MONITORS=FAILED (native-layout gate remains open)"
    native_status=1
fi
# Verify that the scanout detector catches actual panning, not just cursor motion.
xrandr --output DUMMY0 \
    --panning "$((PHYSICAL_WIDTH + CONTROL_WIDTH))x${PHYSICAL_HEIGHT}+0+0"
if python3 tests/test_vnc.py >/tmp/churchpi-negative-control.log 2>&1; then
    echo "UNRESTRICTED_PANNING_NEGATIVE_CONTROL=FAILED (movement was not detected)"
    native_status=1
elif grep -q SCANOUT_MOVED /tmp/churchpi-negative-control.log; then
    echo "UNRESTRICTED_PANNING_NEGATIVE_CONTROL=PASSED"
else
    cat /tmp/churchpi-negative-control.log
    echo "UNRESTRICTED_PANNING_NEGATIVE_CONTROL=FAILED (unexpected test error)"
    native_status=1
fi
# Restore the production layout after the deliberately broken negative control.
bash /usr/local/lib/churchpi/layout.sh
if ! bash tests/native-session.sh; then
    native_status=1
fi
exit "$native_status"
