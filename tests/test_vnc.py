"""Check passwordless RFB, clipped framebuffer size, and pointer translation."""
import ctypes
import os
import socket
import struct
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

    class Resources(ctypes.Structure):
        _fields_ = [
            ("timestamp", ctypes.c_ulong), ("config_timestamp", ctypes.c_ulong),
            ("ncrtc", ctypes.c_int), ("crtcs", ctypes.POINTER(ctypes.c_ulong)),
            ("noutput", ctypes.c_int), ("outputs", ctypes.POINTER(ctypes.c_ulong)),
            ("nmode", ctypes.c_int), ("modes", ctypes.c_void_p)
        ]

    class CrtcInfo(ctypes.Structure):
        _fields_ = [
            ("timestamp", ctypes.c_ulong), ("x", ctypes.c_int), ("y", ctypes.c_int),
            ("width", ctypes.c_uint), ("height", ctypes.c_uint),
            ("mode", ctypes.c_ulong), ("rotation", ctypes.c_ushort),
            ("noutput", ctypes.c_int), ("outputs", ctypes.POINTER(ctypes.c_ulong)),
            ("rotations", ctypes.c_ushort), ("npossible", ctypes.c_int),
            ("possible", ctypes.POINTER(ctypes.c_ulong))
        ]

    randr = ctypes.CDLL("libXrandr.so.2")
    randr.XRRGetScreenResourcesCurrent.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    randr.XRRGetScreenResourcesCurrent.restype = ctypes.POINTER(Resources)
    randr.XRRGetCrtcInfo.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(Resources), ctypes.c_ulong
    ]
    randr.XRRGetCrtcInfo.restype = ctypes.POINTER(CrtcInfo)
    randr.XRRFreeCrtcInfo.argtypes = [ctypes.POINTER(CrtcInfo)]
    randr.XRRFreeScreenResources.argtypes = [ctypes.POINTER(Resources)]

    def viewport():
        resources = randr.XRRGetScreenResourcesCurrent(display, root)
        active = []
        for index in range(resources.contents.ncrtc):
            info = randr.XRRGetCrtcInfo(display, resources, resources.contents.crtcs[index])
            if info.contents.mode:
                active.append((info.contents.x, info.contents.y,
                               info.contents.width, info.contents.height))
            randr.XRRFreeCrtcInfo(info)
        randr.XRRFreeScreenResources(resources)
        return active

    initial_viewport = viewport()
    assert initial_viewport == [
        (0, 0, int(os.environ["PHYSICAL_WIDTH"]), int(os.environ["PHYSICAL_HEIGHT"]))
    ], initial_viewport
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
        assert viewport() == initial_viewport, "Physical viewport panned into control desktop"
    x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
    x11.XCloseDisplay(display)
print("PASSWORDLESS_VNC_CLIP_POINTER_AND_FIXED_VIEWPORT=PASSED (emulated X server only)")
