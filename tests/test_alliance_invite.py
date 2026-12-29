"""Convite de aliança: reconhecer e fechar sem mexer no resto."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

from src.tasks.base import TaskContext
from src.vision.alliance_invite import (
    find_invite_close,
    looks_like_alliance_invite,
)

FIXTURE = Path(__file__).parent / "fixtures" / "invite_map.jpg"


def _shot() -> np.ndarray:
    return np.array(Image.open(FIXTURE).convert("RGB"))


def test_detects_invite_on_real_print() -> None:
    shot = _shot()
    assert looks_like_alliance_invite(shot) is True
    assert find_invite_close(shot) is not None


def test_close_button_is_the_invite_x_not_the_top_bar() -> None:
    """O X do convite fica em ~0.18h; a barra de eventos está acima de 0.15h."""
    x, y = find_invite_close(_shot())
    assert 0.14 * 720 <= y <= 0.26 * 720, (x, y)


def test_plain_map_has_no_invite() -> None:
    shot = np.zeros((720, 1280, 3), dtype=np.uint8)
    shot[:, :] = (110, 160, 90)
    assert looks_like_alliance_invite(shot) is False
    assert find_invite_close(shot) is None


def test_single_blue_button_is_not_an_invite() -> None:
    """Painel de busca tem um único botão azul: não pode contar como convite."""
    shot = np.zeros((720, 1280, 3), dtype=np.uint8)
    shot[:, :] = (110, 160, 90)
    shot[233:277, 492:620] = (60, 170, 235)
    assert looks_like_alliance_invite(shot) is False


def test_loose_city_blue_buttons_are_not_an_invite() -> None:
    """Cidade: botões azuis soltos (longe / alturas diferentes) não são convite."""
    shot = np.zeros((720, 1280, 3), dtype=np.uint8)
    shot[:, :] = (60, 80, 90)
    # dois botões largos na mesma faixa, mas distantes e de alturas diferentes
    shot[355:383, 658:757] = (40, 110, 200)
    shot[361:396, 930:1087] = (40, 110, 200)
    assert looks_like_alliance_invite(shot) is False
    # Sem um X claro detectado, NÃO devolve posição estimada (o fallback antigo
    # clicava num prédio da cidade quando o detector dava falso positivo).
    assert find_invite_close(shot) is None


def test_invite_is_an_overlay_reason() -> None:
    """_overlay_reason precisa reportar o convite (para o log apontar o motivo)."""
    ctx = TaskContext.__new__(TaskContext)
    assert TaskContext._overlay_reason(ctx, _shot()) == "alliance_invite"


def test_invite_like_screen_without_confident_x_is_not_overlay(monkeypatch) -> None:
    """Falso positivo sem X não pode bloquear Aliança/Coleta/Treino."""
    import src.tasks.base as base

    ctx = TaskContext.__new__(TaskContext)
    monkeypatch.setattr(base, "looks_like_alliance_invite", lambda _s: True)
    monkeypatch.setattr(base, "find_invite_close", lambda _s: None)
    blank = np.zeros((720, 1280, 3), dtype=np.uint8)
    assert TaskContext._overlay_reason(ctx, blank) != "alliance_invite"


class _PopupCtx:
    """Contexto mínimo para PopupTask.run fechar o convite."""

    def __init__(self, shot: np.ndarray) -> None:
        self._shot = shot
        self.taps: list[tuple[int, int, str]] = []
        self.logs: list[str] = []
        self.matcher = None
        self.config = {}
        self.instance_cfg = {}

    def shot(self, refresh: bool = False):
        return self._shot

    def tap_xy(self, x: int, y: int, label: str = "", **_kw) -> bool:
        self.taps.append((x, y, label))
        return True

    def log(self, message: str) -> None:
        self.logs.append(message)

    def wait(self, _s: float) -> None:
        return None

    def clear_ui(self, rounds: int = 2) -> bool:
        return False

    def is_train_panel(self, _shot=None) -> bool:
        return False


def test_popups_task_closes_the_invite() -> None:
    from src.tasks.popups import PopupTask

    shot = _shot()
    ctx = _PopupCtx(shot)
    # depois do clique o convite some
    ctx.shot = lambda refresh=False: shot if not ctx.taps else np.zeros_like(shot)
    did = PopupTask().run(shot, ctx)  # type: ignore[arg-type]
    assert did is True
    assert ctx.taps and ctx.taps[0][2] == "fechar convite de aliança"
    assert any("Convite de aliança fechado" in line for line in ctx.logs)


def test_popups_task_does_not_click_invite_without_confident_x(monkeypatch) -> None:
    """Falso positivo do convite não pode virar clique às cegas na cidade."""
    from src.tasks.popups import PopupTask

    import src.vision.alliance_invite as ai

    monkeypatch.setattr(ai, "looks_like_alliance_invite", lambda _s: True)
    monkeypatch.setattr(ai, "find_invite_close", lambda _s: None)
    shot = _shot()
    ctx = _PopupCtx(shot)
    did = PopupTask().run(shot, ctx)  # type: ignore[arg-type]
    assert did is False
    assert ctx.taps == []
    assert any("sem X confiável" in line for line in ctx.logs)
