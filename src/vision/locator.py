from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Iterable

import cv2
import numpy as np

from src.vision.matcher import MatchResult, TemplateMatcher
from src.vision.ocr_buttons import find_button_by_text


# Botões que mudam de posição — NUNCA usar LAYOUT_* como fallback.
NO_LAYOUT_NAMES: frozenset[str] = frozenset(
    {
        "attack",
        "gather",
        "march",
        "confirm",
        "claim",
        "collect",
        "close",
        "search_barbarian",
        "search_food",
        "search_wood",
        "search_stone",
        "search_gold",
        "search_buscar",
        "search_action",
        "search_minus",
        "search_plus",
        "reunir",
        "heal",
        "train",
        "research",
        "upgrade",
        "explore",
        "scout",
    }
)

# Escalas relativas ao tamanho do template salvo
DEFAULT_SCALES: tuple[float, ...] = (0.85, 0.92, 1.0, 1.08, 1.15)

# OCR labels por nome lógico de template
OCR_ALIASES: dict[str, tuple[str, ...]] = {
    "attack": ("atacar", "attack"),
    "gather": ("coletar", "gather", "recolher", "reunir"),
    "reunir": ("reunir", "gather"),
    "march": ("marcha", "march", "enviar", "marchar"),
    "confirm": ("confirmar", "confirm", "ok", "sim"),
    "claim": ("receber", "claim", "reivindicar"),
    "collect": ("coletar", "collect", "recolher"),
    "close": ("fechar", "close"),
    "search_buscar": ("buscar", "search"),
}


@dataclass(frozen=True)
class Roi:
    """Região normalizada (frações 0-1) da tela."""

    x0: float = 0.0
    y0: float = 0.0
    x1: float = 1.0
    y1: float = 1.0

    def clamp(self) -> Roi:
        return Roi(
            max(0.0, min(1.0, self.x0)),
            max(0.0, min(1.0, self.y0)),
            max(0.0, min(1.0, self.x1)),
            max(0.0, min(1.0, self.y1)),
        )


# ROIs sugeridas por tipo de UI (acelera e reduz falso positivo)
ROI_PRESETS: dict[str, Roi] = {
    "hud_bl": Roi(0.0, 0.70, 0.18, 1.0),
    "hud_br": Roi(0.75, 0.75, 1.0, 1.0),
    "hud_tl": Roi(0.0, 0.0, 0.20, 0.20),
    "search_panel": Roi(0.15, 0.35, 0.90, 0.75),
    # Ícones da lupa ficam na barra inferior (não no centro do painel)
    "search_bar": Roi(0.10, 0.84, 0.90, 0.99),
    "search_buscar": Roi(0.28, 0.50, 0.72, 0.84),
    # − / + ficam na faixa logo acima do BUSCAR
    "search_level": Roi(0.28, 0.40, 0.72, 0.62),
    "target_menu": Roi(0.20, 0.25, 0.80, 0.85),
    "march_panel": Roi(0.35, 0.55, 0.95, 0.95),
    "modal_actions": Roi(0.25, 0.55, 0.75, 0.90),
    "modal_close": Roi(0.58, 0.14, 0.86, 0.32),
}

# Glifos pequenos (X de fechar) passam por um filtro de qualidade mais brando
# e usam limiar menor — o X costuma ser cinza sobre fundo escuro.
SMALL_TEMPLATES: frozenset[str] = frozenset({"close"})
SMALL_TEMPLATE_THRESHOLD: float = 0.70

NAME_ROI: dict[str, str] = {
    "map_button": "hud_bl",
    "city_button": "hud_bl",
    "search": "hud_bl",
    "alliance_help": "hud_br",
    "more": "hud_br",
    "governor_avatar": "hud_tl",
    "search_food": "search_bar",
    "search_wood": "search_bar",
    "search_stone": "search_bar",
    "search_gold": "search_bar",
    "search_barbarian": "search_bar",
    "search_buscar": "search_buscar",
    "search_action": "search_buscar",
    "search_minus": "search_level",
    "search_plus": "search_level",
    "reunir": "target_menu",
    "attack": "target_menu",
    "gather": "target_menu",
    "march": "march_panel",
    "confirm": "modal_actions",
    "claim": "modal_actions",
    "collect": "modal_actions",
    "close": "modal_close",
}


