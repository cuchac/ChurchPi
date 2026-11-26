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
| `.github/workflows/release.yml` | Version-tag build, validation and GitHub Release publication |
| `scripts/ci/` | Hosted-runner preparation, build recovery, release packaging and publication |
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

### GitHub Actions releases

- Pushing a `v*` tag starts `.github/workflows/release.yml`. Accepted versions use
  `vMAJOR.MINOR.PATCH`, optionally followed by a prerelease suffix such as `-rc.1`.
- Both jobs use GitHub-hosted `ubuntu-24.04` runners. GitHub Actions dependencies
  are pinned to commit SHAs and checkout does not persist Git credentials.
- The build job has read-only repository permission and a four-hour limit.
  It checks for at least 40 GiB free space, removing only explicitly listed,
  unused preinstalled SDK directories when necessary. Cleanup is restricted to
  GitHub-hosted Linux runners and is never used by the local build command.
- Container validation runs before the existing Docker/pi-gen build. A fresh
  container resumes saved volumes once if the known lost-loop-device export
  error occurs; other build failures are not automatically retried.
- The exact resulting image must pass SHA-256 verification and the QEMU boot
  milestone test before release packaging.
- Packaging produces `churchpi-<tag>-arm64.img.xz`, a package manifest, build/source
  metadata, release notes and `SHA256SUMS`. The package records the source commit,
  source pins and image metadata. Individual assets must remain below GitHub's
  2 GiB limit. Generated release files are excluded from Git.
- Validated assets pass to a separate publishing job through a short-lived Actions
  artifact with compression disabled for the already-compressed image.
- Only the publishing job receives `contents: write`. It verifies all asset
  checksums, verifies the remote tag still resolves to the packaged source commit,
  and uses the built-in `GITHUB_TOKEN` through GitHub CLI.
- Publication creates a draft release, uploads assets, then publishes it only
  after successful upload. Stable releases are marked latest; prerelease tags
  create prereleases that are not marked latest.
  Existing published releases and unrelated user-created drafts are not overwritten.
  A workflow-owned draft can be resumed after an upload failure.
- Failure diagnostics are collected and uploaded as a separate Actions artifact.
  Logs are retained for 14 days; the inter-job release artifact for 7 days.
- Release notes describe validation boundaries and the intentionally open network,
  VNC and default SSH credentials. QEMU validation does not certify physical Wi-Fi
  or HDMI operation.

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
- systemd-networkd-wait-online is disabled and masked after networkd is enabled,
  so dnsmasq and offline startup do not wait for an external network connection.
  Provisioning temporarily unmasks it before enabling networkd's linked units,
  making repeated customization builds safe.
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
reported by RandR, removes existing ChurchPi logical-monitor definitions so
session setup is repeatable, then:

1. Places the physical output at `(0, 0)` using its preferred mode.
2. Extends the framebuffer to include a control region to its right.
3. Creates `ChurchPi-HDMI` and `ChurchPi-Control` logical monitors.
4. Configures a full-framebuffer cursor area with tracking restricted to the
   physical output rectangle and zero borders. The pointer can enter the virtual
   control region without moving the physical scanout from `(0, 0)`.
5. Writes the resulting geometry into `$XDG_RUNTIME_DIR/churchpi/layout.env`.

The control region defaults to `1280×720`. `configure-openlp.py` requires Qt to
recognize separate physical and control screens, selects the physical screen
for native OpenLP presentation, and sets the operator window position.
`wmctrl` subsequently positions the main application window within the control region.
The session exports `QT_XCB_NO_XRANDR=1` so Qt 5 uses Xinerama's logical-screen
enumeration rather than RandR's physical-output enumeration. RandR remains
enabled in Xorg and continues to configure the display layout.

### VNC and process lifecycle

- x11vnc listens on port `5900` on all interfaces without authentication.
- The shared framebuffer is clipped to the virtual control region.
- If layout creation fails, VNC instead exposes the existing desktop for diagnosis.
- If Qt screen validation fails, diagnostic VNC remains available but OpenLP
  is not launched onto an incorrect screen.
- `supervise.py` restarts Openbox and VNC after failure and terminates their process
  groups when the session ends. OpenLP has its own restart loop.
- Browser-based VNC access and HDMI browser-based presentation are not implemented.

### Native-layout verification

Display checks use RandR CRTC-change events, which report actual scanout position
and mode dimensions. `XRRGetCrtcInfo` is not used as a scanout-size assertion
because it reports the larger panning area when panning is configured.

The test checks passwordless VNC negotiation, clipped dimensions, pointer movement
at the control-region corners, and unchanged physical scanout. An unrestricted
panning negative control must fail the scanout check.

Dummy-Xorg checks do not establish Raspberry Pi KMS behavior. No alternative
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
- Offline release tests cover tag validation, versioned packaging and checksums,
  asset-size limits, source-tag matching, publication order, upload failure,
  existing-release protection and the narrowly scoped loop-device retry.
- GitHub Actions YAML is validated with containerized actionlint.
- The actual session helper is exercised as an unprivileged user on dummy Xorg:
  OpenLP's API must start, its control window must occupy the virtual region,
  and its visible native presentation window must occupy the physical region.

The container suite runs the independent application test even when native-layout
checks fail, then returns a failure status if the native layout is unsuccessful.

### Image boot emulation

`scripts/emulate.sh` runs QEMU inside the validation container. `tests/emulate.py`
decompresses a disposable image copy, pads it to a power-of-two SD size, and extracts
`kernel8.img`, the Raspberry Pi 3B device tree and optional `initramfs8`.

QEMU uses machine `raspi3b`, four CPUs, 1 GB RAM, snapshot-backed SD storage,
serial console and `multi-user.target`. The verification window is 300 seconds;
the serial log is stored in `.cache/emulation/raspi3b-boot.log`. ANSI terminal
sequences are removed before milestone detection. A serial login prompt or
multi-user target identifies a boot milestone; kernel panic is a failure.

An emulator-only device-tree copy assigns the PL011 UART to `serial0`, disables
its Bluetooth child and disables the emulated BCM2835 watchdog/power-management
node. Early-console output uses PL011 at `0x3f201000`; the normal console is
`ttyAMA0`. `watchdog_disarm=0` avoids the initramfs watchdog-disarm operation that
resets this emulator. The image's firmware settings, device tree and physical
hardware watchdog configuration remain unchanged.

The emulator stops after a verified milestone, panic, early exit or deadline.
No external networking is provided. Emulated hardware without a Wi-Fi device
cannot run hostapd successfully.

### Hardware verification boundary

`tests/hardware.md` defines checks for Wi-Fi AP operation, DHCP, offline access,
native HDMI output, remote input, Ethernet services, persistence and device identity.
Container tests do not establish image boot, and QEMU boot does not establish real
Wi-Fi, HDMI, graphics acceleration or Raspberry Pi performance.
