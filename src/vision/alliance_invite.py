"""Convite de aliança: popup que atrapalha o fluxo e precisa ser fechado.

Formato (sem OCR, só cor/forma): um painel escuro translúcido no topo-centro com
o brasão da aliança à esquerda e **dois botões azuis lado a lado**
("JUNTE-SE À ALIANÇA" e "Exibir"), mais um **X claro** acima à direita.

    [Ftt]джха
    Procurando por um lar neste mundo enorme? ...
    [ JUNTE-SE À ALIANÇA ]  [ Exibir ]        (X)
"""

from __future__ import annotations

import cv2
import numpy as np

from src.vision.close_button import find_close_buttons

# Faixa dos botões do convite: acima do meio da tela, centro-direita
_BTN_Y0, _BTN_Y1 = 0.16, 0.55
_BTN_X0, _BTN_X1 = 0.25, 0.88


def find_invite_buttons(shot: np.ndarray) -> list[tuple[int, int, int, int]]:
    """Bboxes ``(x, y, w, h)`` dos botões azuis largos do convite."""
    h, w = shot.shape[:2]
    bx0, by0 = int(w * _BTN_X0), int(h * _BTN_Y0)
    region = shot[by0 : int(h * _BTN_Y1), bx0 : int(w * _BTN_X1)]
    if region.size == 0:
        return []
    r = region[:, :, 0].astype(np.int16)
    g = region[:, :, 1].astype(np.int16)
    b = region[:, :, 2].astype(np.int16)
    mask = ((b > 140) & (b > r + 35) & (g > r + 5)).astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8), iterations=2)
    n, _lab, stats, _cents = cv2.connectedComponentsWithStats(mask, connectivity=8)
    out: list[tuple[int, int, int, int]] = []
    for i in range(1, n):
        bw = int(stats[i, cv2.CC_STAT_WIDTH])
        bh = int(stats[i, cv2.CC_STAT_HEIGHT])
        area = int(stats[i, cv2.CC_STAT_AREA])
        if area < 1200 or bw < 70 or bh < 18 or bh > 60:
            continue
        if bw / float(max(1, bh)) < 1.8:
            continue
        out.append(
            (
                int(stats[i, cv2.CC_STAT_LEFT]) + bx0,
                int(stats[i, cv2.CC_STAT_TOP]) + by0,
                bw,
                bh,
            )
        )
    return out


def looks_like_alliance_invite(shot: np.ndarray) -> bool:
    """True quando há o par de botões do convite (lado a lado, colados).

    No convite real "JUNTE-SE À ALIANÇA" e "Exibir" ficam na mesma linha,
    **colados** (gap ~20px) e com a mesma altura. A cidade tem botões azuis
    soltos (longe um do outro, alturas diferentes) — antes dois deles na mesma
    faixa já marcavam a cidade como convite e bloqueavam o treino.
    """
    btns = find_invite_buttons(shot)
    if len(btns) < 2:
        return False
    h = shot.shape[0]
    rows: list[list[tuple[int, int, int, int]]] = []
    for btn in sorted(btns, key=lambda b: b[1]):
        cy = btn[1] + btn[3] / 2.0
        for row in rows:
            if abs((row[0][1] + row[0][3] / 2.0) - cy) <= h * 0.05:
                row.append(btn)
                break
        else:
            rows.append([btn])
    for row in rows:
        if len(row) < 2:
            continue
        ordered = sorted(row, key=lambda b: b[0])
        for a, b in zip(ordered, ordered[1:]):
            gap = b[0] - (a[0] + a[2])
            if gap < 0 or gap > 80:
                continue
            if min(a[3], b[3]) < 30:
                continue
            if abs(a[3] - b[3]) > max(8, int(0.25 * min(a[3], b[3]))):
                continue
            return True
    return False


def find_invite_close(shot: np.ndarray) -> tuple[int, int] | None:
    """Centro do X do convite (acima à direita dos botões).

    Só devolve um ponto quando existe um X claro detectado na região. Antes
    havia um fallback relativo (``rx+rw+90, ry-105``) que, num falso positivo do
    detector de convite, clicou num prédio da cidade e abriu o Centro de
    Alianças. Sem X confiável, é melhor NÃO clicar.
    """
    h, w = shot.shape[:2]
    btns = find_invite_buttons(shot)
    if not btns:
        return None
    rx, ry, rw, rh = max(btns, key=lambda b: b[0] + b[2])

    best = None
    for hit in find_close_buttons(shot):
        if not (0.08 * h <= hit.y <= 0.34 * h):
            continue
        if hit.x < rx + rw - 120:
            continue
        if best is None or hit.score > best.score:
            best = hit
    if best is not None:
        return int(best.x), int(best.y)
    return None
