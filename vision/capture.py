"""웹캠 → 사진. 가장 최근 장면 하나만 들고 있고, 흐린 장면은 버린다."""

import threading
import time

import cv2

from .model import Frame

RETRY_S = 2.0


def sharpness(image):
    """라플라시안 분산. 클수록 선명하다."""
    h, w = image.shape[:2]
    small = cv2.resize(image, (320, max(1, h * 320 // w)), interpolation=cv2.INTER_AREA)
    return float(cv2.Laplacian(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var())


class Camera(threading.Thread):
    """source: 카메라 번호(int) 또는 영상 파일 경로(str)."""

    def __init__(self, source, cfg):
        super().__init__(daemon=True, name="camera")
        self.source = source
        self.cfg = cfg
        self.error = "카메라 여는 중"
        self.sharpness = 0.0
        self.dropped = 0
        self._cond = threading.Condition()
        self._frame = None
        self._seq = 0
        self._accepted_t = 0.0
        self._stop_evt = threading.Event()

    def wait_new(self, after_seq, timeout):
        """after_seq보다 새 장면. 시간 안에 없으면 None."""
        with self._cond:
            self._cond.wait_for(lambda: self._frame is not None and self._frame.seq > after_seq, timeout)
            f = self._frame
            return f if f is not None and f.seq > after_seq else None

    def offer(self, image, t):
        self.sharpness = sharpness(image)
        # 단색에 가까운 배경은 늘 "흐림"으로 나올 수 있어 끝없이 버리지는 않는다
        if self.sharpness < self.cfg.blur_min and t - self._accepted_t < self.cfg.blur_max_skip_s:
            self.dropped += 1
            return
        self._accepted_t = t
        with self._cond:
            self._seq += 1
            self._frame = Frame(image, t, self._seq)
            self._cond.notify_all()

    def run(self):
        is_file = isinstance(self.source, str)
        while not self._stop_evt.is_set():
            cap = cv2.VideoCapture(self.source)
            try:
                if not cap.isOpened():
                    self.error = f"카메라를 열 수 없음: {self.source}"
                else:
                    self._read(cap, is_file)
            finally:
                cap.release()
            if is_file:
                return
            self._stop_evt.wait(RETRY_S)

    def _read(self, cap, is_file):
        c = self.cfg
        if not is_file:
            cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))  # USB 웹캠이 720p 30장을 내려면 필요
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, c.width)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, c.height)
            cap.set(cv2.CAP_PROP_FPS, c.fps)
        delay = 1.0 / (cap.get(cv2.CAP_PROP_FPS) or c.fps) if is_file else 0.0
        while not self._stop_evt.is_set():
            ok, image = cap.read()
            if not ok:
                self.error = "영상 끝" if is_file else "카메라 연결 끊김"
                return
            self.error = None
            self.offer(image, time.monotonic())
            if delay:
                self._stop_evt.wait(delay)

    def status(self):
        return {"error": self.error, "sharpness": round(self.sharpness, 1), "dropped": self.dropped}

    def stop(self):
        self._stop_evt.set()
