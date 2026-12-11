# ChurchPi

An offline Raspberry Pi appliance running OpenLP, with a `churchpi` Wi-Fi AP
(open by default, optionally protected with WPA2).

**Hardware tested:** basic operation has been successfully verified on a Raspberry Pi.
Automated checks also cover the OpenLP/VNC layout and application integrations.

## Security

This project intentionally provides **unauthenticated OpenLP and VNC access on
every interface**, including Ethernet. SSH is enabled with the publicly known
credentials **`churchpi` / `churchpi`**. HTTP and VNC are unencrypted.
The portal and SMB media share also have no login. A Wi-Fi password protects
wireless access only, not services reachable through Ethernet.
Do not connect it to an untrusted network. SSH authorized keys in the persistent
home directory and SSH configuration can be used to restrict maintenance access.

## Specifications

- [User requirements](design.md)
- [Approved implementation specification](implementation.md)

## Build

The repository contains only project-owned sources, configuration, tests, and
documentation. It does not vendor pi-gen, OpenLP, Web Remote, or container images.
Pinned dependencies are fetched during the build; `.cache/` and `deploy/` are
generated locally and excluded from Git. The resulting device image necessarily
includes the runtime software and web assets required for offline operation.

Requires Linux, Docker, Git, Bash, internet access for the build, and ample free
disk space (allow at least 30 GB). Target operation is offline.

```sh
bash scripts/build.sh
```

The build uses privileged containers and may register QEMU/binfmt handlers in the
host kernel. It installs no build packages directly on the host.
Artifacts are copied to `deploy/`. Use Raspberry Pi Imager's custom-image option
to write the `.img.xz` to a card.

Use an **8 GB or larger card**, preferably **16 GB or larger** for media.

The named container `churchpi-pigen` is preserved for debugging. If a build fails,
inspect its logs before deciding whether to resume or remove it. To resume:

```sh
CONTINUE=1 bash scripts/build.sh
```

Upstream is pinned in `config/sources.env`. User-facing defaults are in
`config/settings.env`; rebuild after changing them. Changing the network prefix
also requires updating `AP_NETMASK` and the DHCP address range.

## GitHub Releases

Commit and push the workflow and all required sources before creating a version
tag. With GitHub Actions enabled, push a tag to start the release pipeline:

```sh
git tag v0.1.0
git push origin v0.1.0
```

Tags use `vMAJOR.MINOR.PATCH`; prerelease suffixes such as `v0.1.0-rc.1` are
supported. The workflow:

1. Runs the container checks.
2. Builds the ARM64 image using Docker and pi-gen.
3. Verifies image checksums and boots that exact image in QEMU.
4. Packages and publishes the corresponding GitHub Release.

Release downloads include:

- `churchpi-v0.1.0-arm64.img.xz` — write this directly with Raspberry Pi Imager.
- `SHA256SUMS` — checksums for every release asset.
- `churchpi-v0.1.0-packages.tsv` — installed package versions.
- `churchpi-v0.1.0-build-info.json` — source commit, dependency pins and image metadata.
- `RELEASE_NOTES.md` — connection instructions and security/validation caveats.
- `churchpi-vVERSION-update.tar.xz` — matching whole-system update for the
  immutable layout.

Stable releases are marked latest; prereleases are not. Assets are uploaded to a
draft first, which is published only after upload succeeds. Reruns can resume a
workflow-owned draft, but never overwrite an already published release or an
unrelated manual draft. Use a new version tag for a new release; do not move tags.

No personal access token is needed: publication uses `GITHUB_TOKEN` with
`contents: write` only in the separate publishing job. Repository/organization
policies must allow this permission. Build jobs use read-only repository access.
Diagnostics are available in Actions artifacts for 14 days.

The GitHub-hosted Ubuntu runner needs 40 GiB free space. CI preparation can remove
unused, explicitly listed SDKs from that disposable runner; it refuses to run on
a local or self-hosted machine. Builds consume GitHub Actions runner minutes.
Dependencies are fetched at build time, not bundled in this repository.

## Intended operation

1. Write the image with Raspberry Pi Imager, connect an HDMI monitor, and power on.
   Allow a few minutes for first-boot filesystem and device initialization.
2. Join open Wi-Fi `churchpi`.
3. Open the portal at `http://churchpi/` or `http://192.168.50.1/`.
   Its Remote Control button opens OpenLP Web Remote 1.3.1 in a new tab.
