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
8. Convert the exported Debian filesystem into the immutable layout below and
   export the compressed card image, update archive and package manifest.

### Immutable system and persistent storage

- Partition 1 is exactly 4 GiB FAT32, aligned at 8 MiB, labelled `BOOT`.
  It contains firmware, kernels, matching initramfs files, device trees, overlays
  and `SYSTEM.squashfs`. Build and update validation require at least 1 GiB free
  and reject files reaching FAT32's 4 GiB limit.
- Partition 2 is ext4, labelled `STORAGE`, initially 512 MiB. A startup service
  expands this final partition and filesystem to the remaining card space.
  Cards must be at least 8 GB; 16 GB or larger is recommended.
- pi-gen remains the Debian builder. A post-export converter reads its finished
  raw image without modifying it, generates XZ-compressed SquashFS and constructs
  the two-partition image. It refreshes image checksum/size metadata and exports
  an update archive with SHA-256 manifest.
- A custom initramfs-tools boot implementation resolves the data partition from
  the kernel root argument, mounts the associated first partition read-only,
  loop-mounts SquashFS read-only and mounts the root as OverlayFS. Its writable
  layer is tmpfs, bounded to 128 MiB; incidental system changes disappear on reboot.
- Boot mounts are retained under `/run/churchpi`; BOOT is exposed read-only at
  `/boot/firmware`, and STORAGE at `/storage`. Missing persistent storage is a
  boot error, never a fallback to temporary application data.
- The complete `/home`, `/var/lib/churchpi`, `/var/lib/samba`, `/etc/ssh` and
  `/var/log` directories are seeded from the system on first boot and bind-mounted
  from STORAGE before services start. Seeding uses temporary directories followed
  by rename, so interrupted copies can be retried. SSH configuration and generated
  host keys persist; general `/etc` and package state do not persist.
  A per-device machine ID is generated on STORAGE before systemd starts.
- The packaged Web Remote directory is bind-mounted read-only from the current
  system over its location in the persistent home. System updates refresh those
  shipped assets without replacing OpenLP preferences, databases or user media.
- Wi-Fi state lives at `/var/lib/churchpi/wifi.json`. Shipped settings/source pins
  remain in the system image so updates refresh appliance defaults and code.
- The original pi-gen fstab entries and firstboot resize command are replaced.
  The generated `cmdline.txt` drops pi-gen's `resize` and `fsck.repair` tokens;
  `systemd-growfs-root`, `rpi-resize` and `systemd-machine-id-commit` are masked
  (the root is an overlay and `/etc/machine-id` is a bind mount from STORAGE).
  Swap files and OS auto-update timers are disabled. Package installation into
  the volatile overlay is not an update method.
- Existing conventional card layouts are not converted in place: the first
  immutable image requires reflashing and restoring backed-up user data.

### Simple system updates

- `churchpi-update.sh <update.tar.xz>` is a root-only local/SSH maintenance command.
  Updates can also be performed offline by copying the archive's verified boot
  payload onto BOOT. There is one system copy and no automatic rollback.
- The archive contains the matching firmware/kernel/initramfs/SquashFS set and
  SHA-256 manifest. The updater validates paths, file types, checksums, required
  files, FAT32 limits, compatibility and available space before writing.
  Checksums detect corruption; archives must come from a trusted source.
- Device-specific `cmdline.txt` is preserved on update. Validated payload files
  and a SHA-256 list are staged in root-only `/storage/.churchpi-update/pending`.
  A readiness marker is written last. The helper reboots by default.
- Initramfs applies a pending update before opening the SYSTEM loop device:
  recheck checksums, remount BOOT writable, replace files, flush, remount read-only,
  remove the pending update and immediately reboot to load the matching new kernel.
  The live SquashFS backing file is never overwritten. This involves two restarts.
  STORAGE is never formatted or replaced. OpenLP controls database migrations.
- Power loss during file replacement can require repairing BOOT externally.
  Back up STORAGE before updating. There are no A/B slots or atomic multi-file updates.

