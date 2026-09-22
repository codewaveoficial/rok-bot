from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Iterable

import cv2
import numpy as np

from src.vision.ocr_buttons import find_button_by_text
from src.vision.locator import Roi


class ActionKind(str, Enum):
    COLLECT_BUBBLE = "collect_bubble"
    UPGRADE_ARROW = "upgrade_arrow"
    HELP_BADGE = "help_badge"
    CONFIRM = "confirm"
    CLOSE = "close"
    ATTACK = "attack"
    GATHER = "gather"
    MARCH = "march"
    CLAIM = "claim"
    MAP_TOGGLE = "map_toggle"
    SEARCH_HUD = "search_hud"


# Textos PT (jogo do usuario)
OCR_LABELS: dict[str, tuple[str, ...]] = {
    ActionKind.CONFIRM.value: ("confirmar", "confirm", "ok", "sim"),
    ActionKind.GATHER.value: ("coletar", "gather", "recolher"),
    ActionKind.ATTACK.value: ("atacar", "attack"),
    ActionKind.MARCH.value: ("marcha", "march", "enviar"),
    ActionKind.CLAIM.value: ("receber", "claim", "reivindicar", "coletar"),
}


@dataclass(frozen=True)
class AutoHit:
    kind: str
    x: int
    y: int
    score: float = 1.0
    source: str = "color"  # color | ocr | hud

    @property
    def center(self) -> tuple[int, int]:
        return (self.x, self.y)


