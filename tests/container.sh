#!/usr/bin/env bash
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
source config/sources.env
test "$(dpkg-query -W -f='${Version}' openlp)" = "$OPENLP_PACKAGE_VERSION"
while IFS= read -r -d '' script; do
    bash -n "$script"
done < <(find scripts stage-churchpi tests -name '*.sh' -print0)
python3 tests/test_config.py
python3 tests/test_portal.py
python3 tests/test_system_image.py
sh -n stage-churchpi/00-install/files/usr/share/initramfs-tools/scripts/churchpi
sh -n stage-churchpi/00-install/files/etc/initramfs-tools/hooks/churchpi
runuser -u churchpi -- python3 tests/test_portal_runtime.py
python3 tests/test_qemu_dtb.py
python3 tests/test_release.py
bash tests/samba.sh
echo "Offline static and configuration checks passed."
native_status=0
bash tests/graphical.sh || native_status=$?
bash tests/openlp-smoke.sh
if ((native_status != 0)); then
    echo "CONFIGURATION_AND_OFFLINE_API=PASSED; NATIVE_DISPLAY=FAILED"
    exit 1
fi
echo "CONTAINER_CHECKS=PASSED"
