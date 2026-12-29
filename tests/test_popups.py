"""Pop-ups reais: fechar promo/loja SOMENTE com back (nunca no X de gemas)."""

from __future__ import annotations

from pathlib import Path

import cv2

from src.tasks.base import TaskContext
from src.tasks.popups import PopupTask
from src.vision.close_button import find_close_button, looks_like_promo_panel
from src.vision.matcher import TemplateMatcher
from src.vision.screens import find_login_start

FIX = Path(__file__).resolve().parent / "fixtures"


def _load(name: str):
    img = cv2.imread(str(FIX / name), cv2.IMREAD_COLOR)
    assert img is not None, name
    return cv2.cvtColor(img, cv2.COLOR_BGR2RGB)


def _ctx(device) -> TaskContext:
    return TaskContext(
        device=device,
        matcher=TemplateMatcher("pt", 0.82),
        config={},
        instance_cfg={},
        log=lambda _m: None,
    )


def test_real_forja_promo_is_detected() -> None:
    shot = _load("popup_forja_l1.png")
    assert find_login_start(shot) is None
    assert looks_like_promo_panel(shot) is True
    ctx = _ctx(device=None)
    assert ctx.is_loading_screen(shot) is False
    assert PopupTask().can_run(shot, ctx) is True
    # O detector de X acha o "X" vermelho perto das gemas (1147,30); o
    # PopupTask NÃO pode clicar nele — promo/loja fecha com back.
    hit = find_close_button(shot)
    assert hit is not None and hit.y < 60


def test_popup_closes_real_promo_with_back_only() -> None:
    promo = _load("popup_forja_l1.png")
    city = _load("city_pt.jpg")

    class _Device:
        def __init__(self) -> None:
            self.frame = promo
            self.backs = 0
            self.taps: list[tuple[int, int]] = []

        def screenshot(self):
            return self.frame.copy()

        def back(self) -> str:
            self.backs += 1
            self.frame = city
            return "ok"

        def tap(self, x: int, y: int) -> str:
            self.taps.append((x, y))
            return "ok"

    dev = _Device()
    ctx = _ctx(dev)
    task = PopupTask()
    assert task.can_run(promo, ctx) is True
    assert task.run(promo, ctx) is True
    assert dev.backs == 1
    assert dev.taps == []  # nenhum toque em X/gemas
    assert ctx._looks_like_modal(city) is False


def test_missoes_panel_is_not_treated_as_popup() -> None:
    """Missões é confundido com painel de treino (heurística azul) — o pop-ups
    NÃO mexe nele (proteção). A limpeza de painel órfão fica com
    `prepare_city_view`/`_close_unknown_overlay`, não com pop-ups."""
    panel = _load("quests_panel_l1.png")
    ctx = _ctx(device=None)
    assert ctx.is_train_panel(panel) is True
    assert PopupTask().can_run(panel, ctx) is False
