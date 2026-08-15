"""Interactive and flag-driven configuration -> :class:`DesiredState`.

``configure()`` turns user input into a :class:`DesiredState`. The CLI
passes explicit values for the non-interactive flags; anything left
unset triggers a prompt.
"""

from __future__ import annotations

from typing import List, Optional

from . import logging
from .models import DesiredState, GraphicsInfo, UserInfo
from .window_managers import list_window_managers

_DEFAULT_WM = "i3"
_SKIP_RESOLUTION = "(skip - no resolution change)"


def configure(
    users: List[UserInfo],
    graphics: GraphicsInfo,
    *,
    user: Optional[str] = None,
    window_manager: Optional[str] = None,
    audio: Optional[bool] = None,
    clipboard: Optional[bool] = None,
    resolution: Optional[str] = None,
    interactive: bool = True,
) -> DesiredState:
    """Build a :class:`DesiredState`, prompting only for unset values."""
    if not users:
        raise ValueError("at least one user account is required")

    if user:
        if not any(u.name == user for u in users):
            raise ValueError(f"no such user account: {user!r}")
    elif interactive:
        user = _choose_user(users)
    else:
        user = users[0].name

    if not window_manager:
        if interactive:
            window_manager = _choose_window_manager()
        else:
            window_manager = _DEFAULT_WM

    if audio is None:
        audio = True if not interactive else logging.ask_yes_no(
            "Enable audio (kernel sound driver)?", default=True
        )
    if clipboard is None:
        clipboard = True if not interactive else logging.ask_yes_no(
            "Install clipboard support (xclip)?", default=True
        )

    if resolution is None and interactive:
        resolution = _choose_resolution(graphics)

    return DesiredState(
        user=user,
        window_manager=window_manager,
        audio=bool(audio),
        clipboard=bool(clipboard),
        resolution=resolution,
    )


def _choose_user(users: List[UserInfo]) -> str:
    logging.section("Choose the user to configure")
    for index, candidate in enumerate(users, start=1):
        print(f"{index}. {candidate.name} (uid {candidate.uid}, home {candidate.home})")
    raw = logging.ask("Which user?", default=users[0].name)
    if raw.isdigit():
        index = int(raw)
        if 1 <= index <= len(users):
            return users[index - 1].name
        raise ValueError(f"invalid choice: {raw}")
    if any(u.name == raw for u in users):
        return raw
    raise ValueError(f"no such user account: {raw!r}")


def _choose_window_manager() -> str:
    logging.section("Choose the window manager")
    choices = list_window_managers()
    for index, (key, label) in enumerate(choices, start=1):
        print(f"{index}. {label}")
    raw = logging.ask("Which window manager?", default=_DEFAULT_WM)
    if raw.isdigit():
        index = int(raw)
        if 1 <= index <= len(choices):
            return choices[index - 1][0]
        raise ValueError(f"invalid choice: {raw}")
    if any(key == raw for key, _ in choices):
        return raw
    raise ValueError(f"unknown window manager: {raw!r}")


def _choose_resolution(graphics: GraphicsInfo) -> Optional[str]:
    if not graphics.resolutions:
        return None
    logging.section("Choose the resolution")
    options = list(graphics.resolutions) + [_SKIP_RESOLUTION]
    for index, option in enumerate(options, start=1):
        print(f"{index}. {option}")
    raw = logging.ask("Which resolution?", default=options[0])
    if raw.isdigit():
        index = int(raw)
        if 1 <= index <= len(options):
            selected = options[index - 1]
            return None if selected == _SKIP_RESOLUTION else selected
        raise ValueError(f"invalid choice: {raw}")
    if raw in graphics.resolutions:
        return raw
    return None
