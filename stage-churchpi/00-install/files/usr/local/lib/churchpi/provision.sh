#!/usr/bin/env bash
set -euo pipefail
source /etc/churchpi/settings.env
source /etc/churchpi/sources.env
export OPENLP_PORT OPENLP_WEBSOCKET_PORT WEB_REMOTE_VERSION

chmod 755 /usr/local/lib/churchpi/*.sh /usr/local/lib/churchpi/*.py
chmod 755 /etc/initramfs-tools/hooks/churchpi \
    /usr/share/initramfs-tools/scripts/churchpi
install -d /var/lib/churchpi /var/lib/samba /storage
printf '%s\n' '# Root, BOOT and STORAGE are mounted by the ChurchPi initramfs.' > /etc/fstab
for unit in systemd-growfs-root.service rpi-resize.service systemd-machine-id-commit.service \
    rpi-swap.service rpi-resize-swap-file.service var-swap.swap \
    dphys-swapfile.service apt-daily.timer \
    apt-daily-upgrade.timer; do
    systemctl mask "$unit"
done
rm -f /var/swap
systemctl enable churchpi-grow-storage.service
for unit in NetworkManager.service NetworkManager-wait-online.service \
    dhcpcd.service networking.service systemd-resolved.service \
    rpi-connect.service userconfig.service cloud-init-local.service \
    cloud-init-network.service cloud-config.service cloud-final.service; do
    systemctl disable "$unit" 2>/dev/null || true
    systemctl mask "$unit"
done
# ChurchPi network files take precedence over generic vendor definitions.
systemctl unmask hostapd.service systemd-networkd-wait-online.service
systemctl enable systemd-networkd.service hostapd.service dnsmasq.service \
    nginx.service ssh.service lightdm.service churchpi-portal.service smbd.service
systemctl disable nmbd.service 2>/dev/null || true
chmod 440 /etc/sudoers.d/churchpi-wifi
visudo -cf /etc/sudoers.d/churchpi-wifi
python3 /usr/local/lib/churchpi/patch-openlp.py
# Enabling networkd also enables wait-online through its Also= relationship.
# Disable it afterwards so offline DNS startup cannot wait for external connectivity.
systemctl disable systemd-networkd-wait-online.service
systemctl mask systemd-networkd-wait-online.service
systemctl set-default graphical.target
rm -f /etc/nginx/sites-enabled/default
ln -sf /etc/nginx/sites-available/churchpi /etc/nginx/sites-enabled/churchpi

printf '%s:%s\n' "$CHURCHPI_USER" "$CHURCHPI_PASSWORD" | chpasswd
install -d -o "$CHURCHPI_USER" -g "$CHURCHPI_USER" \
    "/home/$CHURCHPI_USER/.config/OpenLP" \
    "/home/$CHURCHPI_USER/.local/share/openlp/remotes"
install -d -o "$CHURCHPI_USER" -g "$CHURCHPI_USER" \
    "/home/$CHURCHPI_USER/media/images" "/home/$CHURCHPI_USER/media/presentations" \
    "/home/$CHURCHPI_USER/media/videos"
tmp="$(mktemp)"
curl --fail --location --retry 3 "$WEB_REMOTE_URL" -o "$tmp"
printf '%s  %s\n' "$WEB_REMOTE_SHA256" "$tmp" | sha256sum --check -
unzip -oq "$tmp" -d "/home/$CHURCHPI_USER/.local/share/openlp/remotes"
rm "$tmp"
chown -R "$CHURCHPI_USER:$CHURCHPI_USER" "/home/$CHURCHPI_USER/.local" \
    "/home/$CHURCHPI_USER/.config"
runuser -u "$CHURCHPI_USER" -- env QT_QPA_PLATFORM=offscreen \
    OPENLP_PORT="$OPENLP_PORT" OPENLP_WEBSOCKET_PORT="$OPENLP_WEBSOCKET_PORT" \
    WEB_REMOTE_VERSION="$WEB_REMOTE_VERSION" \
    python3 /usr/local/lib/churchpi/configure-openlp.py --defaults-only

# Do not distribute shared device identities.
find /etc/ssh -maxdepth 1 -name 'ssh_host_*' -type f -delete
bash /usr/local/lib/churchpi/trim-image.sh
dpkg-query -W -f='${Package}\t${Version}\n' > /etc/churchpi/packages.tsv
nginx -t
dnsmasq --test
testparm -s
# Keep the builder's resolver intact until all network-dependent steps finish.
# pi-gen may subsequently refresh resolv.conf while preparing the export.
# A first-boot unit installs the appliance resolver after the build is complete.
systemctl enable churchpi-resolver.service
