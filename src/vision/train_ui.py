"""Visão e layout do treino de tropas (quartéis).

Estados do menu do prédio (cidade):
  - idle (fig.1): [i] [↑ verde] [treinar espada azul]
  - training (fig.2): [i] [>> amarelo + timer] [alvo]  → pular
  - complete: botão de coletar / check verde

Painel TREINAMENTO:
  - tier bloqueado (fig.3): botão IR (sem INSTANTÂNEO laranja)
  - tier liberado (fig.4): INSTANTÂNEO + TREINAR → clicar TREINAR
  Fluxo: T5 → T4 → T3 → T2 → T1 até achar TREINAR.
"""
from __future__ import annotations

from typing import Any, Literal

import cv2
import numpy as np

from src.vision.locator import Roi
from src.vision.ocr_buttons import find_button_by_text
from src.vision.upgrade_ui import _find_blue_menu_buttons, _patch_mean_rgb

# Campos de treino (marcação na GUI)
TRAIN_BUILDINGS = ("barracks", "archery_range", "stable", "siege_workshop")

TRAIN_BUILDING_LABELS = {
    "barracks": "Quartel",
    "archery_range": "Campo de arqueiros",
    "stable": "Estábulo",
    "siege_workshop": "Oficina de cerco",
}

# Nome curto na GUI de escolha de tropa/tier
TRAIN_UNIT_LABELS = {
    "barracks": "Infantaria",
    "archery_range": "Arquearia",
    "stable": "Cavalaria",
    "siege_workshop": "Cerco",
}

# Tier padrão por campo (1–5) se o usuário ainda não escolheu
DEFAULT_TRAIN_TIERS = {
    "barracks": 1,
    "archery_range": 1,
    "stable": 1,
    "siege_workshop": 1,
}

# Fallback layout 1280x720 (como yuceltoluyag/Rise-of-Kingdoms-Bot)
TRAIN_BUTTON = (0.72, 0.86)  # TREINAR (direita, base do painel)
TRAIN_CLAIM = (0.50, 0.55)
UI_POINT_TRAIN_BUTTON = "train_button"  # legado: botão TREINAR no painel
UI_POINT_EMPTY_CLICK = "empty_click"  # lugar vazio na cidade (desmarcar prédio)

# Layout real do painel TREINAMENTO (1280x720), validado em capturas do run de
# 29/12: T1 em (630,175) e botão TREINAR em (989,590), com train_confirm ~0.96.
# Em 20:37/20:38 o Quartel abriu um painel com T1 detectado em (772,161) e
# TREINAR em (740,557), sem train_confirm — esse layout não deve ser clicado.
TRAIN_BUTTON_LAYOUT_1280 = (989, 590)
TRAIN_BUTTON_LAYOUT_RATIO = (
    TRAIN_BUTTON_LAYOUT_1280[0] / 1280.0,
    TRAIN_BUTTON_LAYOUT_1280[1] / 720.0,
)
# Tolerância para aceitar um ponto detectado sem template forte (px em 1280x720:
# ~70 px em x e ~43 px em y para tiers/botão).
TRAIN_LAYOUT_TOL_X = 0.055
TRAIN_LAYOUT_TOL_Y = 0.060
# train_confirm real: 0.96–0.99 nos campos bons; 0.84 num caso antigo (T2);
# ausente (<0.70) no painel errado de 20:37. Abaixo disso, o botão só vale se
# estiver no layout esperado.
TRAIN_CONFIRM_MIN_SCORE = 0.80

# Ícones de tier no painel (T1 … T5) — coords absolutas 1280×720 do bot de referência
TIER_POINTS_1280 = (
    (630, 175),  # T1
    (730, 175),  # T2
    (830, 175),  # T3
    (930, 175),  # T4
    (1030, 175),  # T5
)

# Templates do menu flutuante por prédio (extraídos do Rise-of-Kingdoms-Bot)
TRAIN_MENU_TEMPLATES = {
    "barracks": "train_menu_barracks",
    "archery_range": "train_menu_archery",
    "stable": "train_menu_stable",
    "siege_workshop": "train_menu_siege",
}
TRAIN_CONFIRM_TEMPLATE = "train_confirm"
TRAIN_SPEEDUP_TEMPLATE = "train_speedup"
# Templates opcionais dos ícones de tier no painel (recorte só do círculo T1…T5)
TRAIN_TIER_TEMPLATES = tuple(f"train_tier_t{i}" for i in range(1, 6))

# Ícones de tier no painel (frações — fallback se resolução ≠ 1280)
TIER_POINTS = (
    (0.545, 0.195),  # T1
    (0.605, 0.195),  # T2
    (0.665, 0.195),  # T3
    (0.725, 0.195),  # T4
    (0.785, 0.195),  # T5
)

TrainStatus = Literal["idle", "training", "complete", "unknown"]


def _is_speedup_gold(r: float, g: float, b: float) -> bool:
    """Botão dourado/âmbar de acelerar (>>) — não confunde com telhado fraco."""
    return (
        r > 175
        and g > 145
        and b < 175
        and r > b + 40
        and g > b + 25
        and r >= g - 20
        and (r + g) > 340
    )


def _is_upgrade_green(r: float, g: float, b: float) -> bool:
    """Seta verde de upgrade no meio do menu."""
    return g > 155 and g > r + 25 and g > b + 30 and b < 165 and r < 190


def _is_blueish(r: float, g: float, b: float) -> bool:
    return b > 130 and b > r + 25 and b > g + 5


def _blue_menu_pair(
    shot: np.ndarray,
    *,
    near: tuple[int, int] | None = None,
    search_radius: int = 150,
) -> tuple[tuple[int, int, int, int], tuple[tuple[int, int, int, int]]] | None:
    """Par de botões azuis do menu radial na mesma linha (info … treinar/alvo)."""
    blues = _find_blue_menu_buttons(shot)
    if near is not None:
        nx, ny = near
        blues = [
            b
            for b in blues
            if (b[0] - nx) ** 2 + (b[1] - ny) ** 2 <= search_radius**2
        ]
    if len(blues) < 2:
        return None

    valid: list[tuple[int, int, int, int]] = []
    for cx, cy, bw, bh in blues:
        pr, pg, pb = _patch_mean_rgb(shot, cx, cy, rad=10)
        if _is_blueish(pr, pg, pb):
            valid.append((cx, cy, bw, bh))
    if len(valid) < 2:
        return None

    best: tuple[tuple[int, int, int, int], tuple[int, int, int, int]] | None = None
    best_gap = 10**9
    for i, left in enumerate(valid):
        for right in valid[i + 1 :]:
            if left[0] > right[0]:
                left, right = right, left
            if abs(left[1] - right[1]) > 40:
                continue
            gap = right[0] - left[0]
            # Distância típica info ↔ treinar/alvo (seta/acelerar no meio)
            if gap < 55 or gap > 170:
                continue
            if gap < best_gap:
                best_gap = gap
                best = (left, right)
    return best


