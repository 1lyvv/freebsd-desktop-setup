# freebsd-setup

Provision a FreeBSD desktop environment from the command line: install Xorg
and a window manager, wire up the right guest additions for the hypervisor you
are running under, enable audio and clipboard support, and generate the user's
`~/.xinitrc`.

The tool is **idempotent** and **read-before-write**: it discovers the current
state, builds a minimal plan of changes, asks for confirmation, and validates
the result afterwards.

## Commands

Run it from a checkout, or install it (`pip install .`) and use
`freebsd-setup`:

```
python3 main.py                    # interactive: detect -> plan -> apply -> validate
python3 main.py detect             # read-only system snapshot
python3 main.py plan -u ilyass -w i3
python3 main.py apply -u ilyass -w i3 --dry-run
python3 main.py apply -u ilyass -w i3 -y
python3 main.py doctor             # validation checks (read-only)
python3 main.py status             # summary of the current desktop state
```

`apply` requires root unless `--dry-run` is given.

### Options

| Flag | Meaning |
| --- | --- |
| `-u, --user USER` | account to configure |
| `-w, --wm {twm,i3,bspwm,dwm}` | window manager |
| `--audio {yes,no}` | enable the kernel sound driver |
| `--clipboard {yes,no}` | install clipboard support (`xclip`) |
| `-y, --yes` | skip the confirmation prompt |
| `--dry-run` | show steps without changing anything |
| `-v, --verbose` | debug output |

## What it does

* Detects the hypervisor via `kern.vm_guest` (with SMBIOS and device-node
  fallbacks) and picks the matching guest additions.
* Installs `xorg`, `xinit`, `xterm`, `xrandr`, `dbus` and the chosen window
  manager with its dependencies.
* Enables `dbus` (and the backend's services).
* Adds the selected user to the `video` group (or `wheel` when the group is
  missing).
* Enables audio with `snd_driver_load="YES"` in `/boot/loader.conf` — not
  `rc.conf`, where it has no effect.
* Writes `~/.xinitrc` (backing up an existing one to
  `~/.xinitrc.freebsd-setup.bak`), optional `xrandr -s` line, and the WM's
  config files.
* Validates everything afterwards with `[OK]/[WARN]/[FAIL]` checks.

### Supported window managers

| WM | Packages | Config |
| --- | --- | --- |
| `twm` | `twm` | none |
| `i3` | `i3`, `i3status`, `dmenu` | `~/.config/i3/config` |
| `bspwm` | `bspwm`, `sxhkd`, `dmenu` | `~/.config/bspwm/bspwmrc`, `~/.config/sxhkd/sxhkdrc` |
| `dwm` | `dwm` | none (built from source; customise `config.h`) |

### Hypervisor backends

| Detected | Packages / services | Notes |
| --- | --- | --- |
| QEMU/KVM | none | default VESA driver is sufficient |
| VirtualBox | `virtualbox-ose-additions`; `vboxguest`, `vboxservice` | `VBoxClient-all &` prelude |
| VMware | `xf86-video-vmware`, `xf86-input-vmmouse`, `open-vm-tools` | experimental driver |
| bhyve / bare metal / other | none | no guest additions |

## Requirements

* FreeBSD (tested against FreeBSD 15.x)
* Python 3.9+
* Root privileges for `apply`

Unit tests run anywhere (no FreeBSD needed) with a mocked command runner:

```
pip install -e ".[dev]"
python -m pytest
```

## Layout

```
main.py                  bootstrap entry point (runs from a checkout)
src/freebsd_setup/
  cli.py                 argument parsing and command flow
  discovery.py           read-only system inspection
  virtual_detect.py      hypervisor detection
  window_managers.py     WM and backend registry
  planner.py             current+desired state -> idempotent plan
  executor.py            plan execution (root, dry-run safe)
  validator.py           [OK]/[WARN]/[FAIL] checks
  config.py              interactive/flag-driven configuration
  runner.py              safe command layer (no shell=True)
  models.py              typed system state
  errors.py, logging.py  error and output helpers
tests/                   unit tests with a fake command runner
```

## Warning

The tool installs packages, changes group membership and rewrites
`~/.xinitrc`. Always review the plan with `plan` before running `apply`, and
use `--dry-run` first.

## Credits

Original idea inspired by the FreeBSD VirtualBox setup guide by **Notiee**
([gist](https://gist.github.com/Notiee/b5a9cfd90ddceba1d89e1cb662fd4fce)).
This is a from-scratch reimplementation with hypervisor detection, multiple
window managers, idempotent planning and post-apply validation.
