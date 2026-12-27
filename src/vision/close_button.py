"""Detecção do botão X (fechar) por forma — sem depender de template PNG.

Popups de evento/loja do RoK usam X cinza, branco, dourado ou vermelho, muitas
vezes fora da faixa do detector de "X vermelho" (que só olha 4%–26% da altura e
exige vermelho saturado). Este módulo acha o X pela geometria — duas diagonais
cruzadas com as laterais do quadrado vazias — e também reconhece o painel de
promoção (colorido, com o fundo da tela escurecido), para o módulo de popups
rodar mesmo quando o popup não é um dos tipos conhecidos.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np


@dataclass(frozen=True)
class CloseHit:
    """Um candidato a botão X encontrado por forma."""

    x: int
    y: int
    score: float
    size: int
    color: str  # claro | vermelho | borda


def _on(mask: np.ndarray, x: int, y: int) -> float:
    """1.0 se algum pixel da vizinhança 3x3 está aceso (tolera 1px de erro)."""
    h, w = mask.shape[:2]
    if x < 1 or y < 1 or x >= w - 1 or y >= h - 1:
        return 0.0
    return 1.0 if int(mask[y - 1 : y + 2, x - 1 : x + 2].max()) > 0 else 0.0


def _diagonal_score(
    mask: np.ndarray, x0: int, y0: int, bw: int, bh: int
) -> tuple[float, float, float]:
    """Cobertura das duas diagonais + contexto (centro aceso, laterais vazias)."""
    n = 24
    d1 = 0.0
    d2 = 0.0
    for i in range(n):
        t = i / float(n - 1)
        # diagonal TL -> BR
        d1 += _on(mask, int(round(x0 + t * (bw - 1))), int(round(y0 + t * (bh - 1))))
        # diagonal TR -> BL
        d2 += _on(mask, int(round(x0 + (1.0 - t) * (bw - 1))), int(round(y0 + t * (bh - 1))))
    d1 /= n
    d2 /= n
    center = _on(mask, x0 + bw // 2, y0 + bh // 2)
    # Pontos no meio das laterais devem estar VAZIOS: separa X de O, quadrado e texto.
    offsets = (
        (x0 + bw // 2, y0 + 1),
        (x0 + bw // 2, y0 + bh - 2),
        (x0 + 1, y0 + bh // 2),
        (x0 + bw - 2, y0 + bh // 2),
    )
    off = sum(1.0 - _on(mask, px, py) for px, py in offsets) / 4.0
    return d1, d2, 0.5 * center + 0.5 * off


def _masks(shot: np.ndarray) -> list[tuple[str, np.ndarray]]:
    """Máscaras candidatas: claro-sobre-escuro, vermelho saturado e bordas."""
    gray = cv2.cvtColor(shot, cv2.COLOR_RGB2GRAY)
    blur = cv2.GaussianBlur(gray, (0, 0), 10)
    diff = gray.astype(np.int16) - blur.astype(np.int16)
    bright = ((diff > 10) & (gray > 80)).astype(np.uint8) * 255

    r = shot[:, :, 0].astype(np.int16)
    g = shot[:, :, 1].astype(np.int16)
    b = shot[:, :, 2].astype(np.int16)
    red = ((r > 120) & (r > g + 40) & (r > b + 40)).astype(np.uint8) * 255

    edges = cv2.Canny(gray, 40, 120)

    out: list[tuple[str, np.ndarray]] = []
    for name, mask in (("claro", bright), ("vermelho", red), ("borda", edges)):
        out.append((name, cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))))
    return out


def find_close_buttons(
    shot: np.ndarray,
    *,
    max_y: float = 0.55,
    min_score: float = 0.40,
) -> list[CloseHit]:
    """Retorna candidatos a X, do melhor para o pior (já com supressão de vizinhos)."""
    h, w = shot.shape[:2]
    hits: list[CloseHit] = []
    for color, mask in _masks(shot):
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for cnt in contours:
            bx, by, bw, bh = cv2.boundingRect(cnt)
            if bw < 10 or bh < 10 or bw > 80 or bh > 80:
                continue
            aspect = bw / float(max(1, bh))
            if aspect < 0.55 or aspect > 1.8:
                continue
            # Só a metade de cima da tela (X de popup nunca fica embaixo)
            if by > h * max_y or bx < w * 0.12:
                continue
            area = int(np.count_nonzero(mask[by : by + bh, bx : bx + bw]))
            fill = area / float(max(1, bw * bh))
            if fill < 0.04 or fill > 0.75:
                continue
            d1, d2, ctx = _diagonal_score(mask, bx, by, bw, bh)
            if min(d1, d2) < 0.55 or ctx < 0.5:
                continue
            score = min(d1, d2) * (0.5 + 0.5 * ctx)
            if score < min_score:
                continue
            hits.append(
                CloseHit(
                    x=int(bx + bw // 2),
                    y=int(by + bh // 2),
                    score=float(score),
                    size=int(max(bw, bh)),
                    color=color,
                )
            )

    # Melhor score primeiro; descarta candidatos quase na mesma posição.
    hits.sort(key=lambda hit: hit.score, reverse=True)
    kept: list[CloseHit] = []
    for hit in hits:
        if all((hit.x - k.x) ** 2 + (hit.y - k.y) ** 2 > 30 * 30 for k in kept):
            kept.append(hit)
    return kept


def find_close_button(shot: np.ndarray) -> CloseHit | None:
    """Melhor candidato a X.

    Prioridade: (1) canto superior direito do painel detectado, (2) metade
    superior direita da tela, (3) qualquer candidato. Isso evita que um "X"
    de texto no meio do popup roube o clique do botão de fechar.
    """
    hits = find_close_buttons(shot)
    if not hits:
        return None
    h, w = shot.shape[:2]

    panel = find_panel_bbox(shot)
    if panel is not None:
        px, py, pw, ph = panel
        corner_x, corner_y = px + pw, py
        ranked: list[tuple[float, CloseHit]] = []
        for hit in hits:
            # Dentro do painel (com folga) e na metade superior direita dele
            if not (px - 80 <= hit.x <= px + pw + 80 and py - 80 <= hit.y <= py + ph + 80):
                continue
            if hit.y > py + ph * 0.30 or hit.x < px + pw * 0.50:
                continue
            dist = ((hit.x - corner_x) ** 2 + (hit.y - corner_y) ** 2) ** 0.5
            ranked.append((hit.score - 0.4 * min(1.0, dist / 300.0), hit))
        if ranked:
            return max(ranked, key=lambda item: item[0])[1]

    preferred = [hit for hit in hits if hit.x > w * 0.45 and hit.y < h * 0.55]
    return (preferred or hits)[0]


def find_panel_bbox(shot: np.ndarray) -> tuple[int, int, int, int] | None:
    """Maior retângulo claro/colorido central — o painel de um popup."""
    h, w = shot.shape[:2]
    hsv = cv2.cvtColor(shot, cv2.COLOR_RGB2HSV)
    mask = ((hsv[:, :, 2] > 90) & (hsv[:, :, 1] > 40)).astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    best: tuple[int, int, int, int] | None = None
    for cnt in contours:
        bx, by, bw, bh = cv2.boundingRect(cnt)
        if bw < w * 0.35 or bh < h * 0.30:
            continue
        if best is None or bw * bh > best[2] * best[3]:
            best = (int(bx), int(by), int(bw), int(bh))
    return best


def looks_like_promo_panel(shot: np.ndarray) -> bool:
    """True para popups de evento/loja: painel grande colorido + fundo escurecido.

    Esses popups não são pergaminho (bege), nem painel azul, nem modal de
    recompensa (faixa laranja) — por isso o bot não os reconhecia como overlay.
    """
    h, w = shot.shape[:2]
    if find_panel_bbox(shot) is None:
        return False

    center = shot[int(h * 0.12) : int(h * 0.80), int(w * 0.12) : int(w * 0.88)]
    if center.size == 0:
        return False
    hsv = cv2.cvtColor(center, cv2.COLOR_RGB2HSV)
    val = float(hsv[:, :, 2].mean())
    sat = float(hsv[:, :, 1].mean())
    if val < 80 or sat < 50:
        return False

    # A borda da tela fica escurecida atrás do popup; na cidade ela é o HUD claro.
    ring = np.concatenate(
        [
            shot[: int(h * 0.05), :, :].reshape(-1, 3),
            shot[int(h * 0.95) :, :, :].reshape(-1, 3),
            shot[:, : int(w * 0.04), :].reshape(-1, 3),
            shot[:, int(w * 0.96) :, :].reshape(-1, 3),
        ]
    )
    if ring.size == 0:
        return False
    ring_hsv = cv2.cvtColor(ring.reshape(-1, 1, 3), cv2.COLOR_RGB2HSV)
    ring_val = float(ring_hsv[:, :, 2].mean())
    if ring_val > val - 12:
        return False

    # Botão de ação claro no terço inferior (Grátis / preço / Confirmar)
    lower = shot[int(h * 0.55) : int(h * 0.92), int(w * 0.20) : int(w * 0.80)]
    if lower.size == 0:
        return False
    lower_val = cv2.cvtColor(lower, cv2.COLOR_RGB2HSV)[:, :, 2]
    return float((lower_val > 165).mean()) > 0.03


def point_on_panel(shot: np.ndarray, x: int, y: int, *, margin: int = 90) -> bool:
    """True se o ponto está no topo de um painel de modal detectado.

    Usado para autorizar cliques de "fechar" na faixa superior da tela: um X de
    popup fica na borda superior de um painel; um ícone vermelho da barra de
    eventos não tem painel nenhum embaixo.
    """
    panel = find_panel_bbox(shot)
    if panel is None:
        return False
    px, py, pw, ph = panel
    h, w = shot.shape[:2]
    if pw < w * 0.25 or ph < h * 0.18:
        return False  # retângulo pequeno demais: não é um modal
    if pw >= w * 0.96 and ph >= h * 0.96:
        return False  # "painel" do tamanho da tela = mapa, não modal
    if not (px - margin <= x <= px + pw + margin):
        return False
    # X fica no topo do painel (com folga para painéis com cabeçalho alto)
    return py - margin <= y <= py + ph * 0.40 + margin
