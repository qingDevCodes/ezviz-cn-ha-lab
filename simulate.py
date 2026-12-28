"""Run deterministic scenarios without a camera, credentials, or wall-clock waits."""
import heapq
from dataclasses import dataclass
from typing import Callable

from playback import Playback


@dataclass
class Alarm:
    callback: Callable[[], None] | None

    def cancel(self):
        self.callback = None


class ManualClock:
    def __init__(self):
        self.now = 0
        self._seq = 0
        self._queue = []

    def call_later(self, delay, callback):
        self._seq += 1
        alarm = Alarm(callback)
        heapq.heappush(self._queue, (self.now + delay, self._seq, alarm))
        return alarm

    def advance(self, seconds):
        if seconds < 0:
            raise ValueError("cannot go back in time")
        end = self.now + seconds
        while self._queue and self._queue[0][0] <= end:
            self.now, _, alarm = heapq.heappop(self._queue)
            if alarm.callback is not None:
                alarm.callback()
        self.now = end


class FakeSource:
    def __init__(self):
        self.starts = self.stops = 0

    def start(self, on_frame, on_error):
        self.starts += 1
        self.frame, self.fail = on_frame, on_error

    def stop(self):
        self.stops += 1


def demo():
    scenarios = {
        "manual close": ["poll", "play", "play", 2, "frame", "close", 120],
        "no first frame": ["play", 15, "frame", 120],
        "disconnected": ["play", "frame", "fail", 120],
        "silent stream": ["play", "frame", 10, 120],
        "time limit": ["play"] + ["frame", 8] * 8,
    }
    for name, events in scenarios.items():
        clock = ManualClock()
        source = FakeSource()
        player = Playback(lambda: source, clock=clock)
        history = [player.state]
        for event in events:
            if isinstance(event, int):
                clock.advance(event)
            elif event == "play":
                player.manual_play()
            elif event == "close":
                player.close()
            elif event != "poll":
                getattr(source, event)()
            if player.state != history[-1]:
                history.append(player.state)
        print(f"{name:16} {' -> '.join(history)} "
              f"(starts={source.starts}, stops={source.stops})")


if __name__ == "__main__":
    demo()
