# ChurchPi — Implementation Specification

## 1. Source layout and configuration

| Path | Responsibility |
| --- | --- |
| `config/settings.env` | Shared image and runtime parameters |
| `config/sources.env` | Upstream revision, package version, Web Remote URL and SHA-256 |
| `config/pi-gen` | Raspberry Pi OS image configuration |
| `scripts/build.sh` | Upstream checkout, Docker build, resume handling and artifact export |
| `scripts/pi-gen-postrun.sh` | Package manifest export |
| `stage-churchpi/` | Custom pi-gen installation stage and target filesystem overlay |
| `docker/validation.Dockerfile` | Containerized validation and emulator dependencies |
| `scripts/test.sh` | Container validation entry point |
| `scripts/emulate.sh` | Actual-image QEMU boot test entry point |
| `tests/` | Configuration, application, display, emulator and hardware checks |

Project-owned sources are tracked in Git. Third-party sources, packages and
container images are fetched rather than vendored. `.cache/`, `deploy/`, logs,
downloaded Debian packages and generated disk images are excluded from Git.

Configuration files are shell fragments. Runtime copies are installed under
`/etc/churchpi/`. Files ending in `.churchpi-template` beneath the target `/etc`
are rendered using `@VARIABLE@` substitutions. Unknown variables cause a build
failure; rendering does not traverse pseudo-filesystems or unrelated mounts.

## 2. Image construction

### Platform

- Generator: `RPi-Distro/pi-gen`, ARM64 branch, pinned by `PI_GEN_REVISION`.
- Distribution: Raspberry Pi OS based on Debian Trixie, ARM64.
- Target hardware: Raspberry Pi 3 and newer with supported Wi-Fi hardware.
  ARM32-only models require a separate image.
- Build host: Linux x86_64 with Docker, Git, Bash and standard shell utilities.
- Dependencies execute inside Docker containers. Privileged containers use
  QEMU/binfmt for ARM64 execution and loop devices for disk-image construction.
  Binfmt registration affects the host kernel; container isolation is not complete.

### Build sequence

1. Fetch pi-gen into `.cache/pi-gen` and select the pinned revision.
2. Copy shared configuration and the custom stage into the build context.
3. Build stages `stage0`, `stage1`, `stage2`, then `stage-churchpi`.
4. Skip intermediate Lite-image export and the upstream cloud-init stage.
5. Install the pinned OpenLP package and supporting system packages.
6. Copy the filesystem overlay without preserving host UID/GID ownership.
7. Render templates, provision services and run root-filesystem assertions.
8. Export the final compressed image and package manifest.

The custom stage hooks are executable. Runtime shell and Python helpers are
installed under `/usr/local/lib/churchpi/` with executable permissions.

### Resume and artifacts

- The build container is named `churchpi-pigen` and preserved for diagnostics.
- `CONTINUE=1` reuses its build volumes only when it is stopped and the saved
  image configuration, settings and source pins match the current inputs.
- Only base stages with completed-stage log entries and existing root filesystems
  are skipped. The ChurchPi customization stage is always rerun.
- Current custom-stage sources and configuration are bind-mounted into the builder.
- Final artifacts are copied to `deploy/`: `.img.xz`, `SHA256SUMS`,
  `churchpi-packages.tsv`, source pins and upstream image metadata.
- Generator and application artifacts are pinned; moving distribution package
  repositories mean builds are not guaranteed to be byte-for-byte reproducible.

## 3. Networking

### Wi-Fi access point

| Parameter | Default |
| --- | --- |
| Hostname / SSID | `churchpi` |
| Interface | `wlan0` |
| AP service | hostapd, nl80211 driver |
| Authentication | Open; `wpa=0`, no password |
| Radio | 2.4 GHz, channel 6, 802.11n and WMM enabled |
| AP address | `192.168.50.1/24` |
| DHCP range | `192.168.50.50`–`192.168.50.200` |
| DHCP lease | 12 hours |

