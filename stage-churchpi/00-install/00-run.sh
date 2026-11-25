#!/bin/bash -e
source /pi-gen/churchpi/sources.env
on_chroot <<EOF
apt-get -o Acquire::Retries=3 install --no-install-recommends -y "openlp=${OPENLP_PACKAGE_VERSION}"
EOF
