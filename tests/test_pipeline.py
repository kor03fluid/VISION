"""가짜 카메라와 검출기로 전체 흐름을 돌린다."""

import json
import threading
import time
import urllib.error
import urllib.request

import numpy as np
import pytest

from vision.alert import Alerter
from vision.capture import Camera
from vision.config import CameraCfg, Config, DetectorCfg
from vision.detector import RateLimited
from vision.fake import FakeCamera
from vision.judge import Judge
from vision.logger import EventLog
from vision.model import BLADE, HAND, PLUG_IN, Box
from vision.pipeline import Pace, Pipeline
from vision.web import host_allowed, serve

BOXES = [Box(PLUG_IN, 0.9, 900, 500, 960, 550), Box(BLADE, 0.9, 400, 200, 600, 400),
         Box(HAND, 0.9, 500, 250, 700, 350)]


class Pod:
    def __init__(self):
        self.sent = []

    def send(self, msg):
        self.sent.append((time.monotonic(), msg))

    def status(self):
        return {"connected": True, "error": None}


class Voice:
    error = None

    def speak(self, *a, **k):
        return True

    def stop(self):
        pass


class SlowDetector:
    """클라우드처럼 늦게, 순서를 뒤섞어 답한다."""

    def __init__(self, delays=(0.3, 0.1, 0.2)):
        self.delays, self.calls, self.fail = delays, 0, False

    def detect(self, frame):
        self.calls += 1
        time.sleep(self.delays[self.calls % len(self.delays)])
        if self.fail:
            raise RuntimeError("서버 멈춤")
        return BOXES


@pytest.fixture
def rig(tmp_path):
    cfg = Config()
    cfg.detector.max_fps = 10.0
    cfg.alert.stale_s = 0.6
    log, pod, det = EventLog(str(tmp_path)), Pod(), SlowDetector()
    alerter = Alerter(cfg.alert, pod, Voice())
    p = Pipeline(cfg, FakeCamera(30), det, Judge(cfg.judge), alerter, log)
    alerter.start()
    thread = threading.Thread(target=p.run, daemon=True)
    thread.start()
    yield p, pod, det, log
    p.stop()
    alerter.stop()
    thread.join(2)
    assert not thread.is_alive()
    log.close()


