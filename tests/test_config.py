"""Tests for configuration prompts (non-interactive paths only)."""

from __future__ import annotations

import pytest

from freebsd_setup.config import configure
from freebsd_setup.models import GraphicsInfo, UserInfo

USER = UserInfo(name="ilyass", uid=1001, gid=1001, home="/home/ilyass", shell="/bin/sh")
GRAPHICS = GraphicsInfo(gpu=None, resolutions=["1920x1080", "1280x720"])


def test_configure_with_all_flags():
    desired = configure(
        [USER],
        GRAPHICS,
        user="ilyass",
        window_manager="bspwm",
        audio=False,
        clipboard=False,
        resolution="1280x720",
        interactive=False,
    )
    assert desired.user == "ilyass"
    assert desired.window_manager == "bspwm"
    assert not desired.audio
    assert not desired.clipboard
    assert desired.resolution == "1280x720"


def test_configure_defaults_without_flags():
    desired = configure([USER], GRAPHICS, interactive=False)
    assert desired.user == "ilyass"
    assert desired.window_manager == "i3"
    assert desired.audio
    assert desired.clipboard
    assert desired.resolution is None


def test_configure_rejects_unknown_user():
    with pytest.raises(ValueError):
        configure([USER], GRAPHICS, user="root", interactive=False)


def test_configure_requires_users():
    with pytest.raises(ValueError):
        configure([], GRAPHICS, interactive=False)
