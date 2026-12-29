"""Confirmação de marcha enviada e fechamento seguro do painel."""

from __future__ import annotations

import numpy as np

from src.tasks.gather import GatherTask
from src.vision.gather_ui import (
    MARCH_BUTTON,
    march_button_present,
    march_panel_open,
)


def _blank(w: int = 1280, h: int = 720) -> np.ndarray:
    return np.zeros((h, w, 3), dtype=np.uint8)


def _draw_march(shot, cx: float, cy: float, color=(240, 190, 40)) -> np.ndarray:
    h, w = shot.shape[:2]
    x, y = int(w * cx), int(h * cy)
    shot[y - 32 : y + 32, x - 110 : x + 110] = color
    return shot


def test_march_button_present_at_anchor() -> None:
    shot = _draw_march(_blank(), MARCH_BUTTON[0], MARCH_BUTTON[1])
    assert march_button_present(shot) is not None
    assert march_panel_open(shot) is True


def test_await_march_sent_does_not_retap_without_troops_visible() -> None:
    """Amarelo no lugar do MARCHAR, mas sem painel de tropas: não repete o clique."""
    ctx = _Ctx([_draw_march(_blank(), *MARCH_BUTTON)])
    result = GatherTask()._await_march_sent(
        ctx,  # type: ignore[arg-type]
        queue_no=1,
        label="Comida",
        level=2,
        march_pt=(1049, 633),
        timeout_s=0.4,
        retry_after_s=0.05,
    )
    assert result == "fail"
    assert ctx.taps == []


def test_map_yellow_blob_is_not_a_march_panel() -> None:
    """Amarelo grande no mapa (fora da âncora) não pode parecer o botão MARCHAR."""
    shot = _draw_march(_blank(), 0.70, 0.78)
    assert march_button_present(shot) is None
    assert march_panel_open(shot) is False


def test_disabled_march_button_keeps_panel_open() -> None:
    shot = _draw_march(_blank(), MARCH_BUTTON[0], MARCH_BUTTON[1], color=(150, 150, 150))
    assert march_button_present(shot) is None
    assert march_panel_open(shot) is True


class _Ctx:
    """Contexto mínimo para exercitar _await_march_sent sem emulador."""

    def __init__(self, frames, *, abort=False) -> None:
        self._frames = list(frames)
        self.taps: list[tuple[int, int, str]] = []
        self.logs: list[str] = []
        self._abort = abort

    def shot(self, refresh: bool = False):
        return self._frames.pop(0) if len(self._frames) > 1 else self._frames[0]

    def tap_xy(self, x: int, y: int, label: str = "") -> None:
        self.taps.append((x, y, label))

    def log(self, message: str) -> None:
        self.logs.append(message)

    def wait(self, _s: float) -> None:
        return None

    def aborted(self) -> bool:
        return self._abort


def test_await_march_sent_when_panel_closes() -> None:
    closed = _blank()
    ctx = _Ctx([_draw_march(_blank(), *MARCH_BUTTON), closed])
    result = GatherTask()._await_march_sent(
        ctx,  # type: ignore[arg-type]
        queue_no=1,
        label="Comida",
        level=3,
        march_pt=(1049, 633),
    )
    assert result == "sent"
    assert ctx.taps == []
    assert any("marcha enviada" in line for line in ctx.logs)


def _draw_troops(shot) -> np.ndarray:
    """Barra verde de tropas dentro do ROI do painel (esquerda)."""
    h, w = shot.shape[:2]
    x0, y0 = int(w * 0.06), int(h * 0.45)
    shot[y0 : y0 + 26, x0 : x0 + 90] = (40, 200, 90)
    return shot


def test_await_march_sent_retries_once_then_fail() -> None:
    open_frame = _draw_troops(_draw_march(_blank(), *MARCH_BUTTON))
    ctx = _Ctx([open_frame])
    result = GatherTask()._await_march_sent(
        ctx,  # type: ignore[arg-type]
        queue_no=1,
        label="Comida",
        level=3,
        march_pt=(1049, 633),
        timeout_s=0.8,
        retry_after_s=0.05,
    )
    assert result == "fail"
    assert len([t for t in ctx.taps if "repetir" in t[2]]) == 1


def test_await_march_sent_disabled_button_after_click_is_unconfirmed() -> None:
    """Botão cinza DEPOIS do clique não prova "sem tropas".

    Ao vivo (leidian1): Madeira e Pedra saíram, o painel demorou a fechar e o
    botão ficou desabilitado. Antes isso virava "no_troops" e cancelava as
    demais filas. Agora devolve "fail" (não confirmei) e o run reconfere a
    lista de Tropas antes de concluir que nada foi enviado.
    """
    grey = _draw_march(_blank(), *MARCH_BUTTON, color=(150, 150, 150))
    ctx = _Ctx([grey])
    result = GatherTask()._await_march_sent(
        ctx,  # type: ignore[arg-type]
        queue_no=2,
        label="Madeira",
        level=5,
        march_pt=(1049, 633),
        timeout_s=0.2,
        retry_after_s=0.05,
    )
    assert result == "fail"
    assert ctx.taps == []
    assert any("não confirmei o envio" in line for line in ctx.logs)


def test_cancel_march_ui_never_taps_top_of_screen() -> None:
    """Sem X detectável o bot não pode chutar clique no topo (área de eventos)."""
    h, w = 720, 1280
    ctx = _Ctx([_blank(w, h)])
    ctx.size = lambda shot=None: (w, h)  # type: ignore[attr-defined]
    ctx.matcher = None  # type: ignore[attr-defined]
    ctx.find_red_close_button = lambda shot=None: None  # type: ignore[attr-defined]
    ctx.clear_ui = lambda rounds: ctx.logs.append(f"clear_ui({rounds})")  # type: ignore[attr-defined]
    GatherTask()._cancel_march_ui(ctx)  # type: ignore[arg-type]
    assert all(y > h * 0.20 for _x, y, _label in ctx.taps), ctx.taps
    assert any("clear_ui" in line for line in ctx.logs)


def test_troop_panel_visible_does_not_fall_back_to_march_button() -> None:
    """Amarelo no lugar do MARCHAR não conta como 'lista de tropas visível'."""
    from src.vision.gather_ui import has_selectable_troops, troop_panel_visible

    shot = _draw_march(_blank(), *MARCH_BUTTON)
    assert has_selectable_troops(shot) is True  # fallback antigo
    assert troop_panel_visible(shot) is False  # o que usamos para repetir o clique

    assert troop_panel_visible(_draw_troops(_blank())) is True
