# ChurchPi

An offline Raspberry Pi appliance running OpenLP, with an open `churchpi` Wi-Fi AP.

**Work in progress:** the specification is approved, but no working image or native
HDMI/virtual-monitor behavior has been verified yet.

## Security

This project intentionally provides **unauthenticated OpenLP and VNC access on
every interface**, including Ethernet. SSH is enabled with the publicly known
credentials **`churchpi` / `churchpi`**. HTTP and VNC are unencrypted.
Do not connect it to an untrusted network.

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

The named container `churchpi-pigen` is preserved for debugging. If a build fails,
inspect its logs before deciding whether to resume or remove it. To resume:

```sh
CONTINUE=1 bash scripts/build.sh
```

Upstream is pinned in `config/sources.env`. User-facing defaults are in
`config/settings.env`; rebuild after changing them. Changing the network prefix
also requires adjusting the DHCP netmask template.

## Intended operation

1. Connect an HDMI monitor and power on the Raspberry Pi.
2. Join open Wi-Fi `churchpi`.
3. Open `http://churchpi/`, or `http://192.168.50.1:4316/`.
4. Connect a VNC client to `192.168.50.1:5900` for the operator desktop.
5. For maintenance: `ssh churchpi@192.168.50.1`.

Web Remote also uses WebSocket port `4317`. DHCP allocation is AP-only; services
otherwise accept connections on all interfaces. Ethernet clients can use the
Ethernet IP directly for OpenLP, VNC, and SSH; the fixed hostname redirect requires
DNS resolution and routing to the AP address.

The native display setup is experimental. If RandR/Qt cannot create separate
screens, VNC remains available for diagnosis, but OpenLP is not launched onto the
wrong display. See `~/.local/state/churchpi/session.log`.
No browser-output fallback is silently enabled.

## Validation

```sh
bash scripts/test.sh
bash scripts/emulate.sh deploy/your-churchpi-image.img.xz
```

Tests run in containers. Static configuration tests run offline. The application
smoke test runs a real OpenLP process on an isolated test X server, checks Web
Remote assets, HTTP control without login, and WebSocket connectivity. This is
not a test of the deployed physical/virtual monitor arrangement.

The dummy-Xorg test reports native-monitor recognition separately. A failure
there does not prove Pi KMS will fail, and is never counted as a successful
display test. The full test command exits unsuccessfully if the native-layout
checks fail, but still runs the independent OpenLP API smoke test.

### Current verified results

- Seven configuration/service tests pass, including live DNS and redirects.
- Real OpenLP 3.1.7 starts offline, serves the bundled Web Remote assets, accepts
  unauthenticated display control, and supplies WebSocket state.
- **Native display checks fail on dummy Xorg:** Qt sees one screen instead of
  two, and the VNC pointer cannot enter the virtual control region.
- No actual Raspberry Pi display or Wi-Fi behavior is verified.

`tests/experiment-monitors.sh` is a container-only investigation, not part of the
image. Xinerama enumeration sees both logical screens there, but its panning
experiment does not pass the physical-viewport assertions. It is not a working
replacement for the approved display setup.

The emulator script attempts booting the actual image as a Raspberry Pi 3B and
records serial output in `.cache/emulation/raspi3b-boot.log`. QEMU lacks the real
Wi-Fi and graphics stack; booting does not establish AP or HDMI functionality.
The emulator has no external network access and uses a disposable image copy.

On hardware, collect diagnostics with:

```sh
ssh churchpi@192.168.50.1 /usr/local/lib/churchpi/diagnose.sh
```

OpenLP content lives in `~/.local/share/openlp`; preferences are in
`~/.config/OpenLP`. Back up both. Use `sudo poweroff` before disconnecting power.
