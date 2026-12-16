"""venv/bin/python -m unittest services.wallpaper.test_shufflebag"""
import random
import unittest

from services.wallpaper.shufflebag import ShuffleBag


class ShuffleBagTest(unittest.TestCase):
    def test_every_image_once_per_round(self):
        names = ["a.jpg", "b.jpg", "c.jpg", "d.jpg", "e.jpg"]
        bag = ShuffleBag(random.Random(1))
        for _ in range(4):
            self.assertEqual(sorted(bag.next(names) for _ in names), names)

    def test_no_repeat_across_rounds_and_not_in_order(self):
        names = [f"{i}.jpg" for i in range(6)]
        bag = ShuffleBag(random.Random(3))
        seq = [bag.next(names) for _ in range(60)]
        self.assertTrue(all(x != y for x, y in zip(seq, seq[1:])))
        self.assertNotEqual(seq[:6], names)

    def test_added_and_removed_images(self):
        bag = ShuffleBag(random.Random(5))
        first = [bag.next(["a", "b", "c"]) for _ in range(2)]
        rest = ["a", "b", "c", "new"]
        left = {n for n in rest if n not in first}
        got = {bag.next(rest) for _ in range(len(left))}
        self.assertEqual(got, left)                  # the new one joins this round
        self.assertIsNone(bag.next([]))
        bag2 = ShuffleBag(random.Random(2))
        bag2.next(["a", "b", "c"])
        self.assertIn(bag2.next(["a"]), ["a"])     # deleted ones are skipped

    def test_single_image(self):
        bag = ShuffleBag()
        self.assertEqual([bag.next(["only"]) for _ in range(3)], ["only"] * 3)


if __name__ == "__main__":
    unittest.main()
