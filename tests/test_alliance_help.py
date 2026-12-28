"""Detecção do botão de Ajuda da Aliança (aperto de mão, canto inferior direito).

Fixtures reais 1280x720 (tests/fixtures):
- ally_help_pending.jpg: leidian0 na cidade com ajuda pendente (badge "2");
- ally_help_pending2.jpg: mesma cidade em outra iluminação, ajuda pendente;
- ally_help_done.jpg: leidian0 logo depois de ajudar (widget sumiu);
- city_no_help.jpg: leidian1 na cidade sem ajuda, com badge "51" no menu azul;
- login_pt.jpg: tela de login.

O detector antigo (por cor) pegava o badge vermelho do menu azul e tocava no
lugar errado; o novo usa o template do aperto de mão (embutido).
"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from src.vision.alliance_help import find_alliance_help

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _load(name: str) -> np.ndarray:
    image = cv2.imread(str(FIXTURES / name), cv2.IMREAD_COLOR)
    assert image is not None, f"fixture ausente: {name}"
    return cv2.cvtColor(image, cv2.COLOR_BGR2RGB)


def test_help_template_embedded() -> None:
    path = FIXTURES.parent.parent / "src" / "assets" / "pt" / "alliance_help_button.png"
    assert path.exists() and path.stat().st_size > 1500
    image = cv2.imread(str(path), cv2.IMREAD_COLOR)
    assert image is not None and image.shape[:2] == (46, 42)


def test_detects_handshake_button_with_pending_help() -> None:
    button = find_alliance_help(_load("ally_help_pending.jpg"))
    assert button is not None
    assert abs(button.x - 1146) <= 4 and abs(button.y - 670) <= 4
    assert button.score >= 0.9
    assert button.badge_red >= 120
    assert button.has_badge is True


def test_detects_in_second_lighting_state() -> None:
    button = find_alliance_help(_load("ally_help_pending2.jpg"))
    assert button is not None
    assert abs(button.x - 1146) <= 4 and abs(button.y - 670) <= 4
    assert button.has_badge is True


def test_no_help_widget_after_helping() -> None:
    assert find_alliance_help(_load("ally_help_done.jpg")) is None


def test_blue_menu_red_badge_is_not_help() -> None:
    """Regressão: o badge vermelho "51" do menu azul não pode virar ajuda."""
    assert find_alliance_help(_load("city_no_help.jpg")) is None


def test_login_screen_is_not_help() -> None:
    assert find_alliance_help(_load("login_pt.jpg")) is None


def test_blank_or_none_returns_none() -> None:
    assert find_alliance_help(np.zeros((720, 1280, 3), dtype=np.uint8)) is None
    assert find_alliance_help(None) is None
