"""공식 SDK에 가짜 서버를 붙여, 실제로 나가는 요청과 받은 답의 해석을 확인한다."""

import base64
import json

import cv2
import httpx
import numpy as np
import pytest
from superb_ai import Client

from vision.config import DetectorCfg
from vision.detector import DetectorError, RateLimited, SuperbDetector
from vision.model import BLADE, HAND, Frame

FRAME = Frame(np.zeros((720, 1280, 3), dtype=np.uint8), 0.0, 1)


def detector(handler, **cfg):
    client = Client(tenant="team", api_key="test", max_retries=0, transport=httpx.MockTransport(handler))
    return SuperbDetector(DetectorCfg(**cfg), client)


def found(name, conf, x, y, w, h):
    return {"type": "bbox", "class_name": name, "confidence": conf,
            "geometry": {"type": "bbox", "x": x, "y": y, "w": w, "h": h}}


def reply(*predictions):
    return httpx.Response(200, json={"predictions": list(predictions),
                                     "image": {"width": 640, "height": 360}, "inference_ms": 80})


def test_zero_request_and_boxes():
    seen = {}

    def handler(req):
        seen["path"], seen["body"] = req.url.path, json.loads(req.content)
        return reply(found("Exposed fan blade", 0.8, 100, 50, 200, 100), found("hand", 0.3, 0, 0, 5, 5))

    boxes = detector(handler, send_width=640).detect(FRAME)
    assert seen["path"].endswith("/tenants/team/foundation-models/zero/predict")
    assert "exposed fan blade" in seen["body"]["text_prompts"] and seen["body"]["confidence"] == 0.5
    sent = cv2.imdecode(np.frombuffer(base64.b64decode(seen["body"]["image"]["image_b64"]), np.uint8), 1)
    assert sent.shape == (360, 640, 3)
    b, = boxes  # 기준보다 낮은 손은 빠진다
    assert (b.cls, b.x1, b.y1, b.x2, b.y2) == (BLADE, 200, 100, 600, 300)  # 원본 좌표


def test_gloved_hand_prompt_is_a_hand():
    def handler(req):
        assert {"hand", "gloved hand"} <= set(json.loads(req.content)["text_prompts"])
        return reply(found("gloved hand", 0.9, 1, 2, 3, 4))

    assert [b.cls for b in detector(handler).detect(FRAME)] == [HAND]


def test_rate_limit_is_told_apart():
    with pytest.raises(RateLimited):
        detector(lambda r: httpx.Response(429, json={"error": {"code": "X", "message": "m"}})).detect(FRAME)


def test_deployed_model():
    def handler(req):
        assert req.url.path.endswith("/deployments/abc/predict")
        return reply(dict(found("hand", 0.9, 1, 2, 3, 4), class_id=4))

    assert [b.cls for b in detector(handler, provider="deployment", deployment_id="abc").detect(FRAME)] == [HAND]


def test_unknown_name_is_an_error():
    with pytest.raises(DetectorError, match="toaster"):
        detector(lambda r: reply(found("toaster", 0.9, 0, 0, 9, 9))).detect(FRAME)


@pytest.mark.parametrize("status,text", [(401, "API 키"), (403, "관리자"), (429, "한도"), (503, "준비 중"), (500, "오류")])
def test_server_errors_are_explained(status, text):
    with pytest.raises(DetectorError, match=text):
        detector(lambda r: httpx.Response(status, json={"error": {"code": "X", "message": "m"}})).detect(FRAME)


def test_timeout_is_explained():
    def handler(req):
        raise httpx.ReadTimeout("slow")

    with pytest.raises(DetectorError, match="연결"):
        detector(handler).detect(FRAME)


@pytest.mark.parametrize("cfg", [{"provider": "yolo"}, {"provider": "deployment"}, {"prompts": {"hand": "hand"}},
                                 {"prompts": {**DetectorCfg().prompts, "hand": ["hand", 3]}}])
def test_bad_config(cfg):
    with pytest.raises(ValueError):
        SuperbDetector(DetectorCfg(**cfg), client=object())


def test_missing_key(monkeypatch):
    monkeypatch.delenv("SUPERB_AI_API_KEY", raising=False)
    monkeypatch.setenv("SUPERB_AI_TENANT", "team")
    with pytest.raises(ValueError, match="SUPERB_AI_API_KEY"):
        SuperbDetector(DetectorCfg())
