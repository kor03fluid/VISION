"""촬영 → 검출 → 판정 → 경고 → 기록. 기록과 화면은 경고가 나간 뒤에 처리한다.

검출은 클라우드에서 하므로 답이 올 때까지 시간이 걸린다. 한 장씩 기다리면 "5장 중 3장"을 채우는 데
왕복 시간이 세 번 들기 때문에, 답을 기다리는 동안 다음 장면을 겹쳐 보낸다. 답은 찍힌 순서대로 처리한다.
"""

import sys
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor, wait

BACKOFF_S = 0.5  # 검출이 실패한 뒤 다음 사진을 보내기까지


class Pipeline:
    def __init__(self, cfg, camera, detector, judge, alerter, log):
        self.cfg = cfg
        self.camera, self.detector, self.judge = camera, detector, judge
        self.alerter, self.log = alerter, log
        self.latest = None        # (Frame, 박스 목록, Judgement)
        self.error = None
        self.latency_ms = 0.0     # 찍힌 때부터 Pod로 보낼 때까지
        self.fps = 0.0
        self._done_t = None
        self._stop_evt = threading.Event()

    def run(self):
        c = self.cfg.detector
        pool = ThreadPoolExecutor(c.parallel, thread_name_prefix="detect")
        pending, seq, due = deque(), 0, 0.0
        try:
            while not self._stop_evt.is_set():
                while pending and pending[0][1].done():
                    if not self._finish(*pending.popleft()):
                        due = max(due, time.monotonic() + BACKOFF_S)
                now = time.monotonic()
                room = len(pending) < c.parallel
                if room and now >= due:
                    frame = self.camera.wait_new(seq, timeout=0.05)
                    if frame is not None:
                        seq, due = frame.seq, now + 1.0 / c.max_fps
                        pending.append((frame, pool.submit(self.detector.detect, frame)))
                    continue
                timeout = min(0.5, due - now) if room else 0.5
                if pending:
                    wait([pending[0][1]], timeout)
                else:
                    self._stop_evt.wait(timeout)
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    def _finish(self, frame, future):
        try:
            self.step(frame, future.result())
            self.error = None
            return True
        except Exception as e:  # 판정이 멈추면 Alerter가 신호를 끊어 Pod가 고장을 알린다
            msg = str(e) or type(e).__name__
            if msg != self.error:
                print(f"[검출] {msg}", file=sys.stderr, flush=True)
            self.error = msg
            return False

    def step(self, frame, boxes):
        j = self.judge.update(boxes, frame.t)
        self.alerter.update(j, frame.t)
        now = time.monotonic()
        self.latency_ms = (now - frame.t) * 1000
        if self._done_t is not None and now > self._done_t:
            inst = 1.0 / (now - self._done_t)
            self.fps = inst if not self.fps else self.fps * 0.9 + inst * 0.1
        self._done_t = now
        self.latest = (frame, boxes, j)
        self.log.add(j, frame)
        return j

    def state(self):
        cam, latest = self.camera.status(), self.latest
        stale = latest is None or time.monotonic() - latest[0].t > self.cfg.alert.stale_s
        s = {"running": not stale, "camera": cam, "pod": self.alerter.pod.status(),
             "voice": {"error": self.alerter.voice.error},
             "error": self.error, "log_error": self.log.error,
             "fps": round(self.fps, 1), "latency_ms": round(self.latency_ms),
             "events": self.log.events(limit=50)[::-1]}
        if not stale:  # 멈춘 뒤의 옛 단계는 보여주지 않는다
            j = latest[2]
            s.update(level=int(j.level), label=j.level.label, reason=j.reason)
        return s

    def stop(self):
        self._stop_evt.set()
