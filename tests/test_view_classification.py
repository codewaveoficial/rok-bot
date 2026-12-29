from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from src.config import load_config
from src.tasks.base import TaskContext
from src.vision.matcher import TemplateMatcher


FIX = Path(__file__).parent / "fixtures"


def _load(name: str) -> np.ndarray:
    image = cv2.imread(str(FIX / name), cv2.IMREAD_COLOR)
    assert image is not None, name
    return cv2.cvtColor(image, cv2.COLOR_BGR2RGB)


def _ctx() -> TaskContext:
    cfg = load_config()
    return TaskContext(
        device=None,
        matcher=TemplateMatcher("pt", 0.82),
        config=cfg,
        instance_cfg={},
        log=lambda _m: None,
    )


def test_real_map_is_still_map() -> None:
    shot = _load("map_world_l0.png")
    ctx = _ctx()
    assert ctx._has_castle_button(shot)
    assert ctx._map_hud(shot)
    assert ctx.is_on_map(shot)
    assert not ctx.is_in_city(shot)
    assert ctx._view_kind_vision(shot) == "map"


def test_city_with_globe_map_button_is_not_misread_as_map() -> None:
    """Regressão ao vivo (rksA001, leidian0).

    O botão de MAPA da cidade casava com ``city_button`` a 0.825 (limiar antigo
    0.80); a cidade virava "mapa", ``go_city``/Coleta cidade falhavam e o
    caçador de troca alternava cidade/mapa. No mapa real o score é ~0.997.
    """
    shot = _load("character_city_rksa001_l0.png")
    ctx = _ctx()
    assert len(ctx.find_resource_bubbles(shot)) >= 1
    assert not ctx._has_castle_button(shot)
    assert not ctx._map_hud(shot)
    assert ctx._view_kind_vision(shot) == "city"
    assert ctx.is_in_city(shot)
    assert not ctx.is_on_map(shot)


def test_city_without_bubbles_still_uses_hammer() -> None:
    shot = _load("character_city_full_l1.png")
    ctx = _ctx()
    assert not ctx._has_castle_button(shot)
    assert ctx._has_builder_hammer(shot)
    assert ctx._view_kind_vision(shot) == "city"
    assert not ctx.is_on_map(shot)
