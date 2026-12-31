"""Turncoat says exactly why a computer cannot run extensions."""

import subprocess

import pytest

from backend.sandbox import __main__ as command
from backend.sandbox import machine
from backend.sandbox.errors import SandboxUnavailable


@pytest.fixture
def linux(monkeypatch):
    """A Linux computer that has everything, whatever these tests run on."""
    monkeypatch.setattr(machine.sys, "platform", "linux")
    monkeypatch.setattr(machine.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(machine.importlib.util, "find_spec", lambda name: object())
    monkeypatch.setattr(machine, "_playwright_chromium", lambda: __file__)
    monkeypatch.setattr(machine, "_try_wall", lambda kind: None)


def test_ready(linux, capsys):
    assert machine.find_problems() == ()
    command.main()
    assert "This computer can run extensions" in capsys.readouterr().out


@pytest.mark.parametrize("system", ["win32", "darwin"])
def test_other_systems_only_check_files(linux, monkeypatch, system):
    monkeypatch.setattr(machine.sys, "platform", system)
    [problem] = machine.find_problems()
    assert "need Linux" in problem and "WSL2" in problem
    with pytest.raises(SandboxUnavailable):
        machine.run_in_sandbox({}, None)


def test_every_missing_part_is_named(linux, monkeypatch, capsys):
    monkeypatch.setattr(machine.shutil, "which", lambda name: None)
    monkeypatch.setattr(machine, "_playwright_chromium", lambda: None)
    monkeypatch.delenv("TURNCOAT_CHROMIUM", raising=False)
    with pytest.raises(SystemExit, match="File checks still work"):
        command.main()
    shown = capsys.readouterr().out
    assert "MISSING Command 'unshare'" in shown
    assert "MISSING Chromium for Playwright" in shown
    assert machine.INSTALL_BROWSER in shown
    assert "Private network" not in shown  # pointless before the rest is there


def test_missing_package(linux, monkeypatch):
    monkeypatch.setattr(
        machine.importlib.util, "find_spec", lambda name: None if name == "pyroute2" else 1
    )
    assert machine.find_problems() == (machine.INSTALL_PACKAGES,)


@pytest.mark.parametrize("number", range(len(machine.SETTINGS)))
def test_blocked_private_network_names_the_setting(monkeypatch, number):
    path, value, advice = machine.SETTINGS[number]
    refused = subprocess.CompletedProcess([], 1, "", "unshare failed: Operation not permitted")
    monkeypatch.setattr(machine.subprocess, "run", lambda *_, **__: refused)
    monkeypatch.setattr(machine, "_read", lambda asked: value if str(asked) == path else None)
    assert machine._namespace_problem() == advice


def test_blocked_private_network_without_a_known_cause(monkeypatch):
    refused = subprocess.CompletedProcess([], 1, "", "unshare failed: Operation not permitted")
    monkeypatch.setattr(machine.subprocess, "run", lambda *_, **__: refused)
    monkeypatch.setattr(machine, "_read", lambda path: None)
    assert "Operation not permitted" in machine._namespace_problem()
