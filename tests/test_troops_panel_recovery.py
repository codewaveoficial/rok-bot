"""Rede de segurança: painel de Tropas aberto não pode travar as tarefas de cidade.

Regressão ao vivo (leidian1, 18:32): o bot abriu o painel de marchas, o
detector de cabeçalho falhou e ele deixou o painel aberto. As tarefas
seguintes (Coleta cidade, Aliança) viram "vista unknown" e não rodaram; o
usuário fechou o painel e no ciclo seguinte funcionou.

Aqui testamos o fechamento do overlay pela visão: com o painel sobre a
cidade, a visão é "unknown" e o widget de marchas sumiu → back; com a cidade
limpa, nada é tocado.
"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from src.tasks.base import TaskContext
from src.vision.matcher import TemplateMatcher

FIX = Path(__file__).resolve().parent / "fixtures"


def _load(name: str) -> np.ndarray:
    img = cv2.imread(str(FIX / name), cv2.IMREAD_COLOR)
    assert img is not None, f"fixture ausente: {name}"
    return cv2.cvtColor(img, cv2.COLOR_BGR2RGB)


class _Dev:
    """Device mínimo: devolve o frame atual; back troca para a cidade."""

    def __init__(self, shot: np.ndarray, after: np.ndarray | None = None) -> None:
        self.shot = shot
        self.after = after
        self.backs = 0

    def screenshot(self) -> np.ndarray:
        return self.shot

    def back(self) -> None:
        self.backs += 1
        if self.after is not None:
            self.shot = self.after


def _ctx(dev: _Dev) -> TaskContext:
    ctx = TaskContext(
        device=dev,  # type: ignore[arg-type]
        matcher=TemplateMatcher("pt", 0.82),
        config={},
        instance_cfg={},
        log=lambda _m: None,
    )
    ctx.wait = lambda _s: None  # type: ignore[method-assign]
    return ctx


def test_troops_panel_over_city_is_closed_with_back() -> None:
    panel = _load("troops_panel_2_l1.jpg")
    city = _load("train_city_l0.jpg")
    dev = _Dev(panel, city)
    ctx = _ctx(dev)
    assert ctx._view_kind_vision(panel) == "unknown"
    assert ctx._close_unknown_overlay() is True
    assert dev.backs == 1
    assert ctx._view_kind_vision(dev.shot) == "city"


def test_clean_city_does_not_press_back() -> None:
    city = _load("train_city_l0.jpg")
    dev = _Dev(city)
    ctx = _ctx(dev)
    assert ctx._close_unknown_overlay() is False
    assert dev.backs == 0


def test_prepare_city_view_recovers_from_troops_panel(monkeypatch) -> None:
    """A tarefa de cidade chama prepare_city_view: o painel é fechado antes."""
    panel = _load("troops_panel_2_l1.jpg")
    city = _load("train_city_l0.jpg")
    dev = _Dev(panel, city)
    ctx = _ctx(dev)
    monkeypatch.setattr(ctx, "auto_scan_buildings", lambda **_k: None)
    assert ctx.prepare_city_view(zoom=False) is True
    assert dev.backs == 1
