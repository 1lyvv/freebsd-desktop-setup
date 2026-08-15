"""Tests for the executor (apply + dry-run behaviour)."""

from __future__ import annotations

import os
import tempfile

from tests.conftest import FakeRunner

from freebsd_setup.executor import Executor
from freebsd_setup.planner import Plan, PlanStep


def test_executor_installs_packages():
    runner = FakeRunner()
    executor = Executor(runner)
    plan = Plan([PlanStep(kind="install_packages", description="install", packages=("xorg", "i3"))])
    executor.apply(plan)
    assert runner.executed == [["pkg", "install", "-y", "xorg", "i3"]]


def test_executor_enables_services():
    runner = FakeRunner()
    executor = Executor(runner)
    plan = Plan([PlanStep(kind="enable_services", description="enable", services=("dbus",))])
    executor.apply(plan)
    assert ["sysrc", "dbus_enable=YES"] in runner.executed
    assert ["service", "dbus", "start"] in runner.executed


def test_executor_dry_run_writes_nothing(tmp_path):
    runner = FakeRunner(dry_run=True)
    executor = Executor(runner)
    target = str(tmp_path / "sub" / ".xinitrc")
    plan = Plan(
        [
            PlanStep(kind="write_file", description="write", file_path=target, content="exec i3\n"),
            PlanStep(kind="run_command", description="chown", command=("chown", "ilyass:1001", target)),
        ]
    )
    executor.apply(plan)
    assert not os.path.exists(target)
    assert runner.simulated == [["chown", "ilyass:1001", target]]


def test_executor_writes_file_with_exec_bit(tmp_path):
    runner = FakeRunner(root=True)
    executor = Executor(runner)
    target = str(tmp_path / ".config" / "bspwm" / "bspwmrc")
    plan = Plan(
        [
            PlanStep(
                kind="write_file",
                description="write",
                file_path=target,
                content="sxhkd &\n",
                executable=True,
            )
        ]
    )
    executor.apply(plan)
    with open(target, encoding="utf-8") as handle:
        assert handle.read() == "sxhkd &\n"
    assert os.access(target, os.X_OK)


def test_executor_backup_skips_when_backup_exists(tmp_path):
    runner = FakeRunner(root=True)
    source = tmp_path / ".xinitrc"
    source.write_text("old", encoding="utf-8")
    backup = tmp_path / ".xinitrc.freebsd-setup.bak"
    backup.write_text("kept", encoding="utf-8")
    executor = Executor(runner)
    plan = Plan([PlanStep(kind="backup_file", description="backup", file_path=str(source))])
    executor.apply(plan)
    assert backup.read_text(encoding="utf-8") == "kept"
    assert ("cp", "-p", str(source), str(backup)) not in runner.executed


def test_empty_plan_is_noop():
    runner = FakeRunner()
    executor = Executor(runner)
    executor.apply(Plan([]))
    assert runner.executed == []
