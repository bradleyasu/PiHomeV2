"""Small JPEG thumbnails of uploaded photos, for the web app's photo grid.

A phone showing an album of full-size photos would pull megabytes per tile
from the Pi's single-threaded server; a thumbnail is a few KB. Each is made
once (JPEG "draft" mode decodes at a fraction of full size, so it is quick on
a Pi 3) and kept under cache/thumbs/, remade when the photo changes.
"""

import hashlib
import os

THUMB_DIR = "cache/thumbs"
THUMB_EDGE = 360


def thumb_path(file_path, root=THUMB_DIR):
    """Where *file_path*'s thumbnail lives; the name changes when the file does."""
    st = os.stat(file_path)
    key = f"{os.path.abspath(file_path)}|{st.st_mtime_ns}|{st.st_size}|{THUMB_EDGE}"
    return os.path.join(root, hashlib.sha1(key.encode()).hexdigest()[:20] + ".jpg")


def thumbnail(file_path, root=THUMB_DIR, edge=THUMB_EDGE):
    """Path of a JPEG at most *edge* px on its long side, made if missing. None on failure."""
    try:
        out = thumb_path(file_path, root)
    except OSError:
        return None
    if os.path.isfile(out):
        return out
    try:
        from PIL import Image, ImageOps
        with Image.open(file_path) as img:
            img.draft("RGB", (edge * 2, edge * 2))       # JPEG: decode at reduced scale
            img = ImageOps.exif_transpose(img)           # phone photos: honour rotation
            img.thumbnail((edge, edge))
            if img.mode not in ("RGB", "L"):
                img = img.convert("RGB")
            os.makedirs(root, exist_ok=True)
            tmp = out + ".tmp"
            img.save(tmp, "JPEG", quality=80, optimize=True)
            os.replace(tmp, out)
        return out
    except Exception:
        return None
