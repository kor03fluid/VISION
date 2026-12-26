"""Left Pod USB 시리얼 연결. 끊기면 2초마다 다시 연다.

PC → Pod  {"s":2,"n":153}      s 단계, n 순번. 확인 필요이면서 손이 가까우면 "h":1을 붙인다
Pod → PC  {"b":1}              버튼을 누름
"""

import json
import threading

RETRY_S = 2.0
ESPRESSIF_VID = 0x303A  # ESP32-C3 내장 USB


def find_port():
    from serial.tools import list_ports

    for p in list_ports.comports():
        if p.vid == ESPRESSIF_VID:
            return p.device
    return None


class PodLink(threading.Thread):
    def __init__(self, port, baud, on_button=lambda: None):
        super().__init__(daemon=True, name="pod")
        self.port = port
        self.baud = baud
        self.on_button = on_button
        self.connected = False
        self.error = None
        self._ser = None
        self._wlock = threading.Lock()
        self._stop_evt = threading.Event()

    def run(self):
        import serial

        while not self._stop_evt.is_set():
            ser = None
            try:
                port = find_port() if self.port == "auto" else self.port
                if port is None:
                    raise OSError("Pod를 찾지 못함(USB 확인 또는 --port 지정)")
                ser = serial.Serial(port, self.baud, timeout=0.5, write_timeout=0.2)
                with self._wlock:
                    self._ser = ser
                self.connected, self.error = True, None
                self._read(ser)
            except Exception as e:  # SerialException, OSError, 분리 중 TypeError 등
                self.error = str(e)
            finally:
                self.connected = False
                with self._wlock:
                    self._ser = None
                    if ser is not None:
                        try:
                            ser.close()
                        except Exception:
                            pass
            self._stop_evt.wait(RETRY_S)

    def _read(self, ser):
        buf = b""
        while not self._stop_evt.is_set() and self.error is None:  # 쓰기 오류가 나도 다시 연다
            buf += ser.readline()
            if len(buf) > 1024:
                buf = b""
            if not buf.endswith(b"\n"):
                continue
            line, buf = buf, b""
            try:
                msg = json.loads(line)
            except ValueError:  # 부팅 메시지 등
                continue
            if isinstance(msg, dict) and msg.get("b") == 1:
                self.on_button()

    def send(self, msg):
        data = (json.dumps(msg, separators=(",", ":")) + "\n").encode()
        with self._wlock:
            if self._ser is None:
                return False
            try:
                self._ser.write(data)
                return True
            except Exception as e:
                self.error = str(e) or type(e).__name__
                return False

    def status(self):
        return {"connected": self.connected, "error": self.error}

    def stop(self):
        self._stop_evt.set()


class NoPod:
    """Pod 없이 실행할 때."""

    on_button = None

    def start(self):
        pass

    def send(self, msg):
        return False

    def status(self):
        return {"connected": False, "error": "Pod 사용 안 함"}

    def stop(self):
        pass
