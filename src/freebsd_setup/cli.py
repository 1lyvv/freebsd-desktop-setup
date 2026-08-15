"""Command-line interface.

Commands:
    (none)   interactive provisioning: detect -> configure -> plan -> apply
    detect   print a read-only snapshot of the system
    plan     compute the steps for a desired state (no changes)
    apply    plan and execute the steps (requires root)
    doctor   run read-only validation checks
    status   summary of the current desktop state

Global flags: ``--verbose`` for debug logging, ``--version``.
"""

from __future__ import annotations

import argparse
import sys
from typing import List, Optional

from . import __version__, logging
from .discovery import (
    discover_current_state,
    discover_desktop_state,
    discover_users,
)
from .errors import SetupError, UnsupportedSystemError
from .executor import Executor
from .models import CurrentState, DesiredState, UserInfo
from .planner import build_plan, candidate_packages
from .runner import CommandRunner
from .validator import print_checks, run_checks
from .window_managers import (
    BASE_SERVICES,
    get_backend,
    get_window_manager,
    list_window_managers,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="freebsd-setup",
        description="Provision a FreeBSD desktop (Xorg + window manager).",
    )
    parser.add_argument("-V", "--version", action="version", version=__version__)
    parser.add_argument("-v", "--verbose", action="store_true", help="debug output")
    sub = parser.add_subparsers(dest="command", metavar="command")

    for name, help_text in (
        ("detect", "snapshot the system (read-only)"),
        ("plan", "show the steps to reach a desired state"),
        ("apply", "plan and apply the steps (requires root)"),
        ("doctor", "run validation checks (read-only)"),
        ("status", "summarise the current desktop state"),
    ):
        cmd = sub.add_parser(name, help=help_text)
        if name in ("plan", "apply", "doctor", "status"):
            _add_desired_flags(cmd)
        if name == "apply":
            cmd.add_argument("-y", "--yes", action="store_true", help="skip confirmation")
            cmd.add_argument("--dry-run", action="store_true", help="show steps, change nothing")
        cmd.set_defaults(func=_COMMANDS[name])

    parser.set_defaults(func=None)
    return parser


def _add_desired_flags(parser: argparse.ArgumentParser) -> None:
    wm_keys = [key for key, _ in list_window_managers()]
    parser.add_argument("-u", "--user", help="user account to configure")
    parser.add_argument("-w", "--wm", choices=wm_keys, help="window manager")
    parser.add_argument(
        "--audio", choices=("yes", "no"), help="enable audio (snd_driver_load)"
    )
    parser.add_argument(
        "--clipboard", choices=("yes", "no"), help="install clipboard support (xclip)"
    )


_COMMANDS: dict = {}


def _register(name):
    def wrap(func):
        _COMMANDS[name] = func
        return func

    return wrap


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    logging.log.verbosity = 1 if args.verbose else 0

    if args.command is None:
        return _provision(args)

    try:
        return args.func(args)
    except UnsupportedSystemError as exc:
        logging.fail(str(exc))
        if exc.hint:
            logging.info(f"hint: {exc.hint}")
        return 2
    except SetupError as exc:
        logging.fail(str(exc))
        if exc.hint:
            logging.info(f"hint: {exc.hint}")
        return 1
    except KeyboardInterrupt:
        logging.warn("interrupted")
        return 130


def _build_runner(args) -> CommandRunner:
    dry_run = getattr(args, "dry_run", False)
    return CommandRunner(dry_run=dry_run)


@_register("detect")
def _cmd_detect(args) -> int:
    runner = _build_runner(args)
    current = discover_current_state(runner)
    _print_current_state(current)
    return 0


def _print_current_state(current: CurrentState) -> None:
    system = current.system
    logging.section("System")
    print(f"  OS: {system.os_name} {system.os_version} ({system.architecture})")
    print(f"  Kernel: {system.kernel_version}")
    print(f"  Host: {system.hostname}")
    print(f"  CPU: {system.cpu_model} ({system.cpu_count} core{'s' if system.cpu_count != 1 else ''})")
    print(f"  RAM: {system.ram_mb} MB")

    logging.section("Virtualization")
    print(f"  {current.virtualization.label} (confidence: {current.virtualization.confidence.value})")
    for key, value in current.virtualization.evidence.items():
        print(f"    evidence: {key}={value}")

    logging.section("Graphics")
    graphics = current.graphics
    print(f"  GPU: {graphics.gpu or 'unknown'}")
    xorg = graphics.xorg_version or "not installed"
    print(f"  Xorg: {xorg}")
    print(f"  X11 session: {graphics.display_server or 'no active session'}")
    print(f"  Resolutions: {', '.join(graphics.resolutions) if graphics.resolutions else 'none detected'}")

    logging.section("Users")
    if not current.users:
        print("  (no user accounts with UID >= 1000 found)")
    for user in current.users:
        print(f"  {user.name} (uid {user.uid}, home {user.home}, groups: {', '.join(user.groups) or '-'})")


