"""Layout e helpers da UI de busca/coleta no mapa (1280x720)."""
from __future__ import annotations

from typing import Any

# Recursos coletáveis (sem bárbaros)
GATHER_RESOURCES = ("food", "wood", "stone", "gold")

GATHER_RESOURCE_LABELS = {
    "food": "Comida",
    "wood": "Madeira",
    "stone": "Pedra",
    "gold": "Ouro",
}

# Ícones na barra inferior do Search (após abrir a lupa)
# Ordem: Bárbaros | Comida | Madeira | Pedra | Ouro
# Y ~0.93–0.95 no viewport BlueStacks 1220x686 (log: food em y≈648)
SEARCH_BAR_Y = 0.935
SEARCH_RESOURCE_ICONS: dict[str, tuple[float, float]] = {
    "food": (0.34, SEARCH_BAR_Y),
    "wood": (0.46, SEARCH_BAR_Y),
    "stone": (0.58, SEARCH_BAR_Y),
    "gold": (0.70, SEARCH_BAR_Y),
}
SEARCH_BARBARIAN_ICON = (0.22, SEARCH_BAR_Y)
# Templates opcionais (GUI Capturar) — estilo OSROKBOT
SEARCH_RESOURCE_TEMPLATES: dict[str, tuple[str, ...]] = {
    "food": ("search_food",),
    "wood": ("search_wood",),
    "stone": ("search_stone",),
    "gold": ("search_gold",),
}
SEARCH_BUSCAR_TEMPLATES = ("search_buscar", "search_action", "confirm")
GATHER_TEMPLATES = ("gather",)
MARCH_TEMPLATES = ("march", "confirm")

# Fallback layout: quadrados azuis − / + (âncora = centro do painel)
SEARCH_LEVEL_MINUS = (0.37, 0.54)
SEARCH_LEVEL_PLUS = (0.63, 0.54)
SEARCH_BUSCAR = (0.50, 0.66)
SEARCH_LEVEL_OFFSET_X = 0.135
SEARCH_LEVEL_OFFSET_Y = 0.105
# Após BUSCAR: nó costuma ficar no centro (OSROKBOT ManualClick 50,50)
SEARCH_NODE_CLICK = (0.50, 0.48)

# Após achar o nó: coletar / marcha
GATHER_BUTTON = (0.55, 0.72)
MARCH_BUTTON = (0.78, 0.85)
NEW_TROOP_SLOT = (0.50, 0.55)
MARCH_CLOSE = (0.96, 0.08)
TROOP_PANEL_ROI = (0.02, 0.18, 0.42, 0.88)


def find_search_buscar(shot) -> tuple[int, int] | None:
    """Centro do botão azul/ciano BUSCAR — painel central (evita missões/HUD)."""
    import cv2
    import numpy as np

    h, w = shot.shape[:2]
    x0, y0 = int(w * 0.28), int(h * 0.48)
    x1, y1 = int(w * 0.72), int(h * 0.84)
    region = shot[y0:y1, x0:x1]
    if region.size == 0:
        return None
    r = region[:, :, 0].astype(np.int16)
    g = region[:, :, 1].astype(np.int16)
    b = region[:, :, 2].astype(np.int16)
    # RoK: BUSCAR pode ser azul clássico OU ciano (G ≈ B)
    mask = (
        ((b > 115) & (b > r + 18) & (b >= g - 22) & (g > r + 5) & (r < 200))
        | ((b > 140) & (b > r + 35) & (b > g + 8) & (r < 160))
    ).astype(np.uint8) * 255
    kernel = np.ones((5, 5), np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=2)
    n, _labels, stats, cents = cv2.connectedComponentsWithStats(mask, connectivity=8)
    mid = (x1 - x0) / 2.0
    best = None
    best_score = -1.0
    for i in range(1, n):
        area = int(stats[i, cv2.CC_STAT_AREA])
        bw = int(stats[i, cv2.CC_STAT_WIDTH])
        bh = int(stats[i, cv2.CC_STAT_HEIGHT])
        if area < 120:
            continue
        # BUSCAR é retângulo largo (não −/+ nem lupa)
        if bw < 55 or bh < 14 or bh > bw * 0.75:
            continue
        if bw > int(w * 0.45):
            continue
        cx = int(cents[i, 0]) + x0
        cy = int(cents[i, 1]) + y0
        score = area + bw * 5 - abs(cents[i, 0] - mid) * 0.6
        if score > best_score:
            best_score = score
            best = (cx, cy)
    if best is None:
        return None
    if not (0.32 * w <= best[0] <= 0.68 * w):
        return None
    if not (0.48 * h <= best[1] <= 0.86 * h):
        return None
    return best


