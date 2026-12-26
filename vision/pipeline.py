"""촬영 → 검출 → 판정 → 경고 → 기록. 기록과 화면은 경고가 나간 뒤에 처리한다.

두 갈래가 함께 돈다.
  ZERO    플러그, 날개, 손(장갑 포함). 클라우드라 답이 늦다. 한 장씩 기다리면 "5장 중 3장"을 채우는 데
          왕복 시간이 세 번 들기 때문에, 답을 기다리는 동안 다음 장면을 겹쳐 보내고 찍힌 순서대로 처리한다.
  노트북  손만 찾는다. 가장 최근에 ZERO가 알려 준 날개 자리와 비교한다.

고장 판단은 ZERO가 본 장면의 시각으로만 한다. 노트북 손 검출이 살아 있어도 ZERO가 멈추면
날개와 플러그를 모르는 상태이므로 신호를 끊어야 한다.
"""

import math
import sys
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor, wait

from .detector import RateLimited

BACKOFF_S = 0.5  # 검출이 실패한 뒤 다음 사진을 보내기까지
MIN_PARALLEL = 3
MIN_FPS = 2.0


class Pace:
    """ZERO로 보내는 속도.

    인터넷이나 서버가 느린데 많이 겹쳐 보내면 요청이 줄을 서서 답이 오히려 늦어진다. 실제로 답이 오는
    속도에 맞는 만큼만(답 오는 속도 × 가장 짧았던 왕복 시간, 조금 여유) 겹쳐 보낸다.
    """

    def __init__(self, cfg):
        self.fps, self._max = cfg.max_fps, cfg.parallel
        self._best = math.inf   # 가장 짧았던 왕복 시간
        self._done = deque()    # 최근 1초에 답이 온 시각
        self._slowed_t = -math.inf

    def finished(self, sent_t, now):
        self._best = min(self._best, now - sent_t)
        self._done.append(now)

    def parallel(self, now):
        while self._done and now - self._done[0] > 1.0:
            self._done.popleft()
        want = math.ceil(len(self._done) * self._best * 1.25) + 1 if self._done else 0
        return min(self._max, max(MIN_PARALLEL, want))

    def limited(self, sent_t, now):
        """요청 한도에 걸림. 같은 때 겹쳐 보낸 요청이 함께 실패해도 한 번만 늦춘다."""
        if sent_t > self._slowed_t:
            self.fps, self._slowed_t = max(min(MIN_FPS, self.fps), self.fps / 2), now


