"""Refina templates com recortes manuais nas capturas ja salvas."""
from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "src" / "assets" / "pt"
OUT.mkdir(parents=True, exist_ok=True)
CAP = ROOT / "captures"


def load(name: str) -> np.ndarray:
    path = CAP / name
    bgr = cv2.imread(str(path))
    if bgr is None:
        raise FileNotFoundError(path)
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)


def save(rgb: np.ndarray, name: str, box: tuple[int, int, int, int]) -> None:
    x0, y0, x1, y1 = box
    crop = rgb[y0:y1, x0:x1]
    if crop.size == 0:
        print("  FAIL empty", name, box)
        return
    path = OUT / f"{name}.png"
    cv2.imwrite(str(path), cv2.cvtColor(crop, cv2.COLOR_RGB2BGR))
    print(f"  OK {name} {crop.shape[1]}x{crop.shape[0]}")


def main() -> None:
    # --- cidade limpa ---
    city = load("tpl_work.png")
    print("=== cidade ===")
    # mapa (globo) canto inferior esquerdo — so o circulo
    save(city, "map_button", (18, 618, 118, 712))
    # quest scroll esquerda (sem o predio)
    save(city, "quest", (8, 255, 72, 345))
    # avatar
    save(city, "governor_avatar", (8, 12, 95, 105))
    # VIP badge sob avatar
    save(city, "vip_chest", (88, 78, 165, 125))
    # ajuda alianca HUD — so o circulo das maos (evitar badge dinamico)
    save(city, "alliance_help", (1095, 625, 1205, 715))
    # menu tres linhas
    save(city, "more", (1188, 625, 1270, 715))
    # seta upgrade verde (varios predios) — amostra tipica centro-esq
    # procura seta verde e corta
    r = city[:, :, 0].astype(np.int16)
    g = city[:, :, 1].astype(np.int16)
    b = city[:, :, 2].astype(np.int16)
    mask = (g > 200) & (r < 80) & (b < 90) & (g > r + 120)
    mask[:180, :] = False
    mask[560:, :] = False
    ys, xs = np.where(mask)
    if len(xs) > 20:
        # densest cell
        cells = {}
        for x, y in zip(xs.tolist(), ys.tolist()):
            cells.setdefault((x // 12, y // 12), []).append((x, y))
        best = max(cells.values(), key=len)
        cx = int(sum(p[0] for p in best) / len(best))
        cy = int(sum(p[1] for p in best) / len(best))
        save(city, "upgrade", (cx - 22, cy - 22, cx + 22, cy + 22))
        save(city, "builder_hammer", (cx - 22, cy - 22, cx + 22, cy + 22))

    # bolhas recurso: milho amarelo
    yellow = (r > 210) & (g > 170) & (b < 50) & (g > b + 100)
    yellow[:200, :] = False
    yellow[520:, :] = False
    ys, xs = np.where(yellow)
    if len(xs) > 30:
        cells = {}
        for x, y in zip(xs.tolist(), ys.tolist()):
            cells.setdefault((x // 20, y // 20), []).append((x, y))
        ranked = sorted(cells.values(), key=len, reverse=True)
        if ranked:
            best = ranked[0]
            cx = int(sum(p[0] for p in best) / len(best))
            cy = int(sum(p[1] for p in best) / len(best))
            save(city, "resource_food", (cx - 30, cy - 34, cx + 30, cy + 34))

    # --- mapa (tpl_cityhall.png na verdade e mapa) ---
    mp = load("tpl_cityhall.png")
    print("=== mapa ===")
    save(mp, "search", (18, 530, 110, 615))
    save(mp, "city_button", (18, 618, 118, 712))
    save(mp, "alliance_help", (1095, 625, 1205, 715))

    # --- tile vazio com Marcha (tpl_quest.png) ---
    tile = load("tpl_quest.png")
    print("=== marcha / close ===")
    # botao Marcha (direita do popup)
    save(tile, "march", (520, 455, 700, 520))
    # botao azul generico tambem serve de confirm em alguns paineis
    save(tile, "confirm", (340, 455, 510, 520))
    # X do popup Desocupado — topo direito do painel ~ 
    # painel centro-esquerda; X tipicamente ~ 0.62*w? olhando descricao top-right of window
    r = tile[:, :, 0].astype(np.int16)
    g = tile[:, :, 1].astype(np.int16)
    b = tile[:, :, 2].astype(np.int16)
    red = (r > 170) & (g < 80) & (b < 80) & (r > g + 70)
    red[200:, :] = False
    red[:, :500] = False
    red[:, 900:] = False
    ys, xs = np.where(red)
    if len(xs) > 15:
        cells = {}
        for x, y in zip(xs.tolist(), ys.tolist()):
            cells.setdefault((x // 10, y // 10), []).append((x, y))
        best = max(cells.values(), key=len)
        cx = int(sum(p[0] for p in best) / len(best))
        cy = int(sum(p[1] for p in best) / len(best))
        save(tile, "close", (cx - 18, cy - 18, cx + 18, cy + 18))

    # claim/collect: botao verde/azul tipico — usar confirm azul como collect tambem
    save(tile, "claim", (520, 455, 700, 520))
    save(tile, "collect", (520, 455, 700, 520))

    # --- hospital/academy/train de capturas se existirem ---
    for src, name, box in [
        ("tpl_academy.png", "research", (480, 400, 720, 560)),
        ("tpl_hospital.png", "heal", (480, 400, 720, 560)),
    ]:
        p = CAP / src
        if p.exists():
            img = load(src)
            print(f"=== {name} ===")
            save(img, name, box)

    # train: from barracks if we have city hall menu style - use more as placeholder no
    # attack: similar to gather - use a distinct crop from map troops later
    # gather: precisa de menu de recurso — criar a partir de botao verde se houver captura
    gather_cap = CAP / "tpl_gather_target.png"
    if gather_cap.exists():
        gimg = load("tpl_gather_target.png")
        print("=== gather target ===")
        # tenta achar botao verde "Coletar"
        r = gimg[:, :, 0].astype(np.int16)
        g = gimg[:, :, 1].astype(np.int16)
        b = gimg[:, :, 2].astype(np.int16)
        green = (g > 150) & (g > r + 25) & (r < 140) & (b < 140)
        green[:300, :] = False
        ys, xs = np.where(green)
        if len(xs) > 80:
            cells = {}
            for x, y in zip(xs.tolist(), ys.tolist()):
                cells.setdefault((x // 24, y // 24), []).append((x, y))
            best = max(cells.values(), key=len)
            xs_p = [p[0] for p in best]
            ys_p = [p[1] for p in best]
            save(gimg, "gather", (min(xs_p) - 10, min(ys_p) - 10, max(xs_p) + 10, max(ys_p) + 10))
        # attack similar red button
        red = (r > 160) & (g < 90) & (b < 90)
        red[:300, :] = False
        ys, xs = np.where(red)
        if len(xs) > 80:
            cells = {}
            for x, y in zip(xs.tolist(), ys.tolist()):
                cells.setdefault((x // 24, y // 24), []).append((x, y))
            best = max(cells.values(), key=len)
            if len(best) > 60:
                xs_p = [p[0] for p in best]
                ys_p = [p[1] for p in best]
                save(gimg, "attack", (min(xs_p) - 10, min(ys_p) - 10, max(xs_p) + 10, max(ys_p) + 10))

    # search resource icons — painel de busca falhou; usar icones da barra de recursos do topo
    print("=== icones recurso topo (search_*) ===")
    save(city, "search_food", (520, 8, 580, 55))
    save(city, "search_wood", (640, 8, 700, 55))
    save(city, "search_stone", (760, 8, 820, 55))
    save(city, "search_gold", (880, 8, 940, 55))
    # barbaro: usar crop generico do mapa se houver tropa vermelha
    save(mp, "search_barbarian", (1050, 520, 1150, 620))

    # train: botao acao — usar upgrade verde como fallback visual diferente; melhor crop do more nao
    # usar parte do menu construir se tpl_search for build menu
    build = load("tpl_search.png")
    print("=== build menu (train placeholder skip) ===")
    # X close no editor de cidade
    r = build[:, :, 0].astype(np.int16)
    g = build[:, :, 1].astype(np.int16)
    b = build[:, :, 2].astype(np.int16)
    red = (r > 170) & (g < 80) & (b < 80)
    red[180:, :] = False
    ys, xs = np.where(red)
    if len(xs) > 10:
        cells = {}
        for x, y in zip(xs.tolist(), ys.tolist()):
            cells.setdefault((x // 10, y // 10), []).append((x, y))
        best = max(cells.values(), key=len)
        cx = int(sum(p[0] for p in best) / len(best))
        cy = int(sum(p[1] for p in best) / len(best))
        if cy < 120:
            save(build, "close", (cx - 20, cy - 20, cx + 20, cy + 20))

    files = sorted(OUT.glob("*.png"))
    print(f"\nTOTAL {len(files)}")
    for f in files:
        im = cv2.imread(str(f))
        print(f"  {f.name} {im.shape[1]}x{im.shape[0]}" if im is not None else f"  {f.name} BAD")


if __name__ == "__main__":
    main()
