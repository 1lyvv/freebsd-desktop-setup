"""Plan builder: current state + desired state -> ordered, idempotent steps.

Pure logic: no commands are executed here. Every step the executor later
runs originates in :func:`build_plan`, which only emits a step when the
current state does not already satisfy it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Sequence, Tuple

from .models import CurrentState, DesiredState
from .window_managers import (
    BASE_PACKAGES,
    BASE_SERVICES,
    VIDEO_GROUP,
    WHEEL_GROUP,
    Backend,
    ConfigFile,
    WindowManager,
    get_backend,
    get_window_manager,
)
from .xinitrc import render_xinitrc


@dataclass
class PlanStep:
    """One unit of work. ``kind`` drives the executor's behaviour."""

    kind: str
    description: str
    packages: Tuple[str, ...] = ()
    services: Tuple[str, ...] = ()
    command: Tuple[str, ...] = ()
    file_path: str = ""
    content: str = ""
    executable: bool = False

    def __str__(self) -> str:
        return self.description


@dataclass
class Plan:
    """An ordered, idempotent list of steps."""

    steps: List[PlanStep] = field(default_factory=list)

    def add(self, step: PlanStep) -> None:
        self.steps.append(step)

    @property
    def empty(self) -> bool:
        return not self.steps

    @property
    def summary(self) -> str:
        if self.empty:
            return "nothing to do - system already matches the desired state"
        counts: dict = {}
        for step in self.steps:
            counts[step.kind] = counts.get(step.kind, 0) + 1
        parts = [
            f"{count} {kind.replace('_', ' ')}{'' if count == 1 else 's'}"
            for kind, count in counts.items()
        ]
        return f"{len(self.steps)} step{'s' if len(self.steps) != 1 else ''}: " + ", ".join(parts)

    def describe(self) -> str:
        return "\n".join(f"  - {step}" for step in self.steps)


def candidate_packages(desired: DesiredState, wm: WindowManager, backend: Backend) -> List[str]:
    """Every package the desired state requires, deduplicated in order."""
    packages: List[str] = []
    for package in BASE_PACKAGES + wm.packages + backend.packages:
        if not desired.clipboard and package == "xclip":
            continue
        if package not in packages:
            packages.append(package)
    return packages


def build_plan(current: CurrentState, desired: DesiredState) -> Plan:
    """Compute the steps needed to reach ``desired`` from ``current``."""
    wm = get_window_manager(desired.window_manager)
    backend = get_backend(current.virtualization.kind)
    desktop = current.desktop
    if desktop is None:
        raise ValueError("current state has no desktop information; run discovery first")

    plan = Plan()
    user = desktop.user
    home = user.home
    packages = candidate_packages(desired, wm, backend)
    services = list(BASE_SERVICES) + list(backend.services)

    missing = [
        name for name in packages
        if not (desktop.packages.get(name) and desktop.packages[name].installed)
    ]
    if missing:
        plan.add(
            PlanStep(
                kind="install_packages",
                description=f"Install {len(missing)} package{'s' if len(missing) != 1 else ''}: "
                f"{', '.join(missing)}",
                packages=tuple(missing),
            )
        )

    to_enable = [name for name in services if not _service_enabled(desktop, name)]
    if to_enable:
        plan.add(
            PlanStep(
                kind="enable_services",
                description=f"Enable {'services' if len(to_enable) != 1 else 'service'}: "
                f"{', '.join(to_enable)}",
                services=tuple(to_enable),
            )
        )

    if desired.audio and not desktop.audio_configured:
        plan.add(
            PlanStep(
                kind="run_command",
                description="Enable audio: snd_driver_load=\"YES\" in /boot/loader.conf",
                command=("sysrc", "-f", "/boot/loader.conf", "snd_driver_load=YES"),
            )
        )

    if not desktop.in_video_group:
        group = VIDEO_GROUP if desktop.video_group_exists else WHEEL_GROUP
        plan.add(
            PlanStep(
                kind="run_command",
                description=f"Add {user.name} to the {group} group for GPU access",
                command=("pw", "groupmod", group, "-m", user.name),
            )
        )

    xinitrc_path = home + "/.xinitrc"
    content = render_xinitrc(wm, backend, desired, resolution=desired.resolution)
    written_files: List[str] = []

    if desktop.xinitrc_exists and not desktop.xinitrc_backup_exists:
        plan.add(
            PlanStep(
                kind="backup_file",
                description="Back up ~/.xinitrc to ~/.xinitrc.freebsd-setup.bak",
                file_path=xinitrc_path,
            )
        )

    if content != desktop.xinitrc_content:
        plan.add(
            PlanStep(
                kind="write_file",
                description="Write ~/.xinitrc",
                file_path=xinitrc_path,
                content=content,
            )
        )
        written_files.append(xinitrc_path)

    for config_file in wm.config_files:
        path = _config_path(home, config_file)
        if not desktop.wm_config_files.get(path, False):
            plan.add(
                PlanStep(
                    kind="write_file",
                    description=f"Write ~/{config_file.rel_path}",
                    file_path=path,
                    content=config_file.template,
                    executable=config_file.executable,
                )
            )
            written_files.append(path)

    if written_files:
        plan.add(
            PlanStep(
                kind="run_command",
                description="Set ownership of desktop configuration files",
                command=("chown", f"{user.name}:{user.gid}", *written_files),
            )
        )

    return plan


def _service_enabled(desktop, name: str) -> bool:
    service = desktop.services.get(name)
    return bool(service and service.enabled)


def _config_path(home: str, config_file: ConfigFile) -> str:
    return home + "/" + config_file.rel_path
