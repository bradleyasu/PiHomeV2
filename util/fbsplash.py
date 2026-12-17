"""Put the boot image on the screen the moment PiHome starts.

The boot splash service (``setup/pihome-splash.service``, fbi) is stopped as
PiHome's service starts, and Python and Kivy then take a while to draw anything,
so without this the console shows in between. Writing ``setup/splash.png``
straight to the framebuffer bridges that gap: it stays up until Kivy draws its
first frame, which is the startup card's, laid out the same.

Kivy-free and quick: the image is converted once to the framebuffer's own format
and kept under ``cache/``; later starts copy those bytes. Linux only, and any
failure just leaves the console showing, as before.
"""

import glob
import os
import sys

SPLASH = "setup/splash.png"
FB = "/dev/fb0"
CACHE_DIR = "cache"


def _read(path, default=None):
    try:
        with open(path) as f:
            return f.read().strip()
    except Exception:
        return default


def fb_geometry(sysfs="/sys/class/graphics/fb0"):
    """(width, height, bits per pixel, stride in bytes), or None."""
    size = _read(os.path.join(sysfs, "virtual_size"))
    bpp = _read(os.path.join(sysfs, "bits_per_pixel"))
    if not size or not bpp:
        return None
    w, h = (int(v) for v in size.split(","))
    bpp = int(bpp)
    stride = int(_read(os.path.join(sysfs, "stride"), 0) or w * bpp // 8)
    return w, h, bpp, stride


def convert(png, w, h, bpp, stride):
    """The image as framebuffer bytes: covered to w x h, 16 bit RGB565 or 32 bit BGRA."""
    from PIL import Image
    im = Image.open(png).convert("RGB")
    if im.size != (w, h):
        scale = max(w / im.width, h / im.height)
        im = im.resize((max(w, round(im.width * scale)), max(h, round(im.height * scale))))
        left, top = (im.width - w) // 2, (im.height - h) // 2
        im = im.crop((left, top, left + w, top + h))
    if bpp == 16:
        rgb = im.tobytes()
        try:
            import numpy as np
            a = np.frombuffer(rgb, dtype=np.uint8).reshape(h, w, 3).astype(np.uint16)
            v = ((a[..., 0] >> 3) << 11) | ((a[..., 1] >> 2) << 5) | (a[..., 2] >> 3)
            rows = v.astype("<u2").tobytes()
        except ImportError:
            out = bytearray(w * h * 2)
            for i in range(w * h):
                r, g, b = rgb[3 * i], rgb[3 * i + 1], rgb[3 * i + 2]
                v = ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)
                out[2 * i], out[2 * i + 1] = v & 0xFF, v >> 8
            rows = bytes(out)
        line = w * 2
    elif bpp == 32:
        rows = im.convert("RGBA").tobytes("raw", "BGRA")
        line = w * 4
    else:
        raise ValueError("%d bits per pixel" % bpp)
    if stride == line:
        return rows
    pad = b"\0" * (stride - line)
    return b"".join(rows[y * line:(y + 1) * line] + pad for y in range(h))


def show(png=SPLASH, fb=FB, cache_dir=CACHE_DIR, geometry=None):
    """Draw ``png`` on the framebuffer. True if it did."""
    if not sys.platform.startswith("linux") or not os.path.exists(fb):
        return False
    try:
        geo = geometry or fb_geometry()
        if geo is None:
            return False
        w, h, bpp, stride = geo
        st = os.stat(png)
        raw = os.path.join(cache_dir, "splash_fb_%dx%d_%d_%d_%d.raw" % (w, h, bpp, int(st.st_mtime), st.st_size))
        if os.path.exists(raw):
            with open(raw, "rb") as f:
                data = f.read()
        else:
            data = convert(png, w, h, bpp, stride)
            os.makedirs(cache_dir, exist_ok=True)
            for old in glob.glob(os.path.join(cache_dir, "splash_fb_*.raw")):
                os.remove(old)
            with open(raw, "wb") as f:
                f.write(data)
        _quiet_console()
        with open(fb, "wb") as f:
            f.write(data)
        return True
    except Exception as e:
        print("fbsplash: %s" % e, file=sys.stderr)
        return False


def _quiet_console():
    """Stop the console's cursor blinking over the image."""
    for path, text in (("/sys/class/graphics/fbcon/cursor_blink", "0"), ("/dev/tty1", "\033[?25l")):
        try:
            with open(path, "w") as f:
                f.write(text)
        except Exception:
            pass
