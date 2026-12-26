"""모듈 사이에 오가는 값."""

from dataclasses import dataclass
from enum import Enum, IntEnum

import numpy as np

PLUG_IN = "plug_in"      # 콘센트에 꽂힌 플러그
PLUG_OUT = "plug_out"    # 뽑힌 플러그
BLADE = "blade"          # 안전망 없이 드러난 날개
GUARD = "guard"          # 날개를 덮고 있는 안전망(판정에는 쓰지 않음)
HAND = "hand"
CLASSES = (PLUG_IN, PLUG_OUT, BLADE, GUARD, HAND)  # 플랫폼에서 라벨링할 때도 같은 이름을 쓴다


class Level(IntEnum):
    """값은 Pod에 보내는 s와 같다. 위험한 정도의 순서는 rank를 쓴다."""

    NORMAL = 0
    CAUTION = 1
    DANGER = 2
    CHECK = 3

    @property
    def rank(self):
        return {Level.NORMAL: 0, Level.CHECK: 1, Level.CAUTION: 2, Level.DANGER: 3}[self]

    @property
    def label(self):
        return {Level.NORMAL: "정상", Level.CHECK: "확인 필요",
                Level.CAUTION: "주의", Level.DANGER: "위험"}[self]


class Plug(Enum):
    IN = "꽂힘"
    OUT = "뽑힘"
    UNKNOWN = "모름"


@dataclass(frozen=True)
class Box:
    cls: str
    score: float
    x1: float
    y1: float
    x2: float
    y2: float

    def scaled(self, k):
        """중심은 그대로 두고 가로와 세로를 k배로."""
        cx, cy = (self.x1 + self.x2) / 2, (self.y1 + self.y2) / 2
        w, h = (self.x2 - self.x1) * k / 2, (self.y2 - self.y1) * k / 2
        return Box(self.cls, self.score, cx - w, cy - h, cx + w, cy + h)

    def overlaps(self, o):
        return self.x1 < o.x2 and o.x1 < self.x2 and self.y1 < o.y2 and o.y1 < self.y2


@dataclass(frozen=True)
class Frame:
    image: np.ndarray  # BGR
    t: float           # 찍힌 시각(time.monotonic)
    seq: int


@dataclass(frozen=True)
class Judgement:
    level: Level
    plug: Plug
    blade: bool      # 날개가 드러나 있음(기억 포함)
    hand_near: bool
    changed: bool    # 이번 장면에서 단계가 바뀜

    @property
    def reason(self):
        parts = [f"플러그 {self.plug.value}"]
        parts.append("날개 드러남" if self.blade else "날개 안 보임")
        if self.hand_near:
            parts.append("손이 가까움")
        return " + ".join(parts)