systemd-networkd configures the static AP address without requiring carrier.
The AP interface does not advertise IPv6 connectivity. hostapd unblocks Wi-Fi
through rfkill before starting and restarts after failure.

### DHCP and DNS

- dnsmasq provides DHCP and DNS.
- DHCP ranges are tagged with the AP interface; Ethernet DHCP serving is disabled.
- Wi-Fi clients receive `192.168.50.1` as their DNS server.
- No internet gateway is advertised to Wi-Fi clients.
- The DNS host record maps `churchpi` to `192.168.50.1`.
- DNS listens on all interfaces. Public-domain forwarding is disabled.
- No wildcard domain interception or captive portal is configured.

### Ethernet and device resolver

- systemd-networkd obtains Ethernet addresses through DHCP.
- NetworkManager, dhcpcd, legacy networking, systemd-resolved and cloud-init
  network services are masked to prevent competing interface configuration.
- Ethernet internet sharing, forwarding and NAT are not implemented.
- The first-boot `churchpi-resolver.service` installs device-maintenance DNS
  resolvers `1.1.1.1` and `9.9.9.9`. It does not replace the build resolver while
  packages or Web Remote assets are being downloaded.
- The fixed `churchpi` DNS record remains the AP address. Ethernet clients without
  a route to that subnet use the device's Ethernet address directly.
- No interface-based access firewall is installed. Firmware and kernel radio
  restrictions remain in effect.

## 4. OpenLP and web services

### Installation and persistent data

- OpenLP package: `3.1.7+ds-1`, selected through `config/sources.env`.
- Supporting packages include PyQt5, QtWebEngine, Xorg, Openbox, LightDM and x11vnc.
- Web Remote: `0.9.22`, downloaded during construction and checked against the
  pinned SHA-256 before extraction.
- Web Remote assets: `/home/churchpi/.local/share/openlp/remotes/`.
- Application data: `/home/churchpi/.local/share/openlp/`.
- Preferences: `/home/churchpi/.config/OpenLP/OpenLP.conf`.
- Data and settings reside on the writable root filesystem and persist across boots.
- No licensed worship content is included.

### Application configuration

`configure-openlp.py` seeds settings through Qt's QSettings interface:

- First-run wizard marked complete and application version set to the installed
  version, avoiding the initial upgrade-backup dialog.
- English language setting; splash screen and update checks disabled.
- Songs, custom slides and image plugins enabled.
- HTTP API bound to `0.0.0.0:4316`, WebSocket server on port `4317`.
- Remote authentication disabled.
- Existing preferences are preserved; display geometry is refreshed for the
  connected screen layout.

The web server runs inside OpenLP, not as an independent daemon. If the graphical
session or native-screen validation prevents OpenLP from starting, its API and
Web Remote are unavailable even though network services remain operational.

### HTTP redirect

nginx listens on IPv4 and IPv6 port `80` on all interfaces and returns HTTP `302`
to `http://churchpi:4316$request_uri`. Paths and query strings are preserved.
The destination hostname is configured rather than copied from the request Host
header. Direct AP access is `http://192.168.50.1:4316/`.

There is no reverse proxy, HTTPS endpoint or HTTPS interception.

## 5. Graphical session and remote desktop

### Native display layout

LightDM automatically logs the `churchpi` user into the custom ChurchPi X11
session. Xorg uses the Raspberry Pi KMS graphics stack; Openbox manages windows.

`layout.sh` selects the configured HDMI output or the first connected HDMI output
reported by RandR, then:

1. Places the physical output at `(0, 0)` using its preferred mode.
2. Extends the framebuffer to include a control region to its right.
3. Disables panning and creates `ChurchPi-HDMI` and `ChurchPi-Control` logical monitors.
4. Writes the resulting geometry into `$XDG_RUNTIME_DIR/churchpi/layout.env`.