def _search_resource_bar_visible(shot) -> bool:
    """Barra inferior da lupa: ícones redondos + anel amarelo (ex.: bárbaros)."""
    import cv2
    import numpy as np

    h, w = shot.shape[:2]
    y0, y1 = int(h * 0.86), int(h * 0.99)
    x0, x1 = int(w * 0.12), int(w * 0.88)
    bar = shot[y0:y1, x0:x1]
    if bar.size == 0:
        return False
    r = bar[:, :, 0].astype(np.int16)
    g = bar[:, :, 1].astype(np.int16)
    b = bar[:, :, 2].astype(np.int16)

    # Anel dourado do ícone selecionado (bárbaros/comida/etc.)
    yellow = (r > 145) & (g > 110) & (b < 150) & (r > b + 30) & (g > b + 15)
    if float(yellow.mean()) > 0.002:
        return True

    # Vários blobs coloridos/claros na faixa (ícones da busca)
    sat = (np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)) > 30
    bright = (r.astype(np.int16) + g + b) > 300
    mask = (sat | bright).astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8), iterations=1)
    n, _lab, stats, cents = cv2.connectedComponentsWithStats(mask, connectivity=8)
    icons = []
    for i in range(1, n):
        area = int(stats[i, cv2.CC_STAT_AREA])
        bw = int(stats[i, cv2.CC_STAT_WIDTH])
        bh = int(stats[i, cv2.CC_STAT_HEIGHT])
        if area < 35 or area > 4000:
            continue
        if bw < 10 or bh < 10 or bw > 100 or bh > 100:
            continue
        if abs(bw - bh) > 32:
            continue
        icons.append((int(cents[i, 0]) + x0, int(cents[i, 1]) + y0))
    if len(icons) < 3:
        return False
    icons.sort(key=lambda p: p[0])
    ys = [p[1] for p in icons]
    if max(ys) - min(ys) > int(h * 0.07):
        return False
    gaps = [icons[i + 1][0] - icons[i][0] for i in range(len(icons) - 1)]
    good_gaps = sum(1 for g_ in gaps if int(w * 0.04) <= g_ <= int(w * 0.24))
    return good_gaps >= 2


def _search_level_slider_visible(shot) -> bool:
    """Trilho verde/cinza do nível no painel central."""
    import numpy as np

    h, w = shot.shape[:2]
    region = shot[int(h * 0.46) : int(h * 0.64), int(w * 0.32) : int(w * 0.68)]
    if region.size == 0:
        return False
    r = region[:, :, 0].astype(np.int16)
    g = region[:, :, 1].astype(np.int16)
    b = region[:, :, 2].astype(np.int16)
    green = (g > 130) & (g > r + 15) & (g > b + 15) & (r < 180)
    # Painel claro atrás do slider
    light = (r > 175) & (g > 170) & (b > 160)
    return float(green.mean()) > 0.012 and float(light.mean()) > 0.08


def looks_like_search_panel(shot) -> bool:
    """Painel de busca aberto (BUSCAR, barra de recursos ou slider de nível)."""
    import numpy as np

    if find_search_buscar(shot) is not None:
        return True
    if _search_resource_bar_visible(shot):
        return True
    if _search_level_slider_visible(shot):
        return True

    h, w = shot.shape[:2]
    # Painel claro no centro + azul/ciano na faixa do BUSCAR
    panel = shot[int(h * 0.36) : int(h * 0.58), int(w * 0.30) : int(w * 0.70)]
    if panel.size == 0:
        return False
    pr = panel[:, :, 0].astype(np.int16)
    pg = panel[:, :, 1].astype(np.int16)
    pb = panel[:, :, 2].astype(np.int16)
    light = (pr > 175) & (pg > 170) & (pb > 155)
    if float(light.mean()) < 0.18:
        return False

    btn = shot[int(h * 0.54) : int(h * 0.80), int(w * 0.32) : int(w * 0.68)]
    if btn.size == 0:
        return False
    br = btn[:, :, 0].astype(np.int16)
    bg = btn[:, :, 1].astype(np.int16)
    bb = btn[:, :, 2].astype(np.int16)
    cyan = (bb > 110) & (bb > br + 15) & (bb >= bg - 25) & (bg > br + 5) & (br < 200)
    return float(cyan.mean()) > 0.015


def search_panel_debug(shot) -> str:
    """Resumo curto para log quando a confirmação do painel falha."""
    buscar = find_search_buscar(shot)
    bar = _search_resource_bar_visible(shot)
    slider = _search_level_slider_visible(shot)
    return f"buscar={buscar} barra={bar} slider={slider}"


