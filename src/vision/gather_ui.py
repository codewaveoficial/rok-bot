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
# Calibrado no LDPlayer 1280x720 (barra fica entre ~78% e ~93% da altura).
SEARCH_BAR_Y = 0.86
SEARCH_RESOURCE_ICONS: dict[str, tuple[float, float]] = {
    "food": (0.357, SEARCH_BAR_Y),
    "wood": (0.515, SEARCH_BAR_Y),
    "stone": (0.674, SEARCH_BAR_Y),
    "gold": (0.820, SEARCH_BAR_Y),
}
SEARCH_BARBARIAN_ICON = (0.206, SEARCH_BAR_Y)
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

# Fallback layout: quadrados azuis − / + (painel de busca fica à esquerda
# no LDPlayer 1280x720). Templates continuam sendo o caminho principal.
SEARCH_LEVEL_MINUS = (0.246, 0.571)
SEARCH_LEVEL_PLUS = (0.471, 0.571)
SEARCH_BUSCAR = (0.36, 0.67)
SEARCH_LEVEL_OFFSET_X = 0.135
SEARCH_LEVEL_OFFSET_Y = 0.105
# Após BUSCAR: nó costuma ficar no centro (OSROKBOT ManualClick 50,50)
SEARCH_NODE_CLICK = (0.50, 0.48)

# Após achar o nó: REUNIR (card) → Novas tropas (popup superior-direita) → Marchar
GATHER_BUTTON = (0.62, 0.64)
MARCH_BUTTON = (0.82, 0.88)
# Popup "Novas tropas" fica no alto à direita (log/foto: ~991,153 em 1280x720)
NEW_TROOP_SLOT = (0.77, 0.21)
MARCH_CLOSE = (0.93, 0.12)
# Cabeçalho/X do painel "Novas tropas" (modal que abre após REUNIR).
NOVAS_TROPAS_CLOSE = (0.871, 0.058)
NOVAS_TROPAS_HEADER_ROI = (0.40, 0.035, 0.60, 0.085)
NO_TROOPS_MSG_ROI = (0.44, 0.24, 0.86, 0.34)
NO_TROOPS_COUNT_ROI = (0.46, 0.67, 0.86, 0.75)
NO_TROOPS_BUTTON_ROI = (0.64, 0.83, 0.86, 0.90)
# Tutorial "Conselheiro" que cobre o card do primeiro ponto de recurso
# (leidian1, 30/12): cabeçalho azul "Conselheiro" + seta ">" no canto
# inferior direito do diálogo. O card (REUNIR) só aparece depois dos passos.
ADVISOR_HEADER_ROI = (0.64, 0.62, 0.90, 0.72)
ADVISOR_CONTINUE = (0.832, 0.92)
# Medido em 29/12/2026 no centro REAL do ícone (template -20 px no y):
# bloqueados: saturação 1,6–36,8 e pixels coloridos 0–23%;
# liberados: saturação 96,7–195,5 e pixels coloridos 60–91%.
# O layout fixo fica ~21 px à direita do ícone real; a Madeira da leidian1
# dava 96,7/63% no layout e 105,7/66% no ícone. Os limiares têm folga para os
# dois modos (com e sem hit de template).
RESOURCE_ICON_SAT_MIN = 70.0
RESOURCE_ICON_COLORFUL_MIN = 0.45
TROOP_PANEL_ROI = (0.02, 0.18, 0.42, 0.88)
# Template `gather.png` = "Novas tropas"; `reunir.png` = botão REUNIR do painel do nó
NEW_TROOPS_TEMPLATES = ("gather",)
REUNIR_TEMPLATES = ("reunir",)


