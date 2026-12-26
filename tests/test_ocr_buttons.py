from __future__ import annotations

import numpy as np

from src.vision.ocr_buttons import _normalize, find_text


def test_normalize_strips_accents() -> None:
    assert _normalize("Verificação") == "verificacao"
    assert _normalize("  Ação & Reação ") == "acao & reacao"


def test_find_text_without_tesseract_returns_none() -> None:
    img = np.zeros((40, 40, 3), dtype=np.uint8)
    # Sem o binário tesseract no ambiente, a função deve falhar silenciosamente
    assert find_text(img, ["verificação"]) is None
