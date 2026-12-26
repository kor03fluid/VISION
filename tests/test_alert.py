from vision.alert import Alerter
from vision.config import AlertCfg
from vision.model import Judgement, Level, Plug


class Pod:
    def __init__(self):
        self.sent = []

    def send(self, msg):
        self.sent.append(msg)


class Voice:
    def __init__(self):
        self.said = []

    def speak(self, text, urgent=False):
        self.said.append((text, urgent))
        return True


class Rig:
    def __init__(self):
        self.now, self.pod, self.voice = 100.0, Pod(), Voice()
        self.a = Alerter(AlertCfg(), self.pod, self.voice, clock=lambda: self.now)

    def update(self, level, hand=False, age=0.0):
        self.a.update(Judgement(level, Plug.IN, True, hand, False), self.now - age)


def test_change_is_sent_at_once_and_repeats_only_on_heartbeat():
    r = Rig()
    r.update(Level.CAUTION)
    r.update(Level.CAUTION)
    r.update(Level.DANGER, hand=True)
    r.a.heartbeat()
    assert r.pod.sent == [{"s": 1, "n": 1}, {"s": 2, "n": 2}, {"s": 2, "n": 3}]


def test_hand_flag_only_for_check():
    r = Rig()
    r.update(Level.CHECK)
    r.update(Level.CHECK, hand=True)
    assert r.pod.sent == [{"s": 3, "n": 1}, {"s": 3, "n": 2, "h": 1}]


def test_heartbeat_stops_when_evidence_is_old():
    r = Rig()
    r.a.heartbeat()
    assert r.pod.sent == []
    r.update(Level.NORMAL, age=2.0)
    r.now += 0.9
    r.a.heartbeat()
    assert len(r.pod.sent) == 2
    r.now += 0.2  # 근거 장면이 3초보다 오래됨
    r.a.heartbeat()
    assert len(r.pod.sent) == 2


def test_same_voice_once_per_five_seconds():
    r = Rig()
    for _ in range(100):
        r.update(Level.CAUTION)
        r.now += 0.1
    assert len(r.voice.said) == 2


def test_button_mutes_caution_only():
    r = Rig()
    r.a.mute()
    r.update(Level.CAUTION)
    assert r.voice.said == []
    r.update(Level.DANGER)
    assert r.voice.said == [("손을 빼세요", True)]
    r.now += 10.1
    r.update(Level.CAUTION)
    assert r.voice.said[-1] == ("플러그를 먼저 뽑으세요", False)


def test_change_based_on_old_evidence_is_not_sent():
    r = Rig()
    r.update(Level.CAUTION)
    r.update(Level.DANGER, hand=True, age=3.1)
    assert len(r.pod.sent) == 1 and r.voice.said == [("플러그를 먼저 뽑으세요", False)]
