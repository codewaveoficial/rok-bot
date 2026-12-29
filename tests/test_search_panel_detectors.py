"""Detectores do painel de busca vs. card do nó (REUNIR).

Regressão ao vivo (leidian1, mapa de dia): depois do BUSCAR o card do nó abria,
mas `is_search_panel_really_open` dizia que o painel continuava aberto:

- `_search_level_slider_visible` aceitava light > 0,08; o card branco sobre o
  mapa verde cobria ~0,32 da região (painel real ~0,60) e disparava o slider;
- `find_search_buscar` (cor) achava um azul falso em y≈561 (chat/mapa), fora do
  botão BUSCAR real (~y 0,67), e o detector "via" BUSCAR no card/mapa.

Com isso o bot reclicava BUSCAR, fechava o card e nunca achava o REUNIR (que o
template casa normalmente no card: score ~0,81 em (931,478)).
"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from src.vision.gather_ui import (
    _search_level_slider_visible,
    find_search_buscar,
    is_search_panel_really_open,
    looks_like_search_panel,
)
from src.vision.matcher import TemplateMatcher

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _load(name: str) -> np.ndarray:
    image = cv2.imread(str(FIXTURES / name), cv2.IMREAD_COLOR)
    assert image is not None, f"fixture ausente: {name}"
    return cv2.cvtColor(image, cv2.COLOR_BGR2RGB)


def test_slider_rejects_node_card_on_green_map() -> None:
    """Mapa verde + card branco parcial (light ~0,32) não é o painel de busca."""
    shot = np.zeros((720, 1280, 3), dtype=np.uint8)
    # região do slider: x 0.32..0.68, y 0.46..0.64
    shot[int(720 * 0.46) : int(720 * 0.64), int(1280 * 0.32) : int(1280 * 0.68)] = (80, 140, 60)
    # metade direita coberta pelo card branco (como no frame real do nó)
    shot[int(720 * 0.46) : int(720 * 0.64), int(1280 * 0.55) : int(1280 * 0.68)] = (240, 238, 225)
    assert _search_level_slider_visible(shot) is False


def test_slider_accepts_real_panel() -> None:
    """Painel claro cobrindo a região com trilho verde (~0,60 de claro)."""
    shot = np.zeros((720, 1280, 3), dtype=np.uint8)
    shot[int(720 * 0.46) : int(720 * 0.64), int(1280 * 0.32) : int(1280 * 0.68)] = (240, 238, 225)
    shot[390:410, int(1280 * 0.38) : int(1280 * 0.62)] = (60, 170, 80)
    assert _search_level_slider_visible(shot) is True


def test_find_search_buscar_ignores_blue_outside_button_band() -> None:
    """Azul no chat/mapa em y≈561 não pode virar BUSCAR (botão real ~y 487)."""
    shot = np.zeros((720, 1280, 3), dtype=np.uint8)
    shot[550:575, 520:640] = (50, 140, 230)  # y≈561 (faixa antiga)
    assert find_search_buscar(shot) is None


def test_find_search_buscar_finds_real_band_button() -> None:
    shot = np.zeros((720, 1280, 3), dtype=np.uint8)
    shot[462:512, 570:710] = (50, 140, 230)  # BUSCAR real ~ (640, 487)
    pt = find_search_buscar(shot)
    assert pt is not None
    assert 600 <= pt[0] <= 690 and 470 <= pt[1] <= 505


def test_real_node_card_is_not_search_panel() -> None:
    """Frame real da leidian1 com o card do REUNIR (mapa verde de dia)."""
    shot = _load("reunir_card_l1.jpg")
    matcher = TemplateMatcher("pt", 0.82)
    assert is_search_panel_really_open(shot, matcher) is False
    assert looks_like_search_panel(shot) is False
    assert find_search_buscar(shot) is None


def test_real_search_panel_is_still_detected() -> None:
    shot = _load("search_panel_l1.jpg")
    matcher = TemplateMatcher("pt", 0.82)
    assert is_search_panel_really_open(shot, matcher) is True
    assert looks_like_search_panel(shot) is True
    pt = find_search_buscar(shot)
    assert pt is not None
    assert 600 <= pt[0] <= 690 and 470 <= pt[1] <= 505


def test_reunir_template_matches_real_node_card() -> None:
    """O REUNIR está no card real e o template casa (0,81 em 931,478)."""
    from src.paths import ASSETS

    matcher = TemplateMatcher("pt", 0.82)
    shot = _load("reunir_card_l1.jpg")
    match = matcher.find(shot, "reunir", threshold=0.62, allow_small=True)
    assert match is not None, f"template ausente em {ASSETS / 'pt' / 'reunir.png'}?"
    assert match.score >= 0.75
    assert abs(match.center[0] - 931) <= 6 and abs(match.center[1] - 478) <= 6
