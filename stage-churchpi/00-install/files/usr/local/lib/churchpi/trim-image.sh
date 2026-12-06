#!/usr/bin/env bash
# Conservative cleanup: no forced removals or removal of presentation dependencies.
set -euo pipefail
packages=()
for package in build-essential gcc g++ make dpkg-dev pkg-config manpages-dev \
    gdb rpi-connect-lite rpicam-apps rpicam-apps-lite; do
    if [[ "$(dpkg-query -W -f='${db:Status-Status}' "$package" 2>/dev/null || true)" == installed ]]; then
        packages+=("$package")
    fi
done
if ((${#packages[@]})); then
    plan="$(apt-get -s purge "${packages[@]}")"
    # Refuse to remove anything except this explicitly unused list.
    safe=1
    while read -r removed; do
        found=0
        for package in "${packages[@]}"; do
            if [[ "$removed" == "$package" ]]; then found=1; fi
        done
        if ((found == 0)); then
            echo "Skipping optional package cleanup: it would also remove $removed" >&2
            safe=0
        fi
    done < <(awk '/^(Remv|Purg) / {print $2}' <<<"$plan")
    if ((safe)); then
        apt-get purge -y "${packages[@]}"
    fi
fi
apt-get clean
# Limit deletion to generated APT indexes, never application data.
find /var/lib/apt/lists -maxdepth 1 -type f -delete
