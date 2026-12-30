"""Painel de busca acompanha o ícone do recurso (Ouro fica à direita).

Ao vivo (leidian1): ao selecionar Ouro o painel vai para ~0,80w, com
− em (881,418), + em (1162,418) e BUSCAR em (1023,487). Os detectores
antigos procuravam −/+ perto do centro (0,37w/0,63w) e rejeitavam BUSCAR
acima de 0,72w — o bot ajustava o nível no lugar errado e a busca do ouro
nunca acontecia (o template search_buscar casava 0,994 na posição real).
"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from src.tasks.base import TaskContext
from src.tasks.gather import GatherTask
from src.vision.gather_ui import is_search_panel_really_open
from src.vision.matcher import MatchResult, TemplateMatcher

FIX = Path(__file__).resolve().parent / "fixtures"


def _load(name: str) -> np.ndarray:
    img = cv2.imread(str(FIX / name), cv2.IMREAD_COLOR)
    assert img is not None, f"fixture ausente: {name}"
    return cv2.cvtColor(img, cv2.COLOR_BGR2RGB)


class _StubDevice:
    def __init__(self, shot: np.ndarray) -> None:
        self._shot = shot

    def screenshot(self) -> np.ndarray:
        return self._shot


def _ctx(shot: np.ndarray) -> TaskContext:
    return TaskContext(
        device=_StubDevice(shot),  # type: ignore[arg-type]
        matcher=TemplateMatcher("pt", 0.82),
        config={},
        instance_cfg={},
        log=lambda _m: None,
    )


def test_gold_search_panel_is_detected_on_the_right() -> None:
    shot = _load("search_panel_gold_l1.jpg")
    matcher = TemplateMatcher("pt", 0.82)
    assert is_search_panel_really_open(shot, matcher) is True
    m = matcher.find(shot, "search_buscar", threshold=0.78, allow_small=True)
    assert m is not None and m.score >= 0.9
    assert m.center[0] > 980 and m.center[1] > 460  # não está no centro


def test_gold_level_buttons_follow_resource_position() -> None:
    shot = _load("search_panel_gold_l1.jpg")
    ctx = _ctx(shot)
    task = GatherTask()
    task._current_resource_x = 1022  # ícone Ouro (template)
    minus, plus, source = task._level_buttons(ctx)
    assert source == "template"
    assert 875 <= minus[0] <= 886 and 1156 <= plus[0] <= 1168
    assert abs(minus[1] - 418) <= 4 and abs(plus[1] - 418) <= 4
    task._last_level_minus = minus
    task._last_level_plus = plus
    anchor = task._buscar_from_level_buttons(1280, 720)
    assert anchor is not None and 1015 <= anchor[0] <= 1030 and 480 <= anchor[1] <= 500


def test_gold_buscar_template_is_found_and_accepted() -> None:
    shot = _load("search_panel_gold_l1.jpg")
    ctx = _ctx(shot)
    task = GatherTask()
    task._current_resource_x = 1022
    task._level_buttons(ctx)  # preenche _last_level_minus/plus
    pt = task._buscar_template_hit(ctx, shot)
    assert pt is not None and 1015 <= pt[0] <= 1030 and 480 <= pt[1] <= 495
    found, source = task._find_buscar_button(ctx, shot)
    assert source.startswith("template/")
    assert 1015 <= found[0] <= 1030 and 480 <= found[1] <= 495


def test_food_panel_stays_centered_left() -> None:
    shot = _load("search_panel_food_l1.jpg")
    ctx = _ctx(shot)
    task = GatherTask()
    task._current_resource_x = 455
    minus, plus, source = task._level_buttons(ctx)
    assert source == "template"
    assert 295 <= minus[0] <= 315 and 575 <= plus[0] <= 595
    found, bsrc = task._find_buscar_button(ctx, shot)
    assert bsrc.startswith("template/")
    assert 435 <= found[0] <= 465 and 475 <= found[1] <= 500


def test_select_resource_stores_icon_position() -> None:
    """O painel segue o ícone tocado: guarda o x para os detectores."""

    class _SelCtx:
        def __init__(self, hit: MatchResult) -> None:
            self.hit = hit
            self.taps: list[tuple[int, int, str]] = []
            self.logs: list[str] = []

        def shot(self, refresh: bool = False) -> np.ndarray:
            # Ícone de Ouro liberado (colorido): não pode ser confundido com
            # recurso bloqueado/cinza pela trava de disponibilidade.
            img = np.zeros((720, 1280, 3), dtype=np.uint8)
            cx, cy = int(1280 * 0.82), int(720 * 0.86)
            img[cy - 50 : cy + 50, cx - 50 : cx + 50] = (230, 190, 40)
            return img

        def find_ui(self, shot, names, *, near=None, roi=None):
            return self.hit

        def tap_xy(self, x: int, y: int, label: str = "", **_kwargs) -> bool:
            self.taps.append((int(x), int(y), label))
            return True

        def wait(self, _s: float) -> None:
            pass

        def log(self, message: str) -> None:
            self.logs.append(message)

    # MatchResult guarda o canto; centro = (992+30, 602+30) = (1022, 632)
    hit = MatchResult("search_gold", 992, 602, 0.99, 60, 60)
    ctx = _SelCtx(hit)
    task = GatherTask()
    assert task._select_resource(ctx, "gold") is True  # type: ignore[arg-type]
    assert task._current_resource == "gold"
    assert task._current_resource_x == 1022
    assert ctx.taps == [(1022, 632, "recurso Ouro")]
