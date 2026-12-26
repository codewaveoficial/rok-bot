from __future__ import annotations

from enum import Enum

import numpy as np

from src.vision.locator import ROI_PRESETS, Locator
from src.vision.matcher import TemplateMatcher


class ScreenState(str, Enum):
    LOADING = "loading"
    CITY = "city"
    MAP = "map"
    SEARCH_PANEL = "search_panel"
    TARGET_MENU = "target_menu"
    MARCH_PANEL = "march_panel"
    MODAL = "modal"
    UNKNOWN = "unknown"


def classify_screen(
    screenshot: np.ndarray,
    *,
    matcher: TemplateMatcher,
    locator: Locator | None = None,
    is_loading: bool = False,
    is_city: bool = False,
    is_map: bool = False,
    is_overlay: bool = False,
    is_exit: bool = False,
) -> ScreenState:
    """Classifica o estado visual da tela.

    Prioridade: loading > exit/modal bloqueante > paineis (so no mapa) > cidade/mapa > unknown.
    """
    if is_loading:
        return ScreenState.LOADING
    if is_exit:
        return ScreenState.MODAL

    loc = locator or Locator(matcher, use_ocr=False)
    thr = max(0.80, matcher.threshold)

    # Paineis de mapa so fazem sentido fora da cidade limpa
    if is_map or not is_city:
        if loc.find_any(
            screenshot,
            ["march"],
            roi=ROI_PRESETS["march_panel"],
            threshold=thr,
        ):
            return ScreenState.MARCH_PANEL

        if loc.find_any(
            screenshot,
            ["attack", "gather"],
            roi=ROI_PRESETS["target_menu"],
            threshold=thr,
        ):
            return ScreenState.TARGET_MENU

        if loc.find_any(
            screenshot,
            ["search_food", "search_wood", "search_stone", "search_gold", "search_barbarian"],
            roi=ROI_PRESETS["search_panel"],
            threshold=thr,
        ):
            return ScreenState.SEARCH_PANEL

    if is_overlay:
        return ScreenState.MODAL
    if is_city:
        return ScreenState.CITY
    if is_map:
        return ScreenState.MAP
    return ScreenState.UNKNOWN


def is_black_frame(screenshot: np.ndarray, *, max_mean: float = 12.0, max_std: float = 12.0) -> bool:
    """Detecta tela preta/blank (bloqueio de tela do emulador ou app travado).

    Um frame de jogo tem textura (desvio padrão alto); um frame bloqueado é
    quase uniforme e escuro. Evita falsos positivos com telas escuras do jogo.
    """
    if screenshot is None or screenshot.size == 0:
        return True
    import cv2

    gray = cv2.cvtColor(screenshot, cv2.COLOR_RGB2GRAY)
    mean = float(gray.mean())
    std = float(gray.std())
    return mean < max_mean and std < max_std
