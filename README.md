# VISION: 선풍기 정비 안전모

안전모 카메라로 플러그, 날개, 손을 보고 끼임 위험을 착용자에게 알립니다. 플러그, 날개, 손은 Superb AI의 비전 모델 ZERO가 찾고, 맨손은 노트북에서도 따로 찾아 더 빨리 경고합니다. 위험 단계는 노트북의 규칙이 정합니다.

> 시연용 보조 장치입니다. 정비할 때는 반드시 플러그를 먼저 뽑으세요.

```
웹캠 → capture ┬→ detector(Superb AI ZERO: 플러그, 날개, 손) ┬→ judge → alert → Left Pod, 음성
               └→ hands(노트북 MediaPipe: 맨손) ────────────┘        └→ logger, web
```

| 손 | 찾는 곳 | 손이 보인 뒤 위험 신호까지 |
|---|---|---|
| 맨손 | 노트북과 ZERO 가운데 먼저 찾은 쪽 | 약 0.1초 |
| 장갑 낀 손 | ZERO | 왕복 0.2초일 때 0.4초, 0.4초일 때 0.6초, 0.8초일 때 1.2초 |

ZERO의 왕복 시간은 가정한 값이고 웹캠 지연은 빠져 있습니다. 실제 서버에서는 아직 재지 못했습니다.

## 바로 실행하기

Python 3.12 이상이 필요합니다. 예전에 `opencv-python`을 설치한 환경이라면 새 가상환경에서 설치하세요. MediaPipe가 쓰는 `opencv-contrib-python`과 겹칩니다.

```bash
pip install -r requirements.txt
```

카메라, API 키, Pod 없이 가짜 검출값으로 네 단계를 모두 봅니다. 화면은 http://127.0.0.1:8000 입니다.

```bash
python -m vision --fake demo --port none
```

## 실제 카메라로 실행하기

1. 환경 변수 `SUPERB_AI_API_KEY`와 `SUPERB_AI_TENANT`(워크스페이스 이름)를 설정합니다. 키를 파일에 적어 저장소에 올리지 마세요.
2. 작업대 사진으로 ZERO와 노트북이 무엇을 찾는지 확인하고, `config.toml`의 `[detector.prompts]` 문구를 다듬습니다. 시연에 쓸 장갑을 낀 사진도 꼭 넣어 보세요. 처음 실행할 때 손 검출 모델(약 8MB)을 `models/`에 내려받습니다.

   ```bash
   python -m vision.try_image 사진.jpg
   ```

3. 실행합니다. Pod 포트를 자동으로 못 찾으면 `--port COM5`처럼 적습니다.

   ```bash
   python -m vision
   ```

**카메라 사진은 인터넷으로 Superb AI 서버에 보내집니다.** 다른 사람이 찍히지 않게 하세요. ZERO는 워크스페이스 관리자만 쓸 수 있고, 운영 시간이 아니면 응답하지 않습니다. 사진은 1초에 15장까지 보내며, 요청 한도에 걸리거나 인터넷이 느리면 자동으로 덜 보냅니다.

ZERO가 플러그의 꽂힘과 뽑힘을 구분하지 못하면, 플랫폼에서 `plug_in`, `plug_out`, `blade`, `guard`, `hand` 다섯 이름으로 라벨링하고 학습해 배포한 뒤 `provider = "deployment"`와 `deployment_id`를 적습니다.

## 판정 규칙

위에서부터 먼저 맞는 단계를 씁니다. 기준값은 `config.toml`에서 바꿉니다.

| 단계 | 조건 | Left Pod | 음성 |
|---|---|---|---|
| 위험 | 플러그 꽂힘 + 날개 드러남 + 손이 가까움 | 빨강, 부저, 진동 | 손을 빼세요 |
| 주의 | 플러그 꽂힘 + 날개 드러남 | 노랑 | 플러그를 먼저 뽑으세요 |
| 확인 필요 | 플러그 모름 + 날개 드러남 | 파랑, 손이 가까우면 짧은 부저 | 플러그를 보여주세요 |
| 정상 | 그 밖의 경우 | 초록 | 없음 |

카메라, 인터넷, 서버가 멈추면 초록을 유지하지 않고 신호를 끊습니다. Pod는 1.5초 뒤 파랑을 빠르게 깜빡여 고장을 알립니다. 노트북 손 검출만 멈추면 ZERO로 계속 경고하고 화면에 알립니다.

## 알려진 한계

- **노트북은 장갑 낀 손을 거의 못 찾습니다.** 공개 사진에서 공장 고무장갑은 150개 중 1개, 의료용 장갑은 42개 중 3개만 찾았습니다. 장갑은 ZERO에 달려 있는데, ZERO의 장갑 검출율은 아직 재지 못했습니다.
- **화면 끝에 잘린 맨손도 잘 놓칩니다.** 온전히 보이는 손은 74%, 잘린 손은 14%를 찾았습니다. 손이 화면 안에 들어오도록 카메라를 아래로 향하게 답니다.
- **날개 자리는 ZERO의 답이 와야 바뀝니다.** 고개를 빨리 돌리면 그동안 손과 날개의 거리가 어긋날 수 있습니다.
- **손이 날개를 가리면 마지막으로 본 날개 자리를 기준으로 경고를 유지합니다.** 그 상태에서 고개를 돌려 화면 속 손의 위치가 크게 바뀌면 약 3초 뒤 경고가 풀릴 수 있습니다. 반대로 안전망을 다시 끼우는 동안에는 손을 뗄 때까지 경고가 남을 수 있습니다.

## Left Pod

`firmware/pod`를 Arduino IDE로 올립니다. 보드는 ESP32C3 Dev Module, USB CDC On Boot는 Enabled, 라이브러리는 ArduinoJson 7과 FastLED 3입니다. 먼저 `config.h`의 핀 번호와 부저, LED 종류를 실제 배선과 맞추고 `PINS_CONFIRMED`를 1로 바꿔야 컴파일됩니다.

| 방향 | 한 줄 | 뜻 |
|---|---|---|
| PC → Pod | `{"s":2,"n":153}` | s 단계(0 정상, 1 주의, 2 위험, 3 확인 필요), n 순번 |
| PC → Pod | `{"s":3,"n":154,"h":1}` | 확인 필요인데 손이 가까움 |
| Pod → PC | `{"b":1}` | 버튼. 주의 음성만 10초 끔 |

하우징과 밴드 어댑터 STL은 [hkt_true](https://github.com/kor03fluid/hkt_true/tree/main/hailo/hailo)에 있습니다.

## 시험

```bash
pip install -r requirements-dev.txt
python -m pytest
```

## 출처

- `vision/pod.py`의 재연결 구조, `vision/logger.py`의 쓰기 스레드, `vision/web.py`의 Host 확인은 [CLIKA_1](https://github.com/kor03fluid/CLIKA_1)의 `pc/squadlink`를 고쳐 쓴 것입니다.
- 검출은 [superb-ai](https://pypi.org/project/superb-ai/) SDK(Apache-2.0)를, 노트북 손 검출은 [MediaPipe](https://github.com/google-ai-edge/mediapipe)(Apache-2.0)를 씁니다.
