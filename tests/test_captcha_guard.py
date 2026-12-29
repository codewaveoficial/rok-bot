"""Guarda de captcha no tap_xy: nenhum toque é enviado sobre o desafio."""

from __future__ import annotations

import numpy as np
import pytest

from src.tasks.base import TaskContext
from src.tasks.popups import CaptchaError


class _Device:
    def __init__(self, frame: np.ndarray) -> None:
        self.frame = frame
        self.taps: list[tuple[int, int]] = []

    def screenshot(self) -> np.ndarray:
        return self.frame.copy()

    def tap(self, x: int, y: int) -> str:
        self.taps.append((x, y))
        return "ok"


def _ctx(*, interval: float = 0.0) -> TaskContext:
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    return TaskContext(
        device=_Device(frame),  # type: ignore[arg-type]
        matcher=None,  # type: ignore[arg-type]
        config={
            "min_delay_ms": 0,
            "max_delay_ms": 0,
            "captcha_tap_guard_interval_s": interval,
        },
        instance_cfg={},
        log=lambda _m: None,
    )


def test_tap_is_blocked_when_verification_is_on_screen() -> None:
    ctx = _ctx()
    ctx.is_verification = lambda _shot: (True, "template captcha")  # type: ignore[method-assign]
    with pytest.raises(CaptchaError):
        ctx.tap_xy(100, 100, "teste", quick=True)
    assert ctx.device.taps == []  # type: ignore[attr-defined]
    assert ctx.captcha_detected is True


def test_tap_proceeds_without_verification() -> None:
    ctx = _ctx()
    ctx.is_verification = lambda _shot: (False, "")  # type: ignore[method-assign]
    assert ctx.tap_xy(100, 100, "teste", quick=True) is True
    assert ctx.device.taps == [(100, 100)]  # type: ignore[attr-defined]
    assert ctx.captcha_detected is False


def test_tap_guard_is_throttled_between_checks() -> None:
    ctx = _ctx(interval=60.0)
    calls = {"n": 0}

    def _check(_shot):
        calls["n"] += 1
        return False, ""

    ctx.is_verification = _check  # type: ignore[method-assign]
    ctx.tap_xy(100, 100, "1", quick=True)
    ctx.tap_xy(110, 110, "2", quick=True)
    assert calls["n"] == 1  # o 2º toque não repetiu o OCR


def test_force_check_runs_even_inside_interval() -> None:
    ctx = _ctx(interval=60.0)
    calls = {"n": 0}

    def _check(_shot):
        calls["n"] += 1
        return False, ""

    ctx.is_verification = _check  # type: ignore[method-assign]
    ctx.ensure_not_verification(force=True)
    ctx.ensure_not_verification(force=True)
    assert calls["n"] == 2


def test_after_flag_set_no_further_tap_is_sent() -> None:
    ctx = _ctx(interval=60.0)
    ctx.is_verification = lambda _shot: (True, "captcha")  # type: ignore[method-assign]
    with pytest.raises(CaptchaError):
        ctx.tap_xy(100, 100, "1", quick=True)
    # Mesmo que a tarefa tente de novo (e capture a exceção), não toca.
    with pytest.raises(CaptchaError):
        ctx.tap_xy(120, 120, "2", quick=True)
    assert ctx.device.taps == []  # type: ignore[attr-defined]