def _mid_button_color(
    shot: np.ndarray,
    left: tuple[int, int, int, int],
    right: tuple[int, int, int, int],
) -> tuple[str, tuple[int, int]]:
    """Classifica o botão do meio: 'green' | 'gold' | 'none' + ponto."""
    lx, ly, lw, _lh = left
    rx, ry, rw, _rh = right
    mid_y = int(round((ly + ry) / 2.0))
    x0 = lx + max(16, lw // 2 + 2)
    x1 = rx - max(16, rw // 2 + 2)
    if x1 <= x0:
        return "none", ((lx + rx) // 2, mid_y)

    best_green = -1.0
    best_gold = -1.0
    green_pt = gold_pt = ((lx + rx) // 2, mid_y)
    for x in range(x0, x1 + 1, 3):
        for y in (mid_y - 6, mid_y, mid_y + 6):
            r, g, b = _patch_mean_rgb(shot, x, y, rad=10)
            if _is_upgrade_green(r, g, b):
                score = (g - r) + (g - b)
                if score > best_green:
                    best_green = score
                    green_pt = (x, y)
            if _is_speedup_gold(r, g, b):
                score = (r - b) + (g - b) * 0.5
                if score > best_gold:
                    best_gold = score
                    gold_pt = (x, y)

    # Preferência: verde claro = ocioso; ouro forte = treinando
    if best_green >= 50 and best_green >= best_gold - 10:
        return "green", green_pt
    if best_gold >= 55:
        return "gold", gold_pt
    if best_green >= 35:
        return "green", green_pt
    return "none", ((lx + rx) // 2, mid_y)


def _has_timer_above(shot: np.ndarray, cx: int, cy: int) -> bool:
    """Barra/timer azul logo acima do botão de acelerar."""
    h, w = shot.shape[:2]
    for dy in range(18, 70, 4):
        y = cy - dy
        if y < 8:
            break
        blue_px = 0
        for x in range(max(0, cx - 55), min(w, cx + 55), 2):
            r, g, b = _patch_mean_rgb(shot, x, y, rad=2)
            if b > 135 and b > r + 35 and b > g + 10 and r < 150:
                blue_px += 1
        if blue_px >= 12:
            return True
    return False


def _match_template_multiscale(
    shot: np.ndarray,
    matcher,
    name: str,
    *,
    near: tuple[int, int] | None,
    search_radius: int,
    threshold: float = 0.68,
    scales: tuple[float, ...] = (0.70, 0.80, 0.90, 1.00, 1.10, 1.20),
) -> tuple[int, int, float] | None:
    """Template match em varias escalas. Retorna (cx, cy, score) ou None."""
    if matcher is None or not matcher.has_template(name):
        return None
    tpl = matcher.load(name, allow_small=True)
    if tpl is None:
        return None
    h, w = shot.shape[:2]
    hay = cv2.cvtColor(shot, cv2.COLOR_RGB2BGR)
    best: tuple[int, int, float] | None = None
    for scale in scales:
        tw = max(16, int(tpl.shape[1] * scale))
        th = max(16, int(tpl.shape[0] * scale))
        if th >= h or tw >= w:
            continue
        scaled = cv2.resize(tpl, (tw, th), interpolation=cv2.INTER_AREA)
        result = cv2.matchTemplate(hay, scaled, cv2.TM_CCOEFF_NORMED)
        _, max_val, _, max_loc = cv2.minMaxLoc(result)
        if max_val < threshold:
            continue
        cx = int(max_loc[0] + tw // 2)
        cy = int(max_loc[1] + th // 2)
        if _is_bottom_hud_zone(cy, h) or is_missions_hud_zone(cx, cy, w, h):
            continue
        if near is not None:
            if (cx - near[0]) ** 2 + (cy - near[1]) ** 2 > search_radius**2:
                continue
        if best is None or max_val > best[2]:
            best = (cx, cy, float(max_val))
    return best


def _is_menu_hex_size(bw: int, bh: int, area: int | None = None) -> bool:
    """Tamanho tipico dos hex flutuantes do menu (nao grama/telhado)."""
    if bw < 28 or bh < 28 or bw > 100 or bh > 100:
        return False
    aspect = bw / max(1, bh)
    if aspect < 0.55 or aspect > 1.8:
        return False
    if area is not None and (area < 400 or area > 7000):
        return False
    return True


def _has_idle_upgrade_in_menu(
    blues: list[tuple[int, int, int, int]],
    greens: list[tuple[int, int, int, int]],
    *,
    near: tuple[int, int],
    search_radius: int,
) -> bool:
    """True se o meio do trio e a seta VERDE de upgrade (campo ocioso)."""
    nx, ny = near
    menu_greens = [
        g
        for g in greens
        if _is_menu_hex_size(g[2], g[3])
        and (g[0] - nx) ** 2 + (g[1] - ny) ** 2 <= search_radius**2
    ]
    for gx, gy, _gw, _gh in menu_greens:
        left = any(
            bx < gx and abs(by - gy) < 55 and _is_menu_hex_size(bw, bh)
            for bx, by, bw, bh in blues
        )
        right = any(
            bx > gx and abs(by - gy) < 55 and _is_menu_hex_size(bw, bh)
            for bx, by, bw, bh in blues
        )
        if left and right:
            return True
        if left or right:
            return True
    return False


def find_radial_speedup_button(
    shot: np.ndarray,
    *,
    near: tuple[int, int] | None = None,
    search_radius: int = 180,
    matcher=None,
) -> tuple[int, int] | None:
    """Hex >> no MEIO do menu apos clicar o predio (ja treinando).

    Idle = [i][upgrade VERDE][treino]  → None
    Busy = [i][>> DOURADO][espadas]   → ponto do >>
    """
    if near is None:
        return None
    h, w = shot.shape[:2]
    nx, ny = near

    blues, greens = _find_hex_action_buttons(
        shot, near=near, search_radius=search_radius
    )
    # Menu ocioso com upgrade verde → nao e speedup
    if _has_idle_upgrade_in_menu(
        blues, greens, near=near, search_radius=search_radius
    ):
        return None

    # 1) Hex creme com miolo laranja (o >> real) ENTRE dois azuis
    x0 = max(int(w * 0.08), nx - search_radius)
    x1 = min(int(w * 0.95), nx + search_radius)
    y0 = max(int(h * 0.08), ny - search_radius)
    y1 = min(int(h * 0.80), ny + search_radius)
    if x1 > x0 and y1 > y0:
        region = shot[y0:y1, x0:x1]
        r = region[:, :, 0].astype(np.int16)
        g = region[:, :, 1].astype(np.int16)
        b = region[:, :, 2].astype(np.int16)
        cream = (
            (r > 200)
            & (g > 190)
            & (b > 160)
            & (np.abs(r - g) < 40)
            & ((r - b) < 60)
        )
        mask = cream.astype(np.uint8) * 255
        mask = cv2.morphologyEx(
            mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8), iterations=2
        )
        n, _lab, stats, cents = cv2.connectedComponentsWithStats(mask, connectivity=8)
        best: tuple[int, int] | None = None
        best_score = 10**9
        for i in range(1, n):
            area = int(stats[i, cv2.CC_STAT_AREA])
            bw = int(stats[i, cv2.CC_STAT_WIDTH])
            bh = int(stats[i, cv2.CC_STAT_HEIGHT])
            if not _is_menu_hex_size(bw, bh, area):
                continue
            cx = int(cents[i, 0]) + x0
            cy = int(cents[i, 1]) + y0
            if _is_bottom_hud_zone(cy, h) or is_missions_hud_zone(cx, cy, w, h):
                continue
            dist2 = (cx - nx) ** 2 + (cy - ny) ** 2
            if dist2 > search_radius**2:
                continue
            lefts = [
                bl
                for bl in blues
                if bl[0] < cx and abs(bl[1] - cy) < 55 and _is_menu_hex_size(bl[2], bl[3])
            ]
            rights = [
                bl
                for bl in blues
                if bl[0] > cx and abs(bl[1] - cy) < 55 and _is_menu_hex_size(bl[2], bl[3])
            ]
            if not lefts or not rights:
                continue
            rad = max(8, min(bw, bh) // 3)
            patch = shot[
                max(0, cy - rad) : min(h, cy + rad),
                max(0, cx - rad) : min(w, cx + rad),
            ]
            if patch.size == 0:
                continue
            pr = patch[:, :, 0].astype(np.int16)
            pg = patch[:, :, 1].astype(np.int16)
            pb = patch[:, :, 2].astype(np.int16)
            orange = (
                (pr > 185)
                & (pg > 115)
                & (pb < 130)
                & (pr > pb + 50)
                & (pg > pb + 15)
            )
            if float(orange.mean()) < 0.18:
                continue
            score = dist2 * 0.02
            if score < best_score:
                best_score = score
                best = (cx, cy)
        if best is not None:
            return best

    # 2) Template so com score alto + miolo laranja (sem upgrade verde)
    hit = _match_template_multiscale(
        shot,
        matcher,
        TRAIN_SPEEDUP_TEMPLATE,
        near=near,
        search_radius=search_radius,
        threshold=0.82,
        scales=(0.85, 0.95, 1.00, 1.10, 1.15),
    )
    if hit is not None:
        cx, cy, _score = hit
        rad = 18
        patch = shot[
            max(0, cy - rad) : min(h, cy + rad),
            max(0, cx - rad) : min(w, cx + rad),
        ]
        if patch.size:
            pr = patch[:, :, 0].astype(np.int16)
            pg = patch[:, :, 1].astype(np.int16)
            pb = patch[:, :, 2].astype(np.int16)
            orange = (
                (pr > 185)
                & (pg > 120)
                & (pb < 130)
                & (pr > pb + 50)
                & (pg > pb + 20)
            )
            if float(orange.mean()) >= 0.12:
                return (cx, cy)
    return None


def building_menu_shows_speedup(
    shot: np.ndarray,
    *,
    near: tuple[int, int] | None = None,
    search_radius: int = 220,
    matcher=None,
) -> bool:
    """True se, apos clicar o predio, o menu radial mostra >> (ja treinando)."""
    return (
        find_radial_speedup_button(
            shot, near=near, search_radius=search_radius, matcher=matcher
        )
        is not None
    )


def is_missions_hud_zone(x: int, y: int, w: int, h: int) -> bool:
    """Faixa de missões / quest à esquerda — nunca clicar como campo de treino."""
    return x < int(w * 0.14) or (
        x < int(w * 0.20) and y > int(h * 0.25) and y < int(h * 0.75)
    )


def _is_bottom_hud_zone(y: int, h: int) -> bool:
    """Barra Itens/Aliança/Comandante — nunca clicar aqui como 'treino'.

    0.78 era agressivo demais: prédios baixos (cerco) abrem o hex ~y=575
    (0.80·h), que ainda está acima da barra de Aliança (~0.88+).
    """
    return y >= int(h * 0.88)


def _blue_icon_kind(
    shot: np.ndarray,
    cx: int,
    cy: int,
    bw: int,
    bh: int,
) -> Literal["info", "train", "unknown"]:
    """Distingue hex azul: 'i' (info) vs espada (treino) pelo desenho interno."""
    h, w = shot.shape[:2]
    rad = max(10, min(bw, bh) // 3)
    y0, y1 = max(0, cy - rad), min(h, cy + rad)
    x0, x1 = max(0, cx - rad), min(w, cx + rad)
    patch = shot[y0:y1, x0:x1]
    if patch.size == 0:
        return "unknown"
    r = patch[:, :, 0].astype(np.int16)
    g = patch[:, :, 1].astype(np.int16)
    b = patch[:, :, 2].astype(np.int16)
    lum = (r + g + b) / 3.0
    # Só a tinta escura do ícone (não o círculo azul claro)
    ink = lum < 100
    ys, xs = np.where(ink)
    if len(xs) < 20:
        return "unknown"
    ink_w = int(xs.max() - xs.min()) + 1
    ink_h = int(ys.max() - ys.min()) + 1
    ink_ratio = float(ink.mean())
    # "i": traço estreito; espada: mancha mais larga e alta
    if ink_w <= 16 and ink_h >= ink_w * 1.4:
        return "info"
    if ink_w >= 28 and ink_h >= 18:
        return "train"
    if ink_ratio >= 0.16 and ink_w >= 24:
        return "train"
    if ink_ratio < 0.12 and ink_w < 22:
        return "info"
    return "unknown"


def _pick_train_right_of_green(
    blues: list[tuple[int, int, int, int]],
    greens: list[tuple[int, int, int, int]],
) -> tuple[int, int] | None:
    """No trio [i][↑][treino], o treino é o azul imediatamente à direita do verde."""
    best: tuple[int, int] | None = None
    best_score = 10**9
    for gx, gy, _gw, _gh in greens:
        for bx, by, _bw, _bh in blues:
            if bx <= gx:
                continue
            if abs(by - gy) > 55:
                continue
            gap = bx - gx
            if gap < 30 or gap > 260:
                continue
            score = abs(by - gy) * 2 + gap
            if score < best_score:
                best_score = score
                best = (bx, by)
    return best


def _reject_info_left_of_green(
    blues: list[tuple[int, int, int, int]],
    greens: list[tuple[int, int, int, int]],
) -> list[tuple[int, int, int, int]]:
    """Remove azuis que são o 'i' (logo à esquerda do upgrade verde)."""
    kept: list[tuple[int, int, int, int]] = []
    for bx, by, bw, bh in blues:
        is_info = False
        for gx, gy, _gw, _gh in greens:
            if bx >= gx:
                continue
            if abs(by - gy) > 55:
                continue
            gap = gx - bx
            if 30 <= gap <= 260:
                is_info = True
                break
        if not is_info:
            kept.append((bx, by, bw, bh))
    return kept


def _find_hex_action_buttons(
    shot: np.ndarray,
    *,
    near: tuple[int, int] | None = None,
    search_radius: int = 200,
) -> tuple[list[tuple[int, int, int, int]], list[tuple[int, int, int, int]]]:
    """Hexágonos flutuantes do menu do prédio (azul e verde). Exclui HUD inferior."""
    h, w = shot.shape[:2]
    # Só meio da tela — acima da barra Aliança/Itens
    x0, y0 = int(w * 0.10), int(h * 0.18)
    x1, y1 = int(w * 0.92), int(h * 0.76)
    region = shot[y0:y1, x0:x1]
    if region.size == 0:
        return [], []
    r = region[:, :, 0].astype(np.int16)
    g = region[:, :, 1].astype(np.int16)
    b = region[:, :, 2].astype(np.int16)
    blue = (b > 145) & (b > r + 28) & (b > g + 12) & (g > 70) & (r < 170)
    green = (g > 145) & (g > r + 22) & (g > b + 22) & (b < 165) & (r < 195)
    blue_m = cv2.morphologyEx(blue.astype(np.uint8) * 255, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    green_m = cv2.morphologyEx(green.astype(np.uint8) * 255, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))

    def _blobs(mask: np.ndarray) -> list[tuple[int, int, int, int]]:
        n, _l, stats, cents = cv2.connectedComponentsWithStats(mask, connectivity=8)
        blobs: list[tuple[int, int, int, int]] = []
        for i in range(1, n):
            area = int(stats[i, cv2.CC_STAT_AREA])
            bw = int(stats[i, cv2.CC_STAT_WIDTH])
            bh = int(stats[i, cv2.CC_STAT_HEIGHT])
            # Hexágonos do menu são maiores que ícones do HUD
            if area < 500 or area > 18000:
                continue
            if bw < 30 or bh < 30 or bw > 140 or bh > 140:
                continue
            aspect = bw / max(1, bh)
            if aspect < 0.55 or aspect > 1.75:
                continue
            cx = int(cents[i, 0]) + x0
            cy = int(cents[i, 1]) + y0
            if _is_bottom_hud_zone(cy, h):
                continue
            if near is not None:
                nx, ny = near
                if (cx - nx) ** 2 + (cy - ny) ** 2 > search_radius**2:
                    continue
            blobs.append((cx, cy, bw, bh))
        return blobs

    return _blobs(blue_m), _blobs(green_m)


def find_floating_train_menu_button(
    shot: np.ndarray,
    *,
    near: tuple[int, int] | None = None,
    search_radius: int = 200,
) -> tuple[int, int] | None:
    """Botão flutuante de treino (direita do trio [i] [↑] [treino]) perto do prédio.

    Nunca retorna o 'i' (info) nem pontos na barra inferior (Aliança/Itens).
    """
    h, w = shot.shape[:2]
    # O treino fica à direita do trio — precisa de raio maior que o 'i'
    radii = [search_radius, 280, 360, 480]
    if near is None:
        radii = [10**9]

    for radius in radii:
        blues, greens = _find_hex_action_buttons(
            shot, near=near, search_radius=radius
        )
        if not blues and near is not None:
            continue
        if not blues:
            blues, greens = _find_hex_action_buttons(
                shot, near=None, search_radius=10**9
            )

        # 1) Regra geométrica forte: azul à direita do upgrade verde
        picked = _pick_train_right_of_green(blues, greens)
        if picked is not None and not _is_bottom_hud_zone(picked[1], h):
            return picked

        # 2) Descarta azuis que são o 'i' (à esquerda do verde)
        candidates = _reject_info_left_of_green(blues, greens)
        # 3) Classifica ícone (espada vs i)
        scored: list[tuple[float, int, int]] = []
        for bx, by, bw, bh in candidates:
            if _is_bottom_hud_zone(by, h):
                continue
            kind = _blue_icon_kind(shot, bx, by, bw, bh)
            if kind == "info":
                continue
            dist = 0.0
            if near is not None:
                dist = ((bx - near[0]) ** 2 + (by - near[1]) ** 2) ** 0.5
            # Preferir à direita do prédio + ícone "train"
            side_bonus = 0.0
            if near is not None and bx >= near[0] - 10:
                side_bonus = -40.0
            kind_bonus = -80.0 if kind == "train" else 0.0
            # Entre os restantes, o mais à direita costuma ser treino
            score = dist + side_bonus + kind_bonus - bx * 0.05
            scored.append((score, bx, by))

        if scored:
            scored.sort(key=lambda t: t[0])
            # Dos 3 melhores, pega o mais à direita (nunca o info)
            top = scored[: min(3, len(scored))]
            return max(top, key=lambda t: t[1])[1:]

    return None


# Compat: nome antigo — NÃO usar rodapé (Aliança)
def find_bottom_train_action_button(shot: np.ndarray) -> tuple[int, int] | None:
    return find_floating_train_menu_button(shot, near=None, search_radius=10**9)


def find_radial_train_button(
    shot: np.ndarray,
    *,
    near: tuple[int, int] | None = None,
    search_radius: int = 180,
) -> tuple[int, int] | None:
    """Ícone de treino flutuante perto do prédio (nunca a barra Aliança nem o 'i')."""
    # 1) Trio flutuante [i][↑][treino] perto do prédio
    pt = find_floating_train_menu_button(
        shot, near=near, search_radius=max(search_radius, 280)
    )
    if pt is not None:
        return pt
    # 2) Par azul clássico (info … treino) perto do prédio — sempre o da DIREITA
    pair = _blue_menu_pair(
        shot, near=near, search_radius=max(search_radius, 280)
    )
    if pair is not None:
        _left, right = pair
        h = shot.shape[0]
        if not _is_bottom_hud_zone(right[1], h):
            kind = _blue_icon_kind(shot, right[0], right[1], right[2], right[3])
            if kind != "info":
                return (right[0], right[1])
    return None


def training_status(
    shot: np.ndarray,
    *,
    near: tuple[int, int] | None = None,
) -> TrainStatus:
    """Compat: status pelo painel aberto (preferir panel_primary_action)."""
    action = panel_primary_action(shot)
    if action == "acelerar":
        return "training"
    if action == "treinar":
        return "idle"
    if action == "ir":
        return "idle"
    # Sem painel: não classifica menu radial (evita falso positivo)
    _ = near
    return "unknown"


def _panel_mid_signals(shot: np.ndarray) -> tuple[float, float]:
    """Retorna (green_slider_ratio, blue_progress_ratio) na área central do painel.

    Verde = slider de quantidade (ocioso).
    Azul = barra 'Em treinamento' (ocupado) — ROI mais alta, sem a faixa dos botões.
    """
    h, w = shot.shape[:2]
    # Slider verde fica ~meio do painel
    gy0, gy1 = int(h * 0.48), int(h * 0.68)
    gx0, gx1 = int(w * 0.38), int(w * 0.88)
    green_region = shot[gy0:gy1, gx0:gx1]
    # Barra de progresso azul fica acima dos botões, sem incluir TREINAR
    by0, by1 = int(h * 0.40), int(h * 0.62)
    bx0, bx1 = int(w * 0.40), int(w * 0.85)
    blue_region = shot[by0:by1, bx0:bx1]

    green = 0.0
    if green_region.size:
        r = green_region[:, :, 0].astype(np.int16)
        g = green_region[:, :, 1].astype(np.int16)
        b = green_region[:, :, 2].astype(np.int16)
        green = float(((g > 145) & (g > r + 20) & (g > b + 20) & (b < 160)).mean())

    blue = 0.0
    if blue_region.size:
        r = blue_region[:, :, 0].astype(np.int16)
        g = blue_region[:, :, 1].astype(np.int16)
        b = blue_region[:, :, 2].astype(np.int16)
        # Barra de progresso: azul saturado em faixa horizontal (não cromas genéricos)
        blue = float(((b > 150) & (b > r + 40) & (b > g + 15) & (r < 130) & (g < 160)).mean())
    return green, blue


def _has_quantity_green_slider(shot: np.ndarray) -> bool:
    """Slider verde de quantidade no painel ocioso (prova forte de TREINAR)."""
    h, w = shot.shape[:2]
    y0, y1 = int(h * 0.48), int(h * 0.70)
    x0, x1 = int(w * 0.35), int(w * 0.90)
    region = shot[y0:y1, x0:x1]
    if region.size == 0:
        return False
    r = region[:, :, 0].astype(np.int16)
    g = region[:, :, 1].astype(np.int16)
    b = region[:, :, 2].astype(np.int16)
    green = (g > 140) & (g > r + 18) & (g > b + 18) & (b < 165) & (r < 200)
    mask = green.astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((9, 5), np.uint8), iterations=2)
    n, _lab, stats, _c = cv2.connectedComponentsWithStats(mask, connectivity=8)
    for i in range(1, n):
        area = int(stats[i, cv2.CC_STAT_AREA])
        bw = int(stats[i, cv2.CC_STAT_WIDTH])
        bh = int(stats[i, cv2.CC_STAT_HEIGHT])
        # Slider é longo e baixo
        if area > 400 and bw > 80 and bh > 8 and bw > bh * 3:
            return True
    return False


def panel_primary_action(shot: np.ndarray) -> Literal["treinar", "acelerar", "ir", "unknown"]:
    """No painel aberto: botão principal é TREINAR, ACELERAR ou IR.

    Ocioso: slider verde de quantidade + INSTANTÂNEO + TREINAR.
    Treinando: barra 'Em treinamento' + ACELERAR (sem slider verde).
    """
    # OCR: TREINAR tem prioridade sobre falsos positivos de acelerar
    ocr_train = find_button_by_text(
        shot, ("treinar", "train"), roi=Roi(0.40, 0.70, 0.95, 0.97)
    )
    if ocr_train is not None:
        return "treinar"

    ocr_acel = find_button_by_text(
        shot, ("acelerar", "accelerate", "speed up", "speedup"), roi=Roi(0.40, 0.70, 0.95, 0.97)
    )
    ocr_busy = find_button_by_text(
        shot,
        ("em treinamento", "treinando", "in training"),
        roi=Roi(0.35, 0.35, 0.92, 0.70),
    )

    has_slider = _has_quantity_green_slider(shot)
    green, blue = _panel_mid_signals(shot)
    has_instant = _has_instant_orange(shot)
    right_btn = find_panel_primary_button(shot)

    # Slider verde OU INSTANTÂNEO = painel ocioso → TREINAR (nunca ACELERAR)
    if has_slider or green > 0.035:
        return "treinar"
    if has_instant and right_btn is not None:
        return "treinar"
    if has_instant:
        return "treinar"

    # Sem slider: OCR / barra azul de progresso → ACELERAR
    if ocr_acel is not None or ocr_busy is not None:
        return "acelerar"
    if blue > 0.10 and green < 0.02 and right_btn is not None and not has_instant:
        return "acelerar"
    if blue > 0.16 and green < 0.025 and not has_instant:
        return "acelerar"

    # IR: botão azul central sem INSTANTÂNEO e sem slider
    if find_go_button(shot) is not None and not has_instant and not has_slider:
        return "ir"

    if right_btn is not None and not has_instant and green < 0.02:
        # Botão azul sem sinais de ocioso — pode ser ACELERAR
        if blue > 0.08:
            return "acelerar"

    return "unknown"


def find_panel_primary_button(shot: np.ndarray) -> tuple[int, int] | None:
    """Centro do botão azul da direita (TREINAR ou ACELERAR)."""
    buttons = _find_wide_blue_buttons(shot, roi=Roi(0.45, 0.72, 0.95, 0.97))
    if not buttons:
        buttons = _find_wide_blue_buttons(shot, roi=Roi(0.40, 0.70, 0.95, 0.97))
    if not buttons:
        return None
    rightmost = max(buttons, key=lambda p: p[0])
    return (rightmost[0], rightmost[1])


def looks_like_train_panel(shot: np.ndarray) -> bool:
    """Painel TREINAMENTO DE … aberto (não confundir com banner do prédio).

    NÃO usar palavras como 'arqueiro'/'cavalaria' sozinhas — o banner do
    prédio selecionado na cidade dispara falso positivo.
    """
    title = find_button_by_text(
        shot,
        ("treinamento", "training"),
        roi=Roi(0.20, 0.02, 0.88, 0.22),
    )
    if title is not None:
        return True
    has_btn = find_panel_primary_button(shot) is not None
    if not has_btn:
        return False
    green, blue = _panel_mid_signals(shot)
    has_slider = _has_quantity_green_slider(shot)
    # Ocioso: slider verde de quantidade (sinal forte)
    if has_slider or green > 0.035:
        return True
    # Treinando: barra azul "Em treinamento" no meio do painel
    if blue > 0.10 and green < 0.02:
        return True
    # Fallback forte: INSTANTÂNEO + algum sinal no meio do painel.
    # Sem isso, popups de evento ("ESPECIAIS DA FORJA") — que têm botão
    # laranja/azul mas nenhum slider/barra — eram confundidos com treino.
    if _has_instant_orange(shot) and (green > 0.02 or blue > 0.05):
        return True
    return False


def _find_wide_blue_buttons(
    shot: np.ndarray, *, roi: Roi
) -> list[tuple[int, int, int, int]]:
    """Botões azuis largos (TREINAR / IR). Retorna (cx, cy, w, h)."""
    h, w = shot.shape[:2]
    x0, y0 = int(w * roi.x0), int(h * roi.y0)
    x1, y1 = int(w * roi.x1), int(h * roi.y1)
    region = shot[y0:y1, x0:x1]
    if region.size == 0:
        return []
    r = region[:, :, 0].astype(np.int16)
    g = region[:, :, 1].astype(np.int16)
    b = region[:, :, 2].astype(np.int16)
    blue = (b > 135) & (b > r + 25) & (b > g + 5) & (g > 90) & (r < 170)
    mask = blue.astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((7, 5), np.uint8), iterations=2)
    n, _lab, stats, cents = cv2.connectedComponentsWithStats(mask, connectivity=8)
    out: list[tuple[int, int, int, int]] = []
    for i in range(1, n):
        area = int(stats[i, cv2.CC_STAT_AREA])
        bw = int(stats[i, cv2.CC_STAT_WIDTH])
        bh = int(stats[i, cv2.CC_STAT_HEIGHT])
        if area < 800 or bw < 70 or bh < 22:
            continue
        if bh > bw * 0.75:
            continue
        if bw > int(0.55 * w):
            continue
        cx = int(cents[i, 0]) + x0
        cy = int(cents[i, 1]) + y0
        out.append((cx, cy, bw, bh))
    out.sort(key=lambda p: (-p[2] * p[3], p[0]))
    return out


def _has_instant_orange(shot: np.ndarray) -> bool:
    """Botão laranja/amarelo INSTANTÂNEO ao lado de TREINAR."""
    h, w = shot.shape[:2]
    y0, y1 = int(h * 0.72), int(h * 0.95)
    x0, x1 = int(w * 0.15), int(w * 0.58)
    region = shot[y0:y1, x0:x1]
    if region.size == 0:
        return False
    r = region[:, :, 0].astype(np.int16)
    g = region[:, :, 1].astype(np.int16)
    b = region[:, :, 2].astype(np.int16)
    # Laranja clássico OU amarelo dourado (INSTANTÂNEO com gema)
    orange = (r > 170) & (g > 70) & (g < 175) & (b < 100) & (r > g + 25) & (r > b + 70)
    yellow = (r > 180) & (g > 140) & (b < 110) & (r > b + 60) & (g > b + 40)
    mask = ((orange | yellow).astype(np.uint8)) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    n, _lab, stats, _c = cv2.connectedComponentsWithStats(mask, connectivity=8)
    for i in range(1, n):
        area = int(stats[i, cv2.CC_STAT_AREA])
        bw = int(stats[i, cv2.CC_STAT_WIDTH])
        bh = int(stats[i, cv2.CC_STAT_HEIGHT])
        if area > 500 and bw > 45 and bh > 16:
            return True
    ocr = find_button_by_text(
        shot, ("instantaneo", "instantâneo", "instant"), roi=Roi(0.15, 0.70, 0.58, 0.96)
    )
    return ocr is not None


def marked_train_button_point(
    instance_cfg: dict,
    *,
    width: int,
    height: int,
) -> tuple[int, int] | None:
    """Ponto marcado na GUI para o botão TREINAR (legado; frações → pixels)."""
    return _marked_ui_point(instance_cfg, UI_POINT_TRAIN_BUTTON, width=width, height=height)


def marked_empty_click_point(
    instance_cfg: dict,
    *,
    width: int,
    height: int,
) -> tuple[int, int] | None:
    """Ponto marcado na cidade: grama vazia para desmarcar o prédio."""
    return _marked_ui_point(instance_cfg, UI_POINT_EMPTY_CLICK, width=width, height=height)


def _marked_ui_point(
    instance_cfg: dict,
    key: str,
    *,
    width: int,
    height: int,
) -> tuple[int, int] | None:
    ui = instance_cfg.get("ui_points") or {}
    pt = ui.get(key)
    if not isinstance(pt, (list, tuple)) or len(pt) < 2:
        return None
    try:
        nx, ny = float(pt[0]), float(pt[1])
    except (TypeError, ValueError):
        return None
    if not (0.0 <= nx <= 1.0 and 0.0 <= ny <= 1.0):
        return None
    return (int(round(nx * width)), int(round(ny * height)))


def resolve_treinar_click(
    shot: np.ndarray,
    instance_cfg: dict | None = None,
) -> tuple[int, int] | None:
    """Onde clicar em TREINAR no painel: OCR > botão azul detectado > marcação > layout."""
    if not looks_like_train_panel(shot):
        return None
    h, w = shot.shape[:2]

    # 1) OCR do texto TREINAR (mais preciso)
    ocr = find_button_by_text(
        shot, ("treinar", "train"), roi=Roi(0.40, 0.70, 0.95, 0.97)
    )
    if ocr is not None:
        x, y, bw, bh, _ = ocr
        return (x + bw // 2, y + bh // 2)

    # 2) Botão azul largo à direita (ao lado do INSTANTÂNEO)
    detected = find_panel_primary_button(shot)
    if detected is not None:
        return detected

    # 3) Ponto marcado na GUI
    if instance_cfg:
        marked = marked_train_button_point(instance_cfg, width=w, height=h)
        if marked is not None:
            return marked

    return (int(w * TRAIN_BUTTON[0]), int(h * TRAIN_BUTTON[1]))


def _train_tier_layout_ok(
    slots: list[tuple[int, int]],
    source: str,
    *,
    width: int,
    height: int,
) -> tuple[bool, str]:
    """Compara os 5 slots T1…T5 com o layout 1280×720 (ou template/calibração)."""
    expected = layout_tier_points(width, height)
    if len(slots) < 5 or len(expected) < 5:
        return False, "slots de tier incompletos"
    if source in ("calibrado", "template"):
        return True, f"tiers {source} (T1 em {slots[0]})"
    tol_x = max(24, int(round(width * TRAIN_LAYOUT_TOL_X)))
    tol_y = max(18, int(round(height * TRAIN_LAYOUT_TOL_Y)))
    for idx, ((sx, sy), (ex, ey)) in enumerate(
        zip(slots[:5], expected[:5]), start=1
    ):
        if abs(sx - ex) > tol_x or abs(sy - ey) > tol_y:
            return (
                False,
                f"T{idx} em ({sx},{sy}) fora do layout esperado ({ex},{ey}) "
                f"[{source}; tolerância {tol_x}x{tol_y}px]",
            )
    return True, f"tiers {source} no layout (T1 em {slots[0]})"


def validate_train_tier_layout(
    shot: np.ndarray,
    *,
    matcher=None,
    cfg: dict | None = None,
) -> tuple[bool, str]:
    """Confere se os ícones T1…T5 estão no layout/template esperado do painel.

    Origem ``layout``/``calibrado``/``template`` é confiável por definição; a
    detecção por círculos (``detectado``) pode escapar do painel (20:37:
    T1 em (772,161) contra (630,175)) e é conferida slot a slot.
    """
    h, w = shot.shape[:2]
    slots, source = resolve_tier_slots(shot, matcher=matcher, cfg=cfg)
    return _train_tier_layout_ok(slots, source, width=w, height=h)


def validate_train_button(
    shot: np.ndarray,
    btn: tuple[int, int] | None,
    *,
    template_score: float | None = None,
) -> tuple[bool, str]:
    """Valida o botão TREINAR: template forte OU centro no layout esperado.

    Sem ``train_confirm`` forte (>= 0.80), o candidato precisa cair perto de
    (989,590) em 1280×720; em 20:37 o candidato era (740,557), fora do layout.
    """
    if btn is None:
        return False, "botão TREINAR não localizado"
    h, w = shot.shape[:2]
    if template_score is not None and float(template_score) >= TRAIN_CONFIRM_MIN_SCORE:
        return True, (
            f"train_confirm {float(template_score):.2f} em ({btn[0]},{btn[1]})"
        )
    ex = int(round(w * TRAIN_BUTTON_LAYOUT_RATIO[0]))
    ey = int(round(h * TRAIN_BUTTON_LAYOUT_RATIO[1]))
    tol_x = max(32, int(round(w * TRAIN_LAYOUT_TOL_X)))
    tol_y = max(24, int(round(h * TRAIN_LAYOUT_TOL_Y)))
    if abs(btn[0] - ex) <= tol_x and abs(btn[1] - ey) <= tol_y:
        return True, f"layout ({btn[0]},{btn[1]}) ~ ({ex},{ey})"
    score_txt = (
        f"train_confirm={float(template_score):.2f}"
        if template_score is not None
        else "sem train_confirm forte"
    )
    return (
        False,
        f"TREINAR em ({btn[0]},{btn[1]}) fora do layout esperado ({ex},{ey}) "
        f"±{tol_x}x{tol_y}px e {score_txt}",
    )


def find_train_confirm_button(shot: np.ndarray) -> tuple[int, int] | None:
    """Botão TREINAR no painel — só se o estado for ocioso (não ACELERAR)."""
    if panel_primary_action(shot) != "treinar":
        ocr = find_button_by_text(
            shot, ("treinar", "train"), roi=Roi(0.40, 0.70, 0.92, 0.96)
        )
        if ocr is None:
            return None
        x, y, bw, bh, _ = ocr
        return (x + bw // 2, y + bh // 2)
    return find_panel_primary_button(shot)


def find_speedup_button(shot: np.ndarray) -> tuple[int, int] | None:
    """Botão ACELERAR quando já está treinando."""
    if panel_primary_action(shot) != "acelerar":
        ocr = find_button_by_text(
            shot, ("acelerar", "accelerate"), roi=Roi(0.40, 0.70, 0.95, 0.97)
        )
        if ocr is not None:
            x, y, bw, bh, _ = ocr
            return (x + bw // 2, y + bh // 2)
        return None
    return find_panel_primary_button(shot)


def find_go_button(shot: np.ndarray) -> tuple[int, int] | None:
    """Botão IR quando o tier está bloqueado (fig.3)."""
    ocr = find_button_by_text(shot, ("ir", "go"), roi=Roi(0.30, 0.70, 0.75, 0.96))
    if ocr is not None:
        x, y, bw, bh, _ = ocr
        # Evita confundir com pedaço de outro texto
        if bw >= 40:
            return (x + bw // 2, y + bh // 2)

    if _has_instant_orange(shot):
        return None  # painel liberado → não é IR

    buttons = _find_wide_blue_buttons(shot, roi=Roi(0.28, 0.72, 0.78, 0.96))
    if not buttons:
        return None
    # IR costuma ser mais central
    h, w = shot.shape[:2]
    cx = w // 2
    centered = min(buttons, key=lambda p: abs(p[0] - cx))
    if abs(centered[0] - cx) < int(w * 0.18):
        return (centered[0], centered[1])
    return None


def find_train_button(shot: np.ndarray) -> tuple[int, int] | None:
    """Compat: botão TREINAR no painel, senão botão radial de treinar."""
    panel = find_train_confirm_button(shot)
    if panel is not None:
        return panel
    return find_radial_train_button(shot)


def tier_click_points(shot: np.ndarray) -> list[tuple[int, int]]:
    """Pontos T5…T1 (compat). Prefira detect_train_tier_slots / tier_point_for."""
    slots = detect_train_tier_slots(shot)
    if slots is not None:
        return list(reversed(slots))
    h, w = shot.shape[:2]
    return [
        (int(round(x * w / 1280.0)), int(round(y * h / 720.0)))
        for x, y in reversed(TIER_POINTS_1280)
    ]


def detect_train_tier_slots(shot: np.ndarray) -> list[tuple[int, int]] | None:
    """Detecta os 5 círculos T1…T5 (esquerda→direita) no painel TREINAMENTO.

    Exige geometria rígida — evita gemas/HUD à direita (bug antigo do HoughCircles).
    """
    h, w = shot.shape[:2]
    # Faixa do painel de tropas (não inclui barra de gemas ~x>0.88)
    y0, y1 = int(h * 0.10), int(h * 0.30)
    x0, x1 = int(w * 0.46), int(w * 0.84)
    region = shot[y0:y1, x0:x1]
    if region.size == 0:
        return None
    gray = cv2.cvtColor(region, cv2.COLOR_RGB2GRAY)
    circles = cv2.HoughCircles(
        gray,
        cv2.HOUGH_GRADIENT,
        dp=1.2,
        minDist=55,
        param1=80,
        param2=22,
        minRadius=16,
        maxRadius=40,
    )
    if circles is None:
        return None
    pts = [(int(c[0]) + x0, int(c[1]) + y0) for c in circles[0]]
    if len(pts) < 5:
        return None

    # Linha horizontal com ≥5 círculos
    pts.sort(key=lambda p: p[1])
    best: list[tuple[int, int]] = []
    for anchor in pts:
        row = [p for p in pts if abs(p[1] - anchor[1]) <= 16]
        if len(row) > len(best):
            best = row
    if len(best) < 5:
        return None
    best.sort(key=lambda p: p[0])
    best = best[:5] if len(best) == 5 else best[-5:]

    xs = [p[0] for p in best]
    ys = [p[1] for p in best]
    gaps = [xs[i + 1] - xs[i] for i in range(4)]
    if min(gaps) < 55 or max(gaps) > 140:
        return None
    if max(gaps) - min(gaps) > 35:
        return None
    if max(ys) - min(ys) > 22:
        return None
    # Ainda dentro da faixa segura (longe das gemas)
    if xs[0] < int(w * 0.46) or xs[-1] > int(w * 0.86):
        return None
    return best


def clamp_train_tier(value: Any, default: int = 1) -> int:
    try:
        return max(1, min(5, int(value)))
    except (TypeError, ValueError):
        return max(1, min(5, int(default)))


def preferred_train_tiers(cfg: dict | None) -> dict[str, int]:
    """Tier 1–5 escolhido por campo (instance_cfg / personagem)."""
    raw = (cfg or {}).get("train_tiers") or {}
    out: dict[str, int] = {}
    for building in TRAIN_BUILDINGS:
        default = DEFAULT_TRAIN_TIERS.get(building, 1)
        out[building] = clamp_train_tier(raw.get(building, default), default)
    return out


def layout_tier_points(width: int, height: int) -> list[tuple[int, int]]:
    """T1…T5 por layout fixo 1280×720 (escala se necessário)."""
    if width == 1280 and height == 720:
        return list(TIER_POINTS_1280)
    return [
        (int(round(nx * width)), int(round(ny * height)))
        for nx, ny in TIER_POINTS
    ]


def calibrated_tier_points(
    cfg: dict | None, width: int, height: int
) -> list[tuple[int, int]] | None:
    """Pontos T1…T5 calibrados na GUI (frações 0–1)."""
    raw = (cfg or {}).get("train_tier_points")
    if not isinstance(raw, (list, tuple)) or len(raw) < 5:
        return None
    pts: list[tuple[int, int]] = []
    for item in raw[:5]:
        if not isinstance(item, (list, tuple)) or len(item) < 2:
            return None
        try:
            nx, ny = float(item[0]), float(item[1])
        except (TypeError, ValueError):
            return None
        if not (0.0 <= nx <= 1.0 and 0.0 <= ny <= 1.0):
            return None
        pts.append((int(round(nx * width)), int(round(ny * height))))
    return pts


def template_tier_points(shot: np.ndarray, matcher) -> list[tuple[int, int]] | None:
    """Localiza T1…T5 por templates train_tier_t1…t5 (se existirem)."""
    if matcher is None:
        return None
    h, w = shot.shape[:2]
    pts: list[tuple[int, int]] = []
    for i, name in enumerate(TRAIN_TIER_TEMPLATES, start=1):
        if not matcher.has_template(name):
            return None
        # Busca na faixa do painel (evita falso positivo no HUD)
        match = matcher.find(
            shot,
            name,
            threshold=0.72,
            allow_small=True,
            near=(int(w * 0.65), int(h * 0.20)),
            search_radius=int(min(w, h) * 0.35),
        )
        if match is None:
            return None
        cx, cy = match.center
        if cy > int(h * 0.35) or cx < int(w * 0.42) or cx > int(w * 0.88):
            return None
        pts.append((cx, cy))
    # Ordena esquerda→direita e confere ordem T1…T5
    ordered = sorted(pts, key=lambda p: p[0])
    if ordered[0][0] >= ordered[-1][0]:
        return None
    return ordered


def resolve_tier_slots(
    shot: np.ndarray,
    *,
    matcher=None,
    cfg: dict | None = None,
) -> tuple[list[tuple[int, int]], str]:
    """Retorna (T1…T5, origem) — calibração > template > detecção > layout."""
    h, w = shot.shape[:2]
    calibrated = calibrated_tier_points(cfg, w, h)
    if calibrated is not None:
        return calibrated, "calibrado"
    templated = template_tier_points(shot, matcher)
    if templated is not None:
        return templated, "template"
    detected = detect_train_tier_slots(shot)
    if detected is not None:
        return detected, "detectado"
    return layout_tier_points(w, h), "layout"


def tier_point_for(
    shot: np.ndarray,
    tier: int,
    *,
    matcher=None,
    cfg: dict | None = None,
) -> tuple[int, int]:
    """Ponto de clique do ícone T1…T5 no painel TREINAMENTO."""
    tier = clamp_train_tier(tier, 1)
    slots, _src = resolve_tier_slots(shot, matcher=matcher, cfg=cfg)
    return slots[tier - 1]
