"""Barbaros: ajuste de nível pelos botões −/+ (visão), sem chute de coordenada."""

from __future__ import annotations

import numpy as np

from src.tasks.barbarians import BarbariansTask


class _Ctx:
    def __init__(self, shot, taps: list | None = None) -> None:
        self._shot = shot
        self.taps: list[tuple[int, int, str]] = taps if taps is not None else []
        self.logs: list[str] = []
        self.size_of = (shot.shape[1], shot.shape[0])

    def shot(self, refresh: bool = False):
        return self._shot

    def size(self, _shot=None):
        return self.size_of

    def tap_xy(self, x: int, y: int, label: str = "") -> bool:
        self.taps.append((x, y, label))
        return True

    def log(self, message: str) -> None:
        self.logs.append(message)

    def wait(self, _s: float) -> None:
        return None

    def aborted(self) -> bool:
        return False

    def find_ui(self, *_a, **_k):
        return None


def _panel_with_controls() -> np.ndarray:
    """Painel de busca com − e + azuis (layout 1280x720)."""
    shot = np.zeros((720, 1280, 3), dtype=np.uint8)
    shot[:, :] = (30, 40, 55)
    # BUSCAR azul largo no centro-baixo
    shot[470:510, 380:560] = (60, 150, 230)
    # − e + quase quadrados, acima do BUSCAR
    shot[400:430, 300:330] = (70, 160, 235)
    shot[400:430, 620:650] = (70, 160, 235)
    return shot


def test_set_level_zeroes_then_climbs() -> None:
    ctx = _Ctx(_panel_with_controls())
    ok = BarbariansTask()._set_level(ctx, 3)  # type: ignore[arg-type]
    assert ok is True
    minus_taps = [t for t in ctx.taps if "−" in t[2]]
    plus_taps = [t for t in ctx.taps if "+" in t[2]]
    assert len(minus_taps) == 12  # zera a partir de qualquer nível
    assert len(plus_taps) == 2  # nível 3 = 1 + 2 cliques


def test_set_level_one_does_not_tap_plus() -> None:
    ctx = _Ctx(_panel_with_controls())
    BarbariansTask()._set_level(ctx, 1)  # type: ignore[arg-type]
    assert not [t for t in ctx.taps if "+" in t[2]]


def test_level_buttons_fall_back_to_layout_without_vision() -> None:
    shot = np.zeros((720, 1280, 3), dtype=np.uint8)
    ctx = _Ctx(shot)
    found = BarbariansTask()._level_buttons(ctx)  # type: ignore[arg-type]
    assert found is not None
    minus, plus, source = found
    assert source == "layout"
    assert minus[0] < plus[0]  # − à esquerda do +