Purge selected unused build-tool packages (`build-essential`, `gcc`, `g++`, `make`,
`dpkg-dev`, `pkg-config`, `manpages-dev`), debugger, camera applications and RPi
Connect if installed. Simulate removal first and refuse unexpected removals; do
not run broad autoremove. Clear package caches and package lists before export. Preserve
LibreOffice, VLC, QtWebEngine and presentation/media functionality. Do not remove
dependencies forcibly or trade supported functionality for image-size savings.

The custom stage hooks are executable. Runtime shell and Python helpers are
installed under `/usr/local/lib/churchpi/` with executable permissions.

### Resume and artifacts

- The build container is named `churchpi-pigen` and preserved for diagnostics.
- `CHURCHPI_BUILD_CONTAINER` can select an isolated named builder while preserving
  an existing build container and its volumes.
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
- Packaging produces `churchpi-<tag>-arm64.img.xz` and the matching
  `churchpi-<tag>-update.tar.xz`, a package manifest, build/source
  metadata, release notes and `SHA256SUMS`. The package records the source commit,
  source pins and image metadata. Individual assets must remain below GitHub's
  2 GiB limit. Generated release files are excluded from Git.
- Both payloads originate from the same image build. Packaging requires the
  immutable-layout metadata and verifies the update archive's checksum against
  that metadata. The existing artifact-transfer and publishing jobs include both
  files; a missing or mismatched update archive fails the release.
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
- Release notes record successful basic Raspberry Pi hardware operation and the
  automated release checks, together with the open-by-default network, VNC and
  default SSH credentials. Test messages identify their test environment.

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

The portal can enable WPA2-Personal (CCMP), change its passphrase, or restore open
mode. Passphrases contain 8–63 printable ASCII characters. A narrow root-owned
helper validates input, atomically writes a root-only persistent hostapd override,
and schedules a delayed hostapd restart so the HTTP response can finish first.
hostapd reads a root-only generated `/run/churchpi-hostapd.conf`; its start hook
reconstructs that file from the base template and `/var/lib/churchpi/wifi.json`.
The generated file contains a derived PSK rather than the plaintext passphrase.
The portal never reads back or displays a passphrase. A local/SSH reset command
restores open mode. Settings survive reboot and repeated template rendering.
Wi-Fi changes apply immediately without a confirmation step; the page text notes
that clients must reconnect.
The initial HTTP submission over an open AP is not encrypted. Services remain
reachable without application authentication over Ethernet.

### DHCP and DNS

- dnsmasq provides DHCP and DNS.
- DHCP ranges are tagged with the AP interface; Ethernet DHCP serving is disabled.
- Wi-Fi clients receive `192.168.50.1` as their DNS server.
- No internet gateway is advertised to Wi-Fi clients.
- The DNS host record maps `churchpi` to `192.168.50.1`.
- `no-hosts` prevents dnsmasq from publishing the operating system's `/etc/hosts`
  entries, including the loopback hostname entry `127.0.1.1 churchpi`.
  An A query for `churchpi` returns exactly one address: `192.168.50.1`.
- DNS listens on all interfaces. Public-domain forwarding is disabled.
- `no-resolv` disables upstream resolver-file loading; it does not replace
  `no-hosts` or suppress local hosts-file records.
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
- `churchpi-resolver.service` runs at every boot (`/etc` is volatile) and installs device-maintenance DNS
  resolvers `1.1.1.1` and `9.9.9.9`. It does not replace the build resolver while
  packages or Web Remote assets are being downloaded.
- The fixed `churchpi` DNS record remains the AP address. Ethernet clients without
  a route to that subnet use the device's Ethernet address directly.
- No interface-based access firewall is installed. Firmware and kernel radio
  restrictions remain in effect.

## 4. OpenLP and web services

### Installation and persistent data

- OpenLP package: `3.1.7+ds-1`, selected through `config/sources.env`.
- Supporting packages include PyQt5, QtWebEngine, Xorg, Openbox, LightDM, x11vnc,
  LibreOffice Impress, VLC, Flask, Waitress and Samba.
- Web Remote: `1.3.1`, downloaded during construction from
  `https://get.openlp.org/remote/1.3.1/remote-1.3.1.zip`.