def find_search_buscar(
    shot, prefer_near: tuple[int, int] | None = None
) -> tuple[int, int] | None:
    """Centro do botão azul/ciano BUSCAR — painel central (evita missões/HUD)."""
    import cv2
    import numpy as np

    h, w = shot.shape[:2]
    # Faixa do botão BUSCAR real (~y 0.64–0.71). A faixa antiga (0.48–0.86)
    # pegava azuis do chat/mapa em y≈561 (0.779) — no card do nó/mapa o
    # detector "via" um BUSCAR que não existia e achava o painel aberto.
    x0, y0 = int(w * 0.28), int(h * 0.58)
    x1, y1 = int(w * 0.72), int(h * 0.76)
    region = shot[y0:y1, x0:x1]
    if region.size == 0:
        return None
    r = region[:, :, 0].astype(np.int16)
    g = region[:, :, 1].astype(np.int16)
    b = region[:, :, 2].astype(np.int16)
    # RoK: BUSCAR pode ser azul clássico OU ciano (G ≈ B)
    mask = (
        ((b > 110) & (b > r + 15) & (b >= g - 25) & (g > r + 3) & (r < 210))
        | ((b > 130) & (b > r + 30) & (b > g + 5) & (r < 170))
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
        if area < 180:
            continue
        # BUSCAR é retângulo largo (não −/+ nem lupa)
        if bw < 65 or bh < 16 or bh > bw * 0.75:
            continue
        if bw > int(w * 0.45):
            continue
        cx = int(cents[i, 0]) + x0
        cy = int(cents[i, 1]) + y0
        score = float(area) + bw * 5.0 - abs(cents[i, 0] - mid) * 1.2
        if prefer_near is not None:
            dist = abs(cx - prefer_near[0]) + abs(cy - prefer_near[1])
            score -= dist * 0.8
            score += max(0, cy - prefer_near[1]) * 0.5  # prefere um pouco abaixo
        if score > best_score:
            best_score = score
            best = (cx, cy)
    if best is None:
        return None
    # BUSCAR fica centralizado no painel (x≈0.50w). A faixa larga antiga
    # (0.30–0.70w) pegava o botão REUNIR à direita (centro ~0.68w) depois que o
    # painel fechava — o "BUSCAR retry via cor" clicava no REUNIR e o fluxo
    # saía do roteiro (abria "Novas tropas" e não achava mais o REUNIR).
    if not (0.38 * w <= best[0] <= 0.62 * w):
        return None
    if not (0.58 * h <= best[1] <= 0.76 * h):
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
    # Painel claro atrás do slider. O card do nó (com REUNIR) também tem uma
    # área branca e mapa verde ao redor, mas cobre só ~0,32 da região; o painel
    # de busca real é ~0,60. O limiar antigo (0,08) dava positivo em quase
    # qualquer tela e fazia o bot achar que o painel continuava aberto após o
    # BUSCAR — reclicando BUSCAR e fechando o card do nó.
    light = (r > 175) & (g > 170) & (b > 160)
    return float(green.mean()) > 0.012 and float(light.mean()) > 0.45


def looks_like_search_panel(shot) -> bool:
    """Painel de busca aberto — exige sinal forte (BUSCAR ou barra de recursos).

    Não usa só 'painel claro + ciano' (falso positivo no mapa sem lupa).
    """
    if find_search_buscar(shot) is not None:
        return True
    if _search_resource_bar_visible(shot) and _search_level_slider_visible(shot):
        return True
    return False


def is_search_panel_really_open(shot, matcher=None) -> bool:
    """Confirmação forte: evita falso positivo no mapa após BUSCAR.

    Exige template search_buscar bom (em qualquer posição — o painel segue o
    recurso selecionado; Ouro fica à direita, ~0,80w) OU (BUSCAR cor + −/+).
    """
    h, w = shot.shape[:2]
    # 1) Template do BUSCAR: específico (>=0,99 no painel real; <=0,56 em
    # cards/mapa), então pode procurar na tela toda sem confundir com REUNIR.
    if matcher is not None and getattr(matcher, "has_template", lambda _n: False)(
        "search_buscar"
    ):
        m = matcher.find(
            shot,
            "search_buscar",
            threshold=0.78,
            allow_small=True,
        )
        if (
            m is not None
            and 0.06 * w <= m.center[0] <= 0.94 * w
            and 0.45 * h <= m.center[1] <= 0.90 * h
        ):
            return True

    buscar = find_search_buscar(shot)
    if buscar is None:
        return False
    # 2) Cor do BUSCAR + botões −/+ acima dele
    pair = find_search_level_controls(shot, buscar=buscar)
    if pair is not None:
        return True
    # 3) Barra de recursos + slider
    return _search_resource_bar_visible(shot) and _search_level_slider_visible(shot)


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
            item["level"] = max(1, min(lvl, 12))
        out.append(item)
    return out


def resource_selection(raw: Any) -> dict[str, dict[str, Any]]:
    """Agrega as 5 filas do config numa seleção por recurso (para a GUI).

    A aba Coletas mostra um cartão por recurso (Comida/Madeira/Pedra/Ouro).
    Configs antigas podiam ter o mesmo recurso em mais de uma fila; aqui
    prevalece a primeira fila ATIVA daquele recurso ou, se nenhuma estiver
    ativa, o nível da primeira ocorrência (para o nível não se perder ao
    desmarcar).
    """
    queues = normalize_gather_queues(raw)
    out: dict[str, dict[str, Any]] = {
        res: {"enabled": False, "level": 1} for res in GATHER_RESOURCES
    }
    first_level: dict[str, int] = {}
    for q in queues:
        res = str(q.get("resource", "food"))
        if res not in GATHER_RESOURCES:
            res = "food"
        level = max(1, min(12, int(q.get("level", 1) or 1)))
        first_level.setdefault(res, level)
        if q.get("enabled") and not out[res]["enabled"]:
            out[res] = {"enabled": True, "level": level}
    for res in GATHER_RESOURCES:
        if not out[res]["enabled"]:
            out[res]["level"] = first_level.get(res, 1)
    return out


def queues_from_resource_selection(selection: dict[str, Any]) -> list[dict[str, Any]]:
    """Monta as 5 filas do worker a partir da seleção por recurso da GUI.

    Ordem fixa Comida → Madeira → Pedra → Ouro (os ativos são executados nessa
    ordem pelo GatherTask); a 5ª fila fica sobrando, desativada.
    """
    raw: list[dict[str, Any]] = []
    for res in GATHER_RESOURCES:
        item = selection.get(res) if isinstance(selection, dict) else None
        if not isinstance(item, dict):
            item = {}
        try:
            level = int(item.get("level", 1))
        except (TypeError, ValueError):
            level = 1
        raw.append(
            {
                "enabled": bool(item.get("enabled", False)),
                "resource": res,
                "level": max(1, min(12, level)),
            }
        )
    raw.append({"enabled": False, "resource": "food", "level": 1})
    return normalize_gather_queues(raw)


def levels_to_try(target: int) -> tuple[int, ...]:
    """Níveis a tentar, do pedido até o 1.

    Se não houver campo do recurso no nível escolhido, o bot tenta os níveis
    abaixo (ex.: madeira nv. 5 → 4 → 3 → 2 → 1) antes de desistir da fila.
    """
    return tuple(range(max(1, min(12, int(target))), 0, -1))


def enabled_gather_queues(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """Filas ativas a partir do config da conta/global."""
    queues = normalize_gather_queues(
        cfg.get("gather_queues") or cfg.get("gather_slots")
    )
    return [q for q in queues if q.get("enabled")]


# Widget de marchas no canto superior direito (1280x720):
# - botão azul de expandir em ~(1176, 145), visível quando há alguma marcha;
# - ao tocar, abre o painel "Tropas" com os status "Coleta mm:ss" /
#   "A caminho de coletar mm:ss" de cada marcha de coleta.
MARCH_QUEUE_TOGGLE_ROI = (0.88, 0.16, 0.97, 0.24)
TROOPS_PANEL_HEADER_ROI = (0.13, 0.075, 0.87, 0.14)
# Barras de progresso das marchas de coleta (status "Coleta mm:ss")
TROOPS_PANEL_BARS_ROI = (0.38, 0.36, 0.72, 0.80)


def find_march_queue_toggle(shot) -> tuple[int, int] | None:
    """Centro do botão azul de expandir a lista de marchas (canto sup. direito).

    Retorna None quando não há widget de marchas (nenhuma marcha ativa).

    O filtro de forma é importante: medido em capturas reais 1280x720, o
    widget é um quadrado azul compacto de ~27x28 px (área ~735, preenchimento
    ~0,97) em torno de (1179,147). Já na tela de login o céu azul/ícone de
    diagnóstico de rede formava um blob grande (115x57, área 3400-5500) ou uma
    mancha de preenchimento ~0,5 no mesmo canto — e era confundido com o
    widget, fazendo o bot tocar no lugar errado. Exigimos tamanho, forma e
    posição compatíveis com o widget real.
    """
    import cv2
    import numpy as np

    h, w = shot.shape[:2]
    rx0 = int(w * MARCH_QUEUE_TOGGLE_ROI[0])
    ry0 = int(h * MARCH_QUEUE_TOGGLE_ROI[1])
    rx1 = int(w * MARCH_QUEUE_TOGGLE_ROI[2])
    ry1 = int(h * MARCH_QUEUE_TOGGLE_ROI[3])
    region = shot[ry0:ry1, rx0:rx1]
    if region.size == 0:
        return None
    r = region[:, :, 0].astype(np.int16)
    g = region[:, :, 1].astype(np.int16)
    b = region[:, :, 2].astype(np.int16)
    mask = ((b > 150) & (b > r + 40) & (g > r + 10)).astype(np.uint8) * 255
    n, _labels, stats, cents = cv2.connectedComponentsWithStats(mask, connectivity=8)
    best: tuple[int, int] | None = None
    best_area = 0
    near_x = w * 0.921
    near_y = h * 0.204
    for i in range(1, n):
        area = int(stats[i, cv2.CC_STAT_AREA])
        bw = int(stats[i, cv2.CC_STAT_WIDTH])
        bh = int(stats[i, cv2.CC_STAT_HEIGHT])
        if area < 300 or area > 1600 or area <= best_area:
            continue
        if not (18 <= bw <= 48 and 18 <= bh <= 48):
            continue
        if area / float(bw * bh) < 0.80:
            continue
        cx = float(cents[i, 0]) + rx0
        cy = float(cents[i, 1]) + ry0
        if ((cx - near_x) ** 2 + (cy - near_y) ** 2) ** 0.5 > 30.0:
            continue
        best_area = area
        best = (int(cx), int(cy))
    return best


def troops_panel_open(shot) -> bool:
    """True se o painel "Tropas" (lista de marchas) está aberto.

    O painel tem um cabeçalho claro (pergaminho) no topo central; na cidade ou
    no mapa normais essa faixa é escura/colorida. Medido ao vivo: painel
    aberto → ~93% de pixels claros e brilho médio ~185; cidade → ~20% / ~155.
    """
    h, w = shot.shape[:2]
    x0 = int(w * TROOPS_PANEL_HEADER_ROI[0])
    y0 = int(h * TROOPS_PANEL_HEADER_ROI[1])
    x1 = int(w * TROOPS_PANEL_HEADER_ROI[2])
    y1 = int(h * TROOPS_PANEL_HEADER_ROI[3])
    region = shot[y0:y1, x0:x1]
    if region.size == 0:
        return False
    gray = region.mean(axis=2)
    bright = float((gray > 160).mean())
    return bright > 0.55 and float(gray.mean()) > 140


def troops_panel_gather_bars(shot) -> int:
    """Linhas com barra verde de progresso no painel "Tropas".

    As barras de coleta têm verde forte e azul quase zero (RGB ~65,160,3), o
    que as separa do gramado e dos ícones. Usado junto com o OCR: o OCR pode
    embaralhar o texto "Coleta" de alguma linha, mas as barras continuam lá.
    Retorna quantas linhas têm >=20 px dessa cor (0 = nenhuma barra visível).
    """
    import numpy as np

    h, w = shot.shape[:2]
    x0 = int(w * TROOPS_PANEL_BARS_ROI[0])
    y0 = int(h * TROOPS_PANEL_BARS_ROI[1])
    x1 = int(w * TROOPS_PANEL_BARS_ROI[2])
    y1 = int(h * TROOPS_PANEL_BARS_ROI[3])
    region = shot[y0:y1, x0:x1]
    if region.size == 0:
        return 0
    r = region[:, :, 0].astype(np.int16)
    g = region[:, :, 1].astype(np.int16)
    b = region[:, :, 2].astype(np.int16)
    mask = (g > 110) & (g > r + 30) & (b < 80)
    rows = mask.sum(axis=1)
    return int((rows >= 20).sum())


# ---------------------------------------------------------------------------
# Identificação das marchas de coleta por recurso
#
# Cada linha "Coleta mm:ss" tem:
#   - barra verde de progresso à direita  → dá a LINHA (e o y);
#   - miniatura do nó à esquerda          → dá o RECURSO
#     (fazenda/comida, toras/madeira, pedreira/pedra, mina/ouro).
# As linhas "A caminho de coletar" ainda não têm barra: o recurso vem do texto
# do alvo ("Nv. 2 Terra de Cultivo"). É isso que permite, havendo uma coleta
# ativa, enviar apenas as filas que faltam em vez de pular todas.
# ---------------------------------------------------------------------------
TROOPS_THUMB_ROI = (0.125, 0.25, 0.28, 0.88)
# A miniatura do nó muda com o tema/era da conta ("Idade do Aço" = nós
# azulados; "Idade das Trevas" = tan/ruínas). Guardamos variantes por
# recurso; o classificador usa a de maior score.
TROOPS_RESOURCE_TEMPLATES: dict[str, tuple[str, ...]] = {
    "food": ("troops_food", "troops_food_dark"),
    # Madeira tem DUAS artes no tema Trevas (ambas observadas em nv.2):
    # a original (17:10) e uma variante ligeiramente maior/deslocada (19:02).
    # Sem a segunda, a linha ficava "não reconhecida" (score 0.671) e o bot
    # (corretamente) não enviava filas.
    "wood": ("troops_wood", "troops_wood_dark", "troops_wood_dark2"),
    "stone": ("troops_stone", "troops_stone_dark"),
    "gold": ("troops_gold",),
}
TROOPS_THUMB_THRESHOLD = 0.80
# Faixa vertical da miniatura em relação à barra verde da mesma linha.
# Medido nas capturas reais: barras em y≈268/412/556; miniatura ~72–94 px
# acima do topo da barra e termina pouco depois do topo dela.
TROOPS_THUMB_ABOVE_BAR = 100
TROOPS_THUMB_BELOW_BAR = 34

# Nomes dos nós de recurso no texto do alvo ("Nv. 2 Terra de Cultivo").
TROOPS_TARGET_KEYWORDS: dict[str, tuple[str, ...]] = {
    "food": ("terra de cultivo", "cultivo", "farmland"),
    "wood": ("campo madeireiro", "madeireiro", "lumber mill"),
    "stone": ("deposito de pedra", "pedra", "stone deposit"),
    "gold": ("deposito de ouro", "mina de ouro", "ouro", "gold deposit"),
}

_TROOPS_TEMPLATE_CACHE: dict[str, Any] = {}


def troops_panel_gather_bar_boxes(shot) -> list[tuple[int, int, int, int]]:
    """Caixas (x, y, w, h) das barras verdes de progresso no painel "Tropas".

    Cada marcha "Coleta mm:ss" tem uma barra; a quantidade de barras é o
    número de linhas coletando. Diferente de ``troops_panel_gather_bars``
    (que conta linhas de pixels e serve só para "há coleta?"), aqui cada
    barra é um blob conectado e vira uma linha identificável.
    """
    import cv2
    import numpy as np

    h, w = shot.shape[:2]
    x0 = int(w * TROOPS_PANEL_BARS_ROI[0])
    y0 = int(h * TROOPS_PANEL_BARS_ROI[1])
    x1 = int(w * TROOPS_PANEL_BARS_ROI[2])
    y1 = int(h * TROOPS_PANEL_BARS_ROI[3])
    region = shot[y0:y1, x0:x1]
    if region.size == 0:
        return []
    r = region[:, :, 0].astype(np.int16)
    g = region[:, :, 1].astype(np.int16)
    b = region[:, :, 2].astype(np.int16)
    # Limiar mais folgado que o de ``troops_panel_gather_bars``: no começo de
    # uma coleta longa (ex.: Ouro ~2 h) a barra verde é só um sliver de
    # 7–11 px de largura. A ROI das barras é apenas painel azul + preenchimento
    # verde, então não há outro verde para confundir.
    mask = ((g > 95) & (g > r + 20) & (b < 90)).astype(np.uint8)
    n, _labels, stats, _cents = cv2.connectedComponentsWithStats(mask, connectivity=8)
    boxes: list[tuple[int, int, int, int]] = []
    for i in range(1, n):
        bx = int(stats[i, cv2.CC_STAT_LEFT]) + x0
        by = int(stats[i, cv2.CC_STAT_TOP]) + y0
        bw = int(stats[i, cv2.CC_STAT_WIDTH])
        bh = int(stats[i, cv2.CC_STAT_HEIGHT])
        area = int(stats[i, cv2.CC_STAT_AREA])
        # A barra real tem ~18 px de altura (sliver no início: ~7–11 x 17).
        # Pontinhos verdes de 3x6 (texto/ícone/borda) não são barra: exigir
        # altura e área de barra evita contar a MESMA linha várias vezes
        # (bug ao vivo: 2 marchas viravam 5 linhas → Madeira 4).
        if area < 40 or bw < 2 or bh < 12 or bh > 30:
            continue
        boxes.append((bx, by, bw, bh))
    boxes.sort(key=lambda box: (box[1], box[0]))
    # Agrupa por linha: blobs com o mesmo y (ex.: barra cheia + fragmentos
    # verdes do texto) valem UMA linha. Mantém o maior blob (a barra).
    rows: list[tuple[int, int, int, int]] = []
    for bx, by, bw, bh in boxes:
        cy = by + bh / 2.0
        if rows:
            ry = rows[-1][1] + rows[-1][3] / 2.0
            if abs(cy - ry) <= 50.0:
                if bw * bh > rows[-1][2] * rows[-1][3]:
                    rows[-1] = (bx, by, bw, bh)
                continue
        rows.append((bx, by, bw, bh))
    return rows


def troops_panel_gather_bar_count(shot) -> int:
    """Quantas marchas "Coleta" (barras verdes) aparecem no painel."""
    return len(troops_panel_gather_bar_boxes(shot))


def _troops_resource_templates() -> dict[str, list[Any]]:
    """Carrega (e cacheia) as miniaturas de recurso do painel "Tropas".

    Cada recurso pode ter mais de uma variante (tema/era).
    """
    import cv2

    from src.paths import ASSETS

    out: dict[str, list[Any]] = {}
    for resource, names in TROOPS_RESOURCE_TEMPLATES.items():
        tpls: list[Any] = []
        for name in names:
            if name not in _TROOPS_TEMPLATE_CACHE:
                path = ASSETS / "pt" / f"{name}.png"
                if not path.is_file():
                    # Sem o asset: a linha fica "não identificada", sem poluir
                    # o console com o aviso do OpenCV.
                    _TROOPS_TEMPLATE_CACHE[name] = None
                else:
                    img = cv2.imread(str(path), cv2.IMREAD_COLOR)
                    _TROOPS_TEMPLATE_CACHE[name] = (
                        cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
                        if img is not None
                        else None
                    )
            tpl = _TROOPS_TEMPLATE_CACHE[name]
            if tpl is not None:
                tpls.append(tpl)
        if tpls:
            out[resource] = tpls
    return out


def _resource_target_counts(text: str) -> dict[str, int]:
    """Conta ocorrências de nomes de recurso no texto do alvo (OCR)."""
    import re

    normalized = text or ""
    counts: dict[str, int] = {}
    for resource, words in TROOPS_TARGET_KEYWORDS.items():
        # Alternativas mais longas primeiro: "deposito de pedra" antes de
        # "pedra" para não contar a mesma ocorrência duas vezes.
        pattern = "|".join(
            re.escape(word) for word in sorted(words, key=len, reverse=True)
        )
        counts[resource] = len(re.findall(pattern, normalized))
    return counts


def _troops_path_row_hints(text: str) -> int:
    """"A caminho de coletar": linhas de coleta que ainda não têm barra."""
    import re

    normalized = text or ""
    return max(
        len(re.findall(r"caminho", normalized)),
        len(re.findall(r"coletar", normalized)),
    )


def _troops_coleta_row_hints(text: str) -> int:
    """Ocorrências do status "Coleta"/"Coletando" (não "coletar")."""
    import re

    return len(re.findall(r"\bcoleta(?:ndo)?\b", text or ""))


def classify_troops_panel(
    shot, text: str = "", *, threshold: float = TROOPS_THUMB_THRESHOLD
) -> dict[str, Any]:
    """Classifica as marchas de coleta do painel "Tropas" por recurso.

    Retorno (dict):
      bars         número de linhas "Coleta" (barras verdes);
      bar_rows     detalhe por linha: recurso reconhecido, score e y;
      by_resource  contagem de marchas ativas por recurso (coletando + a caminho);
      path_rows    linhas "A caminho de coletar";
      unknown      linhas de coleta que não consegui identificar;
      total        total de marchas de coleta ativas (barras + a caminho).

    ``unknown > 0`` significa que NÃO dá para afirmar quais recursos já estão
    ativos: o chamador deve agir com cautela (não enviar filas às cegas).
    """
    import cv2

    bars = troops_panel_gather_bar_boxes(shot)
    templates = _troops_resource_templates()
    h, w = shot.shape[:2]
    rx0 = int(w * TROOPS_THUMB_ROI[0])
    rx1 = int(w * TROOPS_THUMB_ROI[2])
    ry0 = int(h * TROOPS_THUMB_ROI[1])
    ry1 = int(h * TROOPS_THUMB_ROI[3])

    by_resource = {resource: 0 for resource in GATHER_RESOURCES}
    rows: list[dict[str, Any]] = []
    unknown = 0
    for bx, by, bw, bh in bars:
        top = max(ry0, by - TROOPS_THUMB_ABOVE_BAR)
        bottom = min(ry1, by + TROOPS_THUMB_BELOW_BAR)
        region = shot[top:bottom, rx0:rx1]
        best_res: str | None = None
        best_score = -1.0
        best_at: tuple[int, int] | None = None
        if region.size:
            for resource, tpl_list in templates.items():
                for tpl in tpl_list:
                    if (
                        tpl.shape[0] > region.shape[0]
                        or tpl.shape[1] > region.shape[1]
                    ):
                        continue
                    result = cv2.matchTemplate(region, tpl, cv2.TM_CCOEFF_NORMED)
                    _min_val, max_val, _min_loc, max_loc = cv2.minMaxLoc(result)
                    if max_val > best_score:
                        best_res = resource
                        best_score = float(max_val)
                        best_at = (
                            rx0 + int(max_loc[0]),
                            top + int(max_loc[1]),
                        )
        if best_res is not None and best_score >= threshold:
            by_resource[best_res] += 1
            rows.append(
                {
                    "kind": "coleta",
                    "resource": best_res,
                    "score": round(best_score, 3),
                    "y": by,
                    "at": best_at,
                }
            )
        else:
            unknown += 1
            rows.append(
                {
                    "kind": "coleta",
                    "resource": None,
                    "score": round(best_score, 3) if best_score >= 0 else None,
                    "y": by,
                    "at": best_at,
                }
            )

    targets = _resource_target_counts(text)
    target_total = sum(targets.values())
    path_hints = _troops_path_row_hints(text)
    # O status "caminho"/"coletar" é a contagem confiável de linhas a caminho.
    # O OCR pode duplicar o NOME do alvo (ex.: "nv. 2 campo madeireiro" lido
    # duas vezes); usar o total de nomes inflava Madeira para 2 e não pode.
    path_rows = path_hints if path_hints > 0 else target_total
    remaining = path_rows
    for resource, count in targets.items():
        take = min(count, remaining)
        if take > 0:
            by_resource[resource] += take
            remaining -= take
    if remaining > 0:
        # Há linha "a caminho" sem o nome do recurso do alvo reconhecido.
        unknown += remaining
    if not bars and _troops_coleta_row_hints(text) and not path_hints:
        # OCR viu "Coleta" mas as barras verdes não apareceram: sem a linha
        # não dá para casar a miniatura; conta como não identificado.
        unknown += _troops_coleta_row_hints(text)

    total = len(bars) + path_rows
    return {
        "bars": len(bars),
        "bar_rows": rows,
        "by_resource": {r: c for r, c in by_resource.items() if c},
        "path_rows": path_rows,
        "targets": {r: c for r, c in targets.items() if c},
        "unknown": int(unknown),
        "total": int(total),
        "text": text or "",
    }


def find_reunir_button(
    shot, node: tuple[int, int] | None = None
) -> tuple[int, int] | None:
    """Botão azul largo REUNIR no painel branco do nó."""
    hit, _dbg = find_reunir_button_debug(shot, node=node)
    return hit


def find_reunir_button_debug(
    shot, node: tuple[int, int] | None = None
) -> tuple[tuple[int, int] | None, list[str]]:
    """Igual a find_reunir_button, mas devolve linhas de diagnóstico."""
    import cv2
    import numpy as np

    dbg: list[str] = []
    h, w = shot.shape[:2]
    # O card do nó fica na metade de baixo: a faixa 0.22–0.34 é a barra de
    # eventos do topo, que já fez o bot "reunir" num ícone de evento.
    x0, y0 = int(w * 0.22), int(h * 0.34)
    x1, y1 = int(w * 0.92), int(h * 0.88)
    region = shot[y0:y1, x0:x1]
    if region.size == 0:
        dbg.append("região vazia")
        return None, dbg

    r = region[:, :, 0].astype(np.int16)
    g = region[:, :, 1].astype(np.int16)
    b = region[:, :, 2].astype(np.int16)
    mask = (
        ((b > 110) & (b > r + 15) & (b >= g - 25) & (g > r + 3) & (r < 210))
        | ((b > 130) & (b > r + 30) & (b > g + 5) & (r < 170))
    ).astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8), iterations=2)
    n, _lab, stats, cents = cv2.connectedComponentsWithStats(mask, connectivity=8)

    best = None
    best_score = -1.0
    considered = 0
    for i in range(1, n):
        area = int(stats[i, cv2.CC_STAT_AREA])
        bw = int(stats[i, cv2.CC_STAT_WIDTH])
        bh = int(stats[i, cv2.CC_STAT_HEIGHT])
        if area < 400 or area > 30000:
            continue
        if bw < 80 or bh < 20 or bh > 110:
            continue
        if bh > bw * 0.60:
            continue
        if bw > int(w * 0.58):
            continue
        cx = int(cents[i, 0]) + x0
        cy = int(cents[i, 1]) + y0

        # Fundo claro do painel acima do botão
        ay0 = max(0, cy - int(h * 0.14))
        ay1 = max(0, cy - int(h * 0.015))
        ax0 = max(0, cx - int(bw * 0.4))
        ax1 = min(w, cx + int(bw * 0.4))
        above = shot[ay0:ay1, ax0:ax1]
        light = 0.0
        if above.size:
            am = above.mean(axis=(0, 1))
            light = float((am[0] + am[1] + am[2]) / 3.0)

        # Lupa canto inferior esquerdo
        if cx < w * 0.20 and cy > h * 0.68:
            continue

        considered += 1
        score = float(area) + bw * 4.0 + max(0.0, light - 120) * 2.5
        # Painel claro reforça (REUNIR fica na base do card branco)
        if light >= 150:
            score += 80
        elif light < 110:
            score -= 120
        if node is not None:
            score -= abs(cx - node[0]) * 0.12
            score += max(0, cy - node[1]) * 0.2
        dbg.append(
            f"cand#{considered} ({cx},{cy}) {bw}x{bh} area={area} "
            f"light={light:.0f} score={score:.0f}"
        )
        if score > best_score:
            best_score = score
            best = (cx, cy)

    if best is None:
        dbg.append(f"nenhum candidato (blobs azuis largos na ROI; n={n - 1})")
    else:
        dbg.append(f"melhor={best} score={best_score:.0f}")
    return best, dbg


