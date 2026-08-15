"""Tests for the validator."""

from __future__ import annotations

from tests.conftest import make_package, make_service, make_state

from freebsd_setup.models import DesiredState
from freebsd_setup.validator import Status, run_checks


def _desired(**kwargs):
    values = dict(user="ilyass", window_manager="i3", audio=True, clipboard=True)
    values.update(kwargs)
    return DesiredState(**values)


def _provisioned_state():
    packages = {
        "xorg": make_package("xorg"),
        "xinit": make_package("xinit"),
        "xterm": make_package("xterm"),
        "xclip": make_package("xclip"),
        "xrandr": make_package("xrandr"),
        "dbus": make_package("dbus"),
        "i3": make_package("i3"),
        "i3status": make_package("i3status"),
        "dmenu": make_package("dmenu"),
    }
    services = {"dbus": make_service("dbus")}
    return make_state(
        packages=packages,
        services=services,
        in_video_group=True,
        video_group_exists=True,
        audio_configured=True,
        xinitrc_content="exec i3\n",
        wm_config_files={"/home/ilyass/.config/i3/config": True},
    )


def test_all_checks_pass_on_provisioned_state():
    state = _provisioned_state()
    checks = run_checks(state, _desired())
    assert checks, "expected checks to be produced"
    assert all(c.status == Status.OK for c in checks), [
        (c.name, c.status, c.message) for c in checks
    ]


def test_system_level_checks_without_desired():
    state = _provisioned_state()
    checks = run_checks(state, None)
    assert all(c.status == Status.OK for c in checks)


def test_missing_package_fails():
    state = _provisioned_state()
    state.desktop.packages["dmenu"] = make_package("dmenu", installed=False)
    checks = run_checks(state, _desired())
    failed = {c.name for c in checks if c.status == Status.FAIL}
    assert "package: dmenu" in failed


def test_disabled_service_fails():
    state = _provisioned_state()
    state.desktop.services["dbus"] = make_service("dbus", enabled=False)
    checks = run_checks(state, _desired())
    failed = {c.name for c in checks if c.status == Status.FAIL}
    assert "service: dbus" in failed


def test_xinitrc_without_wm_fails():
    state = _provisioned_state()
    state.desktop.xinitrc_content = "exec twm\n"
    checks = run_checks(state, _desired())
    assert any(c.name == "~/.xinitrc" and c.status == Status.FAIL for c in checks)


def test_wheel_fallback_ok_when_video_group_missing():
    state = _provisioned_state()
    state.desktop.video_group_exists = False
    state.desktop.in_video_group = False
    checks = run_checks(state, _desired())
    gpu = next(c for c in checks if c.name == "GPU access")
    assert gpu.status == Status.OK
    assert "wheel" in gpu.message


def test_resolution_warn_when_no_x11():
    state = _provisioned_state()
    state.graphics.resolutions = []
    checks = run_checks(state, _desired(resolution="1920x1080"))
    resolution = next(c for c in checks if c.name == "resolution")
    assert resolution.status == Status.WARN
