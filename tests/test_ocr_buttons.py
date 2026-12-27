from __future__ import annotations

import numpy as np

from src.vision.ocr_buttons import _match_labels, _normalize, find_text


def test_match_labels_ignores_one_letter_ocr_garbage() -> None:
    """Regressão: 'e' não pode casar com 'prefeitura' e marcar a cidade como upgrade."""
    hit, _score = _match_labels("e", ["aprimorar", "upgrade", "atualizar", "prefeitura"])
    assert hit is False


def test_match_labels_exact_and_reasonable_substrings() -> None:
    assert _match_labels("prefeitura", ["prefeitura"])[0] is True
    assert _match_labels("prefeit", ["prefeitura"])[0] is True
    assert _match_labels("atualizar", ["atualizar"])[0] is True
    assert _match_labels("confirm", ["confirmar"])[0] is True
    # rótulo curto só casa exato — "ir" não pode casar "construir"
    assert _match_labels("ir", ["ir"])[0] is True
    assert _match_labels("construir", ["ir"])[0] is False
    # token curto demais não casa por substring
    assert _match_labels("ca", ["captcha"])[0] is False


def test_normalize_strips_accents() -> None:
    assert _normalize("Verificação") == "verificacao"
    assert _normalize("  Ação & Reação ") == "acao & reacao"


def test_find_text_without_tesseract_returns_none() -> None:
    img = np.zeros((40, 40, 3), dtype=np.uint8)
    # Sem o binário tesseract no ambiente, a função deve falhar silenciosamente
    assert find_text(img, ["verificação"]) is None
