#!/usr/bin/env bash
# Actual guest read/write on an isolated container-only Samba instance.
set -euo pipefail
root="$(mktemp -d)"
chmod 755 "$root"
smb_pid=
cleanup() {
    [[ -z "$smb_pid" ]] || kill "$smb_pid" 2>/dev/null || true
}
trap cleanup EXIT
mkdir -p "$root/etc/churchpi"
cp config/settings.env "$root/etc/churchpi/"
cp -r stage-churchpi/00-install/files/etc/samba "$root/etc/"
python3 stage-churchpi/00-install/files/usr/local/lib/churchpi/render.py "$root"
install -d -o churchpi -g churchpi /home/churchpi/media
install -d /run/samba
cat >> "$root/etc/samba/smb.conf" <<EOF

[global]
    pid directory = $root
    lock directory = $root
    state directory = $root
    cache directory = $root
    log file = $root/samba.log
EOF
testparm -s "$root/etc/samba/smb.conf"
setsid smbd --foreground --no-process-group --debuglevel=1 \
    --configfile="$root/etc/samba/smb.conf" &
smb_pid=$!
printf 'ChurchPi SMB guest test\n' > "$root/input.txt"
ready=0
for attempt in {1..30}; do
    if smbclient //127.0.0.1/media -U 'guest%' \
        --option="client min protocol=SMB2" \
        -c "put $root/input.txt churchpi-test.txt; get churchpi-test.txt $root/output.txt; del churchpi-test.txt"; then
        ready=1
        break
    fi
    if ! kill -0 "$smb_pid" 2>/dev/null; then
        cat "$root"/samba.log* 2>/dev/null || true
        exit 1
    fi
    sleep 0.1
done
if ((ready == 0)); then
    cat "$root"/samba.log* 2>/dev/null || true
    exit 1
fi
cmp "$root/input.txt" "$root/output.txt"
echo "SMB_GUEST_READ_WRITE=PASSED (Linux client; Windows policy needs hardware checks)"
