"""Shared test fixtures: a scriptable fake :class:`CommandRunner`."""

from __future__ import annotations

import pytest

from freebsd_setup.errors import CommandError
from freebsd_setup.runner import CommandResult


class FakeRunner:
    """Command runner backed by canned responses; never touches the system.

    Responses map ``tuple(args)`` to either ``(returncode, stdout, stderr)``
    or a callable returning such a tuple. Unlisted commands succeed with
    empty output (matching a lenient probe).
    """

    def __init__(self, responses=None, *, dry_run=False, exists=(), executables=(), root=True):
        self.responses = dict(responses or {})
        self.dry_run = dry_run
        self.exists = set(exists)
        self.executables = set(executables)
        self.root = root
        self.executed = []
        self.simulated = []

    def _respond(self, args):
        key = tuple(args)
        entry = self.responses.get(key)
        if entry is None:
            return 0, "", ""
        if callable(entry):
            return entry(key)
        return entry

    def run(self, args, *, check=False, env=None):
        if self.dry_run:
            self.simulated.append(list(args))
            return CommandResult(list(args), 0, "", "", simulated=True)
        code, out, err = self._respond(args)
        if code == 127:
            raise CommandError(list(args), 127, "", "command not found: " + args[0])
        result = CommandResult(list(args), code, out, err)
        self.executed.append(list(args))
        if check and not result.ok:
            raise CommandError(list(args), code, out, err)
        return result

    def check(self, args):
        return self.run(args).ok

    def capture(self, args, default="", env=None):
        result = self.run(args, env=env)
        return result.stdout.strip() if result.ok else default

    def capture_lines(self, args, default=(), env=None):
        output = self.capture(args, default="", env=env)
        return [line for line in output.splitlines() if line.strip()] if output else list(default)

    def which(self, name):
        if name in self.executables:
            return "/usr/bin/" + name
        return None

    def path_exists(self, path):
        return path in self.exists

    def is_root(self):
        return self.root

    def require_root(self):
        from freebsd_setup.errors import RootRequiredError

        if not self.root:
            raise RootRequiredError("root required")


@pytest.fixture
def fake_runner():
    return FakeRunner()


@pytest.fixture
def freebsd_runner():
    """A fake runner that looks like a freshly provisioned FreeBSD box."""
    responses = {
        ("uname", "-s"): (0, "FreeBSD", ""),
        ("uname", "-r"): (0, "15.0-RELEASE", ""),
        ("uname", "-v"): (0, "FreeBSD 15.0-RELEASE #0: x86_64", ""),
        ("uname", "-m"): (0, "amd64", ""),
        ("sysctl", "-n", "kern.vm_guest"): (0, "kvm", ""),
        ("sysctl", "-n", "hw.smbios.system.product"): (0, "QEMU Standard PC (i440FX + PIIX, 1996)", ""),
        ("sysctl", "-n", "hw.model"): (0, "QEMU Virtual CPU version 2.5+", ""),
        ("sysctl", "-n", "hw.ncpu"): (0, "2", ""),
        ("sysctl", "-n", "hw.physmem"): (0, str(2 * 1024 * 1024 * 1024), ""),
        ("sysctl", "-n", "kern.hostname"): (0, "freebsd-test", ""),
        ("id", "-Gn", "ilyass"): (0, "wheel", ""),
        ("pw", "group", "show", "video"): (1, "", ""),
        ("sysrc", "-f", "/boot/loader.conf", "-n", "snd_driver_load"): (0, "", ""),
        ("pkg", "info", "-e", "xorg"): (1, "", ""),
        ("pciconf", "-lv"): (0, "", ""),
    }
    return FakeRunner(responses)


