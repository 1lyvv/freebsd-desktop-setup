"""Tests for hypervisor detection."""

from __future__ import annotations

from freebsd_setup.models import Confidence, VirtualizationKind
from freebsd_setup.virtual_detect import detect_virtualization


def _runner(vm_guest, smbios="", vboxguest_device=False):
    from tests.conftest import FakeRunner

    responses = {
        ("sysctl", "-n", "kern.vm_guest"): (0, vm_guest, ""),
        ("sysctl", "-n", "hw.smbios.system.product"): (0, smbios, ""),
    }
    exists = {"/dev/vboxguest"} if vboxguest_device else set()
    return FakeRunner(responses, exists=exists)


def test_kvm_detected_high_confidence():
    info = detect_virtualization(_runner("kvm", "QEMU Standard PC (i440FX + PIIX, 1996)"))
    assert info.kind == VirtualizationKind.QEMU_KVM
    assert info.confidence == Confidence.HIGH
    assert info.evidence["kern.vm_guest"] == "kvm"


def test_virtualbox_detected_via_sysctl():
    info = detect_virtualization(_runner("vbox", "VirtualBox"))
    assert info.kind == VirtualizationKind.VIRTUALBOX
    assert info.confidence == Confidence.HIGH


def test_bare_metal_none():
    info = detect_virtualization(_runner("none"))
    assert info.kind == VirtualizationKind.BARE_METAL
    assert info.confidence == Confidence.HIGH


def test_unknown_string_maps_to_unknown():
    info = detect_virtualization(_runner("generic"))
    assert info.kind == VirtualizationKind.UNKNOWN
    assert info.confidence == Confidence.HIGH


def test_all_known_kernel_strings_map():
    expectations = {
        "none": VirtualizationKind.BARE_METAL,
        "kvm": VirtualizationKind.QEMU_KVM,
        "qemu": VirtualizationKind.QEMU_TCG,
        "bhyve": VirtualizationKind.BHYVE,
        "vbox": VirtualizationKind.VIRTUALBOX,
        "vmware": VirtualizationKind.VMWARE,
        "hv": VirtualizationKind.HYPERV,
        "xen": VirtualizationKind.XEN,
        "parallels": VirtualizationKind.PARALLELS,
    }
    for raw, expected in expectations.items():
        assert detect_virtualization(_runner(raw)).kind == expected, raw


def test_smbios_fallback_when_sysctl_empty():
    info = detect_virtualization(_runner("", "VirtualBox"))
    assert info.kind == VirtualizationKind.VIRTUALBOX
    assert info.confidence == Confidence.MEDIUM


def test_device_fallback_when_nothing_else():
    info = detect_virtualization(_runner("", "", vboxguest_device=True))
    assert info.kind == VirtualizationKind.VIRTUALBOX
    assert info.confidence == Confidence.MEDIUM


def test_bare_metal_low_confidence_when_no_signals():
    info = detect_virtualization(_runner("", "", vboxguest_device=False))
    assert info.kind == VirtualizationKind.BARE_METAL
    assert info.confidence == Confidence.LOW
