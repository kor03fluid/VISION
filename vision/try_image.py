"""사진 한 장으로 ZERO 문구와 노트북 손 검출을 시험한다.

python -m vision.try_image 사진.jpg     → 찾은 물체와 걸린 시간을 출력하고 사진.boxes.jpg로 저장
"""

import argparse
import os
import sys
import time

import cv2
import numpy as np

from . import config
from .detector import DetectorError, SuperbDetector
from .hands import HandDetector
from .model import Frame
from .web import draw


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m vision.try_image")
    p.add_argument("photo")
    p.add_argument("--config", default="config.toml")
    a = p.parse_args(argv)
    try:
        cfg = config.load(a.config) if os.path.exists(a.config) else config.Config()
        image = cv2.imdecode(np.fromfile(a.photo, dtype=np.uint8), cv2.IMREAD_COLOR)  # 한글 경로 지원
        if image is None:
            sys.exit(f"사진을 읽을 수 없음: {a.photo}")
        frame = Frame(image, time.monotonic(), 1)
        zero = SuperbDetector(cfg.detector)
        local = HandDetector(cfg.hand) if cfg.hand.enabled else None
        found = []
        for name, d in (("ZERO", zero), ("노트북 손 검출", local)):
            if d is not None:
                start = time.monotonic()
                found.append((name, d.detect(frame), (time.monotonic() - start) * 1000))
        if local is not None:
            local.close()
    except (ValueError, OSError, DetectorError) as e:
        sys.exit(str(e))
    for name, boxes, ms in found:
        print(f"{name}: {ms:.0f} ms, {len(boxes)}개")
        for b in sorted(boxes, key=lambda b: -b.score):
            print(f"  {b.cls:9} {b.score:.2f}  ({b.x1:.0f}, {b.y1:.0f}) - ({b.x2:.0f}, {b.y2:.0f})")
    out = os.path.splitext(a.photo)[0] + ".boxes.jpg"
    cv2.imencode(".jpg", draw(frame, [b for _, boxes, _ in found for b in boxes]))[1].tofile(out)
    print("저장:", out)


if __name__ == "__main__":
    main()
