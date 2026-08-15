"""Tests for the read-only discovery module."""

from __future__ import annotations

import pytest

from freebsd_setup.discovery import (
    detect_graphics,
    detect_system,
    loader_setting,
    parse_pciconf_gpu,
    parse_xrandr_resolutions,
    package_info,
    service_info,
)
from freebsd_setup.errors import UnsupportedSystemError


def test_detect_system_on_freebsd(freebsd_runner):
    system = detect_system(freebsd_runner)
    assert system.os_name == "FreeBSD"
    assert system.os_version == "15.0-RELEASE"
    assert system.architecture == "amd64"
    assert system.cpu_count == 2
    assert system.ram_mb == 2048


def test_detect_system_rejects_linux():
    from tests.conftest import FakeRunner

    runner = FakeRunner({("uname", "-s"): (0, "Linux", "")})
    with pytest.raises(UnsupportedSystemError):
        detect_system(runner)


def test_package_info():
    from tests.conftest import FakeRunner

    runner = FakeRunner(
        {
            ("pkg", "info", "-e", "xorg"): (0, "", ""),
            ("pkg", "query", "%v", "xorg"): (0, "7.5.3_2", ""),
        }
    )
    info = package_info(runner, "xorg")
    assert info.installed
    assert info.version == "7.5.3_2"

    runner2 = FakeRunner({("pkg", "info", "-e", "i3"): (1, "", "")})
    missing = package_info(runner2, "i3")
    assert not missing.installed
    assert missing.version is None


def test_service_info_enabled_and_running():
    from tests.conftest import FakeRunner

    runner = FakeRunner(
        {
            ("sysrc", "-n", "dbus_enable"): (0, "YES", ""),
            ("service", "dbus", "status"): (0, "dbus is running", ""),
        },
        exists=("/usr/local/etc/rc.d/dbus",),
    )
    info = service_info(runner, "dbus")
    assert info.installed
    assert info.enabled
    assert info.running


def test_service_info_disabled():
    from tests.conftest import FakeRunner

    runner = FakeRunner(
        {
            ("sysrc", "-n", "dbus_enable"): (1, "", ""),
            ("service", "dbus", "status"): (1, "", ""),
        },
        exists=("/usr/local/etc/rc.d/dbus",),
    )
    info = service_info(runner, "dbus")
    assert not info.enabled
    assert not info.running


def test_service_info_not_installed():
    from tests.conftest import FakeRunner

    runner = FakeRunner()
    info = service_info(runner, "nonexistent")
    assert not info.installed


def test_loader_setting():
    from tests.conftest import FakeRunner

    runner = FakeRunner({("sysrc", "-f", "/boot/loader.conf", "-n", "snd_driver_load"): (0, "YES", "")})
    assert loader_setting(runner, "snd_driver_load") == "YES"


def test_parse_pciconf_gpu_named():
    text = """vgapci0@pci0:0:2.0: class=0x030000 rev=0x04 hdr=0x00 vendor=0x1234 device=0x1111
    vendor     = 'Red Hat, Inc.'
    device     = 'QEMU Standard VGA'
nil0@pci0:0:3.0: class=0x020000"""
    assert parse_pciconf_gpu(text) == "QEMU Standard VGA (Red Hat, Inc.)"


def test_parse_pciconf_gpu_hex_fallback():
    text = "vgapci0@pci0:0:2.0: class=0x030000 vendor=0x1234 device=0x1111"
    gpu = parse_pciconf_gpu(text)
    assert gpu is not None


def test_parse_pciconf_gpu_none():
    assert parse_pciconf_gpu("") is None


def test_parse_xrandr_resolutions_connected_only():
    text = """Screen 0: minimum 320 x 200, current 1280x720, maximum 1920x1080
VGA-1 connected primary 1280x720+0+0
   1920x1080     60.00*+
   1280x720      60.00
DP-1 disconnected
   1024x768      60.00"""
    assert parse_xrandr_resolutions(text) == ["1920x1080", "1280x720"]


def test_parse_xrandr_resolutions_deduplicates():
    text = """VGA-1 connected
   1920x1080     60.00*+
   1920x1080     50.00
   1280x720      60.00"""
    assert parse_xrandr_resolutions(text) == ["1920x1080", "1280x720"]


def test_detect_graphics_without_x11_session(monkeypatch):
    from tests.conftest import FakeRunner

    runner = FakeRunner(
        {
            ("pkg", "info", "-e", "xorg"): (1, "", ""),
            ("pciconf", "-lv"): (0, "", ""),
        }
    )
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    graphics = detect_graphics(runner)
    assert not graphics.xorg_installed
    assert graphics.display_server is None
    assert not graphics.x11_available
    assert graphics.resolutions == []


def test_detect_graphics_with_x11_and_xrandr(monkeypatch):
    from tests.conftest import FakeRunner

    xrandr_output = """VGA-1 connected
   1920x1080     60.00*+
   1280x720      60.00"""
    runner = FakeRunner(
        {
            ("pkg", "info", "-e", "xorg"): (0, "", ""),
            ("pkg", "query", "%v", "xorg"): (0, "7.5.3_2", ""),
            ("pciconf", "-lv"): (0, "", ""),
            ("xrandr",): (0, xrandr_output, ""),
        },
        executables=("xrandr",),
    )
    monkeypatch.setenv("DISPLAY", ":0")
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    graphics = detect_graphics(runner)
    assert graphics.xorg_installed
    assert graphics.display_server == "X11"
    assert graphics.resolutions == ["1920x1080", "1280x720"]
    assert graphics.resolution_detected
