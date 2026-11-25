#!/usr/bin/env bash
# Exercise the approved RandR strategy on a dummy Xorg server, not Pi KMS.
set -euo pipefail
mkdir -p /etc/churchpi /usr/local/lib/churchpi /tmp/churchpi-runtime
chmod 700 /tmp/churchpi-runtime
cp config/*.env /etc/churchpi/
cp stage-churchpi/00-install/files/usr/local/lib/churchpi/*.py \
    stage-churchpi/00-install/files/usr/local/lib/churchpi/*.sh /usr/local/lib/churchpi/
chmod +x /usr/local/lib/churchpi/*.sh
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
export DISPLAY=:99 XDG_RUNTIME_DIR=/tmp/churchpi-runtime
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
    echo "DUMMY_XORG_LAYOUT=FAILED (does not establish Pi KMS behavior)"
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
    echo "DUMMY_XORG_QT_MONITORS=PASSED (Pi hardware still unverified)"
else
    echo "DUMMY_XORG_QT_MONITORS=FAILED (native-layout gate remains open)"
    native_status=1
fi
exit "$native_status"
