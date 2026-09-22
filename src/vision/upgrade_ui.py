"""Detectores da UI de upgrade (menu radial + painel Aprimorar / botão Ir)."""
from __future__ import annotations

import math

import cv2
import numpy as np

from src.vision.locator import Roi
from src.vision.ocr_buttons import find_button_by_text


def _find_blue_menu_buttons(shot: np.ndarray) -> list[tuple[int, int, int, int]]:
    """Botões azuis do menu radial (info / escudo / stats). Retorna (cx, cy, w, h)."""
    h, w = shot.shape[:2]
    x0, y0 = int(w * 0.12), int(h * 0.20)
    x1, y1 = int(w * 0.92), int(h * 0.86)
    region = shot[y0:y1, x0:x1]
    if region.size == 0:
        return []
    r = region[:, :, 0].astype(np.int16)
    g = region[:, :, 1].astype(np.int16)
    b = region[:, :, 2].astype(np.int16)
    # Azul claro do menu (não o azul escuro do mapa)
    blue = (b > 150) & (b > r + 35) & (b > g + 20) & (g > 80) & (r < 160)
    mask = blue.astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    out: list[tuple[int, int, int, int]] = []
    for cnt in contours:
        area = cv2.contourArea(cnt)
        if area < 350 or area > 7000:
            continue
        bx, by, bw, bh = cv2.boundingRect(cnt)
        if bw < 24 or bh < 24 or bw > 100 or bh > 100:
            continue
        aspect = bw / max(1, bh)
        if aspect < 0.65 or aspect > 1.55:
            continue
        # Solidez: botão é compacto; grama/água não
        hull = cv2.convexHull(cnt)
        solidity = area / max(1.0, cv2.contourArea(hull))
        if solidity < 0.72:
            continue
        out.append((x0 + bx + bw // 2, y0 + by + bh // 2, bw, bh))
    return out


def _find_nameplate_bottoms(shot: np.ndarray) -> list[tuple[int, int]]:
    """Base da faixa azul 'Muralha / Prefeitura Nível X' — a seta fica logo abaixo."""
    h, w = shot.shape[:2]
    x0, y0 = int(w * 0.15), int(h * 0.18)
    x1, y1 = int(w * 0.90), int(h * 0.78)
    region = shot[y0:y1, x0:x1]
    if region.size == 0:
        return []
    r = region[:, :, 0].astype(np.int16)
    g = region[:, :, 1].astype(np.int16)
    b = region[:, :, 2].astype(np.int16)
    # Faixa azul do nome do prédio (mais larga que botão)
    ribbon = (b > 140) & (b > r + 40) & (b > g + 25) & (r < 140) & (g < 170)
    mask = ribbon.astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 3), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    bottoms: list[tuple[int, int]] = []
    for cnt in contours:
        area = cv2.contourArea(cnt)
        if area < 800 or area > 25000:
            continue
        bx, by, bw, bh = cv2.boundingRect(cnt)
        if bw < 70 or bh < 16 or bh > 70:
            continue
        if bw / max(1, bh) < 2.0:
            continue
        # Centro horizontal da faixa, borda inferior
        bottoms.append((x0 + bx + bw // 2, y0 + by + bh))
    return bottoms


def find_radial_upgrade_button(
    shot: np.ndarray,
    *,
    near: tuple[int, int] | None = None,
    search_radius: int = 160,
    wall_menu: bool = False,
    city_hall: bool = False,
) -> tuple[int, int] | None:
    """Botão de subir nível no menu do prédio.

    - Prefeitura: prioriza seta AMARELA (troca de idade)
    - Após Ir / muralha: verde entre dois azuis
    - Senão: idade → verde entre azuis → verde padrão
    """
    if city_hall:
        age = _find_age_upgrade_button(shot, near=near, search_radius=search_radius)
        if age is not None:
            return age
        # Fallback: seta verde normal perto da prefeitura
        std = _find_standard_upgrade_button(shot, near=near, search_radius=search_radius)
        if std is not None:
            return std
        return _find_upgrade_between_blue_pair(shot)

    if wall_menu:
        wall = _find_upgrade_between_blue_pair(shot)
        if wall is not None:
            return wall
        return _find_standard_upgrade_button(shot, near=near, search_radius=search_radius)

    wall = _find_upgrade_between_blue_pair(shot)
    if wall is not None:
        return wall
    age = _find_age_upgrade_button(shot, near=near, search_radius=search_radius)
    if age is not None:
        return age
    return _find_standard_upgrade_button(shot, near=near, search_radius=search_radius)


def _patch_mean_rgb(shot: np.ndarray, cx: int, cy: int, rad: int = 14) -> tuple[float, float, float]:
    h, w = shot.shape[:2]
    x0, y0 = max(0, cx - rad), max(0, cy - rad)
    x1, y1 = min(w, cx + rad), min(h, cy + rad)
    patch = shot[y0:y1, x0:x1]
    if patch.size == 0:
        return 0.0, 0.0, 0.0
    m = patch.mean(axis=(0, 1))
    return float(m[0]), float(m[1]), float(m[2])


def _is_green_button_color(r: float, g: float, b: float) -> bool:
    """Verde do botão de upar — rejeita azul da guarnição/info."""
    return g > 130 and g > b + 25 and g > r + 20 and b < 140


def _is_blue_button_color(r: float, g: float, b: float) -> bool:
    return b > 140 and b > r + 25 and b > g + 10


def _green_score(r: float, g: float, b: float) -> float:
    """Quanto maior, mais 'botão verde de upar'."""
    if b >= g:
        return -1000.0
    return (g - b) + (g - r) * 0.5 + max(0.0, g - 120)


def _find_upgrade_between_blue_pair(shot: np.ndarray) -> tuple[int, int] | None:
    """Clica o VERDE no meio de [azul info] ... [azul guarnição].

    Não depende de contorno verde (que falhava). Varre o segmento entre os azuis
    e escolhe o pixel com maior score verde; recusa se for azul.
    """
    blues = _find_blue_menu_buttons(shot)
    if len(blues) < 2:
        return None

    # Agrupa por faixa de Y
    blues_sorted = sorted(blues, key=lambda p: (p[1], p[0]))
    best: tuple[float, int, int] | None = None

    for i, left in enumerate(blues_sorted):
        for right in blues_sorted[i + 1 :]:
            lx, ly, lw, lh = left
            rx, ry, rw, rh = right
            if abs(ly - ry) > 40:
                continue
            gap = rx - lx
            # Distância típica entre info e guarnição (seta no meio)
            if gap < 55 or gap > 160:
                continue
            # Confirma que as pontas são azuis
            lr, lg, lb = _patch_mean_rgb(shot, lx, ly, rad=12)
            rr, rg, rb = _patch_mean_rgb(shot, rx, ry, rad=12)
            if not _is_blue_button_color(lr, lg, lb):
                continue
            if not _is_blue_button_color(rr, rg, rb):
                continue

            mid_y = int(round((ly + ry) / 2.0))
            # Varre entre os dois azuis (evita as bordas dos próprios botões)
            x_start = lx + max(18, lw // 2 + 4)
            x_end = rx - max(18, rw // 2 + 4)
            if x_end - x_start < 10:
                continue

            local_best: tuple[float, int, int] | None = None
            for x in range(x_start, x_end + 1, 2):
                for dy in (-6, -2, 0, 2, 6):
                    y = mid_y + dy
                    r, g, b = _patch_mean_rgb(shot, x, y, rad=10)
                    if _is_blue_button_color(r, g, b):
                        continue
                    sc = _green_score(r, g, b)
                    if sc < 40:  # precisa ser claramente verde
                        continue
                    if local_best is None or sc > local_best[0]:
                        local_best = (sc, x, y)

            if local_best is None:
                continue
            sc, px, py = local_best
            # Última barreira: amostra final não pode ser azul
            fr, fg, fb = _patch_mean_rgb(shot, px, py, rad=14)
            if _is_blue_button_color(fr, fg, fb) or not _is_green_button_color(fr, fg, fb):
                continue
            # Prefere o par mais central / melhor verde
            pair_score = sc + 500
            if best is None or pair_score > best[0]:
                best = (pair_score, px, py)

    if best is None:
        return None
    return best[1], best[2]


def _score_menu_context(
    px: int,
    py: int,
    *,
    near: tuple[int, int] | None,
    search_radius: int,
    blues: list[tuple[int, int, int, int]],
    plates: list[tuple[int, int]],
) -> tuple[float, bool, bool] | None:
    """Retorna (score_bonus, under_plate, has_left_blue) ou None se deve descartar."""
    score = 0.0
    under_plate = False
    for tx, ty in plates:
        if abs(px - tx) < 130 and 5 <= (py - ty) <= 130:
            score += 8000
            under_plate = True
            break

    has_left_blue = False
    has_right_blue = False
    for bx_, by_, _, _ in blues:
        if abs(by_ - py) > 45:
            continue
        dx = px - bx_
        if 28 <= dx <= 130:
            has_left_blue = True
            score += 5000
        if -130 <= dx <= -28:
            has_right_blue = True
            score += 3500
    if has_left_blue and has_right_blue:
        score += 4000

    if near is not None:
        dist = ((px - near[0]) ** 2 + (py - near[1]) ** 2) ** 0.5
        if dist < search_radius:
            score += max(0, 2500 - dist)
        elif not under_plate and not has_left_blue:
            return None
    elif not under_plate and not has_left_blue:
        # Sem âncora: só segue se o caller exigir seta bem forte
        score -= 1000

    return score, under_plate, has_left_blue


def _find_age_upgrade_button(
    shot: np.ndarray,
    *,
    near: tuple[int, int] | None,
    search_radius: int,
) -> tuple[int, int] | None:
    """Prefeitura troca de idade: botão VERDE com seta AMARELA, à direita do 'i' azul.

    Evita o botão amarelo do castelo (3º) e o hospital atrás do menu.
    """
    h, w = shot.shape[:2]
    # Busca curta em volta da prefeitura — raio grande pegava hospital
    radius = min(search_radius, 150) if near is not None else 180
    if near is not None:
        cx, cy = int(near[0]), int(near[1])
        x0 = max(0, cx - radius)
        y0 = max(int(h * 0.15), cy - radius)
        x1 = min(w, cx + radius)
        y1 = min(int(h * 0.82), cy + int(radius * 0.85))
    else:
        x0, y0 = int(w * 0.15), int(h * 0.20)
        x1, y1 = int(w * 0.75), int(h * 0.75)

    blues = _find_blue_menu_buttons(shot)
    plates = _find_nameplate_bottoms(shot)

    # 1) Preferência: logo à direita de um botão azul "i" (1º do menu)
    best: tuple[float, int, int] | None = None
    for bx, by, bw, bh in blues:
        if near is not None:
            if abs(bx - near[0]) > radius or abs(by - near[1]) > radius:
                continue
        # Abaixo da faixa do nome ajuda
        under = any(abs(bx - tx) < 100 and -20 <= (by - ty) <= 120 for tx, ty in plates)
        # Varre à DIREITA do azul: centro do botão de idade (~55–85px do "i")
        for dx in range(52, 100, 2):
            for dy in range(-20, 40, 2):
                px, py = bx + dx, by + dy
                if px < x0 or px >= x1 or py < y0 or py >= y1:
                    continue
                # Anel / fundo verde
                r, g, b = _patch_mean_rgb(shot, px, py, rad=16)
                if _is_blue_button_color(r, g, b):
                    continue
                # Deve ter verde dominante no anel (não o botão amarelo do castelo)
                ring_g = 0
                ring_y = 0
                samples = 0
                for ang in range(0, 360, 30):
                    sx = int(px + 18 * math.cos(math.radians(ang)))
                    sy = int(py + 18 * math.sin(math.radians(ang)))
                    rr, gg, bb = _patch_mean_rgb(shot, sx, sy, rad=4)
                    samples += 1
                    if gg > rr + 15 and gg > bb + 20 and gg > 120:
                        ring_g += 1
                    if rr > 160 and gg > 120 and bb < 120 and rr > bb + 40:
                        ring_y += 1
                if ring_g < 4:
                    continue  # sem anel verde = não é o botão de idade
                if ring_y > ring_g + 2:
                    continue  # anel amarelo demais = botão do castelo

                # Centro com seta amarela
                cr, cg, cb = _patch_mean_rgb(shot, px, py, rad=10)
                yellow_core = cr > 155 and cg > 115 and cb < 130 and cr > cb + 35
                greenish = _is_green_button_color(cr, cg, cb)
                if not yellow_core and not greenish:
                    continue

                score = ring_g * 200 + (800 if yellow_core else 0) + (2000 if under else 0)
                score += max(0, 120 - dx)  # prefere logo ao lado do "i"
                if near is not None:
                    dist = ((px - near[0]) ** 2 + (py - near[1]) ** 2) ** 0.5
                    score += max(0, 2000 - dist)
                if best is None or score > best[0]:
                    best = (score, px, py)

    if best is not None:
        return best[1], best[2]

    # 2) Fallback: contorno amarelo + anel verde forte (sem expandir para hospital)
    region = shot[y0:y1, x0:x1]
    if region.size == 0:
        return None
    r = region[:, :, 0].astype(np.int16)
    g = region[:, :, 1].astype(np.int16)
    b = region[:, :, 2].astype(np.int16)
    yellow = (r > 165) & (g > 125) & (b < 115) & (r > b + 50) & (g > b + 35)
    mask = yellow.astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    for cnt in contours:
        area = float(cv2.contourArea(cnt))
        if area < 250 or area > 8000:
            continue
        bx, by, bw, bh = cv2.boundingRect(cnt)
        if bw < 20 or bh < 26 or bw > 110 or bh > 130:
            continue
        pad = max(10, max(bw, bh) // 3)
        gx0 = max(0, bx - pad)
        gy0 = max(0, by - pad)
        gx1 = min(region.shape[1], bx + bw + pad)
        gy1 = min(region.shape[0], by + bh + pad)
        ring = region[gy0:gy1, gx0:gx1]
        rr = ring[:, :, 0].astype(np.int16)
        gg = ring[:, :, 1].astype(np.int16)
        bb = ring[:, :, 2].astype(np.int16)
        green_ring = (gg > 135) & (gg > rr + 22) & (gg > bb + 28) & (rr < 160)
        gr = float(green_ring.mean())
        if gr < 0.14:
            continue
        px = x0 + bx + bw // 2
        py = y0 + by + bh // 2
        # Exige "i" azul à esquerda
        has_left_blue = any(
            abs(by_ - py) < 40 and 30 <= (px - bx_) <= 110 for bx_, by_, _, _ in blues
        )
        if not has_left_blue and near is None:
            continue
        if near is not None:
            dist = ((px - near[0]) ** 2 + (py - near[1]) ** 2) ** 0.5
            if dist > radius:
                continue
        score = area + gr * 8000 + (4000 if has_left_blue else 0)
        if best is None or score > best[0]:
            best = (score, px, py)

    return (best[1], best[2]) if best else None


def _find_standard_upgrade_button(
    shot: np.ndarray,
    *,
    near: tuple[int, int] | None,
    search_radius: int,
) -> tuple[int, int] | None:
    """Hexágono verde com seta clara (upgrade normal)."""
    h, w = shot.shape[:2]
    x0, y0 = int(w * 0.10), int(h * 0.18)
    x1, y1 = int(w * 0.92), int(h * 0.84)
    if near is not None:
        cx, cy = int(near[0]), int(near[1])
        x0 = max(0, min(x0, cx - search_radius))
        y0 = max(int(h * 0.15), min(y0, cy - search_radius))
        x1 = min(w, max(x1, cx + search_radius))
        y1 = min(int(h * 0.86), max(y1, cy + search_radius))

    region = shot[y0:y1, x0:x1]
    if region.size == 0:
        return None

    r = region[:, :, 0].astype(np.int16)
    g = region[:, :, 1].astype(np.int16)
    b = region[:, :, 2].astype(np.int16)
    lime = (
        (g > 155)
        & (g > r + 35)
        & (g > b + 45)
        & (r > 40)
        & (r < 150)
        & (b < 120)
    )
    mask = lime.astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    blues = _find_blue_menu_buttons(shot)
    plates = _find_nameplate_bottoms(shot)
    best: tuple[float, int, int] | None = None

    for cnt in contours:
        area = cv2.contourArea(cnt)
        if area < 420 or area > 5500:
            continue
        bx, by, bw, bh = cv2.boundingRect(cnt)
        if bw < 28 or bh < 28 or bw > 100 or bh > 100:
            continue
        aspect = bw / max(1, bh)
        if aspect < 0.75 or aspect > 1.35:
            continue
        hull = cv2.convexHull(cnt)
        solidity = float(area) / max(1.0, float(cv2.contourArea(hull)))
        if solidity < 0.78:
            continue
        fill = float(area) / float(max(1, bw * bh))
        if fill < 0.45:
            continue

        px = x0 + bx + bw // 2
        py = y0 + by + bh // 2
        if py > int(h * 0.86):
            continue

        mr, mg, mb = _patch_mean_rgb(shot, px, py, rad=max(10, bw // 3))
        if _is_blue_button_color(mr, mg, mb) or not _is_green_button_color(mr, mg, mb):
            continue

        pad = max(3, min(bw, bh) // 5)
        core = region[by + pad : by + bh - pad, bx + pad : bx + bw - pad]
        if core.size == 0:
            continue
        cr = core[:, :, 0].astype(np.int16)
        cg = core[:, :, 1].astype(np.int16)
        cb = core[:, :, 2].astype(np.int16)
        arrow = (
            ((cr > 180) & (cg > 180) & (cb > 140))
            | ((cr > 170) & (cg > 150) & (cb < 120))
            | ((cg > 200) & (cg > cr + 40) & (cg > cb + 40))
        )
        arrow_ratio = float(arrow.mean()) if arrow.size else 0.0
        if arrow_ratio < 0.02:
            continue

        ctx = _score_menu_context(
            px, py, near=near, search_radius=search_radius, blues=blues, plates=plates
        )
        if ctx is None:
            continue
        bonus, under_plate, has_left_blue = ctx
        # Prefere fortemente estar entre dois azuis
        score = area + arrow_ratio * 4000 + bonus
        if under_plate:
            score += 500
        if near is None and not under_plate and not has_left_blue and arrow_ratio < 0.06:
            continue
        if best is None or score > best[0]:
            best = (score, px, py)

    return (best[1], best[2]) if best else None


def _has_red_prereq_text_near(shot: np.ndarray, cx: int, cy: int) -> bool:
    """Texto vermelho do pré-req ('Nível X ...') acima ou abaixo do Ir."""
    h, w = shot.shape[:2]
    bands = (
        (cy + 6, cy + 70),
        (cy - 70, cy - 4),
    )
    for y0, y1 in bands:
        ya, yb = max(0, y0), min(h, y1)
        x0, x1 = max(0, cx - 110), min(w, cx + 110)
        if yb <= ya or x1 <= x0:
            continue
        patch = shot[ya:yb, x0:x1]
        if patch.size == 0:
            continue
        r = patch[:, :, 0].astype(np.int16)
        g = patch[:, :, 1].astype(np.int16)
        b = patch[:, :, 2].astype(np.int16)
        red = (r > 150) & (g < 100) & (b < 100) & (r > g + 50) & (r > b + 50)
        if float(red.mean()) > 0.008:
            return True
    return False


def _has_beige_panel_above(shot: np.ndarray, cy: int) -> bool:
    """Confirma modal Aprimorar acima da faixa de Ir (evita HUD inferior)."""
    h, w = shot.shape[:2]
    y0 = max(0, cy - 260)
    y1 = max(0, cy - 50)
    x0, x1 = int(w * 0.20), int(w * 0.80)
    if y1 <= y0:
        return False
    patch = shot[y0:y1, x0:x1]
    if patch.size == 0:
        return False
    r = patch[:, :, 0].astype(np.int16)
    g = patch[:, :, 1].astype(np.int16)
    b = patch[:, :, 2].astype(np.int16)
    beige = (r > 150) & (g > 135) & (b > 100) & (r > b - 5) & (g > b - 15)
    return float(beige.mean()) > 0.08


def _looks_like_prereq_card_around(shot: np.ndarray, cx: int, cy: int) -> bool:
    """Ícone/card do pré-requisito ACIMA do Ir (não o hex azul do menu radial)."""
    h, w = shot.shape[:2]
    y0 = max(0, cy - 90)
    y1 = max(0, cy - 18)
    x0 = max(0, cx - 70)
    x1 = min(w, cx + 70)
    if y1 <= y0:
        return False
    patch = shot[y0:y1, x0:x1]
    if patch.size == 0:
        return False
    mean = patch.mean(axis=(0, 1))
    avg = float(mean.mean())
    return 30 < avg < 190 and float(mean[2]) < float(mean[0]) + 50


def _upgrade_title_hit(shot: np.ndarray) -> bool:
    title_roi = Roi(0.16, 0.08, 0.84, 0.26)
    return (
        find_button_by_text(
            shot, ("aprimorar", "upgrade", "atualizar", "prefeitura"), roi=title_roi
        )
        is not None
    )


def find_ir_buttons(shot: np.ndarray) -> list[tuple[int, int]]:
    """Botões Ir: 1 pré-req = Ir CENTRAL maior; 2+ = Ir menores lado a lado."""
    h, w = shot.shape[:2]
    roi = Roi(0.16, 0.48, 0.86, 0.94)
    hits: list[tuple[int, int]] = []

    x0, y0 = int(w * roi.x0), int(h * roi.y0)
    x1, y1 = int(w * roi.x1), int(h * roi.y1)
    region = shot[y0:y1, x0:x1]
    if region.size == 0:
        return []

    r = region[:, :, 0].astype(np.int16)
    g = region[:, :, 1].astype(np.int16)
    b = region[:, :, 2].astype(np.int16)
    ir_blue = (
        (b > 140)
        & (g > 100)
        & (r < 150)
        & (b > r + 30)
        & (g > r + 10)
        & (b > g - 5)
        & (b < 250)
    )
    mask = ir_blue.astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for cnt in contours:
        area = cv2.contourArea(cnt)
        if area < 200 or area > 22000:
            continue
        bx, by, bw, bh = cv2.boundingRect(cnt)
        if bw < 30 or bh < 14 or bw > 280 or bh > 72:
            continue
        aspect = bw / max(1, bh)
        if aspect < 1.15 or aspect > 6.5:
            continue
        hull = cv2.convexHull(cnt)
        solidity = area / max(1.0, cv2.contourArea(hull))
        if solidity < 0.45:
            continue
        px = x0 + bx + bw // 2
        py = y0 + by + bh // 2
        if py > int(h * 0.935):
            continue
        mr, mg, mb = _patch_mean_rgb(shot, px, py, rad=6)
        if not (mb > 135 and mg > 95 and mr < 155 and mb > mr + 25):
            continue
        if not _has_beige_panel_above(shot, py):
            continue
        if not _has_red_prereq_text_near(shot, px, py):
            continue
        if not _looks_like_prereq_card_around(shot, px, py):
            continue
        hits.append((px, py))

    ocr = find_button_by_text(shot, ("ir",), roi=roi)
    if ocr is not None:
        x, y, bw, bh, _ = ocr
        if 24 <= bw <= 280 and 12 <= bh <= 72:
            cx, cy = x + bw // 2, y + bh // 2
            if _has_beige_panel_above(shot, cy) and (
                _has_red_prereq_text_near(shot, cx, cy) or _upgrade_title_hit(shot)
            ):
                hits.append((cx, cy))

    return _unique_sorted(hits)


def find_first_ir_button(shot: np.ndarray) -> tuple[int, int] | None:
    buttons = find_ir_buttons(shot)
    return buttons[0] if buttons else None


def find_panel_upgrade_button(shot: np.ndarray) -> tuple[int, int] | None:
    """Botão principal de aprimorar no painel (quando não há pré-req bloqueando)."""
    h, w = shot.shape[:2]
    roi = Roi(0.28, 0.62, 0.78, 0.92)

    ocr = find_button_by_text(
        shot,
        ("aprimorar", "atualizar", "construir", "upgrade"),
        roi=roi,
    )
    if ocr is not None:
        x, y, bw, bh, _ = ocr
        return x + bw // 2, y + bh // 2

    x0, y0 = int(w * roi.x0), int(h * 0.72)
    x1, y1 = int(w * roi.x1), int(h * roi.y1)
    region = shot[y0:y1, x0:x1]
    if region.size == 0:
        return None
    r = region[:, :, 0].astype(np.int16)
    g = region[:, :, 1].astype(np.int16)
    b = region[:, :, 2].astype(np.int16)
    mask = ((b > 150) & (b > r + 40) & (b > g + 20) & (r < 120)).astype(np.uint8) * 255
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    best: tuple[float, int, int] | None = None
    for cnt in contours:
        area = cv2.contourArea(cnt)
        if area < 1200:
            continue
        bx, by, bw, bh = cv2.boundingRect(cnt)
        if bw < 80 or bh < 28:
            continue
        px = x0 + bx + bw // 2
        py = y0 + by + bh // 2
        if _has_red_prereq_text_near(shot, px, py):
            continue
        if best is None or area > best[0]:
            best = (float(area), px, py)
    return (best[1], best[2]) if best else None


def looks_like_upgrade_panel(shot: np.ndarray) -> bool:
    """Painel Aprimorar aberto. Evita falso positivo no calendário de eventos."""
    if _upgrade_title_hit(shot):
        return True
    if find_ir_buttons(shot):
        return True

    h, w = shot.shape[:2]
    # Sidebar escura à esquerda = calendário/eventos, não painel de upgrade
    left = shot[int(h * 0.20) : int(h * 0.70), int(w * 0.02) : int(w * 0.14)]
    if left.size and float(left.mean()) < 60:
        return False

    card = shot[int(h * 0.16) : int(h * 0.78), int(w * 0.18) : int(w * 0.82)]
    if card.size == 0:
        return False
    r = card[:, :, 0].astype(np.int16)
    g = card[:, :, 1].astype(np.int16)
    b = card[:, :, 2].astype(np.int16)
    beige = (r > 160) & (g > 140) & (b > 100) & (r > b) & (g > b - 10)
    # Exige bege forte + sem sidebar de eventos
    return float(beige.mean()) > 0.22


def _unique_sorted(points: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Ordena da esquerda para a direita e remove duplicatas próximas."""
    if not points:
        return []
    points = sorted(points, key=lambda p: p[0])
    out: list[tuple[int, int]] = []
    for p in points:
        if any(abs(p[0] - q[0]) < 35 and abs(p[1] - q[1]) < 25 for q in out):
            continue
        out.append(p)
    return out
