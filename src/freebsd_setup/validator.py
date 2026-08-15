"""Post-state validation and the ``doctor`` command.

Read-only checks producing ``OK``/``WARN``/``FAIL`` results. ``doctor``
uses them against the live system; ``apply`` re-runs them afterwards to
prove the machine reached the desired state.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import List, Optional

from .models import CurrentState, DesiredState
from .planner import candidate_packages
from .window_managers import (
    BASE_SERVICES,
    VIDEO_GROUP,
    WHEEL_GROUP,
    Backend,
    WindowManager,
    get_backend,
    get_window_manager,
)


class Status(str, Enum):
    OK = "OK"
    WARN = "WARN"
    FAIL = "FAIL"


@dataclass
class CheckResult:
    name: str
    status: Status
    message: str


def run_checks(
    current: CurrentState,
    desired: Optional[DesiredState] = None,
) -> List[CheckResult]:
    """Run all applicable checks against a (fresh) current state."""
    checks: List[CheckResult] = []
    system = current.system

    if system.os_name == "FreeBSD":
        checks.append(
            CheckResult(
                "operating system", Status.OK, f"FreeBSD {system.os_version}"
            )
        )
    else:
        checks.append(
            CheckResult(
                "operating system",
                Status.FAIL,
                f"expected FreeBSD, found {system.os_name!r}",
            )
        )

    graphics = current.graphics
    if graphics.xorg_installed:
        version = graphics.xorg_version or "unknown"
        checks.append(CheckResult("xorg", Status.OK, f"installed ({version})"))
    else:
        checks.append(
            CheckResult("xorg", Status.FAIL, "not installed (pkg install xorg)")
        )

    if desired is None:
        return checks

    wm = get_window_manager(desired.window_manager)
    backend = get_backend(current.virtualization.kind)
    desktop = current.desktop
    if desktop is None:
        checks.append(
            CheckResult("desktop state", Status.FAIL, "no desktop information available")
        )
        return checks

    for package in candidate_packages(desired, wm, backend):
        installed = desktop.packages.get(package)
        status = Status.OK if (installed and installed.installed) else Status.FAIL
        message = (
            f"{package} installed" if status == Status.OK else f"{package} not installed"
        )
        checks.append(CheckResult(f"package: {package}", status, message))

    for service in list(BASE_SERVICES) + list(backend.services):
        info = desktop.services.get(service)
        if info is None:
            checks.append(
                CheckResult(f"service: {service}", Status.FAIL, "not installed")
            )
        elif info.enabled:
            running = "running" if info.running else "not running"
            checks.append(
                CheckResult(f"service: {service}", Status.OK, f"enabled, {running}")
            )
        else:
            checks.append(
                CheckResult(f"service: {service}", Status.FAIL, "installed but disabled")
            )

    group = VIDEO_GROUP if desktop.video_group_exists else WHEEL_GROUP
    if desktop.in_video_group or group == WHEEL_GROUP:
        checks.append(
            CheckResult(
                "GPU access",
                Status.OK,
                f"{desktop.user.name} is in the {group} group",
            )
        )
    else:
        checks.append(
            CheckResult(
                "GPU access",
                Status.FAIL,
                f"{desktop.user.name} is not in the {group} group",
            )
        )

    if desired.audio:
        if desktop.audio_configured:
            checks.append(
                CheckResult("audio", Status.OK, "snd_driver_load enabled in loader.conf")
            )
        else:
            checks.append(
                CheckResult(
                    "audio", Status.FAIL, "snd_driver_load not enabled in loader.conf"
                )
            )

    xinitrc_ok = f"exec {wm.start_command}" in desktop.xinitrc_content
    checks.append(
        CheckResult(
            "~/.xinitrc",
            Status.OK if xinitrc_ok else Status.FAIL,
            "references " + wm.start_command if xinitrc_ok
            else "does not reference " + wm.start_command,
        )
    )

    for config_file in wm.config_files:
        path = desktop.user.home + "/" + config_file.rel_path
        exists = desktop.wm_config_files.get(path, False)
        checks.append(
            CheckResult(
                f"config: ~/{config_file.rel_path}",
                Status.OK if exists else Status.FAIL,
                "present" if exists else "missing",
            )
        )

    if desired.resolution:
        if desired.resolution in graphics.resolutions:
            checks.append(
                CheckResult(
                    "resolution",
                    Status.OK,
                    f"{desired.resolution} is available",
                )
            )
        elif graphics.x11_available:
            checks.append(
                CheckResult(
                    "resolution",
                    Status.WARN,
                    f"{desired.resolution} not detected; xrandr -s will be attempted",
                )
            )
        else:
            checks.append(
                CheckResult(
                    "resolution",
                    Status.WARN,
                    "no active X session during validation; verify after login",
                )
            )

    return checks


def print_checks(checks: List[CheckResult]) -> None:
    from . import logging

    for check in checks:
        symbol = logging.status_symbol(check.status)
        print(f"{symbol} {check.name}: {check.message}")
    failed = sum(1 for check in checks if check.status == Status.FAIL)
    warned = sum(1 for check in checks if check.status == Status.WARN)
    if failed:
        logging.fail(f"{failed} check{'s' if failed != 1 else ''} failed")
    elif warned:
        logging.warn(f"{warned} warning{'s' if warned != 1 else ''}")
    else:
        logging.ok("all checks passed")
