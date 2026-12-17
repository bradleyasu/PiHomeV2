"""Boot image to framebuffer bytes. Run: venv/bin/python -m unittest util.test_fbsplash"""

import os
import tempfile
import unittest

from PIL import Image

from util import fbsplash


class ConvertTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.png = os.path.join(self.dir, "s.png")
        im = Image.new("RGB", (4, 2), (255, 0, 0))
        im.putpixel((1, 0), (0, 255, 0))
        im.putpixel((2, 0), (0, 0, 255))
        im.save(self.png)

    def test_rgb565_little_endian(self):
        data = fbsplash.convert(self.png, 4, 2, 16, 8)
        self.assertEqual(len(data), 16)
        self.assertEqual(data[0:6], bytes([0x00, 0xF8, 0xE0, 0x07, 0x1F, 0x00]))

    def test_stride_padding(self):
        data = fbsplash.convert(self.png, 4, 2, 16, 10)
        self.assertEqual(len(data), 20)
        self.assertEqual(data[8:10], bytes(2))

    def test_bgra(self):
        data = fbsplash.convert(self.png, 4, 2, 32, 16)
        self.assertEqual(data[0:4], bytes([0, 0, 255, 255]))

    def test_cover_resize(self):
        self.assertEqual(len(fbsplash.convert(self.png, 2, 2, 16, 4)), 8)

    def test_show_writes_and_caches(self):
        fb = os.path.join(self.dir, "fb")
        open(fb, "wb").close()
        import sys
        real, sys.platform = sys.platform, "linux"
        try:
            ok = fbsplash.show(self.png, fb, os.path.join(self.dir, "c"), geometry=(4, 2, 16, 8))
        finally:
            sys.platform = real
        self.assertTrue(ok)
        self.assertEqual(os.path.getsize(fb), 16)
        self.assertEqual(len(os.listdir(os.path.join(self.dir, "c"))), 1)


if __name__ == "__main__":
    unittest.main()
