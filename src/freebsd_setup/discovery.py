"""Read-only system discovery.

Everything in this module inspects the system without modifying it.
Command output is parsed into the typed models from :mod:`models`.

Parsers for ``pciconf`` and ``xrandr`` output are pure functions so they
can be unit-tested without a graphics card or an X session.
"""

from __future__ import annotations

import os
import pwd
import re
from typing import Dict, List, Optional, Sequence

from .errors import UnsupportedSystemError
from .models import (
    CurrentState,
    DesktopState,
    GraphicsInfo,
    PackageInfo,
    ServiceInfo,
    SystemInfo,
    UserInfo,
    VirtualizationInfo,
)
from .runner import CommandRunner
from .virtual_detect import detect_virtualization

MIN_USER_UID = 1000
NOLOGIN_SHELLS = ("/sbin/nologin", "/usr/sbin/nologin", "/bin/false", "/usr/bin/false")
EXCLUDED_HOMES = ("/nonexistent", "/var/empty", "/usr/share/empty")

DEFAULT_RC_DIRS = ("/usr/local/etc/rc.d", "/etc/rc.d")


# ---------------------------------------------------------------------------
# Operating system
# ---------------------------------------------------------------------------

def _sysctl(runner: CommandRunner, name: str, default: str = "") -> str:
    return runner.capture(["sysctl", "-n", name], default=default)


def detect_system(runner: CommandRunner) -> SystemInfo:
    """Gather OS facts. Raises :class:`UnsupportedSystemError` on non-FreeBSD."""
    os_name = runner.capture(["uname", "-s"], default="")
    if os_name != "FreeBSD":
        raise UnsupportedSystemError(
            f"unsupported operating system: expected FreeBSD, found {os_name!r}",
            hint="This tool is designed for FreeBSD systems.",
        )
    physmem = _sysctl(runner, "hw.physmem", default="0")
    try:
        ram_mb = int(physmem) // (1024 * 1024)
    except ValueError:
        ram_mb = 0
    ncpu = _sysctl(runner, "hw.ncpu", default="1")
    try:
        cpu_count = int(ncpu)
    except ValueError:
        cpu_count = 1
    return SystemInfo(
        os_name=os_name,
        os_version=runner.capture(["uname", "-r"], default="unknown"),
        kernel_version=runner.capture(["uname", "-v"], default="unknown"),
        architecture=runner.capture(["uname", "-m"], default="unknown"),
        cpu_model=_sysctl(runner, "hw.model", default="unknown"),
        cpu_count=cpu_count,
        ram_mb=ram_mb,
        hostname=_sysctl(runner, "kern.hostname", default="unknown"),
    )


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------

def discover_users(
    runner: CommandRunner,
    min_uid: int = MIN_USER_UID,
) -> List[UserInfo]:
    """List real user accounts from the system account database.

    Only accounts that look like humans are returned: UID above
    ``min_uid``, a usable login shell and a real home directory.
    """
    users: List[UserInfo] = []
    for entry in pwd.getpwall():
        if entry.pw_uid < min_uid:
            continue
        if entry.pw_shell in NOLOGIN_SHELLS:
            continue
        if entry.pw_dir in EXCLUDED_HOMES or not os.path.isdir(entry.pw_dir):
            continue
        users.append(
            UserInfo(
                name=entry.pw_name,
                uid=entry.pw_uid,
                gid=entry.pw_gid,
                home=entry.pw_dir,
                shell=entry.pw_shell,
            )
        )
    users.sort(key=lambda user: user.uid)
    for user in users:
        user.groups = user_groups(runner, user.name)
    return users


def lookup_user(runner: CommandRunner, username: str) -> Optional[UserInfo]:
    for user in discover_users(runner):
        if user.name == username:
            return user
    return None


def user_groups(runner: CommandRunner, username: str) -> List[str]:
    return runner.capture_lines(["id", "-Gn", username], default=())


def user_in_group(runner: CommandRunner, username: str, group: str) -> bool:
    return group in user_groups(runner, username)