def find_novas_tropas_button(shot) -> tuple[int, int] | None:
    """Popup 'Novas tropas' — botão ciano no alto à direita (após REUNIR)."""
    import cv2
    import numpy as np

    h, w = shot.shape[:2]
    # Região do popup (foto: ~0.77, 0.21)
    x0, y0 = int(w * 0.55), int(h * 0.05)
    x1, y1 = int(w * 0.95), int(h * 0.45)
    region = shot[y0:y1, x0:x1]
    if region.size == 0:
        return None
    r = region[:, :, 0].astype(np.int16)
    g = region[:, :, 1].astype(np.int16)
    b = region[:, :, 2].astype(np.int16)
    mask = (
        ((b > 115) & (b > r + 18) & (b >= g - 22) & (g > r + 5) & (r < 200))
        | ((b > 140) & (b > r + 35) & (b > g + 8) & (r < 160))
    ).astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8), iterations=2)
    n, _lab, stats, cents = cv2.connectedComponentsWithStats(mask, connectivity=8)
    best = None
    best_score = -1.0
    for i in range(1, n):
        area = int(stats[i, cv2.CC_STAT_AREA])
        bw = int(stats[i, cv2.CC_STAT_WIDTH])
        bh = int(stats[i, cv2.CC_STAT_HEIGHT])
        if area < 500 or bw < 90 or bh < 22 or bh > 90:
            continue
        if bh > bw * 0.55:
            continue
        cx = int(cents[i, 0]) + x0
        cy = int(cents[i, 1]) + y0
        # Fundo claro do card acima/ao redor
        ay0 = max(0, cy - int(h * 0.08))
        ay1 = max(0, cy - 4)
        ax0 = max(0, cx - int(bw * 0.4))
        ax1 = min(w, cx + int(bw * 0.4))
        above = shot[ay0:ay1, ax0:ax1]
        light = float(above.mean()) if above.size else 0.0
        score = float(area) + bw * 3.0 + max(0.0, light - 140) * 2.0
        if score > best_score:
            best_score = score
            best = (cx, cy)
    return best


