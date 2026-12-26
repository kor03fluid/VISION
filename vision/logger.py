"""단계 변화 → 사진과 표. 주의와 위험으로 바뀐 순간만 남기고, 영상은 저장하지 않는다.

logs/<시작 시각>/events.jsonl   사건이 생길 때마다 한 줄
logs/<시작 시각>/events.csv     끝낼 때 만드는 표(실행 중에는 웹 화면에서 내려받는다)
logs/<시작 시각>/photos/*.jpg

디스크 쓰기는 전용 스레드가 해서 경고를 늦추지 않는다.
"""

import csv
import io
import json
import os
import queue
import sys
import threading
import time

import cv2

from .model import Level

COLUMNS = {"id": "번호", "time": "시각", "level": "단계", "reason": "이유",
           "plug": "플러그", "photo": "사진", "description": "설명"}
# 기록하는 단계와 설명 문장
DESCRIPTIONS = {
    Level.CAUTION: "플러그가 꽂힌 채 날개가 드러나 있어 플러그를 먼저 뽑도록 안내했습니다.",
    Level.DANGER: "플러그가 꽂힌 채 드러난 날개에 손이 가까워 손을 빼도록 경고했습니다.",
}


class EventLog:
    def __init__(self, base_dir):
        self.dir = os.path.join(base_dir, time.strftime("%Y%m%d-%H%M%S"))
        self.photos = os.path.join(self.dir, "photos")
        os.makedirs(self.photos, exist_ok=True)
        self.error = None
        self._events = []
        self._lock = threading.Lock()
        self._q = queue.Queue()
        self._thread = threading.Thread(target=self._write_loop, daemon=True, name="log-writer")
        self._thread.start()

    def add(self, j, frame):
        if not j.changed or j.level not in DESCRIPTIONS:
            return
        with self._lock:
            n = len(self._events) + 1
            ev = {"id": n, "time": time.strftime("%Y-%m-%d %H:%M:%S"), "level": j.level.label,
                  "reason": j.reason, "plug": j.plug.value, "photo": f"photos/{n:04d}.jpg",
                  "description": DESCRIPTIONS[j.level]}
            self._events.append(ev)
        self._q.put((ev, frame.image))

    def events(self, limit=None):
        with self._lock:
            return self._events[-limit:] if limit else list(self._events)

    def csv_bytes(self):
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(COLUMNS.values())
        w.writerows([e[k] for k in COLUMNS] for e in self.events())
        return out.getvalue().encode("utf-8-sig")  # BOM이 있어야 엑셀에서 한글이 보인다

    def _write_loop(self):
        while (item := self._q.get()) is not None:
            ev, image = item
            try:
                ok, jpg = cv2.imencode(".jpg", image)  # imwrite는 윈도우 한글 경로에서 실패한다
                if not ok:
                    raise OSError("사진 변환 실패")
                with open(os.path.join(self.dir, ev["photo"]), "wb") as f:
                    f.write(jpg.tobytes())
                with open(os.path.join(self.dir, "events.jsonl"), "a", encoding="utf-8") as f:
                    f.write(json.dumps(ev, ensure_ascii=False) + "\n")
                self.error = None
            except OSError as e:
                self.error = str(e)
                print(f"[log] 저장 실패: {e}", file=sys.stderr, flush=True)

    def close(self):
        self._q.put(None)
        self._thread.join(timeout=5)
        try:
            with open(os.path.join(self.dir, "events.csv"), "wb") as f:
                f.write(self.csv_bytes())
        except OSError as e:
            print(f"[log] 표 저장 실패: {e}", file=sys.stderr, flush=True)
