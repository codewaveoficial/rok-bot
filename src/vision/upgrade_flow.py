"""Leitura fail-closed do painel de upgrade (MVP Construções — Prefeitura).

Validado em frames reais da leidian1 (1280x720, PT):
- painel "Aprimorar Prefeitura para o nível 17" com botão ciano "Ir" e
  pré-requisito "Nível 16 Hospital";
- painel "Aprimorar Hospital para o nível 15" com botão ciano "Aprimorar" e
  botão laranja "Instantâneo" (nunca clicar);
- radial verde (Info / seta / ...); quando o prédio está em obra o radial
  mostra só Info + laranja de acelerar (sem seta verde) — parar.

O título é lido numa ROI específica (texto cinza no topo do painel) e os
botões são blobs ciano brilhantes na área inferior direita, com OCR do blob
ampliado. Nada aqui clica: só lê e classifica.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

import numpy as np

from src.vision.locator import Roi
from src.vision.ocr_buttons import ocr_available, read_text

TITLE_ROI = Roi(0.19, 0.075, 0.82, 0.16)
# Faixa mais estreita: em capturas ao vivo (30/12) o título da "Taberna" e o da
# "Prefeitura" nível 7 só foram lidos aqui; a ROI larga pegava o fundo escuro
# e as molduras laterais e o OCR voltava vazio. O banner de evento no topo
# ainda pode cobrir o texto — por isso `_wait_for_panel` tenta várias vezes.
TITLE_ROI_TIGHT = Roi(0.25, 0.08, 0.80, 0.15)
STATUS_ROI = Roi(0.30, 0.45, 0.90, 0.88)
ACTION_ROI = Roi(0.55, 0.68, 0.90, 0.86)
RADIAL_ROI = Roi(0.20, 0.28, 0.80, 0.82)

# Nome em PT (normalizado, sem acento) → id do planner.
BUILDING_PT: dict[str, str] = {
    "prefeitura": "city_hall",
    "muralha": "wall",
    "hospital": "hospital",
    "campo de escoteiros": "scout_camp",
    "armazem": "storehouse",
    "academia": "academy",
    # A guia usa "Tavern" e o jogo PT mostra "Taberna" (com B); manter as
    # duas grafias evita o "título do pré-requisito não reconhecido".
    "taberna": "tavern",
    "taverna": "tavern",
    "centro de alianca": "alliance_center",
    "posto de comercio": "trading_post",
    "quartel": "barracks",
    "estabulo": "stable",
    "campo de arqueiros": "archery_range",
    "oficina de cerco": "siege_workshop",
    # Prédios de produção que aparecem na cadeia da Prefeitura (guia do
    # usuário, 30/12): Pedreira, Fazenda, Madeireira e Mina de Ouro.
    "pedreira": "quarry",
    "fazenda": "farm",
    "madeireira": "lumber_mill",
    "serraria": "lumber_mill",
    "mina de ouro": "gold_mine",
}

ALLOW_TOKENS = ("aprimorar", "atualizar", "construir", "upgrade")
# OCR do botão curto "Ir" às vezes sai "oir"/"1r"/"lr"; não aceitar "abrir".
IR_SHORT_TOKENS = {"ir", "oir", "1r", "lr"}
DENY_TOKENS = (
    "comprar",
    "obter",
    "insuficiente",
    "faltam",
    "sem recursos",
    "recurso insuficiente",
    "buy",
    "get",
    "insufficient",
)
INSTANT_TOKENS = ("instantaneo", "instant", "acelerar", "gema", "gemas", "speedup", "speed up")
BUSY_PHRASES = (
    "fila cheia",
    "fila de construcao cheia",
    "construtor ocupado",
    "construtores ocupados",
    "sem construtor",
    "nenhum construtor",
    "aguarde",
    "queue full",
    "builders busy",
    "no builder",
)
DENY_STATUS_PHRASES = (
    "insuficiente",
    "faltam recursos",
    "sem recursos",
    "comprar",
    "obter",
    "buy",
    "get",
    "insufficient",
)
IN_PROGRESS_PHRASES = (
    "acelerar",
    "em andamento",
    "em construcao",
    "construindo",
    "aprimorando",
    "in progress",
    "upgrading",
)


def _clean(text: str) -> str:
    raw = unicodedata.normalize("NFKD", text or "")
    raw = "".join(ch for ch in raw if not unicodedata.combining(ch))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", raw.lower()).split())


@dataclass(frozen=True)
class ActionButton:
    kind: str  # allow | ir | deny | instant | other
    x: int
    y: int
    text: str = ""


@dataclass(frozen=True)
class UpgradePanel:
    title: str = ""
    building: str | None = None
    target_level: int | None = None
    state: str = "unknown"  # ready|ir|denied|queue_full|in_progress|other_building|ocr_unavailable|unknown
    buttons: tuple[ActionButton, ...] = ()
    status: str = ""

    def _first(self, kind: str) -> ActionButton | None:
        return next((b for b in self.buttons if b.kind == kind), None)

    @property
    def allow(self) -> ActionButton | None:
        return self._first("allow")

    @property
    def ir(self) -> ActionButton | None:
        return self._first("ir")

    @property
    def deny(self) -> ActionButton | None:
        return self._first("deny")


def building_for_name(name: str) -> str | None:
    norm = _clean(name)
    if not norm:
        return None
    for key in sorted(BUILDING_PT, key=len, reverse=True):
        if norm == key or key in norm:
            return BUILDING_PT[key]
    return None


def parse_title(title: str) -> tuple[str | None, int | None]:
    """('prefeitura'→city_hall, nível-alvo) a partir de 'Aprimorar X para o nível N'."""
    norm = _clean(title)
    m = re.search(r"aprimorar\s+(.+?)\s+para\s+o\s+nivel\s+(\d+)", norm)
    if not m:
        return None, None
    return building_for_name(m.group(1)), int(m.group(2))


def _classify_button_text(text: str) -> str:
    norm = _clean(text)
    if not norm:
        return "other"
    if re.search(r"\bir\b", norm) or any(tok in IR_SHORT_TOKENS for tok in norm.split()):
        return "ir"
    if any(tok in norm for tok in DENY_TOKENS):
        return "deny"
    if any(tok in norm for tok in INSTANT_TOKENS):
        return "instant"
    if any(tok in norm for tok in ALLOW_TOKENS):
        return "allow"
    return "other"


def _read_button_text(shot: np.ndarray, x: int, y: int, w: int, h: int) -> str:
    """OCR do botão; testa o recorte justo (Ir) e com padding 6 (Aprimorar)."""
    texts: list[str] = []
    hh, ww = shot.shape[:2]
    for pad, psm in ((0, 7), (6, 6)):
        x0 = max(0, x - pad)
        y0 = max(0, y - pad)
        x1 = min(ww, x + w + pad)
        y1 = min(hh, y + h + pad)
        crop = shot[y0:y1, x0:x1]
        if crop.size == 0:
            continue
        try:
            txt = read_text(crop, psm=psm, scale=2.0, max_width=1000)
        except Exception:
            txt = ""
        if txt and txt not in texts:
            texts.append(txt)
    return " | ".join(texts)


def find_action_buttons(shot: np.ndarray) -> list[ActionButton]:
    """Botões ciano brilhantes na área de ação (Ir / Aprimorar / Comprar...).

    Botões laranja (Instantâneo/Acelerar) ficam fora do filtro de cor e nunca
    viram 'allow'. O botão ciano é o mesmo nos painéis reais de Prefeitura/Hospital.
    """
    import cv2

    h, w = shot.shape[:2]
    x0 = int(w * ACTION_ROI.x0)
    y0 = int(h * ACTION_ROI.y0)
    x1 = int(w * ACTION_ROI.x1)
    y1 = int(h * ACTION_ROI.y1)
    region = shot[y0:y1, x0:x1]
    if region.size == 0:
        return []
    r = region[:, :, 0].astype(np.int16)
    g = region[:, :, 1].astype(np.int16)
    b = region[:, :, 2].astype(np.int16)
    mask = ((b > 150) & (g > 120) & (r < 100) & (b > r + 80)).astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    n, _labels, stats, _cents = cv2.connectedComponentsWithStats(mask, connectivity=8)
    buttons: list[ActionButton] = []
    for i in range(1, n):
        bx = int(stats[i, cv2.CC_STAT_LEFT])
        by = int(stats[i, cv2.CC_STAT_TOP])
        bw = int(stats[i, cv2.CC_STAT_WIDTH])
        bh = int(stats[i, cv2.CC_STAT_HEIGHT])
        area = int(stats[i, cv2.CC_STAT_AREA])
        if area < 500 or bw < 45 or bh < 24 or bw > 320 or bh > 100:
            continue
        aspect = bw / max(1, bh)
        if aspect < 1.3 or aspect > 6.0:
            continue
        text = _read_button_text(shot, x0 + bx, y0 + by, bw, bh)
        buttons.append(
            ActionButton(
                kind=_classify_button_text(text),
                x=x0 + bx + bw // 2,
                y=y0 + by + bh // 2,
                text=text,
            )
        )
    buttons.sort(key=lambda b: (b.y, b.x))
    return buttons


def read_panel_title(shot: np.ndarray) -> str:
    """Título do painel de upgrade; tenta a faixa estreita e depois a larga.

    A faixa larga funciona nos fixtures antigos, mas em capturas ao vivo
    (30/12) voltou vazia. A estreita leu "Aprimorar Prefeitura para o nível 7"
    e "Aprimorar Taberna para o nível 6" na mesma tela em que a larga falhou.
    """
    best = ""
    for roi in (TITLE_ROI_TIGHT, TITLE_ROI):
        try:
            text = read_text(shot, roi=roi, psm=6, scale=2.0, max_width=1400)
        except Exception:
            continue
        compact = _clean(text)
        if "aprimorar" in compact:
            return text
        if not best and text.strip():
            best = text
    return best


def classify_upgrade_panel(
    title: str,
    buttons: list[ActionButton] | tuple[ActionButton, ...],
    status: str = "",
    *,
    expected_building: str | None = None,
) -> UpgradePanel:
    """Classificação pura (testável): allow só com título reconhecido + botão."""
    buttons = tuple(buttons)
    allow = next((b for b in buttons if b.kind == "allow"), None)
    ir = next((b for b in buttons if b.kind == "ir"), None)
    deny = next((b for b in buttons if b.kind == "deny"), None)
    building, target = parse_title(title)
    norm_title = _clean(title)
    norm_status = _clean(status)
    all_text = " ".join([norm_title, norm_status, " ".join(_clean(b.text) for b in buttons)])

    if not ocr_available():
        state = "ocr_unavailable"
    elif any(p in all_text for p in BUSY_PHRASES):
        state = "queue_full"
    elif any(p in norm_title for p in IN_PROGRESS_PHRASES):
        state = "in_progress"
    elif deny is not None or any(p in norm_status for p in DENY_STATUS_PHRASES):
        state = "denied"
    elif ir is not None:
        state = "ir"
    elif allow is not None and building is not None:
        if expected_building is not None and building != expected_building:
            state = "other_building"
        else:
            state = "ready"
    else:
        state = "unknown"

    return UpgradePanel(
        title=title,
        building=building,
        target_level=target,
        state=state,
        buttons=buttons,
        status=status,
    )


def read_upgrade_panel(shot: np.ndarray, *, title: str | None = None) -> UpgradePanel:
    """Lê título, botões e status do painel de upgrade (sem clicar)."""
    if not ocr_available():
        return UpgradePanel(state="ocr_unavailable")
    if title is None:
        title = read_panel_title(shot)
    if not title:
        return UpgradePanel()
    buttons = find_action_buttons(shot)
    try:
        status = read_text(shot, roi=STATUS_ROI, psm=6, scale=1.5, max_width=1200)
    except Exception:
        status = ""
    return classify_upgrade_panel(title, buttons, status)


def find_radial_green_button(shot: np.ndarray) -> tuple[int, int] | None:
    """Centro do botão verde (seta de upgrade) do menu radial — o maior verde.

    Quando o prédio está em obra o radial troca a seta verde por um botão
    laranja de acelerar; não há blob verde grande e a função retorna None.
    """
    import cv2

    h, w = shot.shape[:2]
    x0 = int(w * RADIAL_ROI.x0)
    y0 = int(h * RADIAL_ROI.y0)
    x1 = int(w * RADIAL_ROI.x1)
    y1 = int(h * RADIAL_ROI.y1)
    region = shot[y0:y1, x0:x1]
    if region.size == 0:
        return None
    r = region[:, :, 0].astype(np.int16)
    g = region[:, :, 1].astype(np.int16)
    b = region[:, :, 2].astype(np.int16)
    mask = ((g > 140) & (g > r + 25) & (g > b + 25)).astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    best: tuple[int, int, int] | None = None  # area, cx, cy
    for contour in contours:
        area = int(cv2.contourArea(contour))
        if area < 4000 or area > 20000:
            continue
        bx, by, bw, bh = cv2.boundingRect(contour)
        if bw < 80 or bh < 80 or bw > 170 or bh > 170:
            continue
        aspect = bw / max(1, bh)
        if aspect < 0.65 or aspect > 1.55:
            continue
        cx = x0 + bx + bw // 2
        cy = y0 + by + bh // 2
        if best is None or area > best[0]:
            best = (area, cx, cy)
    if best is None:
        return None
    return best[1], best[2]


def find_build_timer(
    shot: np.ndarray,
    center: tuple[int, int],
    *,
    radius_x: int = 320,
    radius_y_up: int = 250,
    radius_y_down: int = 150,
) -> str | None:
    """Timer de obra (hh:mm:ss) perto do prédio clicado — evidência de início.

    O timer aparece à direita de um ícone verde de seta para cima (o mesmo
    marcador nos prédios em obra). O OCR direto na ROI ampla lia lixo (caso
    real do Quartel: "11:10:33" legível na tela, mas fora do recorte/limiar).
    Aqui ancoramos no ícone verde e lemos só a faixa à direita, em escala 2×
    sem Otsu (texto branco sobre faixa escura); o recorte amplo com Otsu fica
    como fallback.
    """
    import cv2

    h, w = shot.shape[:2]
    rx0 = max(0, center[0] - radius_x)
    rx1 = min(w, center[0] + radius_x)
    ry0 = max(0, center[1] - radius_y_up)
    ry1 = min(h, center[1] + radius_y_down)
    if rx1 <= rx0 or ry1 <= ry0:
        return None

    region = shot[ry0:ry1, rx0:rx1]
    r = region[:, :, 0].astype(np.int16)
    g = region[:, :, 1].astype(np.int16)
    b = region[:, :, 2].astype(np.int16)
    mask = ((g > 140) & (g > r + 40) & (g > b + 30)).astype(np.uint8) * 255
    n, _labels, stats, _cents = cv2.connectedComponentsWithStats(mask, connectivity=8)
    for i in range(1, n):
        area = int(stats[i, cv2.CC_STAT_AREA])
        bw = int(stats[i, cv2.CC_STAT_WIDTH])
        bh = int(stats[i, cv2.CC_STAT_HEIGHT])
        if not (80 <= area <= 900 and 12 <= bw <= 55 and 12 <= bh <= 55):
            continue
        aspect = bw / max(1, bh)
        if aspect < 0.5 or aspect > 2.0:
            continue
        bx = rx0 + int(stats[i, cv2.CC_STAT_LEFT])
        by = ry0 + int(stats[i, cv2.CC_STAT_TOP])
        # Timer fica à direita do ícone (até ~180 px), na mesma faixa vertical.
        crop = shot[
            max(0, by - 12) : min(h, by + bh + 14),
            # 165 px é o suficiente para "hh:mm:ss" e evita o lixo à direita
            # que fazia o OCR ler "41:10:33" em vez de "11:10:33".
            min(w, bx + bw + 2) : min(w, bx + bw + 165),
        ]
        if crop.size == 0:
            continue
        try:
            text = read_text(
                crop, psm=6, scale=2.5, max_width=1200, otsu=False
            )
        except Exception:
            continue
        m = re.search(r"\b\d{1,2}:\d{2}:\d{2}\b", text or "")
        if m:
            return m.group(0)

    # Fallback: ROI ampla (funcionou no Hospital em obra; falhou no Quartel).
    crop = shot[ry0:ry1, rx0:rx1]
    try:
        text = read_text(crop, psm=6, max_width=1200)
    except Exception:
        return None
    m = re.search(r"\b\d{1,2}:\d{2}:\d{2}\b", text or "")
    return m.group(0) if m else None
