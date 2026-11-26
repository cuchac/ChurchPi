"""Check passwordless RFB, clipped framebuffer size, and pointer translation."""
import ctypes
import os
import socket
import struct
import subprocess
import time


def read_exact(connection, size):
    data = b""
    while len(data) < size:
        part = connection.recv(size - len(data))
        if not part:
            raise RuntimeError("VNC connection closed unexpectedly")
        data += part
    return data


connection = None
for _ in range(50):
    try:
        connection = socket.create_connection(("127.0.0.1", 5905), timeout=2)
        break
    except OSError:
        time.sleep(0.1)
assert connection is not None, "VNC server did not start"
with connection:
    version = read_exact(connection, 12)
    assert version == b"RFB 003.008\n", version
    connection.sendall(version)
    count = read_exact(connection, 1)[0]
    security_types = read_exact(connection, count)
    assert 1 in security_types, "Passwordless VNC security type not offered"
    connection.sendall(b"\x01")
    assert read_exact(connection, 4) == b"\0\0\0\0", "VNC rejected no-authentication"
    connection.sendall(b"\x01")
    header = read_exact(connection, 24)
    width, height = struct.unpack("!HH", header[:4])
    read_exact(connection, struct.unpack("!I", header[20:24])[0])
    assert width == int(os.environ["CONTROL_WIDTH"]), (width, height)
    assert height == int(os.environ["CONTROL_HEIGHT"]), (width, height)
    x11 = ctypes.CDLL("libX11.so.6")
    x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
    x11.XOpenDisplay.restype = ctypes.c_void_p
    display = x11.XOpenDisplay(os.environ["DISPLAY"].encode())
    assert display
    x11.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
    x11.XDefaultRootWindow.restype = ctypes.c_ulong
    root = x11.XDefaultRootWindow(display)
    root_return, child_return = ctypes.c_ulong(), ctypes.c_ulong()
    root_x, root_y, win_x, win_y = (ctypes.c_int() for _ in range(4))
    mask = ctypes.c_uint()
    x11.XQueryPointer.argtypes = [
        ctypes.c_void_p, ctypes.c_ulong,
        ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_ulong),
        ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int),
        ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int),
        ctypes.POINTER(ctypes.c_uint)
    ]

    class CrtcEvent(ctypes.Structure):
        _fields_ = [
            ("type", ctypes.c_int), ("serial", ctypes.c_ulong),
            ("send_event", ctypes.c_int), ("display", ctypes.c_void_p),
            ("window", ctypes.c_ulong), ("subtype", ctypes.c_int),
            ("crtc", ctypes.c_ulong), ("mode", ctypes.c_ulong),
            ("rotation", ctypes.c_ushort), ("x", ctypes.c_int), ("y", ctypes.c_int),
            ("width", ctypes.c_uint), ("height", ctypes.c_uint)
        ]

    class Event(ctypes.Union):
        _fields_ = [("crtc", CrtcEvent), ("padding", ctypes.c_long * 24)]

    randr = ctypes.CDLL("libXrandr.so.2")
    randr.XRRQueryExtension.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int)
    ]
    event_base, error_base = ctypes.c_int(), ctypes.c_int()
    assert randr.XRRQueryExtension(display, ctypes.byref(event_base), ctypes.byref(error_base))
    randr.XRRSelectInput.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int]
    randr.XRRSelectInput(display, root, 2)  # RRCrtcChangeNotifyMask
    x11.XSync.argtypes = [ctypes.c_void_p, ctypes.c_int]
    x11.XPending.argtypes = [ctypes.c_void_p]
    x11.XNextEvent.argtypes = [ctypes.c_void_p, ctypes.POINTER(Event)]
    actual_viewport = None

    def viewport():
        global actual_viewport
        x11.XSync(display, 0)
        while x11.XPending(display):
            event = Event()
            x11.XNextEvent(display, ctypes.byref(event))
            crtc = event.crtc
            if crtc.type == event_base.value + 1 and crtc.subtype == 0 and crtc.mode:
                actual_viewport = (crtc.x, crtc.y, crtc.width, crtc.height)
        return actual_viewport

    # CRTC info replies report the panning area, not the scanout. Force real
    # mode-change events to establish the actual initial physical scanout.
    physical_mode = f"{os.environ['PHYSICAL_WIDTH']}x{os.environ['PHYSICAL_HEIGHT']}"
    for mode in ("1024x576", physical_mode):
        subprocess.run(["xrandr", "--output", os.environ["HDMI_OUTPUT"],
                        "--mode", mode, "--pos", "0x0"], check=True)
        viewport()
    initial_viewport = viewport()
    assert initial_viewport == (
        (0, 0, int(os.environ["PHYSICAL_WIDTH"]), int(os.environ["PHYSICAL_HEIGHT"]))
    ), f"SCANOUT_MOVED: {initial_viewport}"
    for x, y in ((100, 100), (0, 0), (width - 1, 0),
                 (width - 1, height - 1), (0, height - 1)):
        connection.sendall(struct.pack("!BBHH", 5, 0, x, y))
        expected = (int(os.environ["CONTROL_X"]) + x, int(os.environ["CONTROL_Y"]) + y)
        for _ in range(30):
            x11.XQueryPointer(display, root, ctypes.byref(root_return), ctypes.byref(child_return),
                              ctypes.byref(root_x), ctypes.byref(root_y),
                              ctypes.byref(win_x), ctypes.byref(win_y), ctypes.byref(mask))
            if (root_x.value, root_y.value) == expected:
                break
            time.sleep(0.1)
        assert (root_x.value, root_y.value) == expected, (root_x.value, root_y.value, expected)
        assert viewport() == initial_viewport, f"SCANOUT_MOVED: {viewport()}"
    x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
    x11.XCloseDisplay(display)
print("PASSWORDLESS_VNC_CLIP_POINTER_AND_FIXED_VIEWPORT=PASSED (emulated X server only)")