# ---------------------------------------------------------------------------
# Packages
# ---------------------------------------------------------------------------

def package_info(runner: CommandRunner, name: str) -> PackageInfo:
    installed = runner.check(["pkg", "info", "-e", name])
    version = (
        runner.capture(["pkg", "query", "%v", name], default="") if installed else None
    )
    return PackageInfo(name=name, installed=installed, version=version)


def package_states(
    runner: CommandRunner, names: Sequence[str]
) -> Dict[str, PackageInfo]:
    return {name: package_info(runner, name) for name in names}


# ---------------------------------------------------------------------------
# Services
# ---------------------------------------------------------------------------

def _rc_script_exists(runner: CommandRunner, name: str, rc_dirs: Sequence[str]) -> bool:
    for directory in rc_dirs:
        if runner.path_exists(os.path.join(directory, name)):
            return True
    return False


def service_info(
    runner: CommandRunner,
    name: str,
    rc_dirs: Sequence[str] = DEFAULT_RC_DIRS,
) -> ServiceInfo:
    installed = _rc_script_exists(runner, name, rc_dirs)
    enabled_raw = runner.capture(["sysrc", "-n", f"{name}_enable"], default="")
    enabled = enabled_raw.strip().upper() == "YES"
    running = runner.check(["service", name, "status"])
    return ServiceInfo(
        name=name, installed=installed, enabled=enabled, running=running
    )


def service_states(
    runner: CommandRunner, names: Sequence[str]
) -> Dict[str, ServiceInfo]:
    return {name: service_info(runner, name) for name in names}


def loader_setting(runner: CommandRunner, key: str) -> str:
    """Value of ``key`` in ``/boot/loader.conf`` ("" when unset)."""
    return runner.capture(["sysrc", "-f", "/boot/loader.conf", "-n", key], default="")


# ---------------------------------------------------------------------------
# Graphics
# ---------------------------------------------------------------------------

_GPU_CLASS = re.compile(r"class=0x03")
_VENDOR_LINE = re.compile(r"^\s+vendor\s*=\s*'([^']+)'")
_DEVICE_LINE = re.compile(r"^\s+device\s*=\s*'([^']+)'")
_VENDOR_HEX = re.compile(r"vendor=0x([0-9a-fA-F]+)")
_DEVICE_HEX = re.compile(r"device=0x([0-9a-fA-F]+)")
_RESOLUTION = re.compile(r"^\s*(\d{3,5}x\d{3,5})")
_OUTPUT_LINE = re.compile(r"^\S.*\bconnected\b")
_NEW_SECTION = re.compile(r"^\S")


def parse_pciconf_gpu(text: str) -> Optional[str]:
    """Extract the primary display adapter from ``pciconf -lv`` output."""
    vendor: Optional[str] = None
    device: Optional[str] = None
    in_display = False
    for line in text.splitlines():
        if _GPU_CLASS.search(line):
            in_display = True
            vendor = None
            device = None
            hex_match = _VENDOR_HEX.search(line)
            device_hex = _DEVICE_HEX.search(line)
            if hex_match:
                vendor = "0x" + hex_match.group(1)
            if device_hex:
                device = "0x" + device_hex.group(1)
            continue
        if not in_display:
            continue
        if _NEW_SECTION.match(line) and not line.startswith(" "):
            in_display = False
            continue
        vendor_match = _VENDOR_LINE.match(line)
        if vendor_match:
            vendor = vendor_match.group(1)
            continue
        device_match = _DEVICE_LINE.match(line)
        if device_match:
            device = device_match.group(1)
            continue
    if device:
        return f"{device} ({vendor})" if vendor and not vendor.startswith("0x") else device
    return None


def parse_xrandr_resolutions(text: str) -> List[str]:
    """Extract available resolutions of connected outputs from ``xrandr``."""
    modes: List[str] = []
    seen = set()
    in_connected = False
    for line in text.splitlines():
        if _OUTPUT_LINE.search(line):
            in_connected = True
            continue
        if in_connected and _NEW_SECTION.match(line):
            in_connected = False
        if not in_connected:
            continue
        match = _RESOLUTION.match(line)
        if match:
            mode = match.group(1)
            if mode not in seen:
                seen.add(mode)
                modes.append(mode)
    return modes