The control region defaults to `1280×720`. `configure-openlp.py` requires Qt to
recognize separate physical and control screens, selects the physical screen
for native OpenLP presentation, and sets the operator window position.
`wmctrl` subsequently positions the main application window within the control region.

### VNC and process lifecycle

- x11vnc listens on port `5900` on all interfaces without authentication.
- The shared framebuffer is clipped to the virtual control region.
- If layout creation fails, VNC instead exposes the existing desktop for diagnosis.
- If Qt screen validation fails, diagnostic VNC remains available but OpenLP
  is not launched onto an incorrect screen.
- `supervise.py` restarts Openbox and VNC after failure and terminates their process
  groups when the session ends. OpenLP has its own restart loop.
- Browser-based VNC access and HDMI browser-based presentation are not implemented.

### Native-layout limitations

On dummy Xorg, RandR creates both logical monitors, but Qt 5 enumerates only the
physical screen. VNC offers passwordless access and the configured clipped size,
but pointer movement is constrained to the physical output. This layout therefore
does not pass the native-display validation checks.

`tests/experiment-monitors.sh` is isolated test code, not image configuration.
Qt's Xinerama fallback enumerates both monitors there, but the constrained-panning
experiment fails the physical-viewport dimension assertions. No alternative
display driver or browser-output fallback is installed.

## 6. Startup, accounts and maintenance

- systemd enables systemd-networkd, hostapd, dnsmasq, nginx, SSH, LightDM and the
  first-boot resolver setup. The default target is `graphical.target`.
- AP, DHCP/DNS and redirects do not depend on OpenLP startup.
- SSH accepts password authentication on all interfaces; root login is disabled.
- Default account credentials are `churchpi` / `churchpi`.
- SSH host keys are removed during construction and generated per device by
  `ssh-keygen -A` before the SSH service starts.
- The graphical account uses password-authenticated sudo, not unrestricted
  passwordless sudo.
- Journald storage limits are 64 MB persistent and 32 MB runtime.
- The graphical session log is rotated at 1 MB with three compressed rotations.
- `diagnose.sh` collects read-only device, network, service and session diagnostics.

OpenLP and VNC are unauthenticated, SSH has a publicly known password, and HTTP/VNC
traffic is unencrypted. Anyone able to reach these services can control the device.

## 7. Validation

### Container and filesystem checks

- Shell syntax, error-level ShellCheck and Python compilation.
- Template rendering, unknown-variable rejection and bounded filesystem traversal.
- Network-range consistency, nginx/dnsmasq syntax, live DNS replies and HTTP redirects.
- Installed service enablement/masking, root ownership, executable helpers, account
  password, sudo authentication, offline assets, preferences and absent shared SSH keys.
- Real OpenLP startup on a test X server without internet, Web Remote asset loading,
  unauthenticated display control and WebSocket state.
- Dummy-Xorg monitor enumeration, VNC no-auth negotiation, clipping, pointer mapping
  and fixed physical viewport.

The container suite runs the independent application test even when native-layout
checks fail, then returns a failure status if the native layout is unsuccessful.

### Image boot emulation

`scripts/emulate.sh` runs QEMU inside the validation container. `tests/emulate.py`
decompresses a disposable image copy, pads it to a power-of-two SD size, and extracts
`kernel8.img`, the Raspberry Pi 3B device tree and optional `initramfs8`.

QEMU uses machine `raspi3b`, four CPUs, 1 GB RAM, snapshot-backed SD storage,
serial console and `multi-user.target`. The verification window is 180 seconds;
the serial log is stored in `.cache/emulation/raspi3b-boot.log`.
A login prompt or multi-user target message identifies a boot milestone.
No external networking is provided.

### Hardware verification boundary

`tests/hardware.md` defines checks for Wi-Fi AP operation, DHCP, offline access,
native HDMI output, remote input, Ethernet services, persistence and device identity.
Container tests do not establish image boot, and QEMU boot does not establish real
Wi-Fi, HDMI, graphics acceleration or Raspberry Pi performance.