@_register("plan")
def _cmd_plan(args) -> int:
    runner = _build_runner(args)
    current = discover_current_state(runner)
    desired, wm, backend = _resolve_desired(runner, current, args, interactive=True)
    _attach_desktop_state(runner, current, desired, wm, backend)
    plan = build_plan(current, desired)
    logging.section("Plan")
    print(plan.describe())
    logging.info(plan.summary)
    return 0


@_register("apply")
def _cmd_apply(args) -> int:
    runner = _build_runner(args)
    current = discover_current_state(runner)
    desired, wm, backend = _resolve_desired(runner, current, args, interactive=not (args.user and args.wm))
    _attach_desktop_state(runner, current, desired, wm, backend)
    plan = build_plan(current, desired)

    logging.section("Plan")
    print(plan.describe())
    logging.info(plan.summary)

    if not plan.empty and not args.yes:
        if not logging.ask_yes_no("Apply these changes?", default=False):
            logging.info("Aborted.")
            return 1

    executor = Executor(runner)
    executor.apply(plan)

    _attach_desktop_state(runner, current, desired, wm, backend, fresh=True)
    logging.section("Validation")
    print_checks(run_checks(current, desired))
    return 0


@_register("doctor")
def _cmd_doctor(args) -> int:
    runner = _build_runner(args)
    current = discover_current_state(runner)
    desired, wm, backend = _resolve_desired(runner, current, args, interactive=False)
    _attach_desktop_state(runner, current, desired, wm, backend)
    checks = run_checks(current, desired if args.user or args.wm else None)
    logging.section("Doctor")
    print_checks(checks)
    return 0 if all(c.status.value != "FAIL" for c in checks) else 1


@_register("status")
def _cmd_status(args) -> int:
    runner = _build_runner(args)
    current = discover_current_state(runner)
    _print_current_state(current)
    desired, wm, backend = _resolve_desired(runner, current, args, interactive=False)
    _attach_desktop_state(runner, current, desired, wm, backend)
    logging.section("Desktop")
    print_checks(run_checks(current, desired))
    return 0


def _provision(args) -> int:
    runner = _build_runner(args)
    current = discover_current_state(runner)
    _print_current_state(current)

    desired, wm, backend = _resolve_desired(runner, current, args, interactive=True)
    _attach_desktop_state(runner, current, desired, wm, backend)
    plan = build_plan(current, desired)

    logging.section("Plan")
    print(plan.describe())
    logging.info(plan.summary)

    if not logging.ask_yes_no("Apply these changes?", default=True):
        logging.info("Aborted.")
        return 1

    executor = Executor(runner)
    executor.apply(plan)

    _attach_desktop_state(runner, current, desired, wm, backend, fresh=True)
    logging.section("Validation")
    print_checks(run_checks(current, desired))
    logging.info(
        "Done. Log in as "
        + desired.user
        + " and run `startx`. The window manager "
        + wm.start_command
        + " will start automatically."
    )
    return 0


def _resolve_desired(
    runner: CommandRunner,
    current: CurrentState,
    args,
    interactive: bool,
):
    """Configure the desired state from flags/prompts and resolve WM/backend."""
    from .config import configure

    users = current.users or discover_users(runner)
    if not users:
        raise SetupError(
            "no user accounts found to configure",
            hint="create a user first, e.g. `pw user add <name> -m -G wheel`.",
        )

    desired = configure(
        users,
        current.graphics,
        user=args.user or None,
        window_manager=args.wm or None,
        audio=None if args.audio is None else args.audio == "yes",
        clipboard=None if args.clipboard is None else args.clipboard == "yes",
        interactive=interactive,
    )
    wm = get_window_manager(desired.window_manager)
    backend = get_backend(current.virtualization.kind)
    return desired, wm, backend


def _attach_desktop_state(
    runner: CommandRunner,
    current: CurrentState,
    desired: DesiredState,
    wm,
    backend,
    fresh: bool = False,
) -> None:
    user = next((u for u in current.users if u.name == desired.user), None)
    if user is None:
        user = discover_users(runner)
        user = next((u for u in user if u.name == desired.user), None)
        if user is None:
            raise SetupError(f"no such user account: {desired.user!r}")
        current.users.append(user)

    packages = candidate_packages(desired, wm, backend)
    services = list(BASE_SERVICES) + list(backend.services)
    config_paths = [user.home + "/" + cf.rel_path for cf in wm.config_files]
    current.desktop = discover_desktop_state(
        runner, user, packages, services, config_paths
    )


if __name__ == "__main__":
    sys.exit(main())
