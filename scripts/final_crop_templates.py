"""Recorte preciso a partir de captura boa da cidade (sem clicar no jogo)."""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "src" / "assets" / "pt"
CAP = ROOT / "captures"
OUT.mkdir(parents=True, exist_ok=True)


def save(crop: np.ndarray, name: str) -> None:
    if crop.size == 0:
        print("FAIL", name)
        return
    path = OUT / f"{name}.png"
    cv2.imwrite(str(path), cv2.cvtColor(crop, cv2.COLOR_RGB2BGR))
    print(f"OK {name:20s} {crop.shape[1]}x{crop.shape[0]}")


def main() -> None:
    # Preferir captura limpa da cidade
    for fname in ("tpl_base.png", "tpl_work.png"):
        p = CAP / fname
        if p.exists():
            bgr = cv2.imread(str(p))
            break
    else:
        raise SystemExit("sem captura base")
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    h, w = rgb.shape[:2]
    print(f"source {w}x{h}")

    # --- HUD fixo conhecido em 1280x720 RoK ---
    # map globe bottom-left
    save(rgb[620:710, 22:112].copy(), "map_button")
    # city button same slot when on map — keep copy for now
    save(rgb[620:710, 22:112].copy(), "city_button")
    # alliance help handshake bottom-right (exclude far menu)
    save(rgb[628:708, 1105:1190].copy(), "alliance_help")
    # more/menu
    save(rgb[628:708, 1195:1270].copy(), "more")
    # quest scroll left — so o icone
    save(rgb[268:340, 12:78].copy(), "quest")
    # governor avatar
    save(rgb[14:100, 12:95].copy(), "governor_avatar")
    # VIP under avatar
    save(rgb[88:128, 95:160].copy(), "vip_chest")
    # top resource icons
    save(rgb[8:52, 505:575].copy(), "search_food")
    save(rgb[8:52, 625:695].copy(), "search_wood")
    save(rgb[8:52, 745:815].copy(), "search_stone")
    save(rgb[8:52, 865:935].copy(), "search_gold")
    save(rgb[8:52, 1000:1070].copy(), "resource_food")  # may be gem; overwrite food from bubble below

    # Detect green upgrade arrows
    r = rgb[:, :, 0].astype(np.int16)
    g = rgb[:, :, 1].astype(np.int16)
    b = rgb[:, :, 2].astype(np.int16)
    arrow = (g > 205) & (r < 85) & (b < 95) & (g > r + 120)
    arrow[:160, :] = False
    arrow[560:, :] = False
    arrow[:, :120] = False
    arrow[:, 1100:] = False
    ys, xs = np.where(arrow)
    if len(xs) > 10:
        # pick densest
        cells = {}
        for x, y in zip(xs.tolist(), ys.tolist()):
            cells.setdefault((x // 10, y // 10), []).append((x, y))
        best = max(cells.values(), key=len)
        cx = int(np.mean([p[0] for p in best]))
        cy = int(np.mean([p[1] for p in best]))
        save(rgb[cy - 24 : cy + 24, cx - 24 : cx + 24].copy(), "upgrade")
        save(rgb[cy - 24 : cy + 24, cx - 24 : cx + 24].copy(), "builder_hammer")
        print(f"  upgrade @ {cx},{cy}")

    # Yellow corn bubble
    yellow = (r > 215) & (g > 175) & (b < 50) & (g > b + 110)
    yellow[:200, :] = False
    yellow[520:, :] = False
    ys, xs = np.where(yellow)
    if len(xs) > 20:
        cells = {}
        for x, y in zip(xs.tolist(), ys.tolist()):
            cells.setdefault((x // 14, y // 14), []).append((x, y))
        best = max(cells.values(), key=len)
        cx = int(np.mean([p[0] for p in best]))
        cy = int(np.mean([p[1] for p in best]))
        save(rgb[cy - 32 : cy + 36, cx - 30 : cx + 30].copy(), "resource_food")
        print(f"  food bubble @ {cx},{cy}")

    # Green alliance help bubble in city
    green = (g > 155) & (g > r + 40) & (g > b + 25) & (r < 120)
    green[:180, :] = False
    green[560:, :] = False
    ys, xs = np.where(green)
    if len(xs) > 40:
        cells = {}
        for x, y in zip(xs.tolist(), ys.tolist()):
            cells.setdefault((x // 16, y // 16), []).append((x, y))
        best = max(cells.values(), key=len)
        if len(best) > 40:
            cx = int(np.mean([p[0] for p in best]))
            cy = int(np.mean([p[1] for p in best]))
            save(rgb[cy - 28 : cy + 28, cx - 28 : cx + 28].copy(), "alliance_gift")
            print(f"  help bubble @ {cx},{cy}")

    # From map capture if available
    for map_name in ("tpl_map.png", "tpl_cityhall.png", "tpl_map_now.png"):
        mp = CAP / map_name
        if not mp.exists():
            continue
        mrgb = cv2.cvtColor(cv2.imread(str(mp)), cv2.COLOR_BGR2RGB)
        if mrgb.shape[0] < 700:
            continue
        print(f"map source {map_name}")
        # search lupa above city button
        save(mrgb[535:610, 25:105].copy(), "search")
        save(mrgb[620:710, 22:112].copy(), "city_button")
        save(mrgb[628:708, 1105:1190].copy(), "alliance_help")
        break

    # From empty-tile popup with Marcha
    for tile_name in ("tpl_quest.png", "tpl_tile_now.png"):
        tp = CAP / tile_name
        if not tp.exists():
            continue
        trgb = cv2.cvtColor(cv2.imread(str(tp)), cv2.COLOR_BGR2RGB)
        print(f"tile source {tile_name}")
        # Find light-blue rectangular buttons with enough area
        r = trgb[:, :, 0].astype(np.int16)
        g = trgb[:, :, 1].astype(np.int16)
        b = trgb[:, :, 2].astype(np.int16)
        # RoK light cyan buttons
        cyan = (b > 170) & (g > 160) & (r > 80) & (r < 180) & (b > r + 20)
        cyan[:350, :] = False
        ys, xs = np.where(cyan)
        if len(xs) > 200:
            cells = {}
            for x, y in zip(xs.tolist(), ys.tolist()):
                cells.setdefault((x // 30, y // 20), []).append((x, y))
            ranked = sorted(
                (
                    (
                        len(pts),
                        min(p[0] for p in pts),
                        min(p[1] for p in pts),
                        max(p[0] for p in pts),
                        max(p[1] for p in pts),
                    )
                    for pts in cells.values()
                    if len(pts) > 150
                ),
                reverse=True,
            )
            buttons = []
            for n, x0, y0, x1, y1 in ranked[:6]:
                if x1 - x0 < 60 or y1 - y0 < 20:
                    continue
                buttons.append((x0, y0, x1, y1))
            buttons.sort(key=lambda t: t[0])
            print("  buttons", buttons)
            if len(buttons) >= 2:
                x0, y0, x1, y1 = buttons[0]
                save(trgb[y0 - 4 : y1 + 4, x0 - 4 : x1 + 4].copy(), "confirm")
                x0, y0, x1, y1 = buttons[1]
                save(trgb[y0 - 4 : y1 + 4, x0 - 4 : x1 + 4].copy(), "march")
                save(trgb[y0 - 4 : y1 + 4, x0 - 4 : x1 + 4].copy(), "claim")
                save(trgb[y0 - 4 : y1 + 4, x0 - 4 : x1 + 4].copy(), "collect")
            elif len(buttons) == 1:
                x0, y0, x1, y1 = buttons[0]
                save(trgb[y0 - 4 : y1 + 4, x0 - 4 : x1 + 4].copy(), "confirm")
                save(trgb[y0 - 4 : y1 + 4, x0 - 4 : x1 + 4].copy(), "march")
        # red X
        red = (r > 175) & (g < 80) & (b < 80) & (r > g + 80)
        red[250:, :] = False
        ys, xs = np.where(red)
        if len(xs) > 12:
            cells = {}
            for x, y in zip(xs.tolist(), ys.tolist()):
                cells.setdefault((x // 8, y // 8), []).append((x, y))
            best = max(cells.values(), key=len)
            cx = int(np.mean([p[0] for p in best]))
            cy = int(np.mean([p[1] for p in best]))
            if cx > 500:
                save(trgb[cy - 18 : cy + 18, cx - 18 : cx + 18].copy(), "close")
                print(f"  close @ {cx},{cy}")
        break

    # gather/attack: keep previous only if decent size; else remove bad tiny ones
    for bad in ("gather.png", "attack.png"):
        p = OUT / bad
        if p.exists():
            im = cv2.imread(str(p))
            if im is None or im.shape[0] < 40 or im.shape[1] < 40:
                # create gather from alliance_help style green? skip
                print(f"keep/replace later {bad}")

    # train/heal/research: crop from academy/hospital captures if large enough region with icons
    for src, name in (("tpl_academy.png", "research"), ("tpl_hospital.png", "heal")):
        p = CAP / src
        if not p.exists():
            continue
        img = cv2.cvtColor(cv2.imread(str(p)), cv2.COLOR_BGR2RGB)
        # find circular action buttons under selection
        r = img[:, :, 0].astype(np.int16)
        g = img[:, :, 1].astype(np.int16)
        b = img[:, :, 2].astype(np.int16)
        blue = (b > 140) & (b > r + 30) & (r < 130)
        blue[:300, :] = False
        blue[600:, :] = False
        ys, xs = np.where(blue)
        if len(xs) > 80:
            cells = {}
            for x, y in zip(xs.tolist(), ys.tolist()):
                cells.setdefault((x // 18, y // 18), []).append((x, y))
            best = max(cells.values(), key=len)
            cx = int(np.mean([p[0] for p in best]))
            cy = int(np.mean([p[1] for p in best]))
            save(img[cy - 40 : cy + 40, cx - 40 : cx + 40].copy(), name)
            if name == "heal":
                save(img[cy - 40 : cy + 40, cx - 40 : cx + 40].copy(), "train")

    # search_barbarian: red troop blob from map
    for map_name in ("tpl_cityhall.png", "tpl_map.png"):
        mp = CAP / map_name
        if not mp.exists():
            continue
        mrgb = cv2.cvtColor(cv2.imread(str(mp)), cv2.COLOR_BGR2RGB)
        r = mrgb[:, :, 0].astype(np.int16)
        g = mrgb[:, :, 1].astype(np.int16)
        b = mrgb[:, :, 2].astype(np.int16)
        red = (r > 150) & (g < 80) & (b < 80)
        red[:100, :] = False
        red[650:, :] = False
        ys, xs = np.where(red)
        if len(xs) > 30:
            cells = {}
            for x, y in zip(xs.tolist(), ys.tolist()):
                cells.setdefault((x // 14, y // 14), []).append((x, y))
            best = max(cells.values(), key=len)
            if len(best) > 25:
                cx = int(np.mean([p[0] for p in best]))
                cy = int(np.mean([p[1] for p in best]))
                save(mrgb[cy - 35 : cy + 35, cx - 35 : cx + 35].copy(), "search_barbarian")
                save(mrgb[cy - 35 : cy + 35, cx - 35 : cx + 35].copy(), "attack")
                break

    print("\n=== resultado ===")
    for f in sorted(OUT.glob("*.png")):
        im = cv2.imread(str(f))
        print(f"  {f.name:22s} {im.shape[1]}x{im.shape[0]}")


if __name__ == "__main__":
    main()