4. Connect a VNC client to `192.168.50.1:5900` for the operator desktop.
5. For maintenance: `ssh churchpi@192.168.50.1`.

Web Remote also uses WebSocket port `4317`. DHCP allocation is AP-only; services
otherwise accept connections on all interfaces. Ethernet clients can use the
Ethernet IP directly for the portal, OpenLP, VNC, SMB, and SSH. The portal's remote
link uses the current hostname/IP. The fixed DNS record points to the AP address.

### Services, settings and media

- Upload a **full OpenLP 3 `.osz` service** through the portal (maximum 512 MiB).
  Opening it discards unsaved changes in the current service. Lite `.oszl` services
  and legacy binary service formats are not accepted.
- Upload one or more OpenLP **themes (`.otz`)**; a theme with the same name is
  overwritten. Nothing in the portal asks for confirmation: pressing a button
  performs the action.
- Upload an OpenLP **settings export `.conf`** to run its built-in importer.
  Preferences are backed up in `~/.local/state/churchpi/backups`. OpenLP restarts,
  interrupting the presentation; ChurchPi reapplies required port, access, data-path
  and screen settings. A settings export does not contain songs, themes or media.
- Copy media through **`\\churchpi\media`** (or `\\192.168.50.1\media`).
  This anonymous read/write share exposes `~/media`, not OpenLP's internal databases.
  Add copied media to OpenLP using the VNC operator desktop; copying is not an import.
  LibreOffice Impress and VLC remain installed for presentations and media.

Modern Windows versions can block insecure guest logons and require SMB signing,
which anonymous SMB cannot provide. Follow your administrator's policy when
enabling guest access/disabling required signing for this connection. ChurchPi
does not change Windows settings. If policy forbids guest SMB, use SSH/SFTP instead.

### Wi-Fi password

The portal can enable **WPA2-Personal**, change the password, or restore open mode.
Use 8–63 printable ASCII characters. Confirming restarts Wi-Fi after a short delay;
all Wi-Fi clients must reconnect. The setting survives reboots. Existing passwords
are never displayed. Configure the initial password in a trusted environment:
the first submission over open Wi-Fi and HTTP is unencrypted.

To recover from a forgotten Wi-Fi password, use Ethernet SSH or a local console:

```sh
sudo python3 /usr/local/lib/churchpi/wifi.py --reset
```

This restores open Wi-Fi; it does not change the SSH password or Ethernet access.

## Read-only system and updates

The image has two partitions:

| Partition | Size | Purpose |
| --- | --- | --- |
| BOOT, FAT32 | 4 GiB | Firmware, kernels, initramfs and `SYSTEM.squashfs`; read-only during normal operation |
| STORAGE, ext4 | Remaining card space | Persistent application data, configuration and media |

The build requires at least **1 GiB free on BOOT**. STORAGE starts small in the
download and expands automatically at boot. The system uses a volatile, bounded
RAM overlay: ordinary system changes disappear after reboot. The complete `/home`,
`/var/lib/churchpi`, `/var/lib/samba`, `/etc/ssh` and `/var/log` directories and
the device machine ID are persistent. General `/etc` changes, including account
database/password changes, are volatile. Do not use `apt upgrade` to update this
appliance.
Packaged Web Remote assets are mounted read-only from the current system over
their home-directory location so that system updates refresh the web client too.

**Moving from the previous writable-root image requires reflashing.** Back up
OpenLP's data and preferences and restore them afterwards; the new layout does
not repartition an existing installation in place.

For subsequent updates, copy a trusted release update archive onto STORAGE,
back up data, verify the release checksums, and run:

```sh
sudo /usr/local/lib/churchpi/churchpi-update.sh /home/churchpi/churchpi-vVERSION-update.tar.xz
```

The helper verifies the payload and stages it on STORAGE. At the next boot,
initramfs replaces BOOT files before opening the system image, then restarts
again to load the matching new kernel. Expect **two restarts**. The device's
partition-specific `cmdline.txt` and STORAGE data are preserved.

There is **one system copy, no A/B slots and no automatic rollback**. Keep power
connected during replacement. A power failure during writing may require repairing
BOOT from another computer. Checksums detect corruption, not an untrusted publisher.
OpenLP database upgrades may require restoring a backup to return to an older version.