def until(cond, timeout=4.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


def test_frames_are_judged_in_order_and_overlapped(rig):
    p, pod, det, _ = rig
    seqs, judge, update = [], p.judge, p.judge.update
    judge.update = lambda boxes, t: seqs.append(t) or update(boxes, t)
    start = time.monotonic()
    assert until(lambda: any(m["s"] == 2 for _, m in pod.sent))
    # 한 장씩 기다리면 평균 0.2초 × 3장 이상. 겹쳐 보내면 더 많은 장면을 처리한다
    assert until(lambda: len(seqs) >= 12, timeout=2.0), f"{len(seqs)}장 / {time.monotonic() - start:.1f}초"
    assert seqs == sorted(seqs)


def test_failure_cuts_signal_and_recovers(rig):
    p, pod, det, _ = rig
    assert until(lambda: p.state()["running"])
    det.fail = True
    assert until(lambda: not p.state()["running"])
    state = p.state()
    assert "level" not in state and state["error"] == "서버 멈춤"
    time.sleep(0.3)
    n = len(pod.sent)
    time.sleep(0.8)
    assert len(pod.sent) == n  # Pod가 스스로 고장을 알리게 된다
    det.fail = False
    assert until(lambda: p.state()["running"] and p.error is None)


def test_event_is_saved_and_served(rig, tmp_path):
    p, _, _, log = rig
    server = serve(p, log, "127.0.0.1", 0)
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        assert until(lambda: [e for e in log.events() if e["level"] == "위험"])
        ev = [e for e in log.events() if e["level"] == "위험"][0]
        time.sleep(0.2)
        state = json.load(urllib.request.urlopen(base + "/api/state"))
        assert state["label"] == "위험" and state["events"]
        assert urllib.request.urlopen(f"{base}/{ev['photo']}").read(2) == b"\xff\xd8"
        table = urllib.request.urlopen(base + "/events.csv").read().decode("utf-8-sig")
        assert table.startswith("번호,시각,단계") and "위험" in table
        assert "정비 안전모" in urllib.request.urlopen(base + "/").read().decode()
        for path in ("/photos/../events.jsonl", "/photos/9999.jpg"):
            with pytest.raises(urllib.error.HTTPError):
                urllib.request.urlopen(base + path)
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(urllib.request.Request(base + "/api/state", headers={"Host": "evil.example"}))
    finally:
        server.shutdown()
    lines = [json.loads(x) for x in open(f"{log.dir}/events.jsonl", encoding="utf-8")]
    assert [x["id"] for x in lines] == list(range(1, len(lines) + 1))


def test_host_check():
    assert host_allowed("localhost:8000") and host_allowed("192.168.0.3:8000") and host_allowed("[::1]:8000")
    assert not host_allowed("evil.example:8000") and not host_allowed(None)


def test_blurry_frames_are_dropped_but_not_forever():
    cam = Camera(0, CameraCfg())
    noise = np.random.default_rng(0).integers(0, 255, (720, 1280, 3), dtype=np.uint8)
    flat = np.full((720, 1280, 3), 90, dtype=np.uint8)
    cam.offer(noise, 10.0)
    cam.offer(flat, 10.1)
    assert cam.dropped == 1 and cam.wait_new(0, 0).seq == 1
    cam.offer(flat, 10.4)
    assert cam.wait_new(1, 0).seq == 2


class Hands:
    def __init__(self):
        self.boxes, self.fail = [], False

    def detect(self, frame):
        time.sleep(0.01)
        if self.fail:
            raise RuntimeError("손 모델 멈춤")
        return self.boxes


@pytest.fixture
def both(tmp_path):
    """ZERO는 0.5초 걸리고 손을 못 본다. 손은 노트북만 본다."""
    cfg = Config()
    cfg.alert.stale_s = 1.0
    log, pod, det, hands = EventLog(str(tmp_path)), Pod(), SlowDetector((0.5,)), Hands()
    detect = det.detect
    det.detect = lambda f: [b for b in detect(f) if b.cls != HAND]
    alerter = Alerter(cfg.alert, pod, Voice())
    p = Pipeline(cfg, FakeCamera(30), det, Judge(cfg.judge), alerter, log, hands)
    alerter.start()
    thread = threading.Thread(target=p.run, daemon=True)
    thread.start()
    yield p, pod, det, hands
    p.stop()
    alerter.stop()
    thread.join(3)
    assert not thread.is_alive()
    log.close()


def test_laptop_hand_is_faster_than_zero_round_trip(both):
    p, pod, _, hands = both
    assert until(lambda: pod.sent and pod.sent[-1][1]["s"] == 1)
    start = time.monotonic()
    hands.boxes = [BOXES[2]]
    assert until(lambda: pod.sent[-1][1]["s"] == 2)
    assert next(t for t, m in pod.sent if m["s"] == 2) - start < 0.4
    assert p.state()["hands"]["error"] is None


def test_nothing_is_sent_before_zero_has_seen_anything(both):
    _, pod, _, _ = both
    time.sleep(0.3)  # 노트북 손 검출은 이미 돌고 있다
    assert pod.sent == []


def test_laptop_hands_do_not_hide_a_dead_zero(both):
    p, pod, det, hands = both
    assert until(lambda: p.state()["running"])
    det.fail = True
    assert until(lambda: not p.state()["running"])
    time.sleep(0.2)
    n = len(pod.sent)
    hands.boxes = [BOXES[2]]
    time.sleep(0.8)
    assert len(pod.sent) == n


def test_dead_laptop_detector_is_shown_and_zero_goes_on(both):
    p, _, _, hands = both
    assert until(lambda: p.state()["running"])
    hands.fail = True
    assert until(lambda: p.state()["hands"]["error"] == "손 모델 멈춤")
    time.sleep(0.5)
    assert p.state()["running"]


def test_view_does_not_jump_back_in_time(both):
    p, _, _, _ = both
    assert until(lambda: p.latest is not None)
    seqs = []
    for _ in range(100):
        seqs.append(p.latest[0].seq)
        time.sleep(0.01)
    assert seqs == sorted(seqs) and seqs[-1] > seqs[0]


def test_rate_limit_slows_down_once_per_burst():
    pace = Pace(DetectorCfg())
    pace.limited(10.0, 10.5)
    pace.limited(10.1, 10.6)  # 함께 떠 있던 요청
    assert pace.fps == 7.5
    for t in range(11, 20):
        pace.limited(t, t + 0.5)
    assert pace.fps == 2.0


def test_overlap_follows_what_the_network_delivers():
    pace = Pace(DetectorCfg())
    assert pace.parallel(0.0) == 3
    for i in range(15):                      # 빠른 망: 초당 15장, 왕복 0.4초
        pace.finished(i / 15, i / 15 + 0.4)
    assert pace.parallel(1.35) == 9
    slow = Pace(DetectorCfg())
    for i in range(4):                       # 느린 망: 초당 4장만 돌아옴
        slow.finished(i / 4, i / 4 + 0.4)
    assert slow.parallel(1.2) == 3


def test_rate_limited_answer_reaches_pace(rig):
    p, _, det, _ = rig

    def limited(frame):
        raise RateLimited("요청 한도 초과")

    det.detect = limited
    assert until(lambda: p.state()["slowed_fps"] == 5.0)
