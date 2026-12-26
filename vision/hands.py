"""노트북에서 손만 빠르게 찾는다(MediaPipe Hand Landmarker).

맨손은 서버를 거치지 않아 빠르지만 장갑 낀 손은 거의 찾지 못한다. 장갑은 ZERO가 맡으므로
이것만 믿으면 안 된다. 날개와 플러그는 찾지 않는다.
"""

import hashlib
import os
import urllib.request

import cv2

from .model import HAND, Box

MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
             "hand_landmarker/float16/1/hand_landmarker.task")
MODEL_SHA256 = "fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1"
OFF_HINT = "노트북 손 검출 없이 ZERO만 쓰려면 config.toml의 [hand] enabled를 false로 바꾸세요"


def load_model(path):
    """모델 파일의 내용. 없으면 한 번 내려받아 path에 둔다."""
    if not os.path.exists(path):
        print("손 검출 모델을 내려받습니다(약 8MB, 처음 한 번).", flush=True)
        try:
            with urllib.request.urlopen(MODEL_URL, timeout=30) as r:
                data = r.read()
        except OSError as e:
            raise ValueError(f"손 검출 모델을 내려받지 못함: {e}\n{OFF_HINT}") from e
        if hashlib.sha256(data).hexdigest() != MODEL_SHA256:
            raise ValueError(f"내려받은 손 검출 모델이 원본과 다름\n{OFF_HINT}")
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path + ".part", "wb") as f:
            f.write(data)
        os.replace(path + ".part", path)
        return data
    with open(path, "rb") as f:
        return f.read()


class HandDetector:
    def __init__(self, cfg):
        data = load_model(cfg.model)
        try:
            import mediapipe as mp
            from mediapipe.tasks.python import BaseOptions, vision

            self._mp = mp
            self._marker = vision.HandLandmarker.create_from_options(vision.HandLandmarkerOptions(
                base_options=BaseOptions(model_asset_buffer=data),  # 경로로 주면 윈도우 한글 폴더에서 실패할 수 있다
                num_hands=cfg.max_hands, min_hand_detection_confidence=cfg.score,
                min_hand_presence_confidence=cfg.score))
        except (ImportError, OSError, RuntimeError, ValueError) as e:
            raise ValueError(f"노트북 손 검출을 시작하지 못함: {e}\n{OFF_HINT}") from e

    def detect(self, frame):
        h, w = frame.image.shape[:2]
        rgb = cv2.cvtColor(frame.image, cv2.COLOR_BGR2RGB)
        r = self._marker.detect(self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb))
        out = []
        for points, side in zip(r.hand_landmarks, r.handedness):
            xs, ys = [p.x * w for p in points], [p.y * h for p in points]
            out.append(Box(HAND, side[0].score, min(xs), min(ys), max(xs), max(ys)))
        return out

    def close(self):
        self._marker.close()