def _blue_square_blobs(
    region, *, x0: int, y0: int, min_pixels: int = 25
) -> list[tuple[int, int, int, int]]:
    """Lista (cx, cy, width, height) de blobs azuis compactos (− / +)."""
    import cv2
    import numpy as np

    if region.size == 0:
        return []
    r = region[:, :, 0].astype(np.int16)
    g = region[:, :, 1].astype(np.int16)
    b = region[:, :, 2].astype(np.int16)
    # Quadrados −/+ são azul vivo; aceita um pouco de branco do ícone
    mask = (
        ((b > 140) & (b > r + 30) & (b > g + 15) & (r < 160))
        | ((b > 160) & (b > r + 20) & (b > g + 10) & (r < 180))
    ).astype(np.uint8) * 255
    # Fecha buracos do ícone branco no centro do botão
    kernel = np.ones((3, 3), np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=2)
    n, labels, stats, cents = cv2.connectedComponentsWithStats(mask, connectivity=8)
    out: list[tuple[int, int, int, int]] = []
    for i in range(1, n):
        area = int(stats[i, cv2.CC_STAT_AREA])
        if area < min_pixels:
            continue
        bw = int(stats[i, cv2.CC_STAT_WIDTH])
        bh = int(stats[i, cv2.CC_STAT_HEIGHT])
        cx = int(cents[i, 0]) + x0
        cy = int(cents[i, 1]) + y0
        out.append((cx, cy, bw, bh))
    return out


def level_controls_from_buscar(
    buscar: tuple[int, int], w: int, h: int
) -> tuple[tuple[int, int], tuple[int, int]]:
    """− / + estimados a partir do centro do BUSCAR (mais estável que o trilho)."""
    bx, by = buscar
    cy = max(int(h * 0.42), by - int(h * SEARCH_LEVEL_OFFSET_Y))
    dx = int(w * SEARCH_LEVEL_OFFSET_X)
    return (bx - dx, cy), (bx + dx, cy)


def find_search_level_controls(
    shot, buscar: tuple[int, int] | None = None
) -> tuple[tuple[int, int], tuple[int, int]] | None:
    """Botões azuis − (esquerda) e + (direita) do nível, acima do BUSCAR.

    Os dois são quadrados azuis; o verde é só o preenchimento do slider (não clicar nele).
    """
    h, w = shot.shape[:2]
    if buscar is None:
        buscar = find_search_buscar(shot)

    if buscar is not None:
        bx, by = buscar
        # Faixa logo acima do BUSCAR (não encostar no botão largo)
        y1 = max(int(h * 0.48), by - int(h * 0.04))
        y0 = max(int(h * 0.38), by - int(h * 0.22))
        x0 = max(int(w * 0.28), bx - int(w * 0.28))
        x1 = min(int(w * 0.72), bx + int(w * 0.28))
    else:
        x0, y0 = int(w * 0.30), int(h * 0.46)
        x1, y1 = int(w * 0.70), int(h * 0.62)

    region = shot[y0:y1, x0:x1]
    blobs = _blue_square_blobs(region, x0=x0, y0=y0, min_pixels=20)
    # −/+ são quase quadrados (exclui BUSCAR largo e o handle miúdo demais)
    small = [
        b
        for b in blobs
        if 10 <= b[2] <= 56 and 10 <= b[3] <= 56 and abs(b[2] - b[3]) <= 22
        and b[2] * b[3] >= 120
    ]

    best_pair = None
    best_score = -1.0
    small.sort(key=lambda p: p[0])
    for i, left in enumerate(small):
        for right in small[i + 1 :]:
            if abs(left[1] - right[1]) > int(h * 0.045):
                continue
            gap = right[0] - left[0]
            if gap < int(w * 0.10) or gap > int(w * 0.36):
                continue
            mid_x = (left[0] + right[0]) / 2.0
            mid_y = (left[1] + right[1]) / 2.0
            if abs(mid_x - w * 0.5) > w * 0.16:
                continue
            # Preferir par centrado e acima do BUSCAR
            score = float(gap)
            if buscar is not None:
                score -= abs(mid_x - buscar[0]) * 0.4
                if mid_y >= buscar[1] - int(h * 0.03):
                    continue
                score += max(0, buscar[1] - mid_y) * 0.2
            if score > best_score:
                best_score = score
                best_pair = ((left[0], left[1]), (right[0], right[1]))
    if best_pair is not None:
        return best_pair

    # Um botão só (geralmente o +): espelha em relação ao BUSCAR / centro
    if len(small) == 1 and buscar is not None:
        cx, cy, _, _ = small[0]
        bx, by = buscar
        if cx > bx:
            return (bx - (cx - bx), cy), (cx, cy)
        return (cx, cy), (bx + (bx - cx), cy)

    return None


