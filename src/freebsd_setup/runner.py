"""Safe command execution layer.

Every system command in the application goes through :class:`CommandRunner`.
It centralises policy:

* commands are always passed as argument arrays (never ``shell=True``);
* stdout/stderr are captured as text;
* exit codes are explicit and mapped to :class:`CommandError`;
* optional timeouts prevent hangs;
* ``dry_run`` mode records what *would* run and returns a simulated result
  without executing anything (used by ``apply --dry-run``);
* every executed command is logged at DEBUG level.

Unit tests inject a scripted fake runner so no real FreeBSD command is
ever needed to test discovery or planning logic.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Union

from .errors import CommandError, RootRequiredError
from .logging import format_command, log

PathLike = Union[str, os.PathLike]


@dataclass
class CommandResult:
    """Outcome of a single command invocation."""

    args: Sequence[str]
    returncode: int
    stdout: str
    stderr: str
    elapsed: float = 0.0
    simulated: bool = False

    @property
    def ok(self) -> bool:
        return self.returncode == 0

    def combined(self) -> str:
        return "\n".join(line for line in (self.stdout, self.stderr) if line)


class CommandRunner:
    """Execute commands safely and uniformly.

    Parameters
    ----------
    dry_run:
        When true, no command is executed; simulated results are returned
        and recorded in :attr:`simulated`.
    timeout:
        Per-command timeout in seconds (``None`` disables it).
    """

    def __init__(self, dry_run: bool = False, timeout: Optional[float] = 60.0) -> None:
        self.dry_run = dry_run
        self.timeout = timeout
        self.executed: List[Sequence[str]] = []
        self.simulated: List[Sequence[str]] = []

    def run(
        self,
        args: Sequence[str],
        *,
        check: bool = False,
        env: Optional[Dict[str, str]] = None,
    ) -> CommandResult:
        """Run ``args`` and return a :class:`CommandResult`.

        Raises :class:`CommandError` when ``check`` is true and the exit
        code is non-zero, or when the command times out.
        """
        if not args or not all(isinstance(a, str) for a in args):
            raise ValueError("commands must be non-empty sequences of strings")

        if self.dry_run:
            return self._simulate(args)

        log.debug("$ " + format_command(args))
        command_env = dict(os.environ)
        if env:
            command_env.update(env)

        started = time.monotonic()
        try:
            proc = subprocess.run(
                list(args),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env=command_env,
                timeout=self.timeout,
                check=False,
            )
        except FileNotFoundError:
            raise CommandError(
                list(args), 127, "", "command not found: " + args[0]
            ) from None
        except subprocess.TimeoutExpired as exc:
            raise CommandError(
                list(args),
                -1,
                exc.stdout.decode() if isinstance(exc.stdout, bytes) else (exc.stdout or ""),
                "command timed out after "
                f"{self.timeout:g}s" if self.timeout else "command timed out",
                message=(
                    f"command timed out after {self.timeout:g}s: {format_command(args)}"
                ),
            ) from None

        elapsed = time.monotonic() - started
        result = CommandResult(
            args=list(args),
            returncode=proc.returncode,
            stdout=proc.stdout or "",
            stderr=proc.stderr or "",
            elapsed=elapsed,
        )
        self.executed.append(result.args)

        if check and not result.ok:
            raise CommandError(
                result.args,
                result.returncode,
                result.stdout,
                result.stderr,
            )
        return result

    def check(self, args: Sequence[str], *, env: Optional[Dict[str, str]] = None) -> bool:
        """Run ``args`` and return whether it exited with status 0.

        Never raises; use for existence/status probes such as
        ``pkg info -e <name>``.
        """
        result = self.run(args, env=env)
        return result.ok

    def capture(
        self,
        args: Sequence[str],
        *,
        default: str = "",
        env: Optional[Dict[str, str]] = None,
    ) -> str:
        """Run ``args`` and return trimmed stdout, or ``default`` on failure."""
        result = self.run(args, env=env)
        if not result.ok:
            return default
        return result.stdout.strip()

    def capture_lines(
        self,
        args: Sequence[str],
        *,
        default: Sequence[str] = (),
        env: Optional[Dict[str, str]] = None,
    ) -> List[str]:
        output = self.capture(args, default="", env=env)
        return [line for line in output.splitlines() if line.strip()] if output else list(default)

    def which(self, name: str) -> Optional[str]:
        """Return the absolute path of ``name`` in PATH, or ``None``."""
        if self.dry_run:
            return None
        return shutil.which(name)

    def path_exists(self, path: PathLike) -> bool:
        """Return whether a file/directory exists (no command required)."""
        return os.path.exists(path)

    def _simulate(self, args: Sequence[str]) -> CommandResult:
        log.debug("DRY-RUN: would run " + format_command(args))
        self.simulated.append(list(args))
        return CommandResult(
            args=list(args),
            returncode=0,
            stdout="",
            stderr="",
            simulated=True,
        )

    def is_root(self) -> bool:
        return os.geteuid() == 0

    def require_root(self) -> None:
        if not self.is_root():
            raise RootRequiredError(
                "This operation requires root privileges.",
                hint="Run the command again as root, e.g. `sudo freebsd-setup apply`.",
            )

    @property
    def dry_run_enabled(self) -> bool:
        return self.dry_run
