"""Detecta botoes HUD por cor e salva templates limpos."""
from __future__ import annotations

import sys
import time
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.adb.bluestacks import instance_serial, parse_bluestacks_conf
from src.adb.device import AdbDevice
from src.config import load_config

OUT = ROOT / "src" / "assets" / "pt"
OUT.mkdir(parents=True, exist_ok=True)
CAP = ROOT / "captures"


def save_rgb(rgb: np.ndarray, name: str) -> None:
    path = OUT / f"{name}.png"
    cv2.imwrite(str(path), cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))
    print(f"  OK {name} {rgb.shape[1]}x{rgb.shape[0]} -> {path.name}")


def blobs(mask: np.ndarray, min_px=50, cell=16, limit=12):
    ys, xs = np.where(mask)
    if len(xs) < min_px:
        return []
    cells: dict[tuple[int, int], list[tuple[int, int]]] = {}
    for x, y in zip(xs.tolist(), ys.tolist()):
        cells.setdefault((x // cell, y // cell), []).append((x, y))
    out = []
    for pts in cells.values():
        if len(pts) < min_px:
            continue
        xs_p = [p[0] for p in pts]
        ys_p = [p[1] for p in pts]
        out.append(
            (
                len(pts),
                int(np.mean(xs_p)),
                int(np.mean(ys_p)),
                min(xs_p),
                min(ys_p),
                max(xs_p),
                max(ys_p),
            )
        )
    out.sort(reverse=True)
    return out[:limit]


def crop_pad(rgb, x0, y0, x1, y1, pad=4):
    h, w = rgb.shape[:2]
    return rgb[max(0, y0 - pad) : min(h, y1 + pad), max(0, x0 - pad) : min(w, x1 + pad)]


def tight_circle_crop(rgb, cx, cy, radius=42):
    h, w = rgb.shape[:2]
    x0, y0 = max(0, cx - radius), max(0, cy - radius)
    x1, y1 = min(w, cx + radius), min(h, cy + radius)
    return rgb[y0:y1, x0:x1]


def main() -> None:
    cfg = load_config()
    inst = next(i for i in parse_bluestacks_conf(cfg["bluestacks_conf"]) if i.name == "Pie64_1")
    adb = AdbDevice(cfg["adb_path"], instance_serial(inst, cfg), input_backend="win32", window_title=inst.name)
    adb.connect()
    w, h = 1280, 720

    # Fechar overlays e voltar cidade
    for _ in range(4):
        adb.tap(int(w * 0.92), int(h * 0.08))
        time.sleep(0.35)
    adb.tap(int(w * 0.055), int(h * 0.92))
    time.sleep(1.3)
    # se estiver no mapa, castelo; se cidade, mapa — tentar de novo se preciso
    shot = adb.screenshot()
    cv2.imwrite(str(CAP / "tpl_now.png"), cv2.cvtColor(shot, cv2.COLOR_RGB2BGR))

    r = shot[:, :, 0].astype(np.int16)
    g = shot[:, :, 1].astype(np.int16)
    b = shot[:, :, 2].astype(np.int16)

    # Botoes azuis circulares do HUD
    blue = (b > 130) & (b > r + 35) & (b > g + 15) & (r < 140)
    # so cantos
    hud = np.zeros_like(blue)
    hud[int(h * 0.78) :, : int(w * 0.18)] = True  # bottom left
    hud[int(h * 0.78) :, int(w * 0.72) :] = True  # bottom right
    hud[int(h * 0.25) : int(h * 0.55), : int(w * 0.12)] = True  # left mid quest
    hud[: int(h * 0.18), : int(w * 0.15)] = True  # avatar
    mask = blue & hud
    found = blobs(mask, min_px=80, cell=18, limit=10)
    print("blue hud blobs:")
    for item in found:
        n, cx, cy, x0, y0, x1, y1 = item
        print(f"  n={n} center=({cx},{cy}) box=({x0},{y0})-({x1},{y1})")

    # Classificar por posicao
    for item in found:
        n, cx, cy, x0, y0, x1, y1 = item
        bw, bh = x1 - x0, y1 - y0
        if bw < 25 or bh < 25:
            continue
        crop = tight_circle_crop(shot, cx, cy, radius=max(36, max(bw, bh) // 2 + 8))
        if cy > int(h * 0.80) and cx < int(w * 0.15):
            save_rgb(crop, "map_button")
            save_rgb(crop, "city_button")  # same corner; icon changes
        elif cy > int(h * 0.80) and cx > int(w * 0.88):
            save_rgb(crop, "more")
        elif cy > int(h * 0.80) and int(w * 0.75) < cx < int(w * 0.90):
            # alliance help — prefer green handshake if visible nearby
            save_rgb(crop, "alliance_help")
        elif int(h * 0.28) < cy < int(h * 0.50) and cx < int(w * 0.12):
            save_rgb(crop, "quest")
        elif cy < int(h * 0.16) and cx < int(w * 0.12):
            save_rgb(crop, "governor_avatar")

    # Alliance help: green+gold handshake bottom-right
    green = (g > 100) & (g > r - 10) & (r > 80) & (b < 120)
    region = np.zeros_like(green)
    region[int(h * 0.82) :, int(w * 0.78) : int(w * 0.95)] = True
    gh = blobs(green & region, min_px=40, cell=14, limit=3)
    if gh:
        _, cx, cy, x0, y0, x1, y1 = gh[0]
        save_rgb(tight_circle_crop(shot, cx, cy, 40), "alliance_help")

    # Search: on map only — go map if city
    print("Abrindo mapa para search...")
    adb.tap(int(w * 0.055), int(h * 0.92))
    time.sleep(1.4)
    mp = adb.screenshot()
    cv2.imwrite(str(CAP / "tpl_map_now.png"), cv2.cvtColor(mp, cv2.COLOR_RGB2BGR))
    r = mp[:, :, 0].astype(np.int16)
    g = mp[:, :, 1].astype(np.int16)
    b = mp[:, :, 2].astype(np.int16)
    blue = (b > 130) & (b > r + 35) & (b > g + 15) & (r < 140)
    left = np.zeros_like(blue)
    left[int(h * 0.70) : int(h * 0.90), : int(w * 0.15)] = True
    for item in blobs(blue & left, min_px=60, cell=16, limit=4):
        n, cx, cy, x0, y0, x1, y1 = item
        print(f"  map-left blue ({cx},{cy})")
        crop = tight_circle_crop(mp, cx, cy, 40)
        if cy < int(h * 0.86):
            save_rgb(crop, "search")
        else:
            save_rgb(crop, "city_button")

    # Click empty grass for march popup? click near center empty
    # Better: click search then close with red X
    adb.tap(int(w * 0.055), int(h * 0.78))
    time.sleep(1.0)
    sp = adb.screenshot()
    cv2.imwrite(str(CAP / "tpl_search_now.png"), cv2.cvtColor(sp, cv2.COLOR_RGB2BGR))
    r = sp[:, :, 0].astype(np.int16)
    g = sp[:, :, 1].astype(np.int16)
    b = sp[:, :, 2].astype(np.int16)
    # red X
    red = (r > 170) & (g < 85) & (b < 85) & (r > g + 70)
    red[int(h * 0.30) :, :] = False
    for item in blobs(red, min_px=20, cell=10, limit=6):
        n, cx, cy, x0, y0, x1, y1 = item
        if int(w * 0.55) < cx < int(w * 0.92) and cy < int(h * 0.22):
            print(f"  close X at ({cx},{cy})")
            save_rgb(tight_circle_crop(sp, cx, cy, 22), "close")
            # also crop search panel icons if present
            break

    # Resource type icons in search panel — look for colorful icons mid row
    # Approximate from typical RoK search UI: row of 5 icons
    # Find yellow/brown/gray circles in mid band
    band = np.zeros_like(r, dtype=bool)
    band[int(h * 0.40) : int(h * 0.65), int(w * 0.20) : int(w * 0.85)] = True
    yellow = (r > 180) & (g > 140) & (b < 100) & band
    for item in blobs(yellow.astype(bool), min_px=40, cell=20, limit=3):
        _, cx, cy, x0, y0, x1, y1 = item
        save_rgb(tight_circle_crop(sp, cx, cy, 36), "search_food")
        break
    brown = (r > 100) & (g > 70) & (b < 70) & (r > b + 30) & band
    for item in blobs(brown.astype(bool), min_px=40, cell=20, limit=3):
        _, cx, cy, *_ = item
        if abs(cx - int(w * 0.28)) > 40:  # not same as food
            save_rgb(tight_circle_crop(sp, cx, cy, 36), "search_wood")
            break

    # Close search
    adb.tap(int(w * 0.78), int(h * 0.10))
    time.sleep(0.5)

    # Click empty tile for Marcha button
    adb.tap(int(w * 0.45), int(h * 0.45))
    time.sleep(1.0)
    tile = adb.screenshot()
    cv2.imwrite(str(CAP / "tpl_tile_now.png"), cv2.cvtColor(tile, cv2.COLOR_RGB2BGR))
    r = tile[:, :, 0].astype(np.int16)
    g = tile[:, :, 1].astype(np.int16)
    b = tile[:, :, 2].astype(np.int16)
    # light blue buttons
    lblue = (b > 160) & (g > 140) & (r > 100) & (b > r) & (g > r - 10)
    lblue[: int(h * 0.40), :] = False
    for i, item in enumerate(blobs(lblue.astype(bool), min_px=200, cell=28, limit=4)):
        n, cx, cy, x0, y0, x1, y1 = item
        print(f"  light-blue btn ({cx},{cy}) {x1-x0}x{y1-y0}")
        crop = crop_pad(tile, x0, y0, x1, y1, pad=6)
        if i == 0:
            save_rgb(crop, "confirm")
        if i == 1 or (i == 0 and x0 > int(w * 0.45)):
            save_rgb(crop, "march")
            save_rgb(crop, "claim")
            save_rgb(crop, "collect")
    # close X
    red = (r > 170) & (g < 85) & (b < 85)
    red[int(h * 0.35) :, :] = False
    for item in blobs(red, min_px=18, cell=10, limit=5):
        n, cx, cy, *_ = item
        if cx > int(w * 0.45):
            save_rgb(tight_circle_crop(tile, cx, cy, 20), "close")
            adb.tap(cx, cy)
            time.sleep(0.4)
            break

    # Upgrade arrow in city
    adb.tap(int(w * 0.055), int(h * 0.92))
    time.sleep(1.3)
    city = adb.screenshot()
    cv2.imwrite(str(CAP / "tpl_city_now.png"), cv2.cvtColor(city, cv2.COLOR_RGB2BGR))
    r = city[:, :, 0].astype(np.int16)
    g = city[:, :, 1].astype(np.int16)
    b = city[:, :, 2].astype(np.int16)
    arrow = (g > 200) & (r < 90) & (b < 100) & (g > r + 110)
    arrow[: int(h * 0.2), :] = False
    arrow[int(h * 0.75) :, :] = False
    for item in blobs(arrow, min_px=15, cell=12, limit=3):
        n, cx, cy, x0, y0, x1, y1 = item
        print(f"  upgrade arrow ({cx},{cy})")
        save_rgb(tight_circle_crop(city, cx, cy, 26), "upgrade")
        save_rgb(tight_circle_crop(city, cx, cy, 26), "builder_hammer")
        break

    # resource food bubble
    yellow = (r > 210) & (g > 170) & (b < 55) & (g > b + 100)
    yellow[: int(h * 0.25), :] = False
    yellow[int(h * 0.70) :, :] = False
    for item in blobs(yellow, min_px=25, cell=16, limit=2):
        n, cx, cy, *_ = item
        save_rgb(tight_circle_crop(city, cx, cy, 32), "resource_food")
        break

    # VIP
    save_rgb(city[75:125, 85:165].copy(), "vip_chest")

    # Open city hall for action buttons research/heal/train-like green upgrade in menu
    pts = (cfg.get("instances") or {}).get("Pie64_1", {}).get("building_points") or {}
    if "city_hall" in pts:
        nx, ny = pts["city_hall"]
        adb.tap(int(round(nx * w)), int(round(ny * h)))
        time.sleep(1.1)
        ch = adb.screenshot()
        cv2.imwrite(str(CAP / "tpl_ch_menu.png"), cv2.cvtColor(ch, cv2.COLOR_RGB2BGR))
        r = ch[:, :, 0].astype(np.int16)
        g = ch[:, :, 1].astype(np.int16)
        b = ch[:, :, 2].astype(np.int16)
        # green circular upgrade in action row
        green = (g > 140) & (g > r + 40) & (g > b + 20) & (r < 120)
        green[: int(h * 0.35), :] = False
        green[int(h * 0.85) :, :] = False
        for item in blobs(green, min_px=70, cell=16, limit=3):
            n, cx, cy, x0, y0, x1, y1 = item
            print(f"  action green ({cx},{cy})")
            save_rgb(tight_circle_crop(ch, cx, cy, 38), "upgrade")
            break
        adb.tap(int(w * 0.5), int(h * 0.12))
        time.sleep(0.4)

    if "academy" in pts:
        nx, ny = pts["academy"]
        adb.tap(int(round(nx * w)), int(round(ny * h)))
        time.sleep(1.0)
        ac = adb.screenshot()
        # action icons often in a row under building
        save_rgb(ac[int(h * 0.52) : int(h * 0.72), int(w * 0.35) : int(w * 0.65)].copy(), "research")
        adb.tap(int(w * 0.5), int(h * 0.12))
        time.sleep(0.3)
    if "hospital" in pts:
        nx, ny = pts["hospital"]
        adb.tap(int(round(nx * w)), int(round(ny * h)))
        time.sleep(1.0)
        hp = adb.screenshot()
        save_rgb(hp[int(h * 0.52) : int(h * 0.72), int(w * 0.35) : int(w * 0.65)].copy(), "heal")
        adb.tap(int(w * 0.5), int(h * 0.12))
        time.sleep(0.3)
    if "barracks" in pts:
        nx, ny = pts["barracks"]
        adb.tap(int(round(nx * w)), int(round(ny * h)))
        time.sleep(1.0)
        br = adb.screenshot()
        save_rgb(br[int(h * 0.52) : int(h * 0.72), int(w * 0.35) : int(w * 0.65)].copy(), "train")
        adb.tap(int(w * 0.5), int(h * 0.12))
        time.sleep(0.3)

    # search_* from top bar resource icons
    save_rgb(city[5:55, 500:575].copy(), "search_food")
    save_rgb(city[5:55, 620:695].copy(), "search_wood")
    save_rgb(city[5:55, 740:815].copy(), "search_stone")
    save_rgb(city[5:55, 860:935].copy(), "search_gold")

    files = sorted(OUT.glob("*.png"))
    print(f"\nTOTAL {len(files)}")
    for f in files:
        im = cv2.imread(str(f))
        print(f"  {f.name:22s} {im.shape[1]}x{im.shape[0]}" if im is not None else f"  {f.name} BAD")


if __name__ == "__main__":
    main()