def find_march_button_color(shot) -> tuple[int, int] | None:
    """Centro do botão amarelo/laranja MARCHAR (canto inferior direito)."""
    import cv2
    import numpy as np

    h, w = shot.shape[:2]
    x0, y0 = int(w * 0.62), int(h * 0.72)
    x1, y1 = int(w * 0.98), int(h * 0.98)
    region = shot[y0:y1, x0:x1]
    if region.size == 0:
        return None
    r = region[:, :, 0].astype(np.int16)
    g = region[:, :, 1].astype(np.int16)
    b = region[:, :, 2].astype(np.int16)
    mask = (
        (r > 160) & (g > 110) & (b < 120) & (r > b + 50) & (g > b + 30)
    ).astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8), iterations=2)
    n, _lab, stats, cents = cv2.connectedComponentsWithStats(mask, connectivity=8)
    best = None
    best_area = 0
    for i in range(1, n):
        area = int(stats[i, cv2.CC_STAT_AREA])
        bw = int(stats[i, cv2.CC_STAT_WIDTH])
        bh = int(stats[i, cv2.CC_STAT_HEIGHT])
        if area < 400 or bw < 60 or bh < 28:
            continue
        if area > best_area:
            best_area = area
            best = (int(cents[i, 0]) + x0, int(cents[i, 1]) + y0)
    return best


