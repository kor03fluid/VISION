"""박스 목록 → 단계.

규칙(위에서부터 먼저 맞는 것):
  1 위험       플러그 꽂힘 + 날개 드러남 + 손이 가까움
  2 주의       플러그 꽂힘 + 날개 드러남
  3 확인 필요  플러그 모름 + 날개 드러남
  4 정상       그 밖

"5장 중 3장"은 단계가 아니라 신호(플러그, 날개, 손)마다 따로 센다. 단계에만 걸면 한 장짜리
오검출 "꽂힘"이 30초 기억에 들어가 거짓 경고가 이어지기 때문이다.

손은 ZERO와 노트북이 따로 찾고(update, update_hands) 따로 센다. 한쪽만 확인해도 손이 있는 것으로
본다. 플러그와 날개의 기억 시간은 ZERO가 본 장면의 시각으로만 흐른다. 노트북은 날개를 보지 못하므로,
노트북 장면이 쌓였다고 날개가 사라진 것으로 치면 안 된다.

손이 날개 자리에 있는 동안에는 날개 기억이 끝나지 않는다. 손이 날개를 가려 안 보이는 때가 가장
위험한 때이기 때문이다.
"""

from collections import deque

from .model import BLADE, HAND, PLUG_IN, PLUG_OUT, Judgement, Level, Plug


LOCAL_HAND = "local_hand"  # 노트북이 찾은 손. ZERO의 손(HAND)과 나눠 센다


def decide(plug, blade, hand_near):
    if not blade or plug is Plug.OUT:
        return Level.NORMAL
    if plug is Plug.UNKNOWN:
        return Level.CHECK
    return Level.DANGER if hand_near else Level.CAUTION


class Judge:
    def __init__(self, cfg):
        self.cfg = cfg
        self.level = Level.NORMAL
        self._hits = {k: deque(maxlen=cfg.window) for k in (PLUG_IN, PLUG_OUT, BLADE, HAND, LOCAL_HAND)}
        self._last_t = self._local_t = None    # ZERO, 노트북의 마지막 장면 시각
        self._in_t = self._out_t = self._blade_t = None  # 마지막으로 확인된 시각
        self._blade_boxes, self._blade_box_t = [], None  # 손 거리 계산용 날개 위치
        self._lower_since = None
        self._plug, self._blade = Plug.UNKNOWN, False    # ZERO의 마지막 장면까지로 본 상태

    def _confirmed(self, key):
        return sum(self._hits[key]) >= self.cfg.confirm

    def _within(self, seen, t, limit):
        return seen is not None and t - seen <= limit

    def update(self, boxes, t):
        c = self.cfg
        if self._last_t is not None and t - self._last_t > c.gap_reset_s:
            # 카메라가 멈췄다 돌아온 경우: 옛 장면을 "연속 장면"으로 세지 않는다
            for k in (PLUG_IN, PLUG_OUT, BLADE, HAND):
                self._hits[k].clear()
            self._lower_since = None
        self._last_t = t
        if self._local_t is not None and t - self._local_t > c.gap_reset_s:
            self._hits[LOCAL_HAND].clear()  # 노트북 손 검출이 멈춤: 마지막 손을 계속 믿지 않는다

        by = {k: [b for b in boxes if b.cls == k] for k in (PLUG_IN, PLUG_OUT, BLADE, HAND)}
        if by[BLADE]:
            self._blade_boxes, self._blade_box_t = by[BLADE], t
        elif not self._within(self._blade_box_t, t, c.blade_memory_s):
            self._blade_boxes = []

        for k in (PLUG_IN, PLUG_OUT, BLADE):
            self._hits[k].append(bool(by[k]))
        self._hits[HAND].append(self._near(by[HAND]))

        if self._confirmed(PLUG_IN):  # 둘 다 보이면 꽂힌 것으로 본다
            self._in_t, self._out_t = t, None
        elif self._confirmed(PLUG_OUT):
            self._in_t, self._out_t = None, t
        if self._confirmed(BLADE):
            self._blade_t = t

        if self._within(self._in_t, t, c.plug_in_memory_s):
            self._plug = Plug.IN
        elif self._within(self._out_t, t, c.plug_out_memory_s):
            self._plug = Plug.OUT
        else:
            self._plug = Plug.UNKNOWN
        self._blade = self._within(self._blade_t, t, c.blade_memory_s)
        if self._blade and self._hand():
            self._blade_t = self._blade_box_t = t
        return self._judge(t)

    def update_hands(self, boxes, t):
        """노트북이 찾은 손. 플러그와 날개는 ZERO가 마지막으로 본 상태를 쓴다."""
        if self._local_t is not None and t - self._local_t > self.cfg.gap_reset_s:
            self._hits[LOCAL_HAND].clear()
        self._local_t = t
        self._hits[LOCAL_HAND].append(self._near(boxes))
        return self._judge(t)

    def _near(self, hands):
        zones = [b.scaled(self.cfg.hand_zone_scale) for b in self._blade_boxes]
        return any(h.overlaps(z) for h in hands for z in zones)

    def _hand(self):
        return self._confirmed(HAND) or self._confirmed(LOCAL_HAND)

    def _judge(self, t):
        before, hand = self.level, self._hand()
        self._step(decide(self._plug, self._blade, hand), t)
        return Judgement(self.level, self._plug, self._blade, hand, self.level is not before)

    def _step(self, target, t):
        """올릴 때는 바로, 내릴 때는 조건이 lower_after_s 동안 사라져 있을 때만."""
        if target.rank >= self.level.rank:
            self.level, self._lower_since = target, None
        elif self._lower_since is None:
            self._lower_since = t
        elif t - self._lower_since >= self.cfg.lower_after_s:
            self.level, self._lower_since = target, None
