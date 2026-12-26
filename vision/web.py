"""관제 화면: 실시간 영상, 현재 단계, 사건 목록. 읽기 전용이다.

GET /              화면
GET /api/state     현재 상태(JSON)
GET /stream.mjpg   박스를 그린 영상
GET /events.csv    사건 표
GET /photos/N.jpg  사건 사진
"""

import ipaddress
import json
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv2

from .model import BLADE, HAND, PLUG_IN

STATIC = os.path.join(os.path.dirname(__file__), "static", "index.html")
COLORS = {PLUG_IN: (60, 60, 230), BLADE: (40, 170, 240), HAND: (230, 160, 40)}
STREAM_GAP_S = 0.1


def host_allowed(header):
    """IP 주소와 localhost만 받는다. 다른 웹사이트가 자기 도메인을 이 주소로 돌려 카메라 영상을 읽는 것을 막는다."""
    h = (header or "").strip().lower()
    h = h[1:h.find("]")] if h.startswith("[") else h.rsplit(":", 1)[0]
    try:
        ipaddress.ip_address(h)
        return True
    except ValueError:
        return h == "localhost"


def draw(frame, boxes):
    img = frame.image.copy()
    for b in boxes:
        color = COLORS.get(b.cls, (170, 170, 170))
        p = (int(b.x1), int(b.y1))
        cv2.rectangle(img, p, (int(b.x2), int(b.y2)), color, 3)
        cv2.putText(img, f"{b.cls} {b.score:.2f}", (p[0], max(24, p[1] - 8)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.8, color, 2)
    return img


def make_handler(pipeline, log):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, body, ctype, **headers):
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for k, v in headers.items():
                self.send_header(k.replace("_", "-"), v)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if not host_allowed(self.headers.get("Host")):
                return self.send_error(403)
            path = self.path.split("?", 1)[0]
            try:
                if path == "/":
                    with open(STATIC, "rb") as f:
                        self._send(f.read(), "text/html; charset=utf-8")
                elif path == "/api/state":
                    self._send(json.dumps(pipeline.state(), ensure_ascii=False).encode(), "application/json")
                elif path == "/events.csv":
                    self._send(log.csv_bytes(), "text/csv; charset=utf-8",
                               Content_Disposition='attachment; filename="events.csv"')
                elif path == "/stream.mjpg":
                    self._stream()
                elif re.fullmatch(r"/photos/\d+\.jpg", path):
                    with open(os.path.join(log.photos, os.path.basename(path)), "rb") as f:
                        self._send(f.read(), "image/jpeg")
                else:
                    self.send_error(404)
            except FileNotFoundError:
                self.send_error(404)
            except ConnectionError:  # 브라우저가 창을 닫음
                pass

        def _stream(self):
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            seq = -1
            while True:
                latest = pipeline.latest
                if latest is not None and latest[0].seq != seq:
                    seq = latest[0].seq
                    ok, jpg = cv2.imencode(".jpg", draw(latest[0], latest[1]), [cv2.IMWRITE_JPEG_QUALITY, 75])
                    if ok:
                        self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n"
                                         % len(jpg) + jpg.tobytes() + b"\r\n")
                time.sleep(STREAM_GAP_S)

    return Handler


def serve(pipeline, log, host, port):
    server = ThreadingHTTPServer((host, port), make_handler(pipeline, log))
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True, name="web").start()
    return server
