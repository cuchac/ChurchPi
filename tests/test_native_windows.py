"""Check visible native OpenLP window placement through X11, across processes."""
import ctypes as c
import os
import time


class Attributes(c.Structure):
    _fields_ = [
        ("x", c.c_int), ("y", c.c_int), ("width", c.c_int), ("height", c.c_int),
        ("border_width", c.c_int), ("depth", c.c_int), ("visual", c.c_void_p),
        ("root", c.c_ulong), ("window_class", c.c_int), ("bit_gravity", c.c_int),
        ("win_gravity", c.c_int), ("backing_store", c.c_int),
        ("backing_planes", c.c_ulong), ("backing_pixel", c.c_ulong),
        ("save_under", c.c_int), ("colormap", c.c_ulong), ("map_installed", c.c_int),
        ("map_state", c.c_int), ("all_event_masks", c.c_long),
        ("your_event_mask", c.c_long), ("do_not_propagate_mask", c.c_long),
        ("override_redirect", c.c_int), ("screen", c.c_void_p)
    ]


x11 = c.CDLL("libX11.so.6")
x11.XOpenDisplay.argtypes = [c.c_char_p]
x11.XOpenDisplay.restype = c.c_void_p
display = x11.XOpenDisplay(os.environ["DISPLAY"].encode())
assert display
x11.XDefaultRootWindow.argtypes = [c.c_void_p]
x11.XDefaultRootWindow.restype = c.c_ulong
root = x11.XDefaultRootWindow(display)
x11.XQueryTree.argtypes = [
    c.c_void_p, c.c_ulong, c.POINTER(c.c_ulong), c.POINTER(c.c_ulong),
    c.POINTER(c.POINTER(c.c_ulong)), c.POINTER(c.c_uint)
]
x11.XFetchName.argtypes = [c.c_void_p, c.c_ulong, c.POINTER(c.c_void_p)]
x11.XFree.argtypes = [c.c_void_p]
x11.XGetWindowAttributes.argtypes = [c.c_void_p, c.c_ulong, c.POINTER(Attributes)]
x11.XTranslateCoordinates.argtypes = [
    c.c_void_p, c.c_ulong, c.c_ulong, c.c_int, c.c_int,
    c.POINTER(c.c_int), c.POINTER(c.c_int), c.POINTER(c.c_ulong)
]


def windows(parent, depth=0):
    result = []
    root_return, parent_return = c.c_ulong(), c.c_ulong()
    children, count = c.POINTER(c.c_ulong)(), c.c_uint()
    if not x11.XQueryTree(display, parent, c.byref(root_return), c.byref(parent_return),
                          c.byref(children), c.byref(count)):
        return result
    ids = list(children[:count.value])
    if children:
        x11.XFree(children)
    for window in ids:
        title = c.c_void_p()
        if x11.XFetchName(display, window, c.byref(title)) and title:
            name = c.string_at(title).decode(errors="replace")
            x11.XFree(title)
            attributes = Attributes()
            if x11.XGetWindowAttributes(display, window, c.byref(attributes)) and attributes.map_state == 2:
                x, y, child = c.c_int(), c.c_int(), c.c_ulong()
                x11.XTranslateCoordinates(display, window, root, 0, 0,
                                           c.byref(x), c.byref(y), c.byref(child))
                result.append((name, x.value, y.value, attributes.width, attributes.height))
        if depth < 2:
            result.extend(windows(window, depth + 1))
    return result


physical = (0, 0, int(os.environ["PHYSICAL_WIDTH"]), int(os.environ["PHYSICAL_HEIGHT"]))
control_x, control_y = int(os.environ["CONTROL_X"]), int(os.environ["CONTROL_Y"])
control_width, control_height = int(os.environ["CONTROL_WIDTH"]), int(os.environ["CONTROL_HEIGHT"])
found = []
for _ in range(100):
    found = windows(root)
    projection = [w for w in found if w[0] == "Display Window" and w[1:] == physical]
    operator = [w for w in found if w[0].startswith("OpenLP") and
                w[1] >= control_x and w[2] >= control_y and
                w[1] + w[3] <= control_x + control_width and
                w[2] + w[4] <= control_y + control_height]
    if projection and operator:
        print("Native HDMI window:", projection)
        print("Virtual operator window:", operator)
        break
    time.sleep(0.1)
else:
    raise AssertionError(f"Native/control window placement failed: {found}")
x11.XCloseDisplay.argtypes = [c.c_void_p]
x11.XCloseDisplay(display)
