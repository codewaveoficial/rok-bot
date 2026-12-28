"""Telas especiais do RoK: login ("Toque para Iniciar") e carregamento.

Por que existe este módulo
--------------------------
Na tela de login o OCR do Tesseract não lê "Toque para Iniciar" de forma
confiável: o texto é claro, estilizado e fica sobre cenas animadas (céu,
personagens). Testado ao vivo com várias ROIs/PSMs, o OCR retornou vazio ou
lixo. Sem detectar o login, a preparação achava que já estava na cidade (as
cores do cenário parecem "bolhas de recurso") e o worker começava as tarefas
na tela de login — inclusive tocando no ícone de diagnóstico de rede do canto
superior direito, confundido com o widget de marchas.

A detecção principal é um TEMPLATE do texto "Toque para Iniciar" (recorte real
1280x720 em ``assets/pt/login_start.png``). Medido nas capturas reais:

- login (cenas diferentes): score 0.59 a 1.00 no texto;
- cidade / splash de carregamento: score <= 0.43.

O template também devolve o ponto exato do texto, então o toque cai em
"Toque para Iniciar" e não em outro botão. O OCR fica como fallback (outros
idiomas/temas), com o rótulo textual de sempre.

O carregamento "Carregando X%" é lido por OCR porque a barra azul pode estar
quase vazia (ex.: 11%) e a visão por fração de azul não a reconhece.
"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from src.vision.locator import Roi
from src.vision.ocr_buttons import read_text

ASSETS = Path(__file__).resolve().parent.parent / "assets"

# Faixa do texto "Toque para Iniciar" na tela de login 1280x720.
LOGIN_ROI = (0.25, 0.72, 0.75, 0.97)
# Score mínimo do template. Login real >= 0.59; negativos <= 0.43.
LOGIN_TEMPLATE_THRESHOLD = 0.55
# Texto do botão para o fallback por OCR.
LOGIN_ROI_OCR = Roi(0.18, 0.78, 0.84, 0.94)

_LOGIN_TEMPLATES: dict[str, np.ndarray | None] = {}


def login_text_indicates(text: str) -> bool:
    """Reconhece o texto da tela de login do RoK ("Toque para Iniciar")."""
    low = (text or "").lower()
    if "toque para iniciar" in low or "tap to start" in low:
        return True
    # OCR às vezes quebra/embaralha: aceita as duas palavras na mesma leitura.
    if "toque" in low and "iniciar" in low:
        return True
    if "tap" in low and "start" in low:
        return True
    return False


def _login_template(game_language: str) -> np.ndarray | None:
    if game_language in _LOGIN_TEMPLATES:
        return _LOGIN_TEMPLATES[game_language]
    path = ASSETS / game_language / "login_start.png"
    image = cv2.imread(str(path), cv2.IMREAD_COLOR) if path.exists() else None
    _LOGIN_TEMPLATES[game_language] = image
    return image


def find_login_start(
    shot: np.ndarray | None,
    *,
    game_language: str = "pt",
    threshold: float = LOGIN_TEMPLATE_THRESHOLD,
) -> tuple[int, int] | None:
    """Retorna o centro do texto "Toque para Iniciar" se a tela for o login.

    ``shot`` é RGB (como o ADB entrega). None quando não é tela de login.
    """
    if shot is None or getattr(shot, "size", 0) == 0:
        return None
    template = _login_template(game_language)
    if template is None:
        return None
    h, w = shot.shape[:2]
    x0 = int(w * LOGIN_ROI[0])
    y0 = int(h * LOGIN_ROI[1])
    x1 = int(w * LOGIN_ROI[2])
    y1 = int(h * LOGIN_ROI[3])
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
    return int(cx), int(cy)


def is_login_screen(shot: np.ndarray | None, *, game_language: str = "pt") -> bool:
    """True se o frame parece a tela inicial do jogo.

    Primeiro tenta o template visual (rápido e confiável); se não houver
    template para o idioma, cai no OCR.
    """
    if find_login_start(shot, game_language=game_language) is not None:
        return True
    if shot is None or getattr(shot, "size", 0) == 0:
        return False
    try:
        text = read_text(shot, roi=LOGIN_ROI_OCR, psm=7, max_width=700)
    except Exception:
        return False
    return login_text_indicates(text)


def screen_says_loading(shot: np.ndarray | None) -> bool:
    """Detecta a tela "Carregando X%" do RoK por OCR.

    A detecção visual do worker olha a fração azul da barra; com a barra quase
    vazia (início do carregamento, ex.: 11%) ela passa despercebida, e o splash
    bege pode ser confundido com overlay. Aqui o OCR garante a espera.
    """
    if shot is None or getattr(shot, "size", 0) == 0:
        return False
    try:
        text = read_text(shot, roi=Roi(0.24, 0.79, 0.76, 0.94), psm=7, max_width=700)
    except Exception:
        return False
    low = text or ""
    return "carregando" in low or "loading" in low or "carreg" in low
