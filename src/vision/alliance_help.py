"""Detecção do botão de Ajuda da Aliança (aperto de mão) no canto inferior direito.

No Rise of Kingdoms (PT-BR, 1280x720), quando há ajuda pendente aparece no canto
inferior direito uma bolha branca com dois ícones — o ícone verde (presentes) e
o **aperto de mão** (Ajuda da Aliança) — com um badge vermelho contando os
pedidos. Tocar no aperto de mão **ajuda todos os membros de uma vez**: o jogo
mostra o toast "Você ajudou todos os membros." e o widget some. Não abre painel
nem existe botão "Ajudar tudo" (validado ao vivo no leidian0).

Sem ajuda pendente o widget some; sobra só o menu azul com o badge vermelho "..."
(ou "51"/"52"), que NÃO é ajuda — o detector antigo, por cor, tocava nesse menu.

Detecção: template do ícone do aperto de mão (embutido; gráfico, independente do
idioma) na faixa inferior direita. Medido nas capturas reais:

- com ajuda pendente: score 0,99–1,00, centro em (1146,670);
- sem ajuda (cidade, incluso badge "51" no menu), depois de ajudar, login,
  loading: score <= 0,35.

O badge vermelho é medido perto do ícone apenas para log; o widget só existe
quando há ajuda pendente, então a presença do ícone já é o sinal.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

ASSETS = Path(__file__).resolve().parent.parent / "assets"

# Faixa do HUD inferior direito onde o widget de ajuda aparece.
HELP_ROI = (0.83, 0.84, 0.97, 0.985)
# CCOEFF_NORMED: reais 0,99–1,00; negativos <= 0,35.
HELP_THRESHOLD = 0.80

# Região do badge vermelho em relação ao centro do ícone (encostado no canto
# superior direito do aperto de mão).
BADGE_DX = (10, 48)
BADGE_DY = (-48, -12)


@dataclass(frozen=True)
class AllianceHelpButton:
    """Botão de Ajuda da Aliança detectado na cidade."""

    x: int  # centro do ícone do aperto de mão (ponto para tocar)
    y: int
    score: float  # CCOEFF_NORMED (1 = idêntico ao template)
    badge_red: int  # pixels vermelhos do badge na região acima/direita

    @property
    def has_badge(self) -> bool:
        # O badge vermelho tem ~420 px; o fundo sozinho nunca chega perto.
        return self.badge_red >= 120


_TEMPLATES: dict[str, np.ndarray | None] = {}


def _load_template(game_language: str) -> np.ndarray | None:
    if game_language in _TEMPLATES:
        return _TEMPLATES[game_language]
    # O ícone é gráfico (não depende do idioma): fallback para pt.
    candidates = [ASSETS / game_language / "alliance_help_button.png"]
    if game_language != "pt":
        candidates.append(ASSETS / "pt" / "alliance_help_button.png")
    image = None
    for path in candidates:
        if path.exists():
            image = cv2.imread(str(path), cv2.IMREAD_COLOR)
            if image is not None:
                break
    _TEMPLATES[game_language] = image
    return image


def _badge_red_pixels(hsv: np.ndarray, cx: int, cy: int) -> int:
    """Conta pixels do badge vermelho acima/direita do ícone de ajuda."""
    h, w = hsv.shape[:2]
    x0 = max(0, min(w, cx + BADGE_DX[0]))
    x1 = max(0, min(w, cx + BADGE_DX[1]))
    y0 = max(0, min(h, cy + BADGE_DY[0]))
    y1 = max(0, min(h, cy + BADGE_DY[1]))
    if x1 <= x0 or y1 <= y0:
        return 0
    region = hsv[y0:y1, x0:x1]
    hue, sat, val = region[:, :, 0], region[:, :, 1], region[:, :, 2]
    red = ((hue <= 10) | (hue >= 170)) & (sat >= 120) & (val >= 120)
    return int(red.sum())


def find_alliance_help(
    shot: np.ndarray | None,
    *,
    game_language: str = "pt",
    threshold: float = HELP_THRESHOLD,
) -> AllianceHelpButton | None:
    """Retorna o botão de Ajuda da Aliança se o widget estiver na tela.

    ``shot`` é RGB (como o ADB entrega). None quando não há ajuda pendente.
    """
    if shot is None or getattr(shot, "size", 0) == 0:
        return None
    template = _load_template(game_language)
    if template is None:
        return None
    h, w = shot.shape[:2]
    x0 = int(w * HELP_ROI[0])
    y0 = int(h * HELP_ROI[1])
    x1 = int(w * HELP_ROI[2])
    y1 = int(h * HELP_ROI[3])
    region = shot[y0:y1, x0:x1]
    if region.shape[0] < template.shape[0] or region.shape[1] < template.shape[1]:
        return None
    bgr = cv2.cvtColor(region, cv2.COLOR_RGB2BGR)
    result = cv2.matchTemplate(bgr, template, cv2.TM_CCOEFF_NORMED)
    _min_val, max_val, _min_loc, max_loc = cv2.minMaxLoc(result)
    if float(max_val) < float(threshold):
        return None
    cx = x0 + int(max_loc[0]) + template.shape[1] // 2
    cy = y0 + int(max_loc[1]) + template.shape[0] // 2
    hsv = cv2.cvtColor(shot, cv2.COLOR_RGB2HSV)
    return AllianceHelpButton(
        cx, cy, float(max_val), _badge_red_pixels(hsv, cx, cy)
    )
