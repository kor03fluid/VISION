import pytest

from vision.config import JudgeCfg
from vision.fake import SCENARIOS, boxes_at
from vision.judge import Judge, decide
from vision.model import BLADE, HAND, PLUG_IN, PLUG_OUT, Box, Level, Plug

IN = Box(PLUG_IN, 0.9, 900, 500, 960, 550)
OUT = Box(PLUG_OUT, 0.9, 900, 600, 960, 650)
FAN = Box(BLADE, 0.9, 400, 200, 600, 400)      # 20% 키우면 380~620
NEAR = Box(HAND, 0.9, 610, 250, 700, 350)      # 날개와는 안 겹치고 키운 영역과만 겹침
FAR = Box(HAND, 0.9, 630, 250, 700, 350)


class Run:
    """초당 10장으로 장면을 넣는다."""

    def __init__(self):
        self.judge, self.t, self.last = Judge(JudgeCfg()), 0.0, None

    def feed(self, boxes, seconds=None, frames=None):
        for _ in range(frames or round(seconds * 10)):
            self.last = self.judge.update(boxes, self.t)
            self.t += 0.1
        return self.last.level


@pytest.mark.parametrize("plug,blade,hand,level", [
    (Plug.IN, True, True, Level.DANGER), (Plug.IN, True, False, Level.CAUTION),
    (Plug.UNKNOWN, True, True, Level.CHECK), (Plug.UNKNOWN, True, False, Level.CHECK),
    (Plug.OUT, True, True, Level.NORMAL), (Plug.IN, False, True, Level.NORMAL),
    (Plug.UNKNOWN, False, False, Level.NORMAL)])
def test_rules(plug, blade, hand, level):
    assert decide(plug, blade, hand) is level


def test_danger_on_third_frame_with_hand():
    r = Run()
    assert r.feed([IN, FAN], 1) is Level.CAUTION
    assert r.feed([IN, FAN, NEAR], frames=2) is Level.CAUTION
    assert r.feed([IN, FAN, NEAR], frames=1) is Level.DANGER
    assert r.last.changed


def test_hand_outside_zone_is_not_danger():
    assert Run().feed([IN, FAN, FAR], 2) is Level.CAUTION


def test_single_false_plug_is_not_remembered():
    r = Run()
    r.feed([FAN], 1)
    r.feed([FAN, IN], frames=1)
    assert r.feed([FAN], 2) is Level.CHECK


def test_level_falls_only_after_one_second():
    r = Run()
    r.feed([IN, FAN, NEAR], 1)
    # 손 신호는 최근 5장에서 빠지는 데 0.3초, 그 뒤 1초
    assert r.feed([IN, FAN], 1.2) is Level.DANGER
    assert r.feed([IN, FAN], 0.2) is Level.CAUTION


def test_both_plugs_visible_counts_as_plugged():
    assert Run().feed([IN, OUT, FAN], 1) is Level.CAUTION


def test_unplugging_clears_caution():
    r = Run()
    r.feed([IN, FAN], 1)
    assert r.feed([OUT, FAN], 2) is Level.NORMAL
    assert r.last.plug is Plug.OUT


def test_hidden_plug_becomes_check_within_40s():
    r = Run()
    r.feed([IN, FAN], 5)
    assert r.feed([FAN], 29) is Level.CAUTION
    assert r.feed([FAN], 11) is Level.CHECK


def test_unplugged_memory_is_shorter():
    r = Run()
    r.feed([OUT, FAN], 1)
    assert r.feed([FAN], 9) is Level.NORMAL
    assert r.feed([FAN], 2) is Level.CHECK


def test_blade_hidden_briefly_keeps_danger():
    r = Run()
    r.feed([IN, FAN, NEAR], 1)
    assert r.feed([IN, NEAR], 2) is Level.DANGER


def test_hand_covering_blade_keeps_danger_until_it_leaves():
    r = Run()
    r.feed([IN, FAN, NEAR], 1)
    assert r.feed([IN, NEAR], 20) is Level.DANGER
    assert r.feed([IN], 4) is Level.NORMAL


def test_hand_away_from_blade_does_not_extend_memory():
    r = Run()
    r.feed([IN, FAN, FAR], 1)
    assert r.feed([IN, FAR], 4) is Level.NORMAL


def test_old_frames_do_not_count_after_camera_gap():
    r = Run()
    r.feed([FAN], frames=2)
    r.t += 10
    assert r.feed([FAN], frames=1) is Level.NORMAL


def test_demo_scenario_shows_every_level():
    r, seen = Run(), []
    for i in range(10 * sum(s for s, _ in SCENARIOS["demo"])):
        r.feed(boxes_at("demo", i / 10), frames=1)
        if not seen or seen[-1] is not r.last.level:
            seen.append(r.last.level)
    assert seen == [Level.NORMAL, Level.CHECK, Level.CAUTION, Level.DANGER, Level.CAUTION, Level.NORMAL]
