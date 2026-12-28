"""Detecção das bolhas de recurso da cidade.

Fixtures reais 1280x720 (tests/fixtures):
- city_pt.jpg: cidade com os cartões das bolhas no estado BRANCO;
- city_pt_beige.jpg: mesma cidade com os cartões no estado BEGE;
- login_pt.jpg / login_pt_cena2.jpg: telas de login (não podem gerar bolhas).

As bolhas reais (9): 3 comida (milho), 2 madeira, 2 pedra, 2 ouro.
"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from src.vision.city_bubbles import (
    ICON_RESOURCES,
    find_city_bubbles,
    icons_available,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures"

# Posições medidas nas capturas reais (centro do ícone dentro do cartão).
EXPECTED = [
    ("food", 677, 410),
    ("food", 37, 468),
    ("wood", 779, 481),
    ("stone", 253, 485),
    ("stone", 574, 485),
    ("food", 131, 542),
    ("gold", 351, 558),
    ("gold", 676, 558),
    ("wood", 228, 616),
]


def _load(name: str) -> np.ndarray:
    image = cv2.imread(str(FIXTURES / name), cv2.IMREAD_COLOR)
    assert image is not None, f"fixture ausente: {name}"
    return cv2.cvtColor(image, cv2.COLOR_BGR2RGB)


def test_icon_templates_embedded_with_alpha() -> None:
    assert icons_available("pt") is True
    for name in ICON_RESOURCES:
        path = FIXTURES.parent.parent / "src" / "assets" / "pt" / f"city_bubble_{name}.png"
        assert path.exists(), f"template ausente: {path.name}"
        image = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
        assert image is not None and image.ndim == 3 and image.shape[2] == 4
        assert int((image[:, :, 3] > 127).sum()) > 100


def test_detects_all_bubbles_with_white_cards() -> None:
    hits = find_city_bubbles(_load("city_pt.jpg"))
    assert len(hits) == 9
    counts: dict[str, int] = {}
    for hit in hits:
        counts[hit.resource] = counts.get(hit.resource, 0) + 1
        assert hit.score <= 0.03, f"{hit.resource} {hit.x},{hit.y} score {hit.score}"
        assert hit.card_bright >= 0.45
    assert counts == {"food": 3, "wood": 2, "stone": 2, "gold": 2}
    for resource, x, y in EXPECTED:
        assert any(
            h.resource == resource and abs(h.x - x) <= 4 and abs(h.y - y) <= 4
            for h in hits
        ), f"não achou {resource} em ({x},{y})"


def test_detects_all_bubbles_with_beige_cards() -> None:
    hits = find_city_bubbles(_load("city_pt_beige.jpg"))
    assert len(hits) == 9
    counts: dict[str, int] = {}
    for hit in hits:
        counts[hit.resource] = counts.get(hit.resource, 0) + 1
        assert hit.score <= 0.03
    assert counts == {"food": 3, "wood": 2, "stone": 2, "gold": 2}
    for resource, x, y in EXPECTED:
        assert any(
            h.resource == resource and abs(h.x - x) <= 4 and abs(h.y - y) <= 4
            for h in hits
        )


def test_login_screens_have_no_resource_bubbles() -> None:
    """Telas de login não podem gerar candidatos (o cenário tem cores quentes)."""
    assert find_city_bubbles(_load("login_pt.jpg")) == []
    assert find_city_bubbles(_load("login_pt_cena2.jpg")) == []


def test_blank_frame_has_no_bubbles() -> None:
    assert find_city_bubbles(np.zeros((720, 1280, 3), dtype=np.uint8)) == []
    assert find_city_bubbles(None) == []
