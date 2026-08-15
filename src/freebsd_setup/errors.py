"""Exception types used across the application.

A single, small hierarchy keeps error handling consistent: every expected
failure is a ``SetupError`` subclass carrying an optional hint that the CLI
prints so the user knows what to do next.
"""

from __future__ import annotations

from typing import List, Optional


class SetupError(Exception):
    """Base class for all expected setup failures."""

    hint: Optional[str] = None

    def __init__(self, message: str, hint: Optional[str] = None) -> None:
        super().__init__(message)
        self.hint = hint


class CommandError(SetupError):
    """A system command failed or returned a non-zero exit code."""

    def __init__(
        self,
        command: List[str],
        returncode: int,
        stdout: str,
        stderr: str,
        message: Optional[str] = None,
    ) -> None:
        super().__init__(message or _describe(command, returncode, stderr))
        self.command = list(command)
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr

    def tail(self, lines: int = 5) -> str:
        """Last ``lines`` of combined command output, for error display."""
        combined = "\n".join(line for line in (self.stdout, self.stderr) if line)
        return "\n".join(combined.splitlines()[-lines:])


def _describe(command: List[str], returncode: int, stderr: str) -> str:
    from .logging import format_command

    detail = stderr.strip().splitlines()[-1] if stderr.strip() else ""
    suffix = f": {detail}" if detail else ""
    return f"command failed with exit code {returncode}: {format_command(command)}{suffix}"


class RootRequiredError(SetupError):
    """The requested operation needs root privileges."""


class UserAbort(SetupError):
    """The user cancelled an interactive prompt."""


class UnsupportedSystemError(SetupError):
    """The host is not a supported FreeBSD system."""


class InvalidConfigurationError(SetupError):
    """User-provided input (flags, config) is invalid."""