Offline updates are also possible: shut down, mount BOOT on another computer and
replace its files with the verified update archive's `boot/` payload, preserving
the existing `cmdline.txt`. Never overwrite the active `SYSTEM.squashfs` while
ChurchPi is running.

If RandR/Qt cannot create separate
screens, VNC remains available for diagnosis, but OpenLP is not launched onto the
wrong display. See `~/.local/state/churchpi/session.log`.
No browser-output fallback is silently enabled.

## Validation

```sh
bash scripts/test.sh
bash scripts/emulate.sh deploy/your-churchpi-image.img.xz
```

The container suite also includes offline release-packaging and mocked GitHub
publication tests. To lint the release workflow without local tool installation:

```sh
docker run --rm -v "$PWD:/repo:ro" -w /repo rhysd/actionlint:1.7.12 .github/workflows/release.yml
```

Tests run in containers. Static configuration tests run offline. The application
smoke test runs a real OpenLP process on an isolated test X server, checks Web
Remote assets, HTTP control without login, and WebSocket connectivity.
An additional test launches the actual unprivileged target session on dummy Xorg
and verifies visible native-presentation and virtual-control window placement.
Physical-device regression steps are documented in `tests/hardware.md`.

Portal/Wi-Fi unit tests validate CSRF, uploads, secrets handling and persistence
without changing the host's network. Integration tests open services through the
private OpenLP bridge, reject invalid/future settings exports, and verify built-in
import followed by automatic restart. Samba is tested with real guest read/write
from a Linux client. The hardware checklist includes WPA2 association and Windows SMB.
The portal also runs as an unprivileged Waitress subprocess in HTTP tests covering
persistent browser sessions, concurrent initialization and recovery from damaged
session-key files. The private key is preserved across restarts; an invalid key
is regenerated automatically and browsers receive a fresh session on the next load.
An additional privileged, network-isolated container exercises real FAT32/ext4,
SquashFS and OverlayFS mounts, the 4 GiB partition size, persistent data across
remounts, online STORAGE growth and a staged system replacement.

The dummy-Xorg test reports native-monitor recognition separately. A failure
there does not prove Pi KMS will fail, and is never counted as a successful
display test. The full test command exits unsuccessfully if the native-layout
checks fail, but still runs the independent OpenLP API smoke test.

### Verification

- Basic Raspberry Pi operation has been successfully verified by the operator.

- The rebuilt SD-card image reaches QEMU's multi-user target with SSH, dnsmasq
  and nginx started. Its compressed-image SHA-256 verifies successfully.
- Configuration/service tests pass, including live DNS and portal proxying; emulator
  device-tree tests verify UART/watchdog adjustments leave the original untouched.
- Real OpenLP 3.1.7 starts offline, serves the bundled Web Remote assets, accepts
  unauthenticated display control, and supplies WebSocket state.
- Native display checks pass on dummy Xorg: Qt sees both screens, VNC input reaches
  the virtual region's corners, and scanout events confirm a fixed physical viewport.
- The actual target session places the visible native presentation at `(0,0)`
  and the OpenLP control window entirely inside the virtual region.
- An unrestricted-panning negative control confirms movement is detected.
- Portal, service upload, built-in settings import/restart, Wi-Fi configuration and
  SMB guest read/write pass automated tests.

`tests/experiment-monitors.sh` provides optional container-only layout diagnostics.
The production session uses Qt's Xinerama enumeration and constrained pointer
tracking; no additional virtual-display driver or browser-output fallback is used.

The emulator script attempts booting the actual image as a Raspberry Pi 3B and
records serial output in `.cache/emulation/raspi3b-boot.log`. It checks OS startup
using an emulated Raspberry Pi 3B.
The emulator has no external network access and uses a disposable image copy.
An emulator-only device tree corrects UART mapping and disables the emulated
watchdog that otherwise causes resets. The image's real-hardware UART and watchdog
configuration are not changed. The test stops at a serial login or multi-user
milestone, kernel panic, early exit, or its 300-second deadline.

On hardware, collect diagnostics with:

```sh
ssh churchpi@192.168.50.1 /usr/local/lib/churchpi/diagnose.sh
```

OpenLP content lives in `~/.local/share/openlp`; preferences are in
`~/.config/OpenLP`. Back up both. Use `sudo poweroff` before disconnecting power.
