"""사진 → 박스 목록. Superb AI 플랫폼의 비전 모델을 쓴다(공식 SDK superb-ai).

provider = "zero"        ZERO에 물체를 글로 적어 보내 찾는다. 학습이 필요 없다.
provider = "deployment"  플랫폼에서 직접 학습해 배포한 모델을 쓴다. ZERO가 플러그의 꽂힘과
                         뽑힘을 잘 구분하지 못할 때를 위한 것이다.

사진은 인터넷으로 Superb AI 서버에 보내진다. 인증은 환경 변수로만 받는다:
SUPERB_AI_API_KEY, SUPERB_AI_TENANT
"""

import base64

import cv2

from .model import BLADE, CLASSES, HAND, PLUG_IN, PLUG_OUT, Box


class DetectorError(Exception):
    """화면에 그대로 보여줄 수 있는 검출 실패 이유."""


class RateLimited(DetectorError):
    """요청 한도 초과. Pipeline이 보내는 속도를 낮춘다."""


def encode(image, width, quality):
    """(base64 JPEG, 원본으로 되돌릴 배율)"""
    h, w = image.shape[:2]
    scale = 1.0
    if w > width:
        scale = w / width
        image = cv2.resize(image, (width, round(h / scale)), interpolation=cv2.INTER_AREA)
    ok, jpg = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise DetectorError("사진을 JPEG로 바꾸지 못함")
    return base64.b64encode(jpg.tobytes()).decode(), scale


def to_boxes(predictions, names, scale, score_min):
    """names: 서버가 돌려주는 이름(소문자) → 우리 클래스."""
    out = []
    for p in predictions:
        cls = names.get((p.class_name or "").strip().lower())
        if cls is None:  # 조용히 버리면 위험한 물체를 놓친 채 초록이 켜질 수 있다
            raise DetectorError(f"모르는 이름의 검출 결과: {p.class_name!r}. config.toml의 이름을 확인하세요")
        if p.confidence < score_min:
            continue
        g = p.geometry
        if g.type != "bbox":
            raise DetectorError(f"박스가 아닌 검출 결과: {g.type}")
        out.append(Box(cls, p.confidence, g.x * scale, g.y * scale,
                       (g.x + g.w) * scale, (g.y + g.h) * scale))
    return out


def explain(e):
    """SDK 예외 → 사용자가 할 일을 알 수 있는 문장."""
    import superb_ai as s

    for kind, text in ((s.AuthenticationError, "API 키가 맞지 않음(SUPERB_AI_API_KEY 확인)"),
                       (s.ForbiddenError, "권한 없음(ZERO와 배포 모델은 워크스페이스 관리자만 사용)"),
                       (s.NotFoundError, "모델을 찾지 못함(SUPERB_AI_TENANT와 deployment_id 확인)"),
                       (s.UnavailableError, "모델이 준비 중이거나 운영 시간이 아님"),
                       (s.RateLimitError, "요청 한도 초과(보내는 속도를 자동으로 낮춤)"),
                       (s.APIConnectionError, "Superb AI 서버에 연결하지 못했거나 응답이 늦음")):
        if isinstance(e, kind):
            return f"{text} · {e}"
    return f"Superb AI 오류 · {e}"


class SuperbDetector:
    def __init__(self, cfg, client=None):
        self.cfg = cfg
        if cfg.provider == "zero":
            # 한 물체를 여러 문구로 찾을 수 있다: hand = ["hand", "gloved hand"]
            prompts = {c: [t] if isinstance(t, str) else t for c, t in cfg.prompts.items()}
            missing = [c for c in (PLUG_IN, PLUG_OUT, BLADE, HAND) if not prompts.get(c)]
            unknown = [c for c in prompts if c not in CLASSES]
            if missing or unknown:
                raise ValueError(f"config: detector.prompts에 없는 항목 {missing}, 모르는 항목 {unknown}")
            if not all(isinstance(t, str) and t.strip() for ts in prompts.values() for t in ts):
                raise ValueError("config: detector.prompts에는 문구나 문구 목록을 적어야 함")
            self._texts = [t for ts in prompts.values() for t in ts]
            self._names = {t.strip().lower(): c for c, ts in prompts.items() for t in ts}
            if len(self._names) != len(self._texts):
                raise ValueError("config: detector.prompts에 같은 문구가 두 번 있음")
        elif cfg.provider == "deployment":
            if not cfg.deployment_id:
                raise ValueError("config: detector.deployment_id가 비어 있음")
            self._names = {c: c for c in CLASSES}  # 플랫폼에서도 이 다섯 이름으로 라벨링한다
        else:
            raise ValueError(f'config: detector.provider는 "zero" 또는 "deployment": {cfg.provider}')
        self._client = client or self._connect()

    def _connect(self):
        from superb_ai import Client

        try:  # 늦게 온 답은 쓸모가 없으므로 다시 시도하지 않고 다음 장면을 보낸다
            return Client(timeout=self.cfg.timeout_s, max_retries=0)
        except ValueError as e:
            raise ValueError(
                "Superb AI 인증 정보가 없습니다. 환경 변수 SUPERB_AI_API_KEY와 SUPERB_AI_TENANT를 설정하세요.\n"
                f"키 없이 시험하려면: python -m vision --fake demo\n({e})") from e

    def detect(self, frame):
        from superb_ai import APIError, RateLimitError

        c = self.cfg
        data, scale = encode(frame.image, c.send_width, c.jpeg_quality)
        try:
            if c.provider == "zero":
                r = self._client.foundation.predict(
                    "zero", image={"image_b64": data}, text_prompts=self._texts,
                    confidence=c.score)
            else:
                r = self._client.deployments.predict(c.deployment_id, image_b64=data, confidence=c.score)
        except APIError as e:
            raise (RateLimited if isinstance(e, RateLimitError) else DetectorError)(explain(e)) from e
        return to_boxes(r.predictions, self._names, scale, c.score)
