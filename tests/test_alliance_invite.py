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


def test_invite_is_an_overlay_reason() -> None:
    """_overlay_reason precisa reportar o convite (para o log apontar o motivo)."""
    ctx = TaskContext.__new__(TaskContext)
    assert TaskContext._overlay_reason(ctx, _shot()) == "alliance_invite"
