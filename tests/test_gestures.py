import math
import random

import pytest

from cocganimetbotu.device.base import NotSupported
from cocganimetbotu.device.touch import ACTION_DOWN, ACTION_MOVE, ACTION_UP, AdbInputTouch, GestureEngine


class Sink:
    def __init__(self):
        self.events = []
        self.keys = []

    def pointer(self, action, pid, p):
        self.events.append((action, pid, p))

    def key(self, name):
        self.keys.append(name)


def engine():
    sink = Sink()
    slept = []
    return GestureEngine(sink, sleep=slept.append, rng=random.Random(0)), sink, slept


def test_tap_is_down_then_up_with_press_time():
    g, sink, slept = engine()
    g.tap((0.3, 0.4))
    assert [e[0] for e in sink.events] == [ACTION_DOWN, ACTION_UP]
    assert all(e[2] == (0.3, 0.4) for e in sink.events)
    assert 0.04 <= sum(slept) <= 0.09


def test_drag_interpolates_and_spreads_time():
    g, sink, slept = engine()
    g.drag([(0.1, 0.5), (0.5, 0.5)], 400)
    actions = [e[0] for e in sink.events]
    assert actions[0] == ACTION_DOWN and actions[-1] == ACTION_UP
    assert set(actions[1:-1]) == {ACTION_MOVE}
    pts = [e[2] for e in sink.events]
    assert all(math.dist(a, b) <= GestureEngine.MOVE_STEP + 1e-9 for a, b in zip(pts, pts[1:]))
    assert sum(slept) == pytest.approx(0.4, rel=0.05)


def test_pinch_out_uses_two_fingers_moving_closer():
    g, sink, _ = engine()
    g.pinch((0.5, 0.5), 0.4, 200)
    downs = [e for e in sink.events if e[0] == ACTION_DOWN]
    ups = [e for e in sink.events if e[0] == ACTION_UP]
    assert {e[1] for e in downs} == {0, 1} and {e[1] for e in ups} == {0, 1}
    d_start = math.dist(downs[0][2], downs[1][2])
    d_end = math.dist(ups[0][2], ups[1][2])
    assert d_end == pytest.approx(d_start * 0.4, rel=1e-6)


def test_pinch_in_moves_fingers_apart():
    g, sink, _ = engine()
    g.pinch((0.5, 0.5), 2.0, 200)
    downs = [e for e in sink.events if e[0] == ACTION_DOWN]
    ups = [e for e in sink.events if e[0] == ACTION_UP]
    assert math.dist(ups[0][2], ups[1][2]) > math.dist(downs[0][2], downs[1][2])


def test_adb_input_commands():
    cmds = []
    t = AdbInputTouch(cmds.append, (1280, 720))
    t.tap((0.5, 0.5))
    t.hold((0.25, 0.25), 300)
    t.drag([(0.0, 0.0), (0.5, 0.5), (1.0, 1.0)], 200)
    t.key("back")
    assert cmds == [
        "input tap 640 360",
        "input swipe 320 180 320 180 300",
        "input swipe 0 0 1279 719 200",
        "input keyevent 4",
    ]
    with pytest.raises(NotSupported):
        t.pinch((0.5, 0.5), 0.5, 200)