class Locator:
    """Localiza UI por template multi-escala (+ OCR opcional). Independente de coordenadas fixas."""

    def __init__(
        self,
        matcher: TemplateMatcher,
        *,
        scales: Iterable[float] = DEFAULT_SCALES,
        use_ocr: bool = True,
    ) -> None:
        self.matcher = matcher
        self.scales = tuple(scales)
        self.use_ocr = use_ocr

    def _crop_roi(
        self, screenshot_rgb: np.ndarray, roi: Roi | None
    ) -> tuple[np.ndarray, int, int]:
        if roi is None:
            return screenshot_rgb, 0, 0
        r = roi.clamp()
        h, w = screenshot_rgb.shape[:2]
        x0, y0 = int(w * r.x0), int(h * r.y0)
        x1, y1 = int(w * r.x1), int(h * r.y1)
        if x1 <= x0 or y1 <= y0:
            return screenshot_rgb, 0, 0
        return screenshot_rgb[y0:y1, x0:x1], x0, y0

    def _match_scaled(
        self,
        haystack_bgr: np.ndarray,
        template_bgr: np.ndarray,
        name: str,
        threshold: float,
        offset_x: int,
        offset_y: int,
        scales: tuple[float, ...] | None = None,
    ) -> list[MatchResult]:
        found: list[MatchResult] = []
        th, tw = template_bgr.shape[:2]
        hh, hw = haystack_bgr.shape[:2]
        for scale in (self.scales if scales is None else scales):
            sw = max(8, int(tw * scale))
            sh = max(8, int(th * scale))
            if sh > hh or sw > hw:
                continue
            scaled = (
                template_bgr
                if scale == 1.0
                else cv2.resize(template_bgr, (sw, sh), interpolation=cv2.INTER_AREA)
            )
            result = cv2.matchTemplate(haystack_bgr, scaled, cv2.TM_CCOEFF_NORMED)
            # pega o melhor e também picos secundários
            flat = result.reshape(-1)
            if flat.size == 0:
                continue
            # top-k locais acima do limiar
            ys, xs = np.where(result >= threshold)
            if len(xs) == 0:
                _, max_val, _, max_loc = cv2.minMaxLoc(result)
                if max_val >= threshold:
                    found.append(
                        MatchResult(
                            name=name,
                            x=int(max_loc[0] + offset_x),
                            y=int(max_loc[1] + offset_y),
                            score=float(max_val),
                            width=sw,
                            height=sh,
                        )
                    )
                continue
            # agrupa por célula para NMS simples
            cells: dict[tuple[int, int], tuple[float, int, int]] = {}
            for x, y in zip(xs.tolist(), ys.tolist()):
                score = float(result[y, x])
                key = (x // max(8, sw // 2), y // max(8, sh // 2))
                prev = cells.get(key)
                if prev is None or score > prev[0]:
                    cells[key] = (score, x, y)
            for score, x, y in cells.values():
                found.append(
                    MatchResult(
                        name=name,
                        x=int(x + offset_x),
                        y=int(y + offset_y),
                        score=score,
                        width=sw,
                        height=sh,
                    )
                )
        return found

    def find_all(
        self,
        screenshot_rgb: np.ndarray,
        name: str,
        *,
        roi: Roi | None = None,
        threshold: float | None = None,
        limit: int = 8,
    ) -> list[MatchResult]:
        allow_small = name in SMALL_TEMPLATES
        if not self.matcher.is_usable(name, allow_small=allow_small):
            return []
        template_bgr = self.matcher.load(name, allow_small=allow_small)
        if template_bgr is None:
            return []
        if threshold is not None:
            thr = float(threshold)
        elif name in SMALL_TEMPLATES:
            thr = float(SMALL_TEMPLATE_THRESHOLD)
        else:
            thr = float(self.matcher.threshold)
        if roi is None and name in NAME_ROI:
            roi = ROI_PRESETS.get(NAME_ROI[name])
        crop, ox, oy = self._crop_roi(screenshot_rgb, roi)
        haystack = cv2.cvtColor(crop, cv2.COLOR_RGB2BGR)
        matches = self._match_scaled(haystack, template_bgr, name, thr, ox, oy)
        # Se a ROI falhou, tenta a tela inteira UMA vez e só na escala 1.0:
        # com 5 escalas em tela cheia cada busca custava ~2s e o ciclo ficava
        # lentíssimo em multi-instância (dois workers disputando CPU).
        if not matches and roi is not None:
            haystack_full = cv2.cvtColor(screenshot_rgb, cv2.COLOR_RGB2BGR)
            matches = self._match_scaled(
                haystack_full, template_bgr, name, thr, 0, 0, scales=(1.0,)
            )
        matches.sort(key=lambda m: m.score, reverse=True)
        return self._nms(matches, limit=limit)

    @staticmethod
    def _nms(matches: list[MatchResult], *, limit: int, iou_pad: float = 0.45) -> list[MatchResult]:
        kept: list[MatchResult] = []
        for m in matches:
            cx, cy = m.center
            conflict = False
            for k in kept:
                kx, ky = k.center
                dx = abs(cx - kx) / max(m.width, k.width, 1)
                dy = abs(cy - ky) / max(m.height, k.height, 1)
                if dx < iou_pad and dy < iou_pad:
                    conflict = True
                    break
            if not conflict:
                kept.append(m)
            if len(kept) >= limit:
                break
        return kept

    def find(
        self,
        screenshot_rgb: np.ndarray,
        name: str,
        *,
        roi: Roi | None = None,
        near: tuple[int, int] | None = None,
        threshold: float | None = None,
    ) -> MatchResult | None:
        matches = self.find_all(
            screenshot_rgb, name, roi=roi, threshold=threshold, limit=12
        )
        if not matches and self.use_ocr:
            ocr_hit = self._ocr_find(screenshot_rgb, name, roi=roi)
            if ocr_hit is not None:
                return ocr_hit
        if not matches:
            return None
        if near is None:
            return matches[0]
        nx, ny = near
        return min(
            matches,
            key=lambda m: (m.center[0] - nx) ** 2 + (m.center[1] - ny) ** 2,
        )

    def find_any(
        self,
        screenshot_rgb: np.ndarray,
        names: list[str],
        *,
        roi: Roi | None = None,
        near: tuple[int, int] | None = None,
        threshold: float | None = None,
    ) -> MatchResult | None:
        best: MatchResult | None = None
        best_dist = float("inf")
        for name in names:
            match = self.find(
                screenshot_rgb, name, roi=roi, near=near, threshold=threshold
            )
            if match is None:
                continue
            if near is None:
                if best is None or match.score > best.score:
                    best = match
            else:
                dist = (match.center[0] - near[0]) ** 2 + (match.center[1] - near[1]) ** 2
                # preferir perto do alvo; empate por score
                score_key = (dist, -match.score)
                if best is None or score_key < (best_dist, -(best.score if best else 0)):
                    best = match
                    best_dist = dist
        return best

    def _ocr_find(
        self,
        screenshot_rgb: np.ndarray,
        name: str,
        *,
        roi: Roi | None = None,
    ) -> MatchResult | None:
        labels = OCR_ALIASES.get(name)
        if not labels:
            return None
        if roi is None and name in NAME_ROI:
            roi = ROI_PRESETS.get(NAME_ROI[name])
        hit = find_button_by_text(screenshot_rgb, labels, roi=roi)
        if hit is None:
            return None
        x, y, w, h, score = hit
        return MatchResult(name=f"ocr:{name}", x=x, y=y, score=score, width=w, height=h)
