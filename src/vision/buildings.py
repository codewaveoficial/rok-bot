from __future__ import annotations

from typing import Any

import numpy as np

from src.vision.locator import Locator
from src.vision.matcher import TemplateMatcher

# Prédios que podem ter template homônimo em assets/pt/
SCAN_BUILDINGS: tuple[str, ...] = (
    "city_hall",
    "academy",
    "wall",
    "tavern",
    "hospital",
    "alliance_center",
    "storehouse",
    "scout_camp",
    "barracks",
    "archery_range",
    "stable",
    "siege_workshop",
    "farm",
    "lumber_mill",
    "quarry",
    "goldmine",
    "trading_post",
    "castle",
)


def auto_locate_buildings(
    screenshot_rgb: np.ndarray,
    matcher: TemplateMatcher,
    *,
    existing: dict[str, Any] | None = None,
    overwrite: bool = False,
    threshold: float | None = None,
) -> dict[str, list[float]]:
    """Procura templates de prédios na cidade e devolve ratios normalizados.

    Só grava o que encontrar visualmente. Não inventa coordenadas.
    """
    h, w = screenshot_rgb.shape[:2]
    if h < 10 or w < 10:
        return {}
    loc = Locator(matcher, use_ocr=False)
    thr = float(threshold if threshold is not None else max(0.78, matcher.threshold - 0.02))
    found: dict[str, list[float]] = {}
    base = dict(existing or {})

    for name in SCAN_BUILDINGS:
        if not overwrite and name in base:
            continue
        if not matcher.is_usable(name):
            continue
        match = loc.find(screenshot_rgb, name, threshold=thr)
        if match is None:
            continue
        cx, cy = match.center
        found[name] = [round(cx / w, 4), round(cy / h, 4)]

    return found