def _blobs(
    mask: np.ndarray,
    *,
    min_pixels: int = 18,
    cell: int = 26,
    limit: int = 8,
    x0: int = 0,
    y0: int = 0,
) -> list[tuple[int, int]]:
    ys, xs = np.where(mask)
    if len(xs) < min_pixels:
        return []
    buckets: dict[tuple[int, int], list[tuple[int, int]]] = {}
    for yy, xx in zip(ys, xs):
        key = (yy // cell, xx // cell)
        buckets.setdefault(key, []).append((xx, yy))
    points: list[tuple[int, int, int]] = []
    for pts in buckets.values():
        if len(pts) < min_pixels:
            continue
        cx = int(sum(p[0] for p in pts) / len(pts)) + x0
        cy = int(sum(p[1] for p in pts) / len(pts)) + y0
        points.append((len(pts), cx, cy))
    points.sort(reverse=True)
    return [(x, y) for _, x, y in points[:limit]]


def _filter_bubble_row(points: list[tuple[int, int]]) -> list[tuple[int, int]]:
    if len(points) < 3:
        return points
    ys = [p[1] for p in points]
    xs = [p[0] for p in points]
    if max(ys) - min(ys) < 24 and max(xs) - min(xs) > 80:
        return []
    if len(points) > 7:
        return []
    return points


def find_resource_bubbles(shot: np.ndarray) -> list[AutoHit]:
    h, w = shot.shape[:2]
    y0, x0 = int(h * 0.30), int(w * 0.25)
    y1, x1 = int(h * 0.68), int(w * 0.72)
    region = shot[y0:y1, x0:x1]
    if region.size == 0:
        return []
    r = region[:, :, 0].astype(np.int16)
    g = region[:, :, 1].astype(np.int16)
    b = region[:, :, 2].astype(np.int16)
    yellow = (r > 205) & (g > 165) & (g < 235) & (b < 55) & (r > g + 10) & (g > b + 95)
    white = (r > 220) & (g > 220) & (b > 210) & (np.abs(r - g) < 12) & (np.abs(g - b) < 18)
    pts = _blobs(yellow, min_pixels=24, cell=28, limit=6, x0=x0, y0=y0)
    if not pts:
        pts = _blobs(white, min_pixels=30, cell=30, limit=6, x0=x0, y0=y0)
    pts = _filter_bubble_row(pts)
    return [AutoHit(ActionKind.COLLECT_BUBBLE.value, x, y, 0.9, "color") for x, y in pts]


def find_upgrade_arrows(shot: np.ndarray) -> list[AutoHit]:
    h, w = shot.shape[:2]
    y0, x0 = int(h * 0.18), int(w * 0.18)
    region = shot[y0 : int(h * 0.72), x0 : int(w * 0.78)]
    if region.size == 0:
        return []
    r = region[:, :, 0].astype(np.int16)
    g = region[:, :, 1].astype(np.int16)
    b = region[:, :, 2].astype(np.int16)
    mask = (g > 190) & (r < 90) & (b < 100) & (g > r + 100) & (g > b + 80)
    pts = _blobs(mask, min_pixels=8, cell=16, limit=6, x0=x0, y0=y0)
    return [AutoHit(ActionKind.UPGRADE_ARROW.value, x, y, 0.9, "color") for x, y in pts]


def find_help_badges(shot: np.ndarray) -> list[AutoHit]:
    h, w = shot.shape[:2]
    y0, x0 = int(h * 0.82), int(w * 0.78)
    region = shot[y0:, x0 : int(w * 0.98)]
    if region.size == 0:
        return []
    r = region[:, :, 0].astype(np.int16)
    g = region[:, :, 1].astype(np.int16)
    b = region[:, :, 2].astype(np.int16)
    mask = (r > 185) & (g < 85) & (b < 85)
    pts = _blobs(mask, min_pixels=12, cell=16, limit=2, x0=x0, y0=y0)
    return [AutoHit(ActionKind.HELP_BADGE.value, x, y, 0.9, "color") for x, y in pts]


def find_blue_button(
    shot: np.ndarray,
    *,
    roi: Roi | None = None,
    near: tuple[int, int] | None = None,
) -> AutoHit | None:
    h, w = shot.shape[:2]
    if roi is None:
        roi = Roi(0.28, 0.55, 0.78, 0.88)
    x0, y0 = int(w * roi.x0), int(h * roi.y0)
    x1, y1 = int(w * roi.x1), int(h * roi.y1)
    region = shot[y0:y1, x0:x1]
    if region.size == 0:
        return None
    r = region[:, :, 0].astype(np.int16)
    g = region[:, :, 1].astype(np.int16)
    b = region[:, :, 2].astype(np.int16)
    mask = (b > 155) & (b > r + 45) & (b > g + 25) & (r < 110)
    pts = _blobs(mask, min_pixels=180, cell=30, limit=6, x0=x0, y0=y0)
    if not pts:
        return None
    if near is None:
        x, y = pts[0]
    else:
        nx, ny = near
        x, y = min(pts, key=lambda p: (p[0] - nx) ** 2 + (p[1] - ny) ** 2)
    return AutoHit(ActionKind.CONFIRM.value, x, y, 0.85, "color")


def find_map_toggle(shot: np.ndarray) -> AutoHit | None:
    """Botao azul do canto inferior-esquerdo (mapa/cidade) — só bem embaixo."""
    h, w = shot.shape[:2]
    # Nunca acima de ~0.88 (martelo de construção fica ~0.70–0.75)
    spots = [(0.055, 0.925), (0.055, 0.91), (0.06, 0.93), (0.05, 0.92)]
    for nx, ny in spots:
        x, y = int(w * nx), int(h * ny)
        rad = 12
        patch = shot[max(0, y - rad) : min(h, y + rad), max(0, x - rad) : min(w, x + rad)]
        if patch.size == 0:
            continue
        mean = patch.mean(axis=(0, 1))
        r, g, b = float(mean[0]), float(mean[1]), float(mean[2])
        if b > r + 20 and b > 110:
            return AutoHit(ActionKind.MAP_TOGGLE.value, x, y, 0.88, "hud")
    return None


def find_search_hud(shot: np.ndarray) -> AutoHit | None:
    """Lupa de busca no mapa — só retorna se o ícone parecer presente (sem fallback cego)."""
    h, w = shot.shape[:2]
    # Coluna esquerda, acima do castelo/globo (~0.92)
    spots = [
        (0.055, 0.80),
        (0.055, 0.82),
        (0.06, 0.81),
        (0.05, 0.79),
        (0.07, 0.83),
        (0.045, 0.80),
    ]
    best: AutoHit | None = None
    best_score = 0.0
    for nx, ny in spots:
        x, y = int(w * nx), int(h * ny)
        rad = 18
        patch = shot[max(0, y - rad) : min(h, y + rad), max(0, x - rad) : min(w, x + rad)]
        if patch.size == 0:
            continue
        r = patch[:, :, 0].astype(np.float32)
        g = patch[:, :, 1].astype(np.float32)
        b = patch[:, :, 2].astype(np.float32)
        blue = (b > r + 20) & (b > 110)
        white = (r > 180) & (g > 180) & (b > 180)
        blue_ratio = float(blue.mean())
        white_ratio = float(white.mean())
        # Lupa: círculo azul com ícone branco (vidro/cabo)
        if blue_ratio < 0.12 or white_ratio < 0.02:
            continue
        score = 0.55 + min(0.35, blue_ratio) + min(0.25, white_ratio * 4)
        if score > best_score:
            best_score = score
            best = AutoHit(ActionKind.SEARCH_HUD.value, x, y, min(0.95, score), "hud")
    return best

def _ocr_hit(shot: np.ndarray, kind: str, roi: Roi | None = None) -> AutoHit | None:
    labels = OCR_LABELS.get(kind)
    if not labels:
        return None
    if roi is None:
        if kind in (ActionKind.ATTACK.value, ActionKind.GATHER.value):
            roi = Roi(0.20, 0.25, 0.80, 0.85)
        elif kind == ActionKind.MARCH.value:
            roi = Roi(0.35, 0.55, 0.95, 0.95)
        else:
            roi = Roi(0.25, 0.55, 0.75, 0.90)
    hit = find_button_by_text(shot, labels, roi=roi)
    if hit is None:
        return None
    x, y, bw, bh, score = hit
    return AutoHit(kind, x + bw // 2, y + bh // 2, score, "ocr")


def find_action(
    shot: np.ndarray,
    kind: str | ActionKind,
    *,
    near: tuple[int, int] | None = None,
    use_ocr: bool = True,
) -> AutoHit | None:
    """Localiza um alvo visual sem template PNG."""
    key = kind.value if isinstance(kind, ActionKind) else str(kind)

    if key == ActionKind.COLLECT_BUBBLE.value:
        hits = find_resource_bubbles(shot)
        return hits[0] if hits else None

    if key == ActionKind.UPGRADE_ARROW.value:
        hits = find_upgrade_arrows(shot)
        return hits[0] if hits else None

    if key == ActionKind.HELP_BADGE.value:
        hits = find_help_badges(shot)
        return hits[0] if hits else None

    if key == ActionKind.MAP_TOGGLE.value:
        return find_map_toggle(shot)

    if key == ActionKind.SEARCH_HUD.value:
        return find_search_hud(shot)

    if key == ActionKind.CLOSE.value:
        # close fica no TaskContext (precisa overlay); aqui so OCR raro
        if use_ocr:
            return _ocr_hit(shot, ActionKind.CLOSE.value)
        return None

    # Botoes de texto / azul
    if use_ocr:
        ocr = _ocr_hit(shot, key)
        if ocr is not None:
            return ocr

    if key in (
        ActionKind.CONFIRM.value,
        ActionKind.GATHER.value,
        ActionKind.ATTACK.value,
        ActionKind.MARCH.value,
        ActionKind.CLAIM.value,
    ):
        if key == ActionKind.ATTACK.value or key == ActionKind.GATHER.value:
            roi = Roi(0.20, 0.30, 0.80, 0.85)
            h, w = shot.shape[:2]
            near = near or (w // 2, int(h * 0.48))
        elif key == ActionKind.MARCH.value:
            roi = Roi(0.40, 0.60, 0.95, 0.95)
        else:
            roi = Roi(0.28, 0.55, 0.78, 0.90)
        hit = find_blue_button(shot, roi=roi, near=near)
        if hit is not None:
            return AutoHit(key, hit.x, hit.y, hit.score, "color")
    return None


def find_all(
    shot: np.ndarray,
    kind: str | ActionKind,
) -> list[AutoHit]:
    key = kind.value if isinstance(kind, ActionKind) else str(kind)
    if key == ActionKind.COLLECT_BUBBLE.value:
        return find_resource_bubbles(shot)
    if key == ActionKind.UPGRADE_ARROW.value:
        return find_upgrade_arrows(shot)
    if key == ActionKind.HELP_BADGE.value:
        return find_help_badges(shot)
    one = find_action(shot, key)
    return [one] if one else []


def calibrated_building_stats(
    building_points: dict,
    required: Iterable[str],
) -> tuple[int, int, list[str]]:
    """Retorna (ok, total, missing)."""
    req = list(required)
    missing = [n for n in req if n not in (building_points or {})]
    return len(req) - len(missing), len(req), missing
