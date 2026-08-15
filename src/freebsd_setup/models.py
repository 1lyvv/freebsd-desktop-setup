"""Typed models for the system's current and desired state.

Discovery produces a :class:`CurrentState` snapshot. The interactive
configuration phase produces a :class:`DesiredState`. The planner compares
the two; the executor and validator consume the result.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional


class VirtualizationKind(str, Enum):
    """Recognised hypervisor families."""

    BARE_METAL = "bare_metal"
    QEMU_KVM = "qemu_kvm"
    QEMU_TCG = "qemu_tcg"
    VIRTUALBOX = "virtualbox"
    VMWARE = "vmware"
    HYPERV = "hyperv"
    BHYVE = "bhyve"
    XEN = "xen"
    PARALLELS = "parallels"
    UNKNOWN = "unknown"

    @property
    def label(self) -> str:
        return _LABELS[self]


_LABELS = {
    VirtualizationKind.BARE_METAL: "Bare metal (no virtualization detected)",
    VirtualizationKind.QEMU_KVM: "QEMU/KVM",
    VirtualizationKind.QEMU_TCG: "QEMU (TCG emulation)",
    VirtualizationKind.VIRTUALBOX: "VirtualBox",
    VirtualizationKind.VMWARE: "VMware",
    VirtualizationKind.HYPERV: "Hyper-V",
    VirtualizationKind.BHYVE: "bhyve",
    VirtualizationKind.XEN: "Xen",
    VirtualizationKind.PARALLELS: "Parallels",
    VirtualizationKind.UNKNOWN: "Unknown",
}


class Confidence(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


@dataclass
class SystemInfo:
    """Read-only facts about the operating system."""

    os_name: str
    os_version: str
    kernel_version: str
    architecture: str
    cpu_model: str
    cpu_count: int
    ram_mb: int
    hostname: str


@dataclass
class UserInfo:
    """A real user account from the system account database."""

    name: str
    uid: int
    gid: int
    home: str
    shell: str
    groups: List[str] = field(default_factory=list)


@dataclass
class VirtualizationInfo:
    """Detected hypervisor with confidence and evidence."""

    kind: VirtualizationKind
    confidence: Confidence
    evidence: Dict[str, str] = field(default_factory=dict)

    @property
    def label(self) -> str:
        return self.kind.label


@dataclass
class GraphicsInfo:
    """Best-effort graphics discovery (never a hard failure)."""

    gpu: Optional[str] = None
    xorg_installed: bool = False
    xorg_version: Optional[str] = None
    x11_available: bool = False
    display_server: Optional[str] = None
    resolutions: List[str] = field(default_factory=list)
    resolution_detected: bool = False


@dataclass
class PackageInfo:
    name: str
    installed: bool
    version: Optional[str] = None


@dataclass
class ServiceInfo:
    """FreeBSD service state: installed vs enabled vs running."""

    name: str
    installed: bool
    enabled: bool
    running: bool


@dataclass
class DesktopState:
    """Current per-user desktop state used by the planner.

    All of it is discovered read-only; ``wm_config_files`` maps absolute
    config paths to whether they already exist.
    """

    user: UserInfo
    packages: Dict[str, PackageInfo] = field(default_factory=dict)
    services: Dict[str, ServiceInfo] = field(default_factory=dict)
    in_video_group: bool = False
    video_group_exists: bool = False
    audio_configured: bool = False
    xinitrc_path: str = ""
    xinitrc_exists: bool = False
    xinitrc_backup_exists: bool = False
    xinitrc_content: str = ""
    wm_config_files: Dict[str, bool] = field(default_factory=dict)


@dataclass
class CurrentState:
    """Full read-only snapshot of the system."""

    system: SystemInfo
    virtualization: VirtualizationInfo
    graphics: GraphicsInfo
    users: List[UserInfo]
    desktop: Optional[DesktopState] = None


@dataclass
class DesiredState:
    """What the user asked for; the planner turns it into a plan."""

    user: str
    window_manager: str
    audio: bool
    clipboard: bool
    display_manager: Optional[str] = None  # v1: always None (no DM)
    resolution: Optional[str] = None       # chosen from detected modes, if any
