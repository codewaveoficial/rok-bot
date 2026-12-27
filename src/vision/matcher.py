from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from src.paths import ASSETS

# Em multi-instância cada worker chama matchTemplate; com 12 threads por
# chamada o CPU era disputado entre workers e com o emulador. 1 thread é mais
# previsível (e não mais lento para templates pequenos).
try:
    cv2.setNumThreads(1)
except Exception:
    pass


@dataclass(frozen=True)
class MatchResult:
    name: str
    x: int
    y: int
    score: float
    width: int
    height: int

    @property
    def center(self) -> tuple[int, int]:
        return (self.x + self.width // 2, self.y + self.height // 2)


class TemplateMatcher:
    def __init__(self, game_language: str, threshold: float) -> None:
        self.game_language = game_language
        self.threshold = threshold
        self._cache: dict[str, np.ndarray] = {}

    @property
    def asset_dir(self) -> Path:
        return ASSETS / self.game_language

    def template_path(self, name: str) -> Path:
        filename = name if name.endswith(".png") else f"{name}.png"
        return self.asset_dir / filename

    def has_template(self, name: str) -> bool:
        path = self.template_path(name)
        if not path.exists():
            return False
        # Arquivos minúsculos quase sempre são crop ruim / falso positivo
        return path.stat().st_size >= 800

    def is_usable(self, name: str, *, allow_small: bool = False) -> bool:
        """Template existe e passa filtro mínimo de qualidade."""
        image = self.load(name, allow_small=allow_small)
        if image is None:
            return False
        h, w = image.shape[:2]
        min_side = 20 if allow_small else 36
        max_side = 280 if allow_small else 220
        if min(h, w) < min_side or max(h, w) > max_side:
            return False
        min_var = 400.0 if allow_small else 1500.0
        if float(image.var()) < min_var:
            return False
        return True

    def load(self, name: str, *, allow_small: bool = False) -> np.ndarray | None:
        path = self.template_path(name)
        min_bytes = 800 if allow_small else 2500
        if not path.exists() or path.stat().st_size < min_bytes:
            return None
        key = f"{path}|{allow_small}"
        if key not in self._cache:
            image = cv2.imread(str(path), cv2.IMREAD_COLOR)
            if image is None:
                return None
            self._cache[key] = image
        return self._cache[key]

    def find(
        self,
        screenshot_rgb: np.ndarray,
        name: str,
        *,
        threshold: float | None = None,
        allow_small: bool = False,
        near: tuple[int, int] | None = None,
        search_radius: int = 220,
    ) -> MatchResult | None:
        if not self.is_usable(name, allow_small=allow_small):
            return None
        template_bgr = self.load(name, allow_small=allow_small)
        if template_bgr is None:
            return None
        haystack = cv2.cvtColor(screenshot_rgb, cv2.COLOR_RGB2BGR)
        th, tw = template_bgr.shape[:2]
        if th > haystack.shape[0] or tw > haystack.shape[1]:
            return None
        thr = self.threshold if threshold is None else threshold

        # Com `near`, busca o melhor match NA VIZINHANÇA — o máximo global
        # (outro hex/ícone igual) não pode “roubar” e descartar o botão certo.
        if near is not None:
            nx, ny = near
            pad = search_radius + max(tw, th) // 2
            x0 = max(0, nx - pad)
            y0 = max(0, ny - pad)
            x1 = min(haystack.shape[1], nx + pad)
            y1 = min(haystack.shape[0], ny + pad)
            roi = haystack[y0:y1, x0:x1]
            if roi.shape[0] < th or roi.shape[1] < tw:
                return None
            result = cv2.matchTemplate(roi, template_bgr, cv2.TM_CCOEFF_NORMED)
            _, max_val, _, max_loc = cv2.minMaxLoc(result)
            if max_val < thr:
                return None
            abs_x = int(x0 + max_loc[0])
            abs_y = int(y0 + max_loc[1])
            match = MatchResult(
                name=name,
                x=abs_x,
                y=abs_y,
                score=float(max_val),
                width=int(tw),
                height=int(th),
            )
            cx, cy = match.center
            if (cx - nx) ** 2 + (cy - ny) ** 2 > search_radius**2:
                return None
            return match

        result = cv2.matchTemplate(haystack, template_bgr, cv2.TM_CCOEFF_NORMED)
        _, max_val, _, max_loc = cv2.minMaxLoc(result)
        if max_val < thr:
            return None
        return MatchResult(
            name=name,
            x=int(max_loc[0]),
            y=int(max_loc[1]),
            score=float(max_val),
            width=int(tw),
            height=int(th),
        )

    def find_any(
        self,
        screenshot_rgb: np.ndarray,
        names: list[str],
        *,
        threshold: float | None = None,
        allow_small: bool = False,
        near: tuple[int, int] | None = None,
        search_radius: int = 220,
    ) -> MatchResult | None:
        best: MatchResult | None = None
        for name in names:
            match = self.find(
                screenshot_rgb,
                name,
                threshold=threshold,
                allow_small=allow_small,
                near=near,
                search_radius=search_radius,
            )
            if match and (best is None or match.score > best.score):
                best = match
        return best
