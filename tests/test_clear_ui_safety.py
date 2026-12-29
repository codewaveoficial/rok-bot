"""clear_ui não pode clicar em X da barra de eventos/topo da HUD."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np

from src.tasks.base import TaskContext
from src.vision.matcher import TemplateMatcher


def _ctx(frame: np.ndarray, taps: list[tuple[int, int]], backs: list[int], logs: list[str]):
    class _Device:
        def screenshot(self) -> np.ndarray:
            return frame.copy()

        def tap(self, x: int, y: int) -> str:
            taps.append((x, y))
            return "ok"

        def back(self) -> None:
            backs.append(1)

    ctx = TaskContext(
        device=_Device(),  # type: ignore[arg-type]
        matcher=TemplateMatcher("pt", 0.82),
        config={},
        instance_cfg={},
        log=logs.append,
    )
    ctx.is_train_panel = lambda _s: False  # type: ignore[method-assign]
    ctx.is_loading_screen = lambda _s=None: False  # type: ignore[method-assign]
    ctx.is_verification = lambda _s: (False, "")  # type: ignore[method-assign]
    ctx._looks_like_overlay = lambda _s: True  # type: ignore[method-assign]
    ctx._overlay_reason = lambda _s: "promo"  # type: ignore[method-assign]
    ctx._looks_like_reward_modal = lambda _s: False  # type: ignore[method-assign]
    ctx.click_named = lambda *a, **k: False  # type: ignore[method-assign]
    ctx._looks_like_alliance_chat = lambda _s: False  # type: ignore[method-assign]
    return ctx


def test_clear_ui_ignores_red_x_in_top_event_bar(monkeypatch) -> None:
    """Caso real: red X em (1003,69) abria evento/loja; deve ser ignorado."""
    import src.tasks.base as base

    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    taps: list[tuple[int, int]] = []
    backs: list[int] = []
    logs: list[str] = []
    ctx = _ctx(frame, taps, backs, logs)
    ctx.find_red_close_button = lambda _s: (1003, 69)  # type: ignore[method-assign]
    monkeypatch.setattr(base, "find_close_button", lambda _s: None)

    assert ctx.clear_ui(rounds=1) is True
    assert taps == []
    assert any("X vermelho em (1003,69) ignorado" in line for line in logs)


def test_clear_ui_ignores_white_shape_x_in_top_event_bar(monkeypatch) -> None:
    """Caso real: X claro em (1118,22) abria 'Reabastecer Recursos'."""
    import src.tasks.base as base

    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    taps: list[tuple[int, int]] = []
    backs: list[int] = []
    logs: list[str] = []
    ctx = _ctx(frame, taps, backs, logs)
    ctx.find_red_close_button = lambda _s: None  # type: ignore[method-assign]
    monkeypatch.setattr(
        base,
        "find_close_button",
        lambda _s: SimpleNamespace(x=1118, y=22, color="claro", score=0.88),
    )

    assert ctx.clear_ui(rounds=1) is True
    assert taps == []
    assert any("X em (1118,22) ignorado" in line for line in logs)
