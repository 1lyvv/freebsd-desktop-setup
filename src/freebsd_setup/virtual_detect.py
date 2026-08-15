"""Hypervisor detection for FreeBSD.

Primary signal: the ``kern.vm_guest`` sysctl, populated by the kernel from
the CPUID hypervisor leaf. Values observed on FreeBSD (see
``sys/x86/x86/identcpu.c``):

* ``none``   - no hypervisor
* ``generic``- present but unrecognised
* ``kvm``    - "KVMKVMKVM\0\0\0"
* ``bhyve``  - "bhyve bhyve \0"
* ``vbox``   - "VBoxVBoxVBox"
* ``vmware`` - "VMwareVMware"
* ``hv``     - Hyper-V ("Microsoft Hv")
* ``xen``    - Xen ("XenVMMXenVMM")
* ``nvmm``   - "___ NVMM ___"
* ``parallels`` - "prl hyperv"
* ``qemu``   - TCG full emulation (no hypervisor signature)

``bhyve`` also reports a hypervisor CPUID signature of its own. ``qemu``
appears when the guest runs under pure TCG emulation (no KVM).

Secondary signals (used when the sysctl is empty or to corroborate):

* SMBIOS product strings, e.g. ``QEMU Standard PC`` or
  ``VirtualBox``.
* the presence of device nodes such as ``/dev/vboxguest``.
"""

from __future__ import annotations

from typing import Dict, Optional

from .models import Confidence, VirtualizationInfo, VirtualizationKind
from .runner import CommandRunner

_SYSCTL = "kern.vm_guest"

# Exact strings FreeBSD's kernel writes into kern.vm_guest.
_KERN_STRINGS: Dict[str, VirtualizationKind] = {
    "none": VirtualizationKind.BARE_METAL,
    "generic": VirtualizationKind.UNKNOWN,
    "kvm": VirtualizationKind.QEMU_KVM,
    "qemu": VirtualizationKind.QEMU_TCG,
    "bhyve": VirtualizationKind.BHYVE,
    "vbox": VirtualizationKind.VIRTUALBOX,
    "vmware": VirtualizationKind.VMWARE,
    "hv": VirtualizationKind.HYPERV,
    "xen": VirtualizationKind.XEN,
    "nvmm": VirtualizationKind.UNKNOWN,
    "parallels": VirtualizationKind.PARALLELS,
}

# Extra values some FreeBSD releases report, normalised here.
_EXTRA_STRINGS: Dict[str, VirtualizationKind] = {
    "virtualbox": VirtualizationKind.VIRTUALBOX,
    "vm": VirtualizationKind.UNKNOWN,
    "vmware_esxi": VirtualizationKind.VMWARE,
    "kvm_and_qemu": VirtualizationKind.QEMU_KVM,
}

# SMBIOS product substrings -> kind, used as a secondary signal.
_SMBIOS_HINTS: Dict[str, VirtualizationKind] = {
    "qemu": VirtualizationKind.QEMU_KVM,
    "kvm": VirtualizationKind.QEMU_KVM,
    "virtualbox": VirtualizationKind.VIRTUALBOX,
    "vmware": VirtualizationKind.VMWARE,
    "hyper-v": VirtualizationKind.HYPERV,
    "xen": VirtualizationKind.XEN,
    "parallels": VirtualizationKind.PARALLELS,
    "bochs": VirtualizationKind.UNKNOWN,
}

_DEVICE_HINTS: Dict[str, VirtualizationKind] = {
    "/dev/vboxguest": VirtualizationKind.VIRTUALBOX,
}


def detect_virtualization(runner: CommandRunner) -> VirtualizationInfo:
    """Detect the hypervisor, preferring the ``kern.vm_guest`` sysctl.

    Falls back to SMBIOS product and device-node hints. Confidence is
    ``high`` for an exact sysctl match, ``medium`` for SMBIOS/device
    corroboration and ``low`` for a bare-metal guess.
    """
    raw = runner.capture(["sysctl", "-n", _SYSCTL], default="").strip().lower()

    if raw:
        kind = _KERN_STRINGS.get(raw) or _EXTRA_STRINGS.get(raw)
        if kind is not None:
            evidence = {_SYSCTL: raw}
            smbios = _read_smbios(runner)
            if smbios and _hint_matches(kind, smbios):
                evidence["hw.smbios.system.product"] = smbios
            return VirtualizationInfo(kind=kind, confidence=Confidence.HIGH, evidence=evidence)
        return VirtualizationInfo(
            kind=VirtualizationKind.UNKNOWN,
            confidence=Confidence.MEDIUM,
            evidence={_SYSCTL: raw},
        )

    evidence: Dict[str, str] = {}
    smbios = _read_smbios(runner)
    if smbios:
        evidence["hw.smbios.system.product"] = smbios
        hint = _match_smbios(smbios)
        if hint is not None:
            return VirtualizationInfo(kind=hint, confidence=Confidence.MEDIUM, evidence=evidence)

    for path, kind in _DEVICE_HINTS.items():
        if runner.path_exists(path):
            evidence[path] = "present"
            return VirtualizationInfo(kind=kind, confidence=Confidence.MEDIUM, evidence=evidence)

    return VirtualizationInfo(
        kind=VirtualizationKind.BARE_METAL,
        confidence=Confidence.LOW,
        evidence={"note": "no virtualization indicators found"},
    )


def _read_smbios(runner: CommandRunner) -> Optional[str]:
    product = runner.capture(
        ["sysctl", "-n", "hw.smbios.system.product"], default=""
    ).strip()
    return product or None


def _match_smbios(product: str) -> Optional[VirtualizationKind]:
    lower = product.lower()
    for hint, kind in _SMBIOS_HINTS.items():
        if hint in lower:
            return kind
    return None


def _hint_matches(kind: VirtualizationKind, product: str) -> bool:
    return _match_smbios(product) == kind