def _march_panel_structure(shot) -> bool:
    """Estrutura do painel de tropas: botão ciano + lista escura à esquerda.

    Ignora o MARCHAR (que pode ser amarelo ou cinza); é o sinal que distingue
    o painel aberto de um mapa/cidade com a âncora do botão em cinza.
    """
    import numpy as np

    h, w = shot.shape[:2]
    # Faixa inferior central: botão "Novas tropas" (ciano)
    band = shot[int(h * 0.70) : int(h * 0.92), int(w * 0.30) : int(w * 0.70)]
    if band.size == 0:
        return False
    r = band[:, :, 0].astype(np.int16)
    g = band[:, :, 1].astype(np.int16)
    b = band[:, :, 2].astype(np.int16)
    cyan = (b > 130) & (g > 120) & (b > r + 25) & (g > r + 10) & (r < 180)
    if float(cyan.mean()) < 0.02:
        return False
    # Lista de tropas à esquerda (painel opaco)
    panel = shot[
        int(h * TROOP_PANEL_ROI[1]) : int(h * TROOP_PANEL_ROI[3]),
        int(w * TROOP_PANEL_ROI[0]) : int(w * TROOP_PANEL_ROI[2]),
    ]
    if panel.size == 0:
        return False
    avg = float(panel.mean())
    return 45 < avg < 175


