# Hardware acceptance checks

These checks require a real Raspberry Pi. Container and emulator results do not
replace them. Record the model, RAM, monitor resolution, image SHA-256, and result
for every test.

## First boot without internet

1. Write the image to an SD card and attach an HDMI monitor.
2. Disconnect Ethernet and power on.
3. Confirm an open Wi-Fi network named exactly `churchpi` appears.
4. Join it without a password. Keep the connection if the phone warns that it
   has no internet. Disable VPN/Secure DNS if it bypasses the local DNS server.
5. Confirm the client obtains an address in `192.168.50.50–200`.
6. Confirm DNS at `192.168.50.1` resolves `churchpi` to `192.168.50.1`.
7. Open `http://churchpi/` explicitly. Confirm redirection to port 4316.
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