- Web Remote SHA-256:
  `b573c0cb6888b53c45e3e4f024d1aec607920e56e42314e467d52be61aef7c48`.
  The archive is verified before extraction; its version and offline client/API
  compatibility are checked against the installed OpenLP 3.1.7.
- Web Remote assets: `/home/churchpi/.local/share/openlp/remotes/`.
- Application data: `/home/churchpi/.local/share/openlp/`.
- Preferences: `/home/churchpi/.config/OpenLP/OpenLP.conf`.
- Data and settings reside on STORAGE through the persistent home bind mount.
- No licensed worship content is included.

### Application configuration

`configure-openlp.py` seeds settings through Qt's QSettings interface:

- First-run wizard marked complete and application version set to the installed
  version, avoiding the initial upgrade-backup dialog.
- English language setting; splash screen and update checks disabled.
- Songs, custom slides, image, presentation and media plugins enabled.
- HTTP API bound to `0.0.0.0:4316`, WebSocket server on port `4317`.
- Remote authentication disabled.
- Existing preferences are preserved except required appliance settings; display
  geometry is refreshed for the connected screen layout on every application start.

The web server runs inside OpenLP, not as an independent daemon. If the graphical
session or native-screen validation prevents OpenLP from starting, its API and
Web Remote are unavailable even though network services remain operational.

### Portal and uploads

nginx listens on IPv4 and IPv6 port `80` on all interfaces and reverse-proxies to
a Python Flask application served by Waitress on `127.0.0.1:8080`. It runs as
`churchpi`, independently of the graphical session, without authentication.
HTML is local and framework-free. A prominent Remote Control link opens port
4316 on the current hostname in a new tab (also works with an Ethernet IP).
No HTTPS endpoint or HTTPS interception is provided.

The Flask session secret is a persistent, randomly generated 32-byte key at
`~/.local/state/churchpi/portal.key`. The state directory has mode `0700`; the
key and its advisory lock file have mode `0600`. Startup holds an exclusive
file lock while reading or creating the key. A missing, empty or incorrectly
sized key is replaced using a same-directory temporary file, file fsync, atomic
rename and directory fsync. Valid keys are reused across restarts. Replacing an
invalid key invalidates existing browser sessions; the next page load creates
a fresh session. Filesystem failures stop startup rather than serving requests
without a usable secret.

State-changing requests use POST and a per-session CSRF token. There are no
confirmation checkboxes or prompts: submitting a form performs the action.
Input validation still rejects malformed files and passwords. Uploads are limited to 512 MiB, use
server-generated storage paths, and are not served as web content. Service ZIP
files are checked for traversal, symlinks, encryption, oversized expansion and
OpenLP 3 full-service metadata before replacing the current service. Uploads
rejected by validation leave the current service unchanged. Free space is checked
and temporary uploads are removed after processing. Settings uploads must be
OpenLP `.conf` exports, limited to 4 MiB. Successfully opened service uploads are
retained for subsequent OpenLP saves/recent-file access.

### Local OpenLP bridge

The session launches OpenLP through a small Python wrapper. A Qt local server
inside OpenLP accepts bounded JSON requests on a user-private Unix socket.
Requests run in the Qt GUI thread; there is no externally exposed bridge port,
GUI click automation or second OpenLP instance. Commands load a service, import
settings or import themes. Valid uploaded services replace the current service,
discarding unsaved changes without a prompt. Theme uploads (`.otz`, one or more
files) call OpenLP's own `ThemeManager.unzip_theme`; an existing theme of the same
name is overwritten without asking. During a bridge theme import, the overwrite
prompt returns "yes" and the error message box is replaced by a captured error
that is returned to the portal; the originals are restored afterwards. Preview
images are refreshed through OpenLP's own routine. Archives are validated
(traversal, symlinks, size, single theme descriptor) before OpenLP sees them.

A version-checked source transformation separates OpenLP 3.1.7's existing settings
import implementation from its file-picker/confirmation dialogs. Both the GUI
and bridge use this same import implementation, including version upgrades and
export validation. The bridge reports validation errors without modal dialogs,
backs up preferences before import, and uses OpenLP's settings-import shutdown
path. The existing restart loop restarts OpenLP; startup reapplies required
ChurchPi network, display and local-data settings. Import restarts interrupt
presentation. Changes are tested against the pinned OpenLP package; unexpected
upstream source causes installation to fail rather than applying a loose patch.
The same fail-closed adapter adds an optional headless error path to the native
service loader: bridge requests receive errors instead of blocking on a modal
message box; normal GUI loading retains its existing dialogs.