def looks_like_march_panel(shot) -> bool:
    """Painel de destacamento aberto: MARCHAR amarelo ou Novas tropas ciano."""
    if find_march_button_color(shot) is not None:
        return True
    return _march_panel_structure(shot)


def march_button_is_ready(shot) -> bool:
    """True se MARCHAR está amarelo/laranja (clicável), não cinza."""
    pt = find_march_button_color(shot)
    if pt is None:
        return False
    h, w = shot.shape[:2]
    mx, my = pt
    rad = 12
    patch = shot[max(0, my - rad) : min(h, my + rad), max(0, mx - rad) : min(w, mx + rad)]
    if patch.size == 0:
        return False
    m = patch.mean(axis=(0, 1))
    r, g, b = float(m[0]), float(m[1]), float(m[2])
    # Amarelo vivo = pronto; cinza = desabilitado
    return r > 150 and g > 100 and r > b + 40 and g > b + 20


def troop_panel_visible(shot) -> bool:
    """Lista de tropas visível (barras verdes/UI clara) — sem olhar o botão MARCHAR.

    ``has_selectable_troops`` cai no ``march_button_is_ready`` como último
    recurso, o que volta a ser verdade com um amarelo qualquer do mapa. Esta
    versão serve para confirmar que o painel de tropas está mesmo na tela.
    """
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
    green_bar = (g > 140) & (g > r + 25) & (g > b + 20)
    bright_ui = (r > 180) & (g > 180) & (b > 160)
    colorful = (np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)) > 40
    if float(green_bar.mean()) > 0.004:
        return True
    return float(bright_ui.mean()) > 0.02 and float(colorful.mean()) > 0.08


