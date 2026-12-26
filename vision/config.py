"""설정. 기본값은 여기 있고, config.toml에 적은 값이 덮어쓴다."""

import tomllib
from dataclasses import dataclass, field, fields


@dataclass
class CameraCfg:
    width: int = 1280
    height: int = 720
    fps: int = 30
    blur_min: float = 20.0       # 라플라시안 분산이 이보다 작으면 흐린 장면. 실제 카메라로 조정
    blur_max_skip_s: float = 0.3  # 흐려도 이 시간 넘게는 연달아 버리지 않는다


@dataclass
class DetectorCfg:
    provider: str = "zero"       # "zero" 또는 "deployment"
    deployment_id: str = ""
    score: float = 0.5
    max_fps: float = 15.0        # 1초에 보내는 사진 수. 요청 한도에 걸리면 자동으로 낮춘다
    parallel: int = 12           # 답을 기다리는 동안 겹쳐 보내는 요청 수의 상한. 느린 망에서는 덜 보낸다
    timeout_s: float = 3.0
    send_width: int = 1280
    jpeg_quality: int = 85
    prompts: dict = field(default_factory=lambda: {
        "plug_in": "power plug inserted into an outlet",
        "plug_out": "unplugged power plug",
        "blade": "exposed fan blade",
        "guard": "fan guard grille",
        "hand": ["hand", "gloved hand"],
    })


@dataclass
class HandCfg:
    """노트북 손 검출(맨손용). ZERO의 손 검출과 함께 쓴다."""

    enabled: bool = True
    score: float = 0.5
    max_hands: int = 4
    max_fps: float = 30.0
    model: str = "models/hand_landmarker.task"  # 없으면 처음 실행할 때 내려받는다


@dataclass
class JudgeCfg:
    window: int = 5
    confirm: int = 3
    hand_zone_scale: float = 1.2
    lower_after_s: float = 1.0
    blade_memory_s: float = 2.0
    plug_in_memory_s: float = 30.0
    plug_out_memory_s: float = 10.0
    gap_reset_s: float = 3.0     # 장면이 이만큼 끊기면 "연속 장면" 세기를 처음부터


@dataclass
class AlertCfg:
    port: str = "auto"           # "auto", "none", "COM5", "/dev/ttyACM0"
    baud: int = 115200
    heartbeat_s: float = 0.5
    stale_s: float = 3.0         # 판정 근거가 이보다 오래되면 신호를 끊어 Pod가 고장을 알리게 한다
    voice: bool = True
    voice_repeat_s: float = 5.0
    mute_s: float = 10.0


@dataclass
class WebCfg:
    host: str = "127.0.0.1"
    port: int = 8000


@dataclass
class Config:
    camera: CameraCfg = field(default_factory=CameraCfg)
    detector: DetectorCfg = field(default_factory=DetectorCfg)
    hand: HandCfg = field(default_factory=HandCfg)
    judge: JudgeCfg = field(default_factory=JudgeCfg)
    alert: AlertCfg = field(default_factory=AlertCfg)
    web: WebCfg = field(default_factory=WebCfg)
    log_dir: str = "logs"


def load(path):
    with open(path, "rb") as f:
        return from_dict(tomllib.load(f))


def from_dict(data):
    cfg = Config()
    _apply(cfg, data, "")
    return cfg


def _apply(obj, data, prefix):
    known = {f.name for f in fields(obj)}
    for key, value in data.items():
        name = prefix + key
        if key not in known:
            raise ValueError(f"config: 모르는 항목 {name}")
        current = getattr(obj, key)
        if hasattr(current, "__dataclass_fields__"):
            if not isinstance(value, dict):
                raise ValueError(f"config: {name}은 [{name}] 묶음이어야 함")
            _apply(current, value, name + ".")
            continue
        if isinstance(current, float) and type(value) is int:
            value = float(value)
        if type(value) is not type(current):
            raise ValueError(f"config: {name}은 {type(current).__name__} 값이어야 함")
        setattr(obj, key, value)
