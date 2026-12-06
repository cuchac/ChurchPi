#!/usr/bin/env bash
# Read-only device diagnostics, callable over SSH.
set -u
source /etc/churchpi/settings.env
echo "ChurchPi device diagnostics"
cat /proc/device-tree/model 2>/dev/null || true
echo
uname -a
ip -brief address
systemctl --no-pager --full status hostapd dnsmasq nginx churchpi-portal smbd \
    ssh lightdm systemd-networkd
echo "Recent graphical session log:"
tail -n 80 "$HOME/.local/state/churchpi/session.log" 2>/dev/null || true
echo "For native monitor details, run xrandr --listmonitors inside the desktop session."