class Pipeline:
    def __init__(self, cfg, camera, detector, judge, alerter, log, hands=None):
        self.cfg = cfg
        self.camera, self.detector, self.judge = camera, detector, judge
        self.alerter, self.log, self.hands = alerter, log, hands
        self.latest = None        # 화면에 보여줄 (Frame, 박스 목록, Judgement)
        self.error = None
        self.hand_error = None
        self.latency_ms = 0.0     # 찍힌 때부터 Pod로 보낼 때까지(ZERO)
        self.hand_ms = 0.0        # 찍힌 때부터 Pod로 보낼 때까지(노트북 손 검출)
        self.fps = 0.0
        self.pace = Pace(cfg.detector)
        self._scene = None        # ZERO가 마지막으로 본 (장면 시각, 박스 목록)
        self._done_t = None
        self._lock = threading.Lock()  # 두 갈래가 판정과 경고를 번갈아 쓴다
        self._stop_evt = threading.Event()

    def run(self):
        watcher = None
        if self.hands is not None:
            watcher = threading.Thread(target=self._watch_hands, daemon=True, name="hands")
            watcher.start()
        try:
            self._run_scene()
        finally:
            self._stop_evt.set()
            if watcher is not None:
                watcher.join(2)

    # ── ZERO ──
    def _run_scene(self):
        pool = ThreadPoolExecutor(self.cfg.detector.parallel, thread_name_prefix="detect")
        pending, seq, due = deque(), 0, 0.0
        try:
            while not self._stop_evt.is_set():
                while pending and pending[0][1].done():
                    if not self._finish(*pending.popleft()):
                        due = max(due, time.monotonic() + BACKOFF_S)
                now = time.monotonic()
                room = len(pending) < self.pace.parallel(now)
                if room and now >= due:
                    frame = self.camera.wait_new(seq, timeout=0.05)
                    if frame is not None:
                        seq, due = frame.seq, now + 1.0 / self.pace.fps
                        pending.append((frame, pool.submit(self._detect, frame)))
                    continue
                timeout = min(0.5, due - now) if room else 0.5
                if pending:
                    wait([pending[0][1]], timeout)
                else:
                    self._stop_evt.wait(timeout)
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    def _detect(self, frame):
        sent = time.monotonic()
        try:
            return self.detector.detect(frame), sent, time.monotonic()
        except RateLimited as e:
            e.sent_t = sent
            raise

    def _finish(self, frame, future):
        try:
            boxes, sent, done = future.result()
            self.pace.finished(sent, done)
            self.step(frame, boxes)
            self.error = None
            return True
        except Exception as e:  # 판정이 멈추면 Alerter가 신호를 끊어 Pod가 고장을 알린다
            if isinstance(e, RateLimited):
                self.pace.limited(e.sent_t, time.monotonic())
            self.error = self._report("검출", e, self.error)
            return False

    def step(self, frame, boxes):
        with self._lock:
            j = self.judge.update(boxes, frame.t)
            self._scene = (frame.t, boxes)
            self.alerter.update(j, frame.t)
            self._show(frame, boxes, j)
        now = time.monotonic()
        self.latency_ms = (now - frame.t) * 1000
        if self._done_t is not None and now > self._done_t:
            inst = 1.0 / (now - self._done_t)
            self.fps = inst if not self.fps else self.fps * 0.9 + inst * 0.1
        self._done_t = now
        self.log.add(j, frame)
        return j

    # ── 노트북 손 검출 ──
    def _watch_hands(self):
        seq, gap = 0, 1.0 / self.cfg.hand.max_fps
        while not self._stop_evt.is_set():
            start = time.monotonic()
            frame = self.camera.wait_new(seq, timeout=0.1)
            if frame is None:
                continue
            seq = frame.seq
            try:
                self.step_hands(frame, self.hands.detect(frame))
                self.hand_error = None
            except Exception as e:  # ZERO도 손을 찾으므로 경고는 계속된다. 화면에는 고장을 알린다
                self.hand_error = self._report("손 검출", e, self.hand_error)
                self._stop_evt.wait(BACKOFF_S)
            # 카메라가 30장이면 다음 장면을 기다리는 것으로 충분하다. 더 빠른 카메라일 때만 쉰다
            self._stop_evt.wait(max(0.0, gap * 0.9 - (time.monotonic() - start)))

    def step_hands(self, frame, hands):
        with self._lock:
            if self._scene is None:  # 날개와 플러그를 한 번도 못 봤으면 초록을 켤 근거가 없다
                return None
            scene_t, boxes = self._scene
            j = self.judge.update_hands(hands, frame.t)
            self.alerter.update(j, scene_t)
            self._show(frame, boxes + hands, j)
        self.hand_ms = (time.monotonic() - frame.t) * 1000
        self.log.add(j, frame)
        return j

    def _show(self, frame, boxes, j):
        """ZERO의 답은 늦게 오므로, 화면이 과거 장면으로 되돌아가지 않게 단계만 바꾼다."""
        if self.latest is not None and frame.t < self.latest[0].t:
            frame, boxes = self.latest[:2]
        self.latest = (frame, boxes, j)

    @staticmethod
    def _report(what, e, before):
        msg = str(e) or type(e).__name__
        if msg != before:
            print(f"[{what}] {msg}", file=sys.stderr, flush=True)
        return msg

    def state(self):
        cam, latest, scene = self.camera.status(), self.latest, self._scene
        stale = latest is None or scene is None or time.monotonic() - scene[0] > self.cfg.alert.stale_s
        s = {"running": not stale, "camera": cam, "pod": self.alerter.pod.status(),
             "voice": {"error": self.alerter.voice.error},
             "error": self.error, "log_error": self.log.error,
             "fps": round(self.fps, 1), "latency_ms": round(self.latency_ms),
             "slowed_fps": self.pace.fps if self.pace.fps < self.cfg.detector.max_fps else None,
             "hands": None if self.hands is None else {"error": self.hand_error, "ms": round(self.hand_ms)},
             "events": self.log.events(limit=50)[::-1]}
        if not stale:  # 멈춘 뒤의 옛 단계는 보여주지 않는다
            j = latest[2]
            s.update(level=int(j.level), label=j.level.label, reason=j.reason)
        return s

    def stop(self):
        self._stop_evt.set()