def has_selectable_troops(shot) -> bool:
    """Há tropas para enviar? (contadores / sliders com cor, não só zeros cinza)."""
    if troop_panel_visible(shot):
        return True
    return march_button_is_ready(shot)


def is_novas_tropas_panel(shot) -> bool:
    """True se o modal "Novas tropas" está aberto (título no cabeçalho)."""
    try:
        from src.vision.locator import Roi
        from src.vision.ocr_buttons import ocr_available, read_text

        if not ocr_available():
            return False
        text = read_text(
            shot, roi=Roi(*NOVAS_TROPAS_HEADER_ROI), psm=6, otsu=False
        )
        compact = "".join(ch for ch in text if ch.isalpha())
        return "novastropas" in compact
    except Exception:
        return False


def is_advisor_tutorial(shot) -> bool:
    """True se o tutorial do "Conselheiro" está cobrindo o card do nó.

    Ao encontrar o primeiro ponto de recurso (leidian1, 30/12), o jogo mostra
    um tutorial de 4 passos com a seta ">" no canto inferior direito do
    diálogo; o card com REUNIR só aparece depois de avançar. O OCR do
    cabeçalho lê "Conselheiro" nas capturas reais e fica vazio no card, no
    mapa, no modal e no painel de busca.
    """
    try:
        from src.vision.locator import Roi
        from src.vision.ocr_buttons import ocr_available, read_text

        if not ocr_available():
            return False
        text = read_text(shot, roi=Roi(*ADVISOR_HEADER_ROI), psm=6, otsu=False)
        compact = "".join(ch for ch in text if ch.isalpha()).lower()
        return "conselheiro" in compact
    except Exception:
        return False


def no_troops_to_send(shot) -> bool:
    """True quando o painel "Novas tropas" diz que não há tropas/unidades.

    O botão MARCHAR continua laranja mesmo com "Sem unidades", então a cor
    sozinha não serve. O texto do modal é a fonte de verdade:
    "Nenhuma tropa para enviar em marcha" / "Unidades: 0/11.000" / "Sem unidades".
    """
    try:
        from src.vision.locator import Roi
        from src.vision.ocr_buttons import ocr_available, read_text

        if not ocr_available():
            return False
        msg = read_text(shot, roi=Roi(*NO_TROOPS_MSG_ROI), psm=6)
        compact = " ".join(msg.split())
        if any(
            phrase in compact
            for phrase in (
                "nenhuma tropa",
                "sem unidades",
                "no troops",
                "no units",
                "none selected",
            )
        ):
            return True
        import re

        count = read_text(shot, roi=Roi(*NO_TROOPS_COUNT_ROI), psm=6)
        if re.search(r"(unidades|units)\s*:?\s*0\s*/", count):
            return True
        button = read_text(shot, roi=Roi(*NO_TROOPS_BUTTON_ROI), psm=6)
        if "sem unidades" in button or "no units" in button:
            return True
    except Exception:
        return False
    return False


