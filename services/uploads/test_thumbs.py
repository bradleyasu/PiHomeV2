"""venv/bin/python -m unittest services.uploads.test_thumbs"""
import os
import tempfile
import unittest

from PIL import Image

from services.uploads.thumbs import thumb_path, thumbnail


class ThumbTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.photo = os.path.join(self.dir, "big.png")
        Image.new("RGBA", (2000, 1000), (200, 100, 50, 255)).save(self.photo)

    def test_makes_a_small_jpeg_once(self):
        root = os.path.join(self.dir, "thumbs")
        out = thumbnail(self.photo, root)
        with Image.open(out) as t:
            self.assertEqual(t.format, "JPEG")
            self.assertEqual(max(t.size), 360)
        mtime = os.stat(out).st_mtime_ns
        self.assertEqual(thumbnail(self.photo, root), out)
        self.assertEqual(os.stat(out).st_mtime_ns, mtime)

    def test_changed_photo_gets_a_new_thumbnail(self):
        root = os.path.join(self.dir, "thumbs")
        first = thumb_path(self.photo, root)
        Image.new("RGB", (500, 500)).save(self.photo)
        self.assertNotEqual(thumb_path(self.photo, root), first)

    def test_not_an_image(self):
        bad = os.path.join(self.dir, "x.jpg")
        open(bad, "w").write("nope")
        self.assertIsNone(thumbnail(bad, os.path.join(self.dir, "thumbs")))


if __name__ == "__main__":
    unittest.main()
