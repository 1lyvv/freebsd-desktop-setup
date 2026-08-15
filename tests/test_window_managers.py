"""Tests for window manager registry and xinitrc rendering."""

from __future__ import annotations

import pytest

from freebsd_setup.errors import InvalidConfigurationError
from freebsd_setup.models import DesiredState, VirtualizationKind
from freebsd_setup.window_managers import (
    get_backend,
    get_window_manager,
    list_window_managers,
)
from freebsd_setup.xinitrc import render_xinitrc


def test_list_window_managers_sorted():
    keys = [key for key, _ in list_window_managers()]
    assert keys == ["twm", "i3", "bspwm", "dwm"]


def test_get_window_manager_i3_deps():
    wm = get_window_manager("i3")
    assert wm.start_command == "i3"
    assert set(wm.packages) == {"i3", "i3status", "dmenu"}


def test_get_window_manager_dwm_has_no_config():
    wm = get_window_manager("dwm")
    assert wm.start_command == "dwm"
    assert wm.config_files == ()


def test_get_window_manager_invalid():
    with pytest.raises(InvalidConfigurationError):
        get_window_manager("kde")


def test_backend_for_qemu_has_no_packages():
    backend = get_backend(VirtualizationKind.QEMU_KVM)
    assert backend.packages == ()


def test_backend_for_virtualbox():
    backend = get_backend(VirtualizationKind.VIRTUALBOX)
    assert "virtualbox-ose-additions" in backend.packages
    assert backend.services == ("vboxguest", "vboxservice")
    assert backend.xinitrc_prelude == ("VBoxClient-all &",)


def test_backend_for_vmware_experimental():
    backend = get_backend(VirtualizationKind.VMWARE)
    assert "xf86-video-vmware" in backend.packages


def test_render_xinitrc_basic():
    wm = get_window_manager("i3")
    backend = get_backend(VirtualizationKind.QEMU_KVM)
    desired = DesiredState(user="ilyass", window_manager="i3", audio=True, clipboard=True)
    content = render_xinitrc(wm, backend, desired)
    assert content.endswith("exec i3\n")
    assert "VBoxClient-all" not in content
    assert "xrandr -s" not in content


def test_render_xinitrc_with_virtualbox_prelude():
    wm = get_window_manager("twm")
    backend = get_backend(VirtualizationKind.VIRTUALBOX)
    desired = DesiredState(user="ilyass", window_manager="twm", audio=True, clipboard=True)
    content = render_xinitrc(wm, backend, desired)
    lines = content.splitlines()
    assert "VBoxClient-all &" in lines
    assert "exec twm" in lines
    assert lines.index("VBoxClient-all &") < lines.index("exec twm")


def test_render_xinitrc_with_resolution():
    wm = get_window_manager("i3")
    backend = get_backend(VirtualizationKind.QEMU_KVM)
    desired = DesiredState(user="ilyass", window_manager="i3", audio=True, clipboard=True)
    content = render_xinitrc(wm, backend, desired, resolution="1920x1080")
    assert "xrandr -s 1920x1080" in content
    assert content.index("xrandr -s 1920x1080") < content.index("exec i3")
