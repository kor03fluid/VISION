"""단계 → Pod 신호와 음성.

단계가 바뀌면 즉시, 그 밖에는 0.5초마다 Pod에 보낸다. 카메라, 인터넷, 서버가 멈춰 판정의 근거가 된
장면이 stale_s보다 오래되면 신호를 끊는다. 그러면 Pod가 1.5초 뒤 스스로 고장을 알린다. 멈춘 화면을 근거로
초록을 계속 켜 두지 않기 위해서다.
"""

import threading
import time

from .model import Level

MESSAGES = {
    Level.DANGER: "손을 빼세요",
    Level.CAUTION: "플러그를 먼저 뽑으세요",
    Level.CHECK: "플러그를 보여주세요",
}


class Alerter:
    def __init__(self, cfg, pod, voice, clock=time.monotonic):
        self.cfg, self.pod, self.voice, self.clock = cfg, pod, voice, clock
        pod.on_button = self.mute
        self._lock = threading.Lock()
        self._n = 0
        self._signal = None        # 마지막 (단계, 손 가까움)
        self._updated = None       # 마지막 판정의 근거가 된 장면 시각
        self._spoken = {}          # 단계 -> 마지막으로 말한 시각
        self._muted_until = 0.0
        self._stop_evt = threading.Event()
        self._thread = threading.Thread(target=self._beat, daemon=True, name="heartbeat")

    def start(self):
        self._thread.start()

    def update(self, j, frame_t):
        now = self.clock()
        signal = (j.level, j.level is Level.CHECK and j.hand_near)
        with self._lock:
            self._updated = frame_t
            if now - frame_t > self.cfg.stale_s:  # 근거가 오래됐으면 단계가 바뀌어도 알리지 않는다
                return
            if signal != self._signal:
                self._signal = signal
                self._send()
        self._speak(j.level, now)

    def _send(self):
        level, hand = self._signal
        self._n += 1
        msg = {"s": int(level), "n": self._n}
        if hand:
            msg["h"] = 1
        self.pod.send(msg)

    def heartbeat(self):
        with self._lock:
            if self._updated is not None and self.clock() - self._updated <= self.cfg.stale_s:
                self._send()

    def _beat(self):
        while not self._stop_evt.wait(self.cfg.heartbeat_s):
            self.heartbeat()

    def _speak(self, level, now):
        text = MESSAGES.get(level)
        if text is None or now - self._spoken.get(level, float("-inf")) < self.cfg.voice_repeat_s:
            return
        if level is Level.CAUTION and now < self._muted_until:
            return
        if self.voice.speak(text, urgent=level is Level.DANGER):
            self._spoken[level] = now

    def mute(self):
        """Pod 버튼: 주의 음성만 끈다. 위험 음성과 부저는 끌 수 없다."""
        self._muted_until = self.clock() + self.cfg.mute_s

    def stop(self):
        self._stop_evt.set()
        self.voice.stop()
