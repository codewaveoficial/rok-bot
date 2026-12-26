from __future__ import annotations

import numpy as np

from src.config import DEFAULTS
from src.vision.diagnose import diagnose_screenshot
from src.vision.matcher import TemplateMatcher


def test_diagnose_describes_frame_without_clicking() -> None:
    # Frame pequeno deixa o teste rápido; a lógica é a mesma
    shot = np.zeros((240, 320, 3), dtype=np.uint8)
    matcher = TemplateMatcher("pt", 0.82)
    lines = diagnose_screenshot(shot, matcher, dict(DEFAULTS), {})
    assert lines[0] == "Resolução do frame: 320x240"
    assert any("Tela:" in line for line in lines)
    assert any("Prédios marcados" in line for line in lines)


def test_diagnose_warns_wrong_resolution() -> None:
    shot = np.zeros((240, 320, 3), dtype=np.uint8)
    matcher = TemplateMatcher("pt", 0.82)
    lines = diagnose_screenshot(shot, matcher, dict(DEFAULTS), {})
    assert any("Esperado 1280x720" in line for line in lines)
