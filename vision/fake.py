"""가짜 검출값. 모델과 카메라 없이 판정, 경고, 기록, 화면을 시험한다."""

import threading
import time

import numpy as np

from .model import BLADE, GUARD, HAND, PLUG_IN, PLUG_OUT, Box, Frame

_plug_in = Box(PLUG_IN, 0.9, 980, 480, 1040, 530)
_plug_out = Box(PLUG_OUT, 0.9, 900, 600, 960, 650)
_blade = Box(BLADE, 0.9, 420, 160, 820, 560)
_guard = Box(GUARD, 0.9, 400, 140, 840, 580)
_hand_near = Box(HAND, 0.9, 760, 420, 940, 620)
_hand_far = Box(HAND, 0.9, 80, 540, 240, 700)

# 이름: [(초, 보이는 물체)]
SCENARIOS = {
    "demo": [
        (4, [_guard, _hand_far]),              # 정상
        (5, [_blade, _hand_far]),              # 확인 필요
        (5, [_blade, _plug_in, _hand_far]),    # 주의
        (5, [_blade, _plug_in, _hand_near]),   # 위험
        (5, [_blade, _plug_in, _hand_far]),    # 주의
        (6, [_blade, _plug_out, _hand_near]),  # 정상
        (12, [_guard]),                        # 뽑힘 기억이 끝날 때까지
    ],
    "plug_hidden": [                           # 꽂힌 플러그가 화면 밖으로 40초
        (5, [_blade, _plug_in]),
        (40, [_blade]),
    ],
}


def boxes_at(scenario, t):
    steps = SCENARIOS[scenario]
    t %= sum(s for s, _ in steps)
    for seconds, boxes in steps:
        if t < seconds:
            return boxes
        t -= seconds
    return []


class FakeCamera:
    """빈 화면을 일정 간격으로 낸다."""

    def __init__(self, fps=10.0):
        self._gap = 1.0 / fps
        self._t0 = time.monotonic()
        self._stop_evt = threading.Event()
        self._image = np.full((720, 1280, 3), 48, dtype=np.uint8)

    def start(self):
        pass

    def wait_new(self, after_seq, timeout):
        now = time.monotonic()
        due = self._t0 + (after_seq + 1) * self._gap
        if due > now and self._stop_evt.wait(min(due - now, timeout)):
            return None
        now = time.monotonic()
        seq = int((now - self._t0) / self._gap + 1e-6)
        return Frame(self._image, now, seq) if seq > after_seq else None

    def status(self):
        return {"error": None, "sharpness": 0.0, "dropped": 0}

    def stop(self):
        self._stop_evt.set()


class FakeDetector:
    def __init__(self, scenario):
        self.scenario = scenario
        self._t0 = None

    def detect(self, frame):
        if self._t0 is None:
            self._t0 = frame.t
        return boxes_at(self.scenario, max(0.0, frame.t - self._t0))
