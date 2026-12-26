import argparse
import os
import sys

from . import config
from .alert import Alerter
from .fake import SCENARIOS, FakeCamera, FakeDetector
from .judge import Judge
from .logger import EventLog
from .pipeline import Pipeline
from .pod import NoPod, PodLink
from .voice import Voice
from .web import serve


def parse_args(argv=None):
    p = argparse.ArgumentParser(prog="python -m vision", description="선풍기 정비 안전모")
    p.add_argument("--config", default="config.toml")
    p.add_argument("--fake", choices=sorted(SCENARIOS), help="카메라와 모델 없이 가짜 검출값으로 실행")
    p.add_argument("--camera", default="0", help="카메라 번호 또는 영상 파일")
    p.add_argument("--port", help='Pod 포트: auto, none, COM5 등')
    p.add_argument("--no-voice", action="store_true")
    p.add_argument("--web-port", type=int)
    return p.parse_args(argv)


def main(argv=None):
    a = parse_args(argv)
    try:
        cfg = config.load(a.config) if os.path.exists(a.config) else config.Config()
        if a.port:
            cfg.alert.port = a.port
        if a.web_port is not None:
            cfg.web.port = a.web_port
        cfg.alert.voice = cfg.alert.voice and not a.no_voice

        if a.fake:
            camera, detector, hands = FakeCamera(cfg.detector.max_fps), FakeDetector(a.fake), None
        else:
            from .capture import Camera
            from .detector import SuperbDetector
            from .hands import HandDetector
            detector = SuperbDetector(cfg.detector)
            hands = HandDetector(cfg.hand) if cfg.hand.enabled else None
            camera = Camera(int(a.camera) if a.camera.isdigit() else a.camera, cfg.camera)
    except (ValueError, OSError) as e:
        sys.exit(str(e))

    pod = NoPod() if cfg.alert.port == "none" else PodLink(cfg.alert.port, cfg.alert.baud)
    log = EventLog(cfg.log_dir)
    alerter = Alerter(cfg.alert, pod, Voice(cfg.alert.voice))
    pipeline = Pipeline(cfg, camera, detector, Judge(cfg.judge), alerter, log, hands)
    try:
        server = serve(pipeline, log, cfg.web.host, cfg.web.port)
    except OSError as e:
        log.close()
        sys.exit(f"웹 화면을 열 수 없음(포트 {cfg.web.port}): {e}")
    if not a.fake:
        print("카메라 사진을 Superb AI 서버로 보내 검출합니다."
              + (" 손은 노트북에서도 찾습니다." if hands else ""), flush=True)
    pod.start()
    alerter.start()
    camera.start()
    print(f"화면: http://{cfg.web.host}:{server.server_port}  기록: {log.dir}  끝내기: Ctrl+C", flush=True)
    try:
        pipeline.run()
    except KeyboardInterrupt:
        pass
    finally:
        pipeline.stop()
        camera.stop()
        alerter.stop()
        pod.stop()
        server.shutdown()
        if hands is not None:
            hands.close()
        log.close()


if __name__ == "__main__":
    main()