def find_novas_tropas_close(shot) -> tuple[int, int] | None:
    """X seguro do modal "Novas tropas" (só com o título confirmado).

    O X fica no canto superior direito do modal (fora da área de eventos do
    jogo, que fica atrás dele). O detector genérico de X às vezes acha pequenos
    "x" no texto; aqui ampliamos apenas a faixa do cabeçalho e, se o desenho
    falhar, usamos a coordenada fixa do modal já confirmado pelo título.
    """
    if not is_novas_tropas_panel(shot):
        return None
    try:
        import cv2

        from src.vision.close_button import find_close_buttons

        h, w = shot.shape[:2]
        x0, y0 = int(w * 0.80), 0
        x1, y1 = int(w * 0.95), int(h * 0.15)
        crop = shot[y0:y1, x0:x1]
        if crop.size:
            scaled = cv2.resize(crop, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)
            hits = find_close_buttons(scaled, max_y=1.0, min_score=0.35)
            if hits:
                hit = hits[0]
                return (
                    int(round(hit.x / 2.0 + x0)),
                    int(round(hit.y / 2.0 + y0)),
                )
    except Exception:
        pass
    h, w = shot.shape[:2]
    return (
        int(round(w * NOVAS_TROPAS_CLOSE[0])),
        int(round(h * NOVAS_TROPAS_CLOSE[1])),
    )


def resource_icon_colorfulness(
    shot, resource: str, center: tuple[int, int] | None = None
) -> tuple[float, float] | None:
    """(saturação média, fração de pixels coloridos) do ícone do recurso.

    Recursos ainda não liberados aparecem **cinzas** na barra do Search; os
    liberados são coloridos. ``center`` é o centro do ícone em pixels (o hit
    do template subindo ~20 px, para medir o ícone e não o rótulo abaixo).
    Sem ``center``, usa a posição fixa de layout como fallback.
    """
    try:
        import cv2
        import numpy as np

        h, w = shot.shape[:2]
        if center is not None:
            cx, cy = int(round(center[0])), int(round(center[1]))
        else:
            point = SEARCH_RESOURCE_ICONS.get(str(resource).lower())
            if point is None:
                return None
            cx, cy = int(round(point[0] * w)), int(round(point[1] * h))
        hw = max(8, int(round(48 * w / 1280.0)))
        hh = max(8, int(round(48 * h / 720.0)))
        region = shot[max(0, cy - hh) : min(h, cy + hh), max(0, cx - hw) : min(w, cx + hw)]
        if region.size == 0:
            return None
        hsv = cv2.cvtColor(region, cv2.COLOR_RGB2HSV)
        sat = float(hsv[:, :, 1].mean())
        chroma = region.max(axis=2).astype(np.int16) - region.min(axis=2).astype(np.int16)
        colorful = float((chroma > 40).mean())
        return sat, colorful
    except Exception:
        return None


def resource_icon_locked(
    shot, resource: str, center: tuple[int, int] | None = None
) -> bool:
    """True se o ícone do recurso está cinza (recurso ainda não liberado).

    ``center`` permite medir no centro real do ícone devolvido pelo template;
    o layout fixo fica ~21 px fora e já causou falso bloqueio da Madeira.
    """
    info = resource_icon_colorfulness(shot, resource, center=center)
    if info is None:
        return False  # sem como medir: mantém o comportamento antigo
    sat, colorful = info
    return sat < RESOURCE_ICON_SAT_MIN or colorful < RESOURCE_ICON_COLORFUL_MIN


def march_button_present(shot) -> tuple[int, int] | None:
    """Centro do MARCHAR amarelo **no lugar esperado** (âncora 0.82/0.88).

    ``find_march_button_color`` aceita qualquer amarelo grande no canto inferior
    direito; no mapa isso pega tile dourado ou a seta da marcha recém-enviada e
    faz o bot achar que o painel continua aberto. Aqui o centro precisa estar
    perto da âncora do botão.
    """
    pt = find_march_button_color(shot)
    if pt is None:
        return None
    h, w = shot.shape[:2]
    ax, ay = w * MARCH_BUTTON[0], h * MARCH_BUTTON[1]
    if abs(pt[0] - ax) > w * 0.12 or abs(pt[1] - ay) > h * 0.10:
        return None
    return pt


def march_panel_open(shot) -> bool:
    """Painel de marcha aberto: MARCHAR amarelo no lugar, ou o botão cinza.

    Serve para decidir se a marcha saiu (painel fecha) sem confundir com o mapa.
    """
    if march_button_present(shot) is not None:
        return True
    h, w = shot.shape[:2]
    ax, ay = int(w * MARCH_BUTTON[0]), int(h * MARCH_BUTTON[1])
    rad = 14
    patch = shot[max(0, ay - rad) : min(h, ay + rad), max(0, ax - rad) : min(w, ax + rad)]
    if patch.size == 0:
        return False
    m = patch.mean(axis=(0, 1))
    r, g, b = float(m[0]), float(m[1]), float(m[2])
    sat = max(r, g, b) - min(r, g, b)
    # MARCHAR desabilitado: cinza claro quase sem saturação
    return 70 < r < 215 and 70 < g < 215 and 70 < b < 215 and sat < 26


def march_panel_confirmed(shot) -> bool:
    """Confirmação FORTE de painel de marcha/tropas aberto.

    ``march_panel_open`` também aceita um cinza na âncora do MARCHAR como
    botão desabilitado. No mapa, na cidade, no login e no painel de busca
    essa área costuma ser cinza — em 14 capturas reais o detector antigo
    deu falso positivo. Foi o que fez o fechamento do "Novas tropas" às 21:51
    de 29/12 achar que o painel continuava aberto depois do back.

    Na captura ao vivo do mapa de 30/12 (``gather_map_leidian1.png``) o
    detector antigo também deu verdadeiro por um blob amarelo na região do
    MARCHAR — o ``march_button_present`` sozinho não separa os dois casos.
    Aqui só vale sinal específico do painel: estrutura (botão ciano + lista
    escura) ou título "Novas tropas"/texto de sem tropas por OCR. O cinza ou
    o amarelo na âncora sozinhos NÃO contam.
    """
    if _march_panel_structure(shot):
        return True
    return bool(is_novas_tropas_panel(shot) or no_troops_to_send(shot))
