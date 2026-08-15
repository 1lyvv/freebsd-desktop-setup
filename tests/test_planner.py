"""Tests for the plan builder (idempotency + step generation)."""

from __future__ import annotations

from tests.conftest import make_package, make_service, make_state

from freebsd_setup.models import DesiredState
from freebsd_setup.planner import build_plan, candidate_packages
from freebsd_setup.window_managers import get_window_manager


def _desired(**kwargs):
    values = dict(user="ilyass", window_manager="i3", audio=True, clipboard=True)
    values.update(kwargs)
    return DesiredState(**values)


def _base_packages_state():
    from freebsd_setup.window_managers import BASE_PACKAGES

    return {
        name: make_package(name) for name in ("xorg", "xinit", "xterm", "xclip", "xrandr", "dbus", "i3", "i3status", "dmenu")
    }


def test_fresh_state_produces_full_plan():
    state = make_state(packages={}, services={})
    plan = build_plan(state, _desired())
    kinds = [step.kind for step in plan.steps]
    assert "install_packages" in kinds
    assert "enable_services" in kinds
    assert "run_command" in kinds  # audio + video group
    assert "write_file" in kinds   # .xinitrc
    assert "backup_file" not in kinds
    assert "chown" in [step.command[0] for step in plan.steps if step.kind == "run_command"]


def test_already_provisioned_state_produces_empty_plan():
    from freebsd_setup.models import VirtualizationKind
    from freebsd_setup.window_managers import get_backend
    from freebsd_setup.xinitrc import render_xinitrc

    desired = _desired()
    wm = get_window_manager("i3")
    backend = get_backend(VirtualizationKind.QEMU_KVM)
    rendered = render_xinitrc(wm, backend, desired)
    state = make_state(
        packages=_base_packages_state(),
        services={"dbus": make_service("dbus")},
        in_video_group=True,
        video_group_exists=True,
        audio_configured=True,
        xinitrc_content=rendered,
        wm_config_files={"/home/ilyass/.config/i3/config": True},
    )
    plan = build_plan(state, desired)
    assert plan.empty, plan.describe()
    assert "nothing to do" in plan.summary


def test_missing_package_is_planned():
    state = make_state(
        packages={name: make_package(name) for name in ("xorg", "xinit", "xterm", "xclip", "xrandr", "dbus", "i3", "i3status")},
        services={"dbus": make_service("dbus")},
        in_video_group=True,
        audio_configured=True,
        xinitrc_content="exec i3\n",
        wm_config_files={"/home/ilyass/.config/i3/config": True},
    )
    plan = build_plan(state, _desired())
    install = [step for step in plan.steps if step.kind == "install_packages"]
    assert install
    assert "dmenu" in install[0].packages


def test_clipboard_false_excludes_xclip():
    state = make_state(packages={}, services={})
    packages = candidate_packages(
        _desired(clipboard=False), get_window_manager("i3"), __import__("freebsd_setup.window_managers", fromlist=["get_backend"]).get_backend(state.virtualization.kind)
    )
    assert "xclip" not in packages


def test_audio_step_writes_loader_conf_not_rc_conf():
    state = make_state(packages={}, services={})
    plan = build_plan(state, _desired())
    audio = [s for s in plan.steps if "loader.conf" in s.description]
    assert audio
    assert audio[0].command[0] == "sysrc"
    assert audio[0].command[1] == "-f"
    assert audio[0].command[2] == "/boot/loader.conf"
    assert audio[0].command[3] == "snd_driver_load=YES"


def test_video_group_membership_uses_wheel_fallback():
    state = make_state(packages={}, services={}, video_group_exists=False)
    plan = build_plan(state, _desired())
    groupmod = [s for s in plan.steps if s.command and s.command[0] == "pw"]
    assert groupmod
    assert groupmod[0].command == ("pw", "groupmod", "wheel", "-m", "ilyass")


def test_backup_step_when_xinitrc_exists():
    state = make_state(
        packages=_base_packages_state(),
        services={"dbus": make_service("dbus")},
        in_video_group=True,
        audio_configured=True,
        xinitrc_exists=True,
        xinitrc_backup_exists=False,
        xinitrc_content="# old content",
        wm_config_files={"/home/ilyass/.config/i3/config": True},
    )
    plan = build_plan(state, _desired())
    assert any(step.kind == "backup_file" for step in plan.steps)


def test_no_backup_when_backup_exists():
    state = make_state(
        packages=_base_packages_state(),
        services={"dbus": make_service("dbus")},
        in_video_group=True,
        audio_configured=True,
        xinitrc_exists=True,
        xinitrc_backup_exists=True,
        xinitrc_content="# old content",
        wm_config_files={"/home/ilyass/.config/i3/config": True},
    )
    plan = build_plan(state, _desired())
    assert not any(step.kind == "backup_file" for step in plan.steps)
    assert any(step.kind == "write_file" for step in plan.steps)


def test_bspwm_config_written_executable():
    state = make_state(packages={}, services={})
    desired = _desired(window_manager="bspwm")
    plan = build_plan(state, desired)
    writes = [s for s in plan.steps if s.kind == "write_file"]
    bspwmrc = next(s for s in writes if s.file_path.endswith("bspwmrc"))
    sxhkdrc = next(s for s in writes if s.file_path.endswith("sxhkdrc"))
    assert bspwmrc.executable
    assert not sxhkdrc.executable
    assert bspwmrc.file_path == "/home/ilyass/.config/bspwm/bspwmrc"


def test_chown_step_lists_written_files():
    state = make_state(packages={}, services={})
    plan = build_plan(state, _desired())
    chown = [s for s in plan.steps if s.command and s.command[0] == "chown"]
    assert chown
    assert chown[0].command[1] == "ilyass:1001"
    assert "/home/ilyass/.xinitrc" in chown[0].command
    assert "/home/ilyass/.config/i3/config" in chown[0].command
