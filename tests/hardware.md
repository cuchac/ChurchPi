# Hardware acceptance checks

Use these regression checks on a real Raspberry Pi. Record the model, RAM,
monitor resolution, image SHA-256, and result for every test.

## First boot without internet

1. Write the image to an SD card and attach an HDMI monitor.
2. Disconnect Ethernet and power on.
3. Confirm an open Wi-Fi network named exactly `churchpi` appears.
4. Join it without a password. Keep the connection if the phone warns that it
   has no internet. Disable VPN/Secure DNS if it bypasses the local DNS server.
5. Confirm the client obtains an address in `192.168.50.50–200`.
6. Confirm DNS at `192.168.50.1` resolves `churchpi` only to `192.168.50.1`,
   never to `127.0.1.1`.
7. Open `http://churchpi/` explicitly. Confirm the portal and its Remote Control
   link opening port 4316 in a new tab.
8. Confirm `http://churchpi:4316/stage` and direct IP access work offline.
9. Confirm there is no first-run wizard or missing Web Remote download.

## Native HDMI and remote control

1. Connect a VNC client to `192.168.50.1:5900` without a password.
2. Confirm the remote desktop contains the OpenLP control application.
3. Confirm the HDMI monitor does not show the operator interface.
4. Create two original text slides, show them live, and advance between them.
5. Confirm the physical monitor shows native presentation output and updates.
6. Move the remote pointer to every edge. Confirm coordinates match and the HDMI
   viewport never pans into the operator desktop.
7. Open an editor and settings dialog. Confirm dialogs remain usable remotely
   without appearing on the presentation screen.
8. Control the presentation through Web Remote without logging in.
9. If monitor validation failed, collect `~/.local/state/churchpi/session.log`.
   Do not count diagnostic-only VNC access as successful OpenLP operation.

## Ethernet, SSH, restart, and storage

1. Attach Ethernet and identify its DHCP address.
2. Confirm direct access to ports 4316, 4317, 5900, and SSH through that address.
   The fixed `churchpi` DNS record still points to the AP address.
3. Log in over SSH as `churchpi` using password `churchpi`.
4. Confirm the account needs a password for `sudo`.
5. Confirm the device does not allocate DHCP leases to Ethernet clients.
6. Restart OpenLP and VNC processes independently and confirm automatic recovery.
7. Reboot safely. Confirm Wi-Fi, graphical session, and services return
   automatically and the saved OpenLP content persists.
8. On two independently flashed cards, confirm SSH host-key fingerprints differ.
9. Collect `/usr/local/lib/churchpi/diagnose.sh` output.
10. Power off with `sudo poweroff` before removing power.

## Portal, uploads and Wi-Fi security

1. Open a valid full OpenLP 3 `.osz` service from the portal, including images and
   presentations. Confirm unsaved changes in the old service are discarded without
   a GUI dialog. Reject an invalid archive without replacing the current service.
2. Export settings from OpenLP, change an ordinary preference, and import the export
   through the portal. Confirm backup creation, automatic restart and restoration
   of that preference. Confirm remote ports and the HDMI/VNC layout still work.
3. Copy an image, PPTX/ODP and video to `\\churchpi\media` from Windows. Record
   Windows version and guest/signing policies; do not assume default guest access.
   Add files in OpenLP and verify presentation and video output on HDMI.
4. Enable WPA2 in the portal. Confirm the change applies at once, disconnection, rejection of a wrong
   password and successful reconnection with the correct password.
5. Reboot and confirm WPA2 persists. Change the password, then restore open mode.
6. Enable WPA2 again and run the documented reset over Ethernet SSH/local console.
   Confirm Wi-Fi becomes open; SSH and Ethernet access remain unchanged.
7. Inspect logs and portal responses: passphrases must not appear.
8. Import an exported `.otz` theme through the portal, then import it again.
   Confirm it appears in OpenLP, the second import overwrites without a prompt,
   and a corrupt `.otz` produces an error message while OpenLP keeps running.
9. Kill the OpenLP process (`pkill -f openlp-launch`). Confirm OpenLP returns within
   seconds without the login screen. Confirm `ssh churchpi@<address>` works after boot
   and that no failed units are listed by `systemctl --failed` (apart from
   hardware-dependent ones).

## Immutable layout and update regression

1. Verify BOOT is 4 GiB with at least 1 GiB free and is mounted read-only.
   Verify `/` is OverlayFS over read-only SquashFS and `/storage` is ext4.
2. Verify STORAGE expands to the card's remaining space on first boot.
3. Change OpenLP preferences, add content/media, set a Wi-Fi password and record
   the machine ID and SSH host-key fingerprints. Reboot and confirm persistence.
4. Create an incidental test file under `/etc`, reboot, and confirm it disappears.
5. Back up STORAGE, stage a trusted update and observe both restarts. Confirm
   the new system starts, BOOT is read-only again, and the data/identity from step 3
   are unchanged.
6. Submit a corrupted update archive and confirm it is rejected before reboot or
   modification of BOOT. Power-loss tests require a disposable card and recovery copy.