def detect_graphics(runner: CommandRunner) -> GraphicsInfo:
    """Best-effort graphics discovery; never raises."""
    gpu = None
    pciconf = runner.capture(["pciconf", "-lv"], default="")
    if pciconf:
        gpu = parse_pciconf_gpu(pciconf)

    xorg_installed = runner.check(["pkg", "info", "-e", "xorg"])
    xorg_version = None
    if xorg_installed:
        xorg_version = runner.capture(["pkg", "query", "%v", "xorg"], default=None)

    display = os.environ.get("DISPLAY")
    wayland = os.environ.get("WAYLAND_DISPLAY")
    display_server = None
    if wayland:
        display_server = "Wayland"
    elif display:
        display_server = "X11"

    x11_available = xorg_installed and display_server is not None

    resolutions: List[str] = []
    resolution_detected = False
    if display and runner.which("xrandr"):
        out = runner.capture(
            ["xrandr"],
            default="",
            env={"DISPLAY": display, "XAUTHORITY": os.environ.get("XAUTHORITY", "")},
        )
        if out:
            resolutions = parse_xrandr_resolutions(out)
            resolution_detected = bool(resolutions)

    return GraphicsInfo(
        gpu=gpu,
        xorg_installed=xorg_installed,
        xorg_version=xorg_version,
        x11_available=x11_available,
        display_server=display_server,
        resolutions=resolutions,
        resolution_detected=resolution_detected,
    )


# ---------------------------------------------------------------------------
# Desktop state (selected user + environment)
# ---------------------------------------------------------------------------

def detect_xinitrc_state(runner: CommandRunner, home: str) -> Dict[str, str]:
    """Return xinitrc facts for ``home`` as a plain dict (absent -> "")."""
    path = os.path.join(home, ".xinitrc")
    backup = os.path.join(home, ".xinitrc.freebsd-setup.bak")
    content = ""
    if runner.path_exists(path):
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as handle:
                content = handle.read()
        except OSError:
            content = ""
    return {
        "path": path,
        "exists": "true" if runner.path_exists(path) else "",
        "backup": "true" if runner.path_exists(backup) else "",
        "content": content,
    }


def discover_desktop_state(
    runner: CommandRunner,
    user: UserInfo,
    package_names: Sequence[str],
    service_names: Sequence[str],
    wm_config_paths: Sequence[str] = (),
) -> DesktopState:
    """Read-only state needed by the planner for a single user."""
    xinitrc = detect_xinitrc_state(runner, user.home)
    wm_config_files: Dict[str, bool] = {
        path: runner.path_exists(path) for path in wm_config_paths
    }
    return DesktopState(
        user=user,
        packages=package_states(runner, package_names),
        services=service_states(runner, service_names),
        in_video_group=user_in_group(runner, user.name, "video"),
        video_group_exists=runner.check(["pw", "group", "show", "video"]),
        audio_configured=loader_setting(runner, "snd_driver_load").upper() == "YES",
        xinitrc_path=xinitrc["path"],
        xinitrc_exists=bool(xinitrc["exists"]),
        xinitrc_backup_exists=bool(xinitrc["backup"]),
        xinitrc_content=xinitrc["content"],
        wm_config_files=wm_config_files,
    )


def discover_current_state(runner: CommandRunner) -> CurrentState:
    """Full read-only snapshot (without the per-user desktop state)."""
    return CurrentState(
        system=detect_system(runner),
        virtualization=detect_virtualization(runner),
        graphics=detect_graphics(runner),
        users=discover_users(runner),
    )


def parse_virtualization(runner: CommandRunner) -> VirtualizationInfo:
    """Compatibility alias; prefer :func:`detect_virtualization`."""
    return detect_virtualization(runner)
