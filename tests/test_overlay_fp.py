"""Falsos positivos de overlay e subprocessos escondidos (janelas do ADB)."""
from __future__ import annotations

import subprocess
import sys

import numpy as np

from src.proc import IS_WINDOWS, hidden_kwargs
from src.tasks.base import TaskContext


def _ctx() -> TaskContext:
    return TaskContext.__new__(TaskContext)


def test_dark_bluish_city_frame_is_not_a_blue_panel() -> None:
    """Regressão: cidade escura/azulada (b≈94) não pode virar overlay 'blue_panel'."""
    shot = np.zeros((720, 1280, 3), dtype=np.uint8)
    shot[:, :] = (50, 76, 94)
    assert _ctx()._looks_like_blue_panel(shot) is False


def test_bright_blue_panel_is_still_detected() -> None:
    shot = np.zeros((720, 1280, 3), dtype=np.uint8)
    shot[:, :] = (60, 110, 180)
    assert _ctx()._looks_like_blue_panel(shot) is True


def test_hidden_kwargs_hides_console_on_windows() -> None:
    kw = hidden_kwargs()
    if IS_WINDOWS:
        assert kw.get("creationflags") == getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        assert kw.get("startupinfo") is not None
    else:
        assert kw == {}
