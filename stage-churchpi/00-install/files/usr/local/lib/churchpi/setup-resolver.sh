#!/usr/bin/env bash
set -euo pipefail
# Public DNS is only for optional maintenance on Ethernet. Local AP DNS works offline.
# Replace the symlink itself, not its potentially missing target.
tmp="$(mktemp /etc/resolv.conf.churchpi.XXXXXX)"
printf 'nameserver 1.1.1.1\nnameserver 9.9.9.9\n' > "$tmp"
chmod 644 "$tmp"
mv -f "$tmp" /etc/resolv.conf
mkdir -p /var/lib/churchpi
touch /var/lib/churchpi/resolver-configured
