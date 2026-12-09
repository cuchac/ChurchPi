FROM debian:trixie-slim
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 python3-pyqt5 python3-pyqt5.qtwebengine openlp \
    nginx dnsmasq hostapd openssh-server shellcheck curl ca-certificates unzip \
    xserver-xorg-core xserver-xorg-video-dummy x11-xserver-utils x11vnc \
    openbox wmctrl dbus-x11 xauth xvfb samba smbclient sudo libreoffice-impress \
    qemu-system-arm qemu-utils e2fsprogs fdisk dosfstools squashfs-tools \
    initramfs-tools busybox cloud-guest-utils rsync xz-utils \
    && rm -rf /var/lib/apt/lists/*
RUN apt-get update && apt-get install -y --no-install-recommends mtools \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /project
COPY config/sources.env /tmp/churchpi-sources.env
RUN . /tmp/churchpi-sources.env && \
    curl --fail --location --retry 3 "$WEB_REMOTE_URL" -o /tmp/remote.zip && \
    echo "$WEB_REMOTE_SHA256  /tmp/remote.zip" | sha256sum --check - && \
    unzip -q /tmp/remote.zip -d /opt/churchpi-web-remote && \
    rm /tmp/remote.zip && useradd --create-home --uid 1000 churchpi
COPY . /project
RUN python3 stage-churchpi/00-install/files/usr/local/lib/churchpi/patch-openlp.py
CMD ["bash", "tests/container.sh"]