def default_gather_queues(n: int = 5) -> list[dict[str, Any]]:
    defaults = [
        {"enabled": False, "resource": "food", "level": 1},
        {"enabled": False, "resource": "wood", "level": 1},
        {"enabled": False, "resource": "stone", "level": 1},
        {"enabled": False, "resource": "gold", "level": 1},
        {"enabled": False, "resource": "food", "level": 1},
    ]
    out: list[dict[str, Any]] = []
    for i in range(n):
        base = dict(defaults[i] if i < len(defaults) else defaults[-1])
        out.append(base)
    return out


def normalize_gather_queues(raw: Any) -> list[dict[str, Any]]:
    base = default_gather_queues(5)
    if not isinstance(raw, list):
        return base
    out: list[dict[str, Any]] = []
    for i in range(5):
        item = dict(base[i])
        if i < len(raw) and isinstance(raw[i], dict):
            src = raw[i]
            item["enabled"] = bool(src.get("enabled", False))
            res = str(src.get("resource", item["resource"])).lower()
            if res not in GATHER_RESOURCES:
                res = "food"
            item["resource"] = res
            try:
                lvl = int(src.get("level", 1))
            except (TypeError, ValueError):
                lvl = 1
            item["level"] = max(1, min(lvl, 8))
        out.append(item)
    return out


def enabled_gather_queues(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """Filas ativas a partir do config da conta/global."""
    queues = normalize_gather_queues(
        cfg.get("gather_queues") or cfg.get("gather_slots")
    )
    return [q for q in queues if q.get("enabled")]


def looks_like_march_panel(shot) -> bool:
    """Painel de destacamento/marcha aberto (lista de tropas à esquerda)."""
    import numpy as np

    h, w = shot.shape[:2]
    x0, y0, x1, y1 = (
        int(w * TROOP_PANEL_ROI[0]),
        int(h * TROOP_PANEL_ROI[1]),
        int(w * TROOP_PANEL_ROI[2]),
        int(h * TROOP_PANEL_ROI[3]),
    )
    panel = shot[y0:y1, x0:x1]
    if panel.size == 0:
        return False
    mean = panel.mean(axis=(0, 1))
    avg = float(mean.mean())
    # Painel escuro/bege lateral cobrindo boa parte da esquerda
    if not (55 < avg < 160):
        return False
    # Botão Marcha (azul ou cinza) na base direita
    mx, my = int(w * MARCH_BUTTON[0]), int(h * MARCH_BUTTON[1])
    rad = 16
    patch = shot[max(0, my - rad) : min(h, my + rad), max(0, mx - rad) : min(w, mx + rad)]
    if patch.size == 0:
        return False
    return float(patch.mean()) > 40


def march_button_is_ready(shot) -> bool:
    """True se o botão Marcha/Enviar está azul (clicável)."""
    h, w = shot.shape[:2]
    mx, my = int(w * MARCH_BUTTON[0]), int(h * MARCH_BUTTON[1])
    rad = 14
    patch = shot[max(0, my - rad) : min(h, my + rad), max(0, mx - rad) : min(w, mx + rad)]
    if patch.size == 0:
        return False
    m = patch.mean(axis=(0, 1))
    r, g, b = float(m[0]), float(m[1]), float(m[2])
    return b > 140 and b > r + 30 and b > g + 15


def has_selectable_troops(shot) -> bool:
    """Há tropas para enviar? (contadores / sliders com cor, não só zeros cinza)."""
    import numpy as np

    h, w = shot.shape[:2]
    x0, y0, x1, y1 = (
        int(w * TROOP_PANEL_ROI[0]),
        int(h * TROOP_PANEL_ROI[1]),
        int(w * TROOP_PANEL_ROI[2]),
        int(h * TROOP_PANEL_ROI[3]),
    )
    panel = shot[y0:y1, x0:x1]
    if panel.size == 0:
        return False
    r = panel[:, :, 0].astype(np.int16)
    g = panel[:, :, 1].astype(np.int16)
    b = panel[:, :, 2].astype(np.int16)
    # Barras/sliders verdes ou números claros com fundo de tropa selecionada
    green_bar = (g > 140) & (g > r + 25) & (g > b + 20)
    bright_ui = (r > 180) & (g > 180) & (b > 160)
    # Ícones de tropa costumam ter saturação
    colorful = (np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)) > 40
    if float(green_bar.mean()) > 0.004:
        return True
    if float(bright_ui.mean()) > 0.02 and float(colorful.mean()) > 0.08:
        return True
    # Sem marcha azul = provavelmente sem tropa / botão desabilitado
    return march_button_is_ready(shot)
