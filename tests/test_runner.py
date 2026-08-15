"""Tests for the command-execution layer."""

from __future__ import annotations

import pytest

from freebsd_setup.errors import CommandError, RootRequiredError
from freebsd_setup.runner import CommandRunner
from freebsd_setup.runner import CommandResult


class _RealFake:
    def __init__(self, runner):
        self.runner = runner


def test_run_success(fake_runner):
    result = fake_runner.run(["echo", "hi"])
    assert result.ok
    assert result.returncode == 0
    assert fake_runner.executed == [["echo", "hi"]]


def test_run_failure_with_check_raises(fake_runner):
    fake_runner.responses[("false",)] = (1, "", "boom")
    with pytest.raises(CommandError) as exc:
        fake_runner.run(["false"], check=True)
    assert exc.value.returncode == 1
    assert exc.value.command == ["false"]
    assert exc.value.tail() == "boom"


def test_run_not_found_raises(fake_runner):
    fake_runner.responses[("missing-tool",)] = (127, "", "")
    with pytest.raises(CommandError) as exc:
        fake_runner.run(["missing-tool"], check=True)
    assert exc.value.returncode == 127


def test_check_returns_bool(fake_runner):
    fake_runner.responses[("pkg", "info", "-e", "xorg")] = (1, "", "")
    assert not fake_runner.check(["pkg", "info", "-e", "xorg"])
    fake_runner.responses[("pkg", "info", "-e", "xorg")] = (0, "", "")
    assert fake_runner.check(["pkg", "info", "-e", "xorg"])


def test_capture_returns_default_on_failure(fake_runner):
    fake_runner.responses[("bad",)] = (1, "", "nope")
    assert fake_runner.capture(["bad"], default="fallback") == "fallback"


def test_dry_run_simulates_without_executing():
    runner = CommandRunner(dry_run=True)
    result = runner.run(["pkg", "install", "-y", "xorg"], check=True)
    assert result.simulated
    assert result.ok
    assert runner.executed == []
    assert runner.simulated == [["pkg", "install", "-y", "xorg"]]


def test_require_root_raises_when_unprivileged():
    runner = CommandRunner()
    assert runner.is_root() is False
    with pytest.raises(RootRequiredError):
        runner.require_root()


def test_arguments_must_be_strings():
    runner = CommandRunner(dry_run=True)
    with pytest.raises(ValueError):
        runner.run(["touch", 123])
    with pytest.raises(ValueError):
        runner.run([])


def test_format_command_quotes():
    from freebsd_setup.logging import format_command

    assert format_command(["pkg", "install", "-y", "x clip"]) == "pkg install -y 'x clip'"
