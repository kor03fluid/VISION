import json
import os
import shutil
import subprocess
import sys
import time

import pytest

from vision import pod as pod_module
from vision.pod import PodLink

LOGIC = os.path.join(os.path.dirname(__file__), "pod_logic_test.cpp")


@pytest.mark.skipif(shutil.which("g++") is None, reason="g++ 없음")
def test_firmware_logic(tmp_path):
    exe = tmp_path / "logic"
    subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra", "-Werror", LOGIC, "-o", exe], check=True)
    subprocess.run([exe], check=True)


@pytest.mark.skipif(sys.platform == "win32", reason="가상 시리얼은 리눅스와 맥에서만")
def test_link_sends_receives_and_reconnects(tmp_path, monkeypatch):
    monkeypatch.setattr(pod_module, "RETRY_S", 0.1)
    port, pressed = str(tmp_path / "pod"), []

    def plug():
        master, slave = os.openpty()
        if os.path.lexists(port):
            os.unlink(port)
        os.symlink(os.ttyname(slave), port)
        return master, slave

    def until(cond):
        end = time.monotonic() + 3
        while not cond():
            assert time.monotonic() < end, link.status()
            time.sleep(0.01)

    link = PodLink(port, 115200, lambda: pressed.append(1))
    assert link.send({"s": 0}) is False  # 연결 전
    link.start()
    until(lambda: link.error)
    m, s = plug()
    until(lambda: link.connected)
    assert link.send({"s": 2, "n": 1})
    assert json.loads(os.read(m, 100)) == {"s": 2, "n": 1}
    os.write(m, b'ESP-ROM boot\n{"b":')
    os.write(m, b'1}\n')
    until(lambda: pressed)
    os.unlink(port)
    os.close(m)
    os.close(s)
    until(lambda: not link.connected)
    m, s = plug()
    until(lambda: link.connected and link.send({"s": 1, "n": 2}))
    assert json.loads(os.read(m, 100)) == {"s": 1, "n": 2}
    link.stop()
    link.join(2)
    os.close(m)
    os.close(s)
