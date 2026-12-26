import os

import pytest

from vision import config


def test_shipped_file_matches_defaults():
    path = os.path.join(os.path.dirname(__file__), "..", "config.toml")
    assert config.load(path) == config.Config()


@pytest.mark.parametrize("data", [{"judge": {"windw": 5}}, {"judge": {"window": "5"}}, {"judge": 3}])
def test_mistakes_are_rejected(data):
    with pytest.raises(ValueError):
        config.from_dict(data)
