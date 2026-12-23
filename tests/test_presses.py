"""The light's press watch (presses.py -- user).

What must hold: a press is a button going down -- one held when the watch starts is waited out; the
first press is said once and the watch ends; it ends by itself after its time; a new watch replaces the
old, and a stopped one says nothing.
"""
from __future__ import annotations

import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import presses  # noqa: E402


class Buttons:
    """A mouse whose buttons are a list of states, one per look."""

    def __init__(self, states):
        self.states, self.looks = list(states), 0

    def __call__(self):
        self.looks += 1
        return self.states.pop(0) if self.states else False


class Watching(unittest.TestCase):
    def watch(self, states, seconds=1.0):
        pressed = threading.Event()
        said = []
        clock = iter(range(0, 10_000))

        def on_press():
            said.append(1)
            pressed.set()

        w = presses.Watch(down=Buttons(states))
        started = w.start(on_press, seconds, sleep=lambda _s: None, clock=lambda: next(clock) * 0.03)
        pressed.wait(2)
        return started, said, w

    def test_a_press_is_said_once(self):
        started, said, _ = self.watch([False, False, True, True, False, True])
        self.assertTrue(started)
        self.assertEqual(said, [1])

    def test_a_button_held_at_the_start_is_not_a_press(self):
        _, said, _ = self.watch([True, True, True])
        self.assertEqual(said, [])
        _, said, _ = self.watch([True, False, True])
        self.assertEqual(said, [1], "the press after the held one was missed")

    def test_it_ends_by_itself(self):
        _, said, _ = self.watch([False] * 5 + [True], seconds=0.06)
        self.assertEqual(said, [])

    def test_never_longer_than_the_longest(self):
        buttons = Buttons([False] * 100_000)
        w = presses.Watch(down=buttons)
        done = threading.Event()
        clock = iter(range(0, 1_000_000))
        w.start(lambda: None, 9999, sleep=lambda _s: None, clock=lambda: next(clock) * presses.EVERY)
        for _ in range(200):
            if w._stop is None:
                done.set()
                break
            threading.Event().wait(0.01)
        self.assertTrue(done.is_set())
        self.assertLessEqual(buttons.looks, presses.LONGEST / presses.EVERY + 3)

    def test_stopped_says_nothing(self):
        gate = threading.Event()
        said = []

        looks = []

        def down():                                 # up at the start, then down -- but only after the stop
            looks.append(1)
            if len(looks) == 1:
                return False
            gate.wait(1)
            return True

        w = presses.Watch(down=lambda: False)
        w._down = down
        w.start(lambda: said.append(1), 1, sleep=lambda _s: None)
        w.stop()
        gate.set()
        threading.Event().wait(0.1)
        self.assertEqual(said, [])


if __name__ == "__main__":
    unittest.main()
