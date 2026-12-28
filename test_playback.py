import unittest
from unittest.mock import Mock

from playback import Playback
from simulate import FakeSource, ManualClock


class PlaybackTests(unittest.TestCase):
    def setUp(self):
        self.clock = ManualClock()
        self.src = FakeSource()
        self.factory = Mock(return_value=self.src)
        self.p = Playback(self.factory, clock=self.clock)

    def check_stopped(self, state):
        self.clock.advance(3600)
        self.assertEqual(self.p.state, state)
        self.assertEqual((self.src.starts, self.src.stops), (1, 1))
        self.factory.assert_called_once_with()

    def test_passive_reads(self):
        for _ in range(10):
            self.assertEqual(self.p.state, "idle")
            self.clock.advance(60)
        self.factory.assert_not_called()

    def test_duplicate_click_and_close(self):
        self.assertTrue(self.p.manual_play())
        self.assertFalse(self.p.manual_play())
        self.src.frame()
        self.assertEqual(self.p.state, "playing")
        self.assertFalse(self.p.manual_play())
        self.p.close()
        self.p.close()
        self.check_stopped("idle")

    def test_close_before_first_frame(self):
        self.p.manual_play()
        self.p.close()
        self.src.frame()
        self.src.fail()
        self.check_stopped("idle")

    def test_first_frame_deadline(self):
        self.p.manual_play()
        self.clock.advance(14)
        self.assertEqual(self.p.state, "starting")
        self.clock.advance(1)
        self.src.frame()
        self.check_stopped("first_frame_timeout")

    def test_stall_resets_on_frame(self):
        self.p.manual_play()
        for _ in range(3):
            self.src.frame()
            self.clock.advance(9)
        self.assertEqual(self.p.state, "playing")
        self.clock.advance(1)
        self.check_stopped("stalled")

    def test_limit_includes_startup(self):
        self.p.manual_play()
        self.clock.advance(12)
        for _ in range(6):
            self.src.frame()
            self.clock.advance(8)
        self.check_stopped("limit")

    def test_disconnect_and_explicit_restart(self):
        self.p.manual_play()
        self.src.frame()
        self.src.fail()
        self.check_stopped("failed")
        new = FakeSource()
        self.factory.return_value = new
        self.assertTrue(self.p.manual_play())
        self.src.frame()
        self.src.fail()
        self.assertEqual(self.p.state, "starting")
        new.frame()
        self.p.close()
        self.assertEqual(new.stops, 1)

    def test_factory_failure(self):
        self.factory.side_effect = RuntimeError
        self.p.manual_play()
        self.clock.advance(600)
        self.factory.assert_called_once_with()
        self.assertEqual(self.p.state, "failed")

    def test_partial_start_failure(self):
        self.src.start = Mock(side_effect=RuntimeError)
        self.p.manual_play()
        self.clock.advance(600)
        self.src.start.assert_called_once()
        self.assertEqual(self.src.stops, 1)
        self.assertEqual(self.p.state, "failed")

    def test_stop_callback(self):
        self.p.manual_play()
        self.src.stop = Mock(side_effect=self.src.fail)
        self.p.close()
        self.src.stop.assert_called_once()
        self.assertEqual(self.p.state, "idle")

    def test_stop_failure_blocks_new_source(self):
        self.p.manual_play()
        self.src.stop = Mock(side_effect=RuntimeError)
        self.p.close()
        self.assertEqual(self.p.state, "release_failed")
        self.assertFalse(self.p.manual_play())
        self.factory.assert_called_once_with()

    def test_invalid_limits(self):
        for invalid in (0, -1, float("inf"), float("nan")):
            with self.assertRaises(ValueError):
                Playback(self.factory, clock=self.clock, limit=invalid)
