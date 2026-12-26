"""모델 파일 받기. 실제 검출은 모델이 있어야 하므로 여기서 시험하지 않는다."""

import io

import pytest

from vision import hands


def test_existing_model_is_used_without_download(tmp_path, monkeypatch):
    monkeypatch.setattr(hands.urllib.request, "urlopen", None)
    path = tmp_path / "m.task"
    path.write_bytes(b"model")
    assert hands.load_model(str(path)) == b"model"


def test_wrong_download_is_rejected_and_not_kept(tmp_path, monkeypatch):
    monkeypatch.setattr(hands.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(b"<html>login</html>"))
    path = tmp_path / "models" / "m.task"
    with pytest.raises(ValueError, match="enabled"):
        hands.load_model(str(path))
    assert not path.exists()


def test_no_network_explains_what_to_do(tmp_path, monkeypatch):
    def offline(*a, **k):
        raise OSError("offline")

    monkeypatch.setattr(hands.urllib.request, "urlopen", offline)
    with pytest.raises(ValueError, match="내려받지 못함"):
        hands.load_model(str(tmp_path / "m.task"))
