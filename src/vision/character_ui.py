"""Visão da troca de personagens do Rise of Kingdoms (Perfil → Configurações → Personagens).

O fluxo real (validado na leidian0 em 29/12) é:

    avatar (canto superior esquerdo) → PERFIL DO GOVERNADOR
    → engrenagem "Configurações" (barra inferior direita) → CONFIGURAÇÕES
    → bloco "Personagens" (2ª linha) → PERSONAGENS
    → cartões ("PERSONAGENS ESTRELA" / "PERSONAGENS NORMAIS")
    → cartão estrela → "LOGIN DE PERSONAGEM" → SIM → carregamento/login
    → cidade (às vezes com pop-up INFO "CONFIRMAR").

Este módulo NÃO clica: só lê a tela e devolve cartões, nomes, estrela,
personagem ativo (✓ verde), contagem da seção e pontos de clique. A navegação
fica em ``src/tasks/switch_character.py``.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from difflib import SequenceMatcher

import cv2
import numpy as np
import pytesseract


# ------------------------------------------------------------------ utilidades
def fold_text(value: str) -> str:
    """Minúsculas, sem acentos e só letras/números (para comparar OCR)."""
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def name_key(value: str) -> str:
    """Chave compacta do nome (rksA001 → rksa001)."""
    return re.sub(r"[^a-z0-9]+", "", fold_text(value))


def clean_character_name(raw: str) -> str:
    """Limpa ruído de OCR nas bordas do nome sem descartar o miolo."""
    text = re.sub(r"\s+", " ", str(raw or "")).strip()
    text = re.sub(r"^[^0-9A-Za-zÀ-ÿ]+", "", text)
    text = re.sub(r"[^0-9A-Za-zÀ-ÿ)\]]+$", "", text)
    parts = text.split(" ")
    # O OCR às vezes cola uma letra isolada no fim ("rksA001 o"). Nomes
    # costumam terminar em número/letra colada; só removemos token solto
    # quando há dígitos no nome.
    if (
        len(parts) > 1
        and len(parts[-1]) == 1
        and parts[-1].isalpha()
        and any(ch.isdigit() for ch in text)
    ):
        parts = parts[:-1]
        text = " ".join(parts)
    return text.strip()


def similarity(a: str, b: str) -> float:
    """Semelhança 0..1 entre dois nomes (tolerante a OCR)."""
    ka, kb = name_key(a), name_key(b)
    if not ka or not kb:
        return 0.0
    if ka == kb:
        return 1.0
    return SequenceMatcher(None, ka, kb).ratio()


def _short_suffix_conflict(a: str, b: str) -> bool:
    """Nomes quase iguais que terminam em números curtos diferentes.

    Na conta nova os dois personagens ESTRELA têm nomes como ``[-FD-]fDKing F1``
    e ``[-FD-]fDKing F2``: o OCR/impressão digital considera os dois "muito
    parecidos" e colapsava o segundo no primeiro. Um sufixo numérico curto
    (F1/F2, Murok 2/Murok 3) identifica o personagem; se o prefixo é o mesmo e
    o número curto difere, são cartões diferentes. Números longos (IDs do tipo
    Governador23444040) continuam tolerantes a OCR.
    """
    ka, kb = name_key(a), name_key(b)
    if not ka or not kb or ka == kb:
        return False
    ma = re.search(r"\d+$", ka)
    mb = re.search(r"\d+$", kb)
    if ma is None or mb is None:
        return False
    da, db = ma.group(0), mb.group(0)
    if da == db or max(len(da), len(db)) > 3:
        return False
    pa, pb = ka[: ma.start()], kb[: mb.start()]
    if not pa or not pb:
        return False
    return SequenceMatcher(None, pa, pb).ratio() >= 0.78


@dataclass(frozen=True)
class Word:
    text: str
    x: int
    y: int
    w: int
    h: int
    conf: float = 0.0

    @property
    def center(self) -> tuple[int, int]:
        return (self.x + self.w // 2, self.y + self.h // 2)


def _plain_ocr(
    shot: np.ndarray,
    box: tuple[int, int, int, int],
    *,
    scale: float = 2.0,
    psm: int = 6,
    lang: str = "por+eng",
) -> str:
    h, w = shot.shape[:2]
    x0, y0, x1, y1 = box
    x0, y0 = max(0, int(x0)), max(0, int(y0))
    x1, y1 = min(w, int(x1)), min(h, int(y1))
    if x1 <= x0 or y1 <= y0:
        return ""
    crop = shot[y0:y1, x0:x1]
    gray = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY)
    if scale != 1.0:
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    try:
        return pytesseract.image_to_string(gray, lang=lang, config=f"--psm {psm}").strip()
    except Exception:
        return ""


def ocr_words(
    shot: np.ndarray,
    roi: tuple[float, float, float, float] | None = None,
    *,
    scale: float = 1.5,
    psm: int = 6,
    min_conf: float = 25.0,
    lang: str = "por+eng",
) -> list[Word]:
    """Palavras com caixa na tela (coordenadas em pixels do screenshot)."""
    h, w = shot.shape[:2]
    px0 = py0 = 0
    px1, py1 = w, h
    if roi is not None:
        x0, y0, x1, y1 = roi
        px0, py0 = int(x0 * w), int(y0 * h)
        px1, py1 = int(x1 * w), int(y1 * h)
    px0, py0 = max(0, px0), max(0, py0)
    px1, py1 = min(w, px1), min(h, py1)
    if px1 <= px0 or py1 <= py0:
        return []
    crop = shot[py0:py1, px0:px1]
    gray = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY)
    if scale != 1.0:
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    try:
        data = pytesseract.image_to_data(
            gray,
            lang=lang,
            config=f"--psm {psm}",
            output_type=pytesseract.Output.DICT,
        )
    except Exception:
        return []
    out: list[Word] = []
    for i, raw in enumerate(data.get("text") or []):
        text = str(raw or "").strip()
        if not text:
            continue
        try:
            conf = float(data["conf"][i])
        except (TypeError, ValueError):
            conf = 0.0
        if conf < min_conf:
            continue
        out.append(
            Word(
                text=text,
                x=px0 + int(round(data["left"][i] / scale)),
                y=py0 + int(round(data["top"][i] / scale)),
                w=int(round(data["width"][i] / scale)),
                h=int(round(data["height"][i] / scale)),
                conf=conf,
            )
        )
    return out


def find_word(
    shot: np.ndarray,
    needles: list[str] | str,
    roi: tuple[float, float, float, float] | None = None,
    *,
    min_conf: float = 45.0,
) -> Word | None:
    """Primeira palavra (mais confiável) que contenha uma das agulhas."""
    wanted = [needles] if isinstance(needles, str) else list(needles)
    folded = [fold_text(n) for n in wanted if fold_text(n)]
    best: tuple[float, Word] | None = None
    for word in ocr_words(shot, roi, min_conf=min_conf):
        wt = fold_text(word.text)
        if not wt:
            continue
        for needle in folded:
            if needle == wt or needle in wt or (len(wt) >= 4 and wt in needle):
                score = word.conf + (20.0 if needle == wt else 0.0)
                if best is None or score > best[0]:
                    best = (score, word)
                break
    return best[1] if best else None


# ------------------------------------------------------------------ cartões
@dataclass(frozen=True)
class CharacterCard:
    """Um cartão de personagem na tela PERSONAGENS."""

    x: int
    y: int
    w: int
    h: int
    name: str = ""
    is_star: bool = False
    is_active: bool = False
    name_hash: str = ""

    @property
    def center(self) -> tuple[int, int]:
        """Ponto de clique seguro: miolo do cartão, longe da estrela/avatar."""
        return (self.x + self.w // 2, self.y + self.h // 2)

    @property
    def key(self) -> str:
        return name_key(self.name)

    def same_as(self, other: "CharacterCard") -> bool:
        """Mesmo cartão entre rolagens (impressão digital do nome primeiro)."""
        if _short_suffix_conflict(self.name, other.name):
            return False
        if self.name_hash and other.name_hash:
            a = bytes.fromhex(self.name_hash)
            b = bytes.fromhex(other.name_hash)
            if len(a) == len(b):
                ham = int(np.unpackbits(np.frombuffer(bytes(x ^ y for x, y in zip(a, b)), dtype=np.uint8)).sum())
                names_ok = not self.name or not other.name or similarity(self.name, other.name) >= 0.45
                if ham <= 15 and names_ok:
                    return True
                if ham <= 22 and similarity(self.name, other.name) >= 0.72:
                    return True
        return similarity(self.name, other.name) >= 0.88


@dataclass
class CharacterListScan:
    cards: list[CharacterCard] = field(default_factory=list)
    star_count: int | None = None

    @property
    def stars(self) -> list[CharacterCard]:
        return [c for c in self.cards if c.is_star]

    @property
    def active(self) -> CharacterCard | None:
        for card in self.cards:
            if card.is_active:
                return card
        return None


def _blue_mask(shot: np.ndarray) -> np.ndarray:
    r = shot[:, :, 0].astype(np.int16)
    g = shot[:, :, 1].astype(np.int16)
    b = shot[:, :, 2].astype(np.int16)
    mask = ((r < 80) & (g > 110) & (g < 200) & (b > 150) & (b > g + 20)).astype(np.uint8) * 255
    k = max(3, int(round(5 * shot.shape[1] / 1280)))
    if k % 2 == 0:
        k += 1
    return cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))


def _components(mask: np.ndarray, min_area: int = 0) -> list[tuple[int, int, int, int, int]]:
    total, _labels, stats, _centroids = cv2.connectedComponentsWithStats(mask, 8)
    out: list[tuple[int, int, int, int, int]] = []
    for i in range(1, total):
        x, y, w, h, area = (int(v) for v in stats[i])
        if area >= min_area:
            out.append((x, y, w, h, area))
    return out


def _card_rects(shot: np.ndarray) -> list[tuple[int, int, int, int]]:
    h, w = shot.shape[:2]
    mask = _blue_mask(shot)
    rects: list[tuple[int, int, int, int]] = []
    for x, y, cw, ch, area in _components(mask, 5000):
        if area < 0.006 * w * h:
            continue
        if not (0.27 * w <= cw <= 0.52 * w):
            continue
        if not (0.09 * h <= ch <= 0.27 * h):
            continue
        if y < 0.12 * h:
            continue
        rects.append((x, y, cw, ch))
    rects.sort(key=lambda r: (r[1], r[0]))
    return rects


def _header_rects(shot: np.ndarray) -> list[tuple[int, int, int, int]]:
    h, w = shot.shape[:2]
    mask = _blue_mask(shot)
    rects: list[tuple[int, int, int, int]] = []
    for x, y, cw, ch, area in _components(mask, 8000):
        if cw < 0.55 * w or ch > 0.13 * h or ch < 0.02 * h:
            continue
        if y < 0.12 * h:
            continue
        rects.append((x, y, cw, ch))
    rects.sort(key=lambda r: (r[1], r[0]))
    return rects


def _name_crop(shot: np.ndarray, rect: tuple[int, int, int, int]) -> np.ndarray:
    x, y, cw, ch = rect
    h, w = shot.shape[:2]
    x0 = max(0, x + int(cw * 0.21))
    x1 = min(w, x + int(cw * 0.87))
    y0 = max(0, y + 6)
    y1 = min(h, y + 50, y + ch - 2)
    return shot[y0:y1, x0:x1]


def _name_dhash(crop: np.ndarray) -> str:
    if crop.size == 0:
        return ""
    gray = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY)
    # 32×12 separou bem os 4 nomes reais (mesmo cartão ≤ 11 bits; cartões
    # diferentes ≥ 28 bits). 16×8 colidia (ex.: RKS Murok 2 × Governador).
    small = cv2.resize(gray, (32, 12), interpolation=cv2.INTER_AREA)
    bits = (small[:, 1:] > small[:, :-1]).flatten()
    return np.packbits(bits).tobytes().hex()


def _ocr_card_name(crop: np.ndarray) -> str:
    """OCR do nome: texto branco sobre cartão azul (máscara de saturação)."""
    if crop.size == 0:
        return ""
    hsv = cv2.cvtColor(crop, cv2.COLOR_RGB2HSV)
    _h, s, v = cv2.split(hsv)
    mask = (v > 170) & (s < 60)
    binary = np.where(mask, 0, 255).astype(np.uint8)  # texto preto, fundo branco
    scaled = cv2.resize(binary, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)
    try:
        raw = pytesseract.image_to_string(scaled, lang="por+eng", config="--psm 6").strip()
    except Exception:
        raw = ""
    cleaned = clean_character_name(raw.split("\n")[0] if raw else "")
    if cleaned:
        return cleaned
    gray = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY)
    scaled = cv2.resize(gray, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)
    try:
        raw = pytesseract.image_to_string(scaled, lang="por+eng", config="--psm 6").strip()
    except Exception:
        return ""
    return clean_character_name(raw.split("\n")[0] if raw else "")


def _has_gold_star(shot: np.ndarray, rect: tuple[int, int, int, int]) -> bool:
    x, y, cw, ch = rect
    h, w = shot.shape[:2]
    x0 = max(0, x + int(cw * 0.74))
    x1 = min(w, x + cw + 1)
    y0 = max(0, y)
    y1 = min(h, y + ch)
    region = shot[y0:y1, x0:x1]
    if region.size == 0:
        return False
    r = region[:, :, 0].astype(np.int16)
    g = region[:, :, 1].astype(np.int16)
    b = region[:, :, 2].astype(np.int16)
    mask = ((r > 150) & (g > 105) & (b < 140) & (r > b + 60) & (g > b + 25)).astype(np.uint8) * 255
    for _x, _y, bw, bh, area in _components(mask, 100):
        if 15 <= bw <= 60 and 15 <= bh <= 60:
            return True
    return False


def _has_green_check(shot: np.ndarray, rect: tuple[int, int, int, int]) -> bool:
    x, y, cw, ch = rect
    h, w = shot.shape[:2]
    x0 = max(0, x - int(0.02 * w))
    x1 = min(w, x + int(0.035 * w))
    y0 = max(0, y)
    y1 = min(h, y + ch)
    region = shot[y0:y1, x0:x1]
    if region.size == 0:
        return False
    r = region[:, :, 0].astype(np.int16)
    g = region[:, :, 1].astype(np.int16)
    b = region[:, :, 2].astype(np.int16)
    mask = ((g > 140) & (g > r + 40) & (g > b + 40)).astype(np.uint8) * 255
    for _x, _y, bw, bh, area in _components(mask, 150):
        if 10 <= bw <= 70 and 10 <= bh <= 70:
            return True
    return False


def detect_character_cards(shot: np.ndarray) -> list[CharacterCard]:
    """Cartões visíveis na tela PERSONAGENS, em ordem de leitura."""
    cards: list[CharacterCard] = []
    for rect in _card_rects(shot):
        x, y, cw, ch = rect
        is_star = _has_gold_star(shot, rect)
        crop = _name_crop(shot, rect) if is_star else np.zeros((0, 0, 3), dtype=np.uint8)
        cards.append(
            CharacterCard(
                x=x,
                y=y,
                w=cw,
                h=ch,
                name=_ocr_card_name(crop),
                is_star=is_star,
                is_active=_has_green_check(shot, rect),
                name_hash=_name_dhash(crop),
            )
        )
    return cards


def read_star_section_count(shot: np.ndarray) -> int | None:
    """Contagem exibida no cabeçalho "PERSONAGENS ESTRELA" (ex.: 2)."""
    h, w = shot.shape[:2]
    for x, y, cw, ch in _header_rects(shot):
        title = _plain_ocr(shot, (x + 8, y, x + int(cw * 0.80), y + ch), scale=2.0, psm=6)
        if "estrela" not in fold_text(title):
            continue
        count = _plain_ocr(
            shot,
            (x + int(cw * 0.90), y + 4, x + int(cw * 0.955), y + ch - 4),
            scale=2.0,
            psm=6,
        )
        match = re.search(r"\d+", count or "")
        if match:
            return int(match.group(0))
        # Header parcialmente cortado às vezes lê "z" para 2.
        if fold_text(count) in {"z", "z z"}:
            return 2
    return None


def scan_character_list(shot: np.ndarray) -> CharacterListScan:
    return CharacterListScan(cards=detect_character_cards(shot), star_count=read_star_section_count(shot))


# ------------------------------------------------------------------ telas
def _title(shot: np.ndarray, y0: float, y1: float) -> str:
    h, w = shot.shape[:2]
    return _plain_ocr(
        shot,
        (int(0.28 * w), int(y0 * h), int(0.72 * w), int(y1 * h)),
        scale=2.0,
        psm=6,
    )


def looks_like_character_list(shot: np.ndarray) -> bool:
    title = fold_text(_title(shot, 0.065, 0.155))
    if "personagens" in title and "configu" not in title:
        return True
    # Fallback visual: cabeçalho de seção + cartões com estrela (dourada ou cinza).
    if _card_rects(shot):
        for x, y, cw, ch in _header_rects(shot):
            text = fold_text(
                _plain_ocr(shot, (x + 8, y, x + int(cw * 0.80), y + ch), scale=2.0, psm=6)
            )
            if "personagens" in text and ("estrela" in text or "normais" in text):
                return True
    return False


def looks_like_profile(shot: np.ndarray) -> bool:
    title = fold_text(_title(shot, 0.06, 0.14))
    # Exigir "perfil" (não só "governador"): um banner de notificação
# "Governador ..." no topo de Configurações fazia a tela ser lida como Perfil.
    if "perfil" in title:
        return True
    # Fallback: rótulos exclusivos da barra inferior do Perfil. O rótulo
    # "Configurações" sozinho não serve (existe na grade de Configurações).
    return (
        find_word(
            shot,
            ["mais informacoes", "classificac", "comandante"],
            (0.0, 0.82, 1.0, 0.98),
            min_conf=70,
        )
        is not None
    )


def looks_like_settings(shot: np.ndarray) -> bool:
    title = fold_text(_title(shot, 0.032, 0.102))
    if "configura" in title:
        # O título da config fica visível atrás da lista/diálogo escurecido.
        # Confirma um bloco real da grade antes de dizer que estamos nela.
        if find_word(shot, ["notificacoes"], (0.20, 0.31, 0.35, 0.39), min_conf=60):
            return True
        if find_word(shot, ["idioma"], (0.21, 0.84, 0.33, 0.91), min_conf=60):
            return True
        if find_word(shot, ["conta"], (0.38, 0.58, 0.46, 0.66), min_conf=60):
            return True
        return False
    word = find_word(shot, ["personagens"], (0.16, 0.55, 0.45, 0.68))
    return word is not None and find_word(shot, ["configura"], (0.15, 0.20, 0.90, 0.45)) is not None


def profile_settings_point(shot: np.ndarray) -> tuple[int, int] | None:
    """Ponto da engrenagem "Configurações" no rodapé do perfil."""
    h, _w = shot.shape[:2]
    word = find_word(shot, ["configuracoes"], (0.0, 0.82, 1.0, 0.97), min_conf=70)
    if word is None:
        return None
    return (word.center[0], int(round(word.center[1] - 0.072 * h)))


def settings_characters_point(shot: np.ndarray) -> tuple[int, int] | None:
    """Ponto do bloco "Personagens" na tela de Configurações.

    A posição do bloco muda conforme a conta/versão da UI: na conta antiga
    (leidian0) fica na 2ª linha à esquerda; numa conta nova (29/12) fica na
    1ª linha à direita. Por isso procura o rótulo "Personagens" em toda a
    grade, em vez de usar uma coordenada fixa.
    """
    h, _w = shot.shape[:2]
    word = find_word(shot, ["personagens"], (0.10, 0.15, 0.95, 0.95), min_conf=70)
    if word is None:
        return None
    return (word.center[0], int(round(word.center[1] - 0.091 * h)))


# ------------------------------------------------------------------ diálogos
def _cyan_confirm_blob(shot: np.ndarray) -> tuple[int, int] | None:
    h, w = shot.shape[:2]
    r = shot[:, :, 0].astype(np.int16)
    g = shot[:, :, 1].astype(np.int16)
    b = shot[:, :, 2].astype(np.int16)
    mask = ((b > 170) & (g > 130) & (r < 130) & (b > r + 60) & (g > r + 40)).astype(np.uint8) * 255
    x0, y0 = int(0.45 * w), int(0.58 * h)
    x1, y1 = int(0.82 * w), int(0.82 * h)
    region = mask[y0:y1, x0:x1]
    best: tuple[int, int, int, int, int] | None = None
    for cx, cy, bw, bh, area in _components(region, 1500):
        if bw < 0.08 * w or bh < 0.03 * h:
            continue
        if best is None or area > best[4]:
            best = (cx, cy, bw, bh, area)
    if best is None:
        return None
    cx, cy, bw, bh, _area = best
    return (x0 + cx + bw // 2, y0 + cy + bh // 2)


def _dialog_text(shot: np.ndarray) -> str:
    h, w = shot.shape[:2]
    return _plain_ocr(
        shot,
        (int(0.30 * w), int(0.25 * h), int(0.74 * w), int(0.40 * h)),
        scale=2.0,
        psm=6,
    )


def looks_like_login_confirm(shot: np.ndarray) -> bool:
    """Diálogo "Entrar com este personagem?" (título estilizado não lê no OCR)."""
    text = fold_text(_dialog_text(shot))
    if "entrar com" in text and "personagem" in text:
        return True
    if "login de personagem" in text:
        return True
    word = find_word(shot, ["entrar"], (0.30, 0.26, 0.74, 0.40), min_conf=80)
    return bool(word and _cyan_confirm_blob(shot) is not None)


def login_confirm_point(shot: np.ndarray) -> tuple[int, int] | None:
    # O botão SIM é o blob ciano à direita; o NÃO é vermelho e nunca é alvo.
    return _cyan_confirm_blob(shot)


def find_confirmar_button(shot: np.ndarray) -> tuple[int, int] | None:
    """Botão textual CONFIRMAR (pop-up INFO pós-troca), sem clicar em NÃO/Comprar."""
    word = find_word(shot, ["confirmar"], (0.28, 0.56, 0.75, 0.86), min_conf=80)
    return word.center if word else None
