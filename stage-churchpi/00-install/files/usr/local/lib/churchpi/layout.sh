#!/usr/bin/env bash
set -euo pipefail
source /etc/churchpi/settings.env
if [[ -z "$HDMI_OUTPUT" ]]; then
    HDMI_OUTPUT="$(xrandr --query | awk '/^HDMI[^ ]* connected/ {print $1; exit}')"
fi
if [[ -z "$HDMI_OUTPUT" ]]; then
    echo "No connected HDMI output. Native display layout cannot be configured." >&2
    exit 1
fi
# Replace only our logical monitors; RandR rejects duplicate monitor definitions.
xrandr --delmonitor ChurchPi-Control 2>/dev/null || true
xrandr --delmonitor ChurchPi-HDMI 2>/dev/null || true
xrandr --output "$HDMI_OUTPUT" --auto --pos 0x0 --primary
mode="$(xrandr --query | awk -v output="$HDMI_OUTPUT" '
    $1 == output {found=1; next}
    found && /^[^ ]/ {exit}
    found && /\*/ {print $1; exit}
')"
width="${mode%x*}"
height="${mode#*x}"
[[ "$width" =~ ^[0-9]+$ && "$height" =~ ^[0-9]+$ ]]
total_width=$((width + CONTROL_WIDTH))
total_height=$((height > CONTROL_HEIGHT ? height : CONTROL_HEIGHT))
xrandr --fb "${total_width}x${total_height}" \
    --output "$HDMI_OUTPUT" --pos 0x0 --panning 0x0
xrandr --setmonitor ChurchPi-HDMI "${width}/0x${height}/0+0+0" "$HDMI_OUTPUT"
xrandr --setmonitor ChurchPi-Control \
    "${CONTROL_WIDTH}/0x${CONTROL_HEIGHT}/0+${width}+0" none
# Permit input on the off-screen control region without following it on HDMI.
# Tracking is deliberately limited to the physical scanout, with zero borders.
xrandr --output "$HDMI_OUTPUT" --pos 0x0 \
    --panning "${total_width}x${total_height}+0+0/${width}x${height}+0+0/0/0/0/0"
mkdir -p "${XDG_RUNTIME_DIR:?}/churchpi"
printf '%s\n' \
    "PHYSICAL_WIDTH=$width" "PHYSICAL_HEIGHT=$height" \
    "CONTROL_X=$width" "CONTROL_Y=0" \
    "CONTROL_WIDTH=$CONTROL_WIDTH" "CONTROL_HEIGHT=$CONTROL_HEIGHT" \
    > "$XDG_RUNTIME_DIR/churchpi/layout.env"
xrandr --listmonitors