### SMB media sharing

Samba exposes only `/home/churchpi/media` as the guest-readable/writable `media`
share, forcing file access to `churchpi`. SMB1 is disabled; SMB2/3 are supported.
Internal OpenLP databases and preferences are not shared. Uploaded media still
needs to be added to OpenLP's library by the operator. Windows clients may need
an explicit guest-access/signing policy adjustment; the image does not weaken
Windows policy automatically or claim anonymous access works with every default.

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
  groups when the session ends. OpenLP has its own restart loop that runs without
  `errexit`: a crash, a vanished window or a failed screen-configuration step is
  logged and followed by a three-second pause and a new start, never by ending the
  session (which would restart X and return to the login screen).
- Browser-based VNC access and HDMI browser-based presentation are not implemented.

### Native-layout verification

Display checks use RandR CRTC-change events, which report actual scanout position
and mode dimensions. `XRRGetCrtcInfo` is not used as a scanout-size assertion
because it reports the larger panning area when panning is configured.

The test checks passwordless VNC negotiation, clipped dimensions, pointer movement
at the control-region corners, and unchanged physical scanout. An unrestricted
panning negative control must fail the scanout check.

Dummy-Xorg checks exercise the configured display strategy. No alternative
display driver or browser-output fallback is installed.

## 6. Startup, accounts and maintenance

- systemd enables systemd-networkd, hostapd, dnsmasq, nginx, SSH, LightDM, smbd,
  the portal and the boot-time resolver setup. The default target is `graphical.target`.
- AP, DHCP/DNS, SMB and the portal do not depend on OpenLP startup.
- SSH accepts password authentication on all interfaces; root login is disabled.
- Default account credentials are `churchpi` / `churchpi`.
- SSH host keys are removed during construction and generated per device by
  `ssh-keygen -A` before the SSH service starts. The `ssh.service` drop-in clears
  the packaged `ExecStartPre` list and runs `ssh-keygen -A` first, then `sshd -t`
  (the packaged order validates before any key exists, and `sshd-keygen.service`
  only runs on a first boot, which a persistent machine ID never is again).
  Keys persist in `/etc/ssh` on STORAGE.
- Local recovery: Ctrl+Alt+F2 on the HDMI console (or the serial console) offers
  a login prompt with the default account.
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
- Network-range consistency, nginx/dnsmasq syntax, live DNS replies and portal proxy.
- Portal tests cover CSRF, uploads, validation failures, bridge errors and Wi-Fi
  confirmation. Bridge integration checks service replacement and built-in settings
  import/restart. Wi-Fi helper tests cover validation, persistence and reset without
  changing the host network. Samba configuration and guest file access are checked.
- A real Waitress subprocess runs as the unprivileged graphical user in container
  tests. HTTP requests verify session/CSRF operation, session persistence across
  restarts and recovery from empty, truncated and oversized secret-key files.
  Concurrent application initialization must produce one shared persistent key.
- DNS regression coverage includes a realistic conflicting `/etc/hosts` entry
  for `127.0.1.1 churchpi` and requires exactly one AP-address answer.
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

The boot check fails if any systemd unit reports `FAILED` before the login prompt,
except an explicit allow-list of units that cannot work in the emulator
(`hostapd` and its dependencies, `rpi-eeprom-update`, `systemd-networkd` and its
persistent-storage dependency). `ssh.service`, growfs and machine-id units are
therefore guarded. After the login prompt, the test logs in on the serial
console and requires `ssh.service` to be active with host keys present.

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

### Hardware verification

`tests/hardware.md` defines checks for Wi-Fi AP operation, DHCP, offline access,
native HDMI output, remote input, Ethernet services, persistence and device identity.
Basic operation has been successfully tested on a Raspberry Pi by the operator.
Container tests cover configuration and application integration; QEMU checks image
boot. The hardware checklist supports regression testing on physical devices.
