# ChurchPi — Requirements

## Requirements

### Image and hardware

- Create a Raspberry Pi image with OpenLP installed, preferably using an existing Raspberry Pi image generation tool.
- Support Raspberry Pi 3 and newer models. Do not deliberately exclude older models unless technically necessary.
- Prefer building on the current machine using Docker containers, without installing build dependencies directly on the host.
- Attempt boot verification in an emulator where possible.
- Record successful basic Raspberry Pi hardware operation and identify automated
  test environments accurately.
- Keep all required project build sources in Git. Avoid bundling third-party sources or generated artifacts where possible.
- Remove unnecessary software where possible, but do not reduce functionality
  for image-size savings. Preserve presentation support.
- Use a read-only system image and a separate writable partition for persistent
  OpenLP settings, databases, services, media and device configuration.
- Reserve a 4 GiB FAT32 boot partition with at least 1 GiB free in built images;
  use the remaining card space for an automatically expanded ext4 data partition.
- Support simple whole-system file replacement updates without A/B slots.
  Keep persistent data during updates; power-loss recovery during replacement
  may require repairing the boot partition.
- Require at least an 8 GB card and recommend 16 GB or larger for media.

### Releases

- Automatically build Raspberry Pi images in GitHub Actions when a version tag is pushed.
- Publish the built image as an asset of the corresponding GitHub Release.
- Build and publish both the complete disk image and a matching system-update
  archive for every version, with checksums.

### Networking

#### Wi-Fi

- Configure Wi-Fi as an open access point without a password, with the SSID `churchpi`.
- Allow enabling, changing and disabling a persistent Wi-Fi password through the
  web application. Warn before disconnecting clients and provide a local/SSH reset.
- Wi-Fi security protects wireless access only; Ethernet access remains available.
- Wi-Fi regulatory compliance is outside the requested scope.
- Optionally share an Ethernet internet connection over Wi-Fi if this is straightforward to implement.

#### DNS and web access

- Run a DNS server that resolves `churchpi` to the device's IP address for clients connected over Wi-Fi.
- Make the OpenLP web interface available at `http://churchpi:4316`.
- Serve a simple web application at `http://churchpi` instead of redirecting it.

### Web application

- Use a simple scripting language and keep the application lightweight.
- Provide a prominent link to OpenLP Remote Control that opens in a new window.
- Allow uploading an OpenLP service file and opening it in the running application.
- Discard unsaved changes in the current service when opening a valid uploaded service.
- If technically feasible, allow uploading and applying/importing OpenLP settings,
  using OpenLP's built-in import functionality. Restart OpenLP automatically after
  import and preserve the settings necessary for ChurchPi operation.

### File sharing

- Provide an open SMB server exposing a media folder for uploading images,
  presentations and other files, not the internal OpenLP databases.
- Windows clients are expected to use the SMB share.

### Presentation and remote control

#### Display

- Show OpenLP's presentation output on a physical HDMI monitor.
- Ideally place the OpenLP control application on a separate virtual screen, keeping it off the physical presentation screen.
- First attempt a single X11 session with a physical HDMI presentation screen and a virtual control screen, using window positioning as needed.

#### Access and authentication

- Provide remote desktop access to control the OpenLP application.
- Remote desktop access must also be passwordless; browser-based access is optional.
- Allow everyone connected to control OpenLP without authentication.
- Allow access to services through all network interfaces, including Ethernet.
- Enable SSH with the default username and password `churchpi` / `churchpi`.

### Startup and offline operation

- Start OpenLP and the Wi-Fi access point automatically as soon as possible after boot.
- Work offline from the first boot.

### Project language

- Use English for all project requirements, documentation, and implementation, as ChurchPi is an international project.

## Specification workflow

- Keep `design.md` limited to user requirements and clarification questions.
- Before initial implementation or any implementation modification, present the proposed technical specification or changes and obtain explicit user approval.
- Approval of a requirement change alone does not authorize its implementation; obtain approval of the corresponding implementation changes first.
- Keep `implementation.md` as a detailed, structured technical specification of the implementation state, without approval history, continuation notes or progress logs.
- When requirements change, propose the corresponding implementation changes, obtain approval, update `implementation.md`, and only then modify the image generator configuration or other implementation files.
