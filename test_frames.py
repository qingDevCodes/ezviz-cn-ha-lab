import unittest
from check_frames import inspect_frames


def check(times):
    return inspect_frames({"frames": [
        {"media_type": "video", "best_effort_timestamp_time": str(t)}
        for t in times
    ]})["continuous"]


class FrameTests(unittest.TestCase):
    def test_continuous(self):
        self.assertTrue(check(i / 5 for i in range(11)))

    def test_snapshot(self):
        self.assertFalse(check([0]))

    def test_brief(self):
        self.assertFalse(check(i / 50 for i in range(20)))

    def test_gap(self):
        self.assertFalse(check(list(range(10)) + [12]))

    def test_repeated_or_reversed(self):
        for end in (9, 8):
            self.assertFalse(check(list(range(10)) + [end]))

    def test_audio(self):
        self.assertFalse(inspect_frames({"frames": [{"media_type": "audio"}]})["continuous"])

    def test_bad_input(self):
        for bad in ("NaN", "inf", "N/A", None):
            with self.assertRaises(ValueError):
                check([bad])
        with self.assertRaises(ValueError):
            inspect_frames({})
