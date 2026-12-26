"""정해진 문장을 운영체제에 들어 있는 음성으로 읽는다. 추가 패키지가 필요 없다."""

import base64
import shutil
import subprocess
import sys


def command(text):
    """읽기 명령. 쓸 수 있는 음성이 없으면 None."""
    if sys.platform == "win32":
        quoted = text.replace("'", "''")
        script = ("Add-Type -AssemblyName System.Speech;"
                  "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
                  "try{$s.SelectVoiceByHints('NotSet','NotSet',0,[cultureinfo]'ko-KR')}catch{};"
                  f"$s.Speak('{quoted}')")
        return ["powershell", "-NoProfile", "-EncodedCommand",
                base64.b64encode(script.encode("utf-16-le")).decode()]
    if sys.platform == "darwin":
        return ["say", "-v", "Yuna", text]
    exe = shutil.which("espeak-ng") or shutil.which("espeak")
    return [exe, "-v", "ko", text] if exe else None


class Voice:
    def __init__(self, enabled=True):
        self.enabled = enabled
        self.error = None if enabled else "음성 끔"
        self._proc = None

    def speak(self, text, urgent=False):
        """말하기 시작했으면 True. 이미 말하는 중이면 급한 말만 끼어든다."""
        if not self.enabled:
            return False
        if self._proc is not None and self._proc.poll() is None:
            if not urgent:
                return False
            self.stop()
        cmd = command(text)
        if cmd is None:
            self.error = "이 컴퓨터에 음성 프로그램이 없음"
            return False
        try:
            self._proc = subprocess.Popen(
                cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as e:
            self.error = str(e)
            return False
        self.error = None
        return True

    def stop(self):
        if self._proc is not None and self._proc.poll() is None:
            self._proc.kill()
            self._proc.wait()
