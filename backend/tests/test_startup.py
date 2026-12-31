import pytest

from backend import config
from backend.__main__ import read_port


def test_default_port(monkeypatch):
    monkeypatch.delenv("TURNCOAT_PORT", raising=False)
    assert read_port() == config.BACKEND_PORT


def test_chosen_port(monkeypatch):
    monkeypatch.setenv("TURNCOAT_PORT", "5055")
    assert read_port() == 5055


@pytest.mark.parametrize("value", ["", "abc", "0", "65536", "-1", "5000.5", " 5000", "٥٠٠٠"])
def test_bad_port_is_explained(monkeypatch, value):
    monkeypatch.setenv("TURNCOAT_PORT", value)
    with pytest.raises(SystemExit, match="TURNCOAT_PORT must be a whole number"):
        read_port()