@pytest.fixture
def configured_runner():
    """A fake runner matching a fully provisioned desktop (for planner/validator)."""
    responses = {
        ("uname", "-s"): (0, "FreeBSD", ""),
        ("uname", "-r"): (0, "15.0-RELEASE", ""),
        ("uname", "-v"): (0, "FreeBSD 15.0-RELEASE #0: x86_64", ""),
        ("uname", "-m"): (0, "amd64", ""),
        ("sysctl", "-n", "kern.vm_guest"): (0, "kvm", ""),
        ("sysctl", "-n", "hw.smbios.system.product"): (0, "QEMU Standard PC (i440FX + PIIX, 1996)", ""),
        ("sysctl", "-n", "hw.model"): (0, "QEMU Virtual CPU version 2.5+", ""),
        ("sysctl", "-n", "hw.ncpu"): (0, "2", ""),
        ("sysctl", "-n", "hw.physmem"): (0, str(2 * 1024 * 1024 * 1024), ""),
        ("sysctl", "-n", "kern.hostname"): (0, "freebsd-test", ""),
        ("id", "-Gn", "ilyass"): (0, "wheel video", ""),
        ("pw", "group", "show", "video"): (0, "", ""),
        ("sysrc", "-f", "/boot/loader.conf", "-n", "snd_driver_load"): (0, "YES", ""),
        ("pkg", "info", "-e", "xorg"): (0, "", ""),
        ("pkg", "query", "%v", "xorg"): (0, "7.5.3_2", ""),
        ("pciconf", "-lv"): (0, "", ""),
    }
    return FakeRunner(responses)


def make_state(
    *,
    vm_guest="kvm",
    smbios="QEMU Standard PC (i440FX + PIIX, 1996)",
    packages=None,
    services=None,
    in_video_group=False,
    video_group_exists=True,
    audio_configured=False,
    xinitrc_exists=False,
    xinitrc_backup_exists=False,
    xinitrc_content="",
    wm_config_files=None,
):
    """Build a CurrentState with a realistic DesktopState for planner tests."""
    from freebsd_setup.models import (
        Confidence,
        CurrentState,
        DesktopState,
        GraphicsInfo,
        PackageInfo,
        ServiceInfo,
        SystemInfo,
        UserInfo,
        VirtualizationInfo,
        VirtualizationKind,
    )

    from freebsd_setup.virtual_detect import _KERN_STRINGS

    kind = _KERN_STRINGS.get(vm_guest, VirtualizationKind.UNKNOWN)
    packages = packages or {}
    services = services or {}
    user = UserInfo(name="ilyass", uid=1001, gid=1001, home="/home/ilyass", shell="/bin/sh")
    current = CurrentState(
        system=SystemInfo(
            os_name="FreeBSD",
            os_version="15.0-RELEASE",
            kernel_version="FreeBSD 15.0-RELEASE #0",
            architecture="amd64",
            cpu_model="QEMU Virtual CPU",
            cpu_count=2,
            ram_mb=2048,
            hostname="freebsd-test",
        ),
        virtualization=VirtualizationInfo(
            kind=kind, confidence=Confidence.HIGH, evidence={"kern.vm_guest": vm_guest, "hw.smbios.system.product": smbios}
        ),
        graphics=GraphicsInfo(gpu=None, xorg_installed=True),
        users=[user],
        desktop=DesktopState(
            user=user,
            packages=packages,
            services=services,
            in_video_group=in_video_group,
            video_group_exists=video_group_exists,
            audio_configured=audio_configured,
            xinitrc_path="/home/ilyass/.xinitrc",
            xinitrc_exists=xinitrc_exists,
            xinitrc_backup_exists=xinitrc_backup_exists,
            xinitrc_content=xinitrc_content,
            wm_config_files=wm_config_files or {},
        ),
    )
    return current


def make_package(name, installed=True, version="1.0"):
    from freebsd_setup.models import PackageInfo

    return PackageInfo(name=name, installed=installed, version=version if installed else None)


def make_service(name, installed=True, enabled=True, running=True):
    from freebsd_setup.models import ServiceInfo

    return ServiceInfo(name=name, installed=installed, enabled=enabled, running=running)
