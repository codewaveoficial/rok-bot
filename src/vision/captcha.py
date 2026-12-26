"""Detecção de verificação/captcha — templates primeiro, OCR como rede de segurança.

O RoK mostra uma tela de verificação de vez em quando. Sem os templates
`captcha/verify/verification` o bot antigo seguia clicando em cima do
desafio (risco real de ban). Aqui combinamos:

1. template matching (rápido e preciso, se o usuário capturou);
2. OCR de palavras típicas do desafio no miolo da tela (fallback).

O OCR só roda quando não há template — e é memoizado por frame para não
custar meio segundo em todos os ciclos.
"""

from __future__ import annotations

import numpy as np

from src.vision.locator import Roi
from src.vision.matcher import TemplateMatcher
from src.vision.ocr_buttons import find_text

VERIFICATION_TEMPLATES: tuple[str, ...] = ("captcha", "verify", "verification")

# Frases fortes o suficiente para não disparar em telas normais do jogo.
# Deliberadamente conservador: palavras genéricas como "robot" ou "segurança"
# aparecem em eventos/missões e causariam pausas falsas.
VERIFICATION_WORDS: tuple[str, ...] = (
    "verificação",
    "verificacao",
    "verification",
    "verifique",
    "captcha",
    "sou humano",
    "i am human",
    "não sou um robô",
    "nao sou um robo",
    "verificação de segurança",
    "security verification",
)

# Miolo da tela: evita OCR no HUD (recursos, botões) e no chat.
_ROI = Roi(x0=0.12, y0=0.16, x1=0.88, y1=0.84)


class VerificationDetector:
    """Detecta tela de verificação. Cache por id do array do screenshot."""

    def __init__(self, matcher: TemplateMatcher | None = None) -> None:
        self.matcher = matcher
        self._cache_key: int | None = None
        self._cache_value: tuple[bool, str] = (False, "")

    def check(self, screenshot: np.ndarray) -> tuple[bool, str]:
        key = id(screenshot)
        if key == self._cache_key:
            return self._cache_value

        result = self._check_uncached(screenshot)
        self._cache_key = key
        self._cache_value = result
        return result

    def _check_uncached(self, screenshot: np.ndarray) -> tuple[bool, str]:
        if self.matcher is not None:
            hit = self.matcher.find_any(screenshot, list(VERIFICATION_TEMPLATES))
            if hit is not None:
                return True, f"template {hit.name} ({hit.score:.2f})"

        found = find_text(screenshot, VERIFICATION_WORDS, roi=_ROI, psm=6)
        if found is not None:
            return True, f"ocr '{found[0]}'"
        return False, ""


def looks_like_verification(
    screenshot: np.ndarray,
    matcher: TemplateMatcher | None = None,
    detector: VerificationDetector | None = None,
) -> tuple[bool, str]:
    """Conveniência: usa detector em cache ou cria um descartável."""
    det = detector or VerificationDetector(matcher)
    return det.check(screenshot)
