"""Não 'fechar' um ícone de evento achando que é o X de um popup."""

from __future__ import annotations

import numpy as np

from src.tasks.base import TaskContext
from src.vision.close_button import point_on_panel
from src.vision.gather_ui import find_reunir_button_debug


class _Stub:
    """TaskContext mínimo: só o que find_red_close_button usa."""

    def __init__(self, shot: np.ndarray, overlay: bool = True) -> None:
        self._shot = shot
        self._overlay = overlay
        self.logs: list[str] = []

    def shot(self, refresh: bool = False) -> np.ndarray:
        return self._shot

    def log(self, message: str) -> None:
        self.logs.append(message)

    def _looks_like_overlay(self, shot: np.ndarray) -> bool:
        return self._overlay

    find_red_close_button = TaskContext.find_red_close_button
    _close_point_allowed = TaskContext._close_point_allowed


def _frame() -> np.ndarray:
    return np.zeros((720, 1280, 3), dtype=np.uint8)


def _red_x(shot: np.ndarray, x: int, y: int, size: int = 18) -> np.ndarray:
    shot[y : y + size, x : x + size] = (225, 30, 30)
    return shot


def test_event_bar_red_icon_is_not_a_close_button() -> None:
    """Cenário do print: blob vermelho em (793,94), sem painel → não é X."""
    shot = _red_x(_frame(), 793, 94)
    assert _Stub(shot).find_red_close_button(shot) is None


def test_red_x_on_light_panel_is_accepted() -> None:
    shot = _frame()
    # Painel claro central com o X no topo dele
    shot[100:600, 400:1050] = (235, 228, 210)
    shot = _red_x(shot, 990, 130)
    assert _Stub(shot).find_red_close_button(shot) is not None


def test_point_on_panel_requires_big_panel() -> None:
    shot = _frame()
    assert point_on_panel(shot, 640, 300) is False  # sem painel
    shot[80:560, 200:1080] = (60, 120, 200)  # painel colorido grande
    assert point_on_panel(shot, 640, 200) is True
    assert point_on_panel(shot, 640, 690) is False  # fora da faixa do topo


def test_reunir_color_ignores_top_event_bar() -> None:
    """Faixa azul larga no topo (barra de evento) não pode virar REUNIR."""
    shot = _frame()
    shot[160:185, 900:1100] = (120, 170, 235)  # topo, y ~0.23h
    hit, _dbg = find_reunir_button_debug(shot)
    assert hit is None

    # Mesmo blob na altura do card do nó continua valendo
    shot2 = _frame()
    shot2[420:450, 900:1100] = (120, 170, 235)
    hit2, _dbg2 = find_reunir_button_debug(shot2)
    assert hit2 is not None


def test_close_point_allowed_guard() -> None:
    """Faixa superior só libera clique de fechar com painel/fundo claro."""
    stub = _Stub(_frame())
    assert stub._close_point_allowed(_frame(), 640, 400) is True  # abaixo do HUD
    assert stub._close_point_allowed(_frame(), 793, 94) is False  # HUD escuro

    light = _frame()
    light[60:140, 700:900] = (235, 228, 210)  # painel claro em volta do X
    assert stub._close_point_allowed(light, 793, 94) is True
