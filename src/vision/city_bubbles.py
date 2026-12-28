"""Bolhas de recurso da cidade: detecção pelos ícones (template + máscara).

Na cidade do Rise of Kingdoms, os prédios de recurso (fazenda, madeireira,
pedreira, mineradora) mostram uma bolha de "coletar" quando acumulam produção.
A bolha é um cartão arredondado com rabicho embaixo contendo o ícone do
recurso: milho (comida), tora (madeira), pedra e moeda (ouro). Tocar na bolha
coleta a produção acumulada.

Por que template dos ÍCONES e não cor do cartão?
- O cartão PULSA entre bege (RGB ~224,200,136) e branco (RGB ~237,225,189).
- As bolhas de upgrade/treino também são brancas (com moldura verde/dourada),
  e os balões "Pesquisar"/"Recrutar" são brancos com texto.
- A cor bege sozinha parecia funcionar, mas falhava no estado branco (medido:
  0% dos cartões bege em `login_now`, onde as bolhas estavam brancas).

Com os ícones recortados de capturas reais 1280x720 e máscara alpha, medido:

- ícones reais (bege ou branco): SQDIFF normalizado 0,00–0,014;
- upgrade/treino/texto/outras telas: >= 0,028 (limiar 0,03);
- anel do cartão ao redor do ícone: bolhas reais >= 0,58 de pixels claros;
  falsos candidatos <= 0,13.

Templates: ``assets/<idioma>/city_bubble_<food|wood|stone|gold>.png`` (BGRA,
alpha = máscara do ícone). A detecção não depende de templates do usuário.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np

ASSETS = Path(__file__).resolve().parent.parent / "assets"

ICON_RESOURCES = ("food", "wood", "stone", "gold")
RESOURCE_LABELS = {
    "food": "Comida",
    "wood": "Madeira",
    "stone": "Pedra",
    "gold": "Ouro",
}

# Faixa vertical da cidade onde bolhas podem aparecer (abaixo da barra de
# recursos/eventos e acima do chat/rodapé).
ROI_Y0 = 0.12
ROI_Y1 = 0.95
# SQDIFF normalizado: menor = melhor. Reais <= 0,014; falsos >= 0,028.
MATCH_THRESHOLD = 0.03
# Fração mínima de pixels claros no anel do cartão (raio 19..28 px).
CARD_MIN_BRIGHT = 0.45
CARD_RING_INNER = 19
CARD_RING_OUTER = 28
# Dois ícones de bolhas diferentes ficam a ~55 px; 26 px elimina duplicatas.
NMS_RADIUS = 26


@dataclass(frozen=True)
class CityBubble:
    """Uma bolha de recurso detectada na cidade."""

    resource: str  # food | wood | stone | gold
    x: int
    y: int
    score: float  # SQDIFF normalizado (0 = igual ao template)
    card_bright: float  # fração de pixels claros no anel do cartão

    @property
    def label(self) -> str:
        return RESOURCE_LABELS.get(self.resource, self.resource)


_ICONS: dict[str, dict[str, tuple[np.ndarray, np.ndarray]]] = {}


def _icon_mask_from_bgr(bgr: np.ndarray) -> np.ndarray:
    """Máscara de ícone para template sem canal alpha (fallback)."""
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    hue, sat, val = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
    beige = (
        (hue >= 12) & (hue <= 58) & (sat >= 40) & (sat <= 165) & (val >= 130)
    )
    mask = (~beige).astype(np.uint8) * 255
    return cv2.erode(mask, np.ones((3, 3), np.uint8))


def _load_icons(game_language: str) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """Carrega (BGR, máscara 3ch) dos ícones de recurso; cache por idioma."""
    if game_language in _ICONS:
        return _ICONS[game_language]
    loaded: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    for name in ICON_RESOURCES:
        # Os ícones são gráficos (não dependem do idioma); se faltar no idioma
        # do jogo, usa os de pt como fallback.
        candidates = [ASSETS / game_language / f"city_bubble_{name}.png"]
        if game_language != "pt":
            candidates.append(ASSETS / "pt" / f"city_bubble_{name}.png")
        image = None
        for path in candidates:
            if path.exists():
                image = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
                if image is not None:
                    break
        if image is None:
            continue
        if image.ndim == 3 and image.shape[2] == 4:
            bgr = image[:, :, :3]
            mask = (image[:, :, 3] > 127).astype(np.uint8) * 255
        else:
            bgr = image
            mask = _icon_mask_from_bgr(bgr)
        if not mask.any():
            continue
        mask3 = cv2.merge([mask, mask, mask])
        loaded[name] = (bgr, mask3)
    _ICONS[game_language] = loaded
    return loaded


def icons_available(game_language: str = "pt") -> bool:
    """True se os 4 ícones de bolha estão presentes para o idioma."""
    return len(_load_icons(game_language)) == len(ICON_RESOURCES)


def _card_brightness(hsv: np.ndarray, cx: int, cy: int) -> float:
    """Fração de pixels claros (cartão bege ou branco) no anel ao redor."""
    h, w = hsv.shape[:2]
    x0, x1 = max(0, cx - CARD_RING_OUTER), min(w, cx + CARD_RING_OUTER + 1)
    y0, y1 = max(0, cy - CARD_RING_OUTER), min(h, cy + CARD_RING_OUTER + 1)
    if x1 <= x0 or y1 <= y0:
        return 0.0
    region = hsv[y0:y1, x0:x1]
    yy, xx = np.mgrid[y0 - cy : y1 - cy, x0 - cx : x1 - cx]
    squared = xx * xx + yy * yy
    ring = (squared >= CARD_RING_INNER**2) & (squared <= CARD_RING_OUTER**2)
    if not ring.any():
        return 0.0
    val = region[:, :, 2]
    sat = region[:, :, 1]
    # Bege: V ~ 185-230, S ~ 90-135. Branco: V ~ 200-237, S ~ 20-60.
    bright = (val >= 165) & (sat <= 150)
    return float(bright[ring].mean())


def find_city_bubbles(
    shot: np.ndarray | None,
    *,
    game_language: str = "pt",
    threshold: float = MATCH_THRESHOLD,
    min_card_bright: float = CARD_MIN_BRIGHT,
) -> list[CityBubble]:
    """Encontra as bolhas de recurso visíveis na cidade.

    ``shot`` é RGB (como o ADB entrega). Retorna a lista ordenada por (y, x).
    """
    if shot is None or getattr(shot, "size", 0) == 0:
        return []
    icons = _load_icons(game_language)
    if not icons:
        return []
    h, w = shot.shape[:2]
    y0 = int(h * ROI_Y0)
    y1 = int(h * ROI_Y1)
    if y1 <= y0:
        return []
    bgr = cv2.cvtColor(shot, cv2.COLOR_RGB2BGR)
    hsv = cv2.cvtColor(shot, cv2.COLOR_RGB2HSV)
    region = bgr[y0:y1]

    candidates: list[CityBubble] = []

    def _match_icon(item: tuple[str, tuple[np.ndarray, np.ndarray]]) -> list[CityBubble]:
        name, (template, mask3) = item
        th, tw = template.shape[:2]
        if region.shape[0] < th or region.shape[1] < tw:
            return []
        found: list[CityBubble] = []
        result = cv2.matchTemplate(region, template, cv2.TM_SQDIFF_NORMED, mask=mask3)
        ys, xs = np.where(result <= threshold)
        for yy, xx in zip(ys.tolist(), xs.tolist()):
            cx = int(xx) + tw // 2
            cy = y0 + int(yy) + th // 2
            card = _card_brightness(hsv, cx, cy)
            if card < min_card_bright:
                continue
            found.append(CityBubble(name, cx, cy, float(result[yy, xx]), card))
        return found

    # O matchTemplate mascarado é caro (~300 ms cada em 1280x600). O OpenCV
    # libera o GIL, então os 4 templates rodam em paralelo (~0,5 s no total).
    items = list(icons.items())
    if len(items) > 1:
        try:
            with ThreadPoolExecutor(max_workers=min(4, len(items))) as pool:
                for found in pool.map(_match_icon, items):
                    candidates.extend(found)
        except Exception:
            candidates = []
            for item in items:
                candidates.extend(_match_icon(item))
    else:
        for item in items:
            candidates.extend(_match_icon(item))

    candidates.sort(key=lambda b: b.score)
    kept: list[CityBubble] = []
    for bubble in candidates:
        if any(
            (bubble.x - k.x) ** 2 + (bubble.y - k.y) ** 2 < NMS_RADIUS**2
            for k in kept
        ):
            continue
        kept.append(bubble)
    kept.sort(key=lambda b: (b.y, b.x))
    return kept
