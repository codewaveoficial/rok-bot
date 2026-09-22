"""Recorta templates PNG a partir do screenshot ADB (1280x720)."""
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
from src.paths import ASSETS

OUT = ASSETS / "pt"
OUT.mkdir(parents=True, exist_ok=True)


def save_crop(rgb: np.ndarray, name: str, x0: int, y0: int, x1: int, y1: int) -> Path:
    h, w = rgb.shape[:2]
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(w, x1), min(h, y1)
    if x1 - x0 < 8 or y1 - y0 < 8:
        raise ValueError(f"crop pequeno demais: {name} {x0},{y0}-{x1},{y1}")
    crop = rgb[y0:y1, x0:x1]
    path = OUT / f"{name}.png"
    cv2.imwrite(str(path), cv2.cvtColor(crop, cv2.COLOR_RGB2BGR))
    print(f"  OK {name}: {x1-x0}x{y1-y0} -> {path.name}")
    return path


def find_blobs(mask: np.ndarray, min_px: int = 40, cell: int = 20, limit: int = 8):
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
                int(sum(xs_p) / len(xs_p)),
                int(sum(ys_p) / len(ys_p)),
                min(xs_p),
                min(ys_p),
                max(xs_p),
                max(ys_p),
            )
        )
    out.sort(reverse=True)
    return out[:limit]


def crop_city_hud(rgb: np.ndarray) -> None:
    h, w = rgb.shape[:2]
    print("=== HUD cidade ===")
    # map button bottom-left
    save_crop(rgb, "map_button", int(w * 0.01), int(h * 0.82), int(w * 0.12), int(h * 0.99))
    save_crop(rgb, "city_button", int(w * 0.01), int(h * 0.82), int(w * 0.12), int(h * 0.99))
    # alliance help bottom-right (handshake)
    save_crop(rgb, "alliance_help", int(w * 0.78), int(h * 0.82), int(w * 0.92), int(h * 0.99))
    # more/menu
    save_crop(rgb, "more", int(w * 0.90), int(h * 0.82), int(w * 0.995), int(h * 0.99))
    # quest scroll left
    save_crop(rgb, "quest", int(w * 0.005), int(h * 0.28), int(w * 0.09), int(h * 0.48))
    # governor avatar
    save_crop(rgb, "governor_avatar", int(w * 0.005), int(h * 0.02), int(w * 0.11), int(h * 0.16))
    # VIP area under avatar
    save_crop(rgb, "vip_chest", int(w * 0.08), int(h * 0.10), int(w * 0.18), int(h * 0.20))

    r = rgb[:, :, 0].astype(np.int16)
    g = rgb[:, :, 1].astype(np.int16)
    b = rgb[:, :, 2].astype(np.int16)

    # Green upgrade arrows in city
    mask = (g > 185) & (r < 100) & (b < 110) & (g > r + 90) & (g > b + 70)
    mask[: int(h * 0.18), :] = False
    mask[int(h * 0.78) :, :] = False
    mask[:, : int(w * 0.15)] = False
    mask[:, int(w * 0.85) :] = False
    arrows = find_blobs(mask, min_px=18, cell=14, limit=4)
    if arrows:
        _, cx, cy, *_ = arrows[0]
        save_crop(rgb, "upgrade", cx - 28, cy - 28, cx + 28, cy + 28)
        save_crop(rgb, "builder_hammer", cx - 28, cy - 28, cx + 28, cy + 28)

    # Resource bubbles: white roundish
    white = (r > 215) & (g > 215) & (b > 205) & (np.abs(r - g) < 18)
    white[: int(h * 0.22), :] = False
    white[int(h * 0.72) :, :] = False
    white[:, : int(w * 0.18)] = False
    white[:, int(w * 0.82) :] = False
    bubbles = find_blobs(white, min_px=80, cell=22, limit=10)
    # classify by dominant inner color
    named = {"resource_food": None, "resource_wood": None, "resource_stone": None, "resource_gold": None}
    for n, cx, cy, x0, y0, x1, y1 in bubbles:
        pad = 8
        crop = rgb[max(0, y0 - pad) : min(h, y1 + pad), max(0, x0 - pad) : min(w, x1 + pad)]
        if crop.size == 0:
            continue
        mean = crop.mean(axis=(0, 1))
        rr, gg, bb = float(mean[0]), float(mean[1]), float(mean[2])
        # center patch for icon color
        ch, cw = crop.shape[:2]
        mid = crop[ch // 3 : 2 * ch // 3, cw // 3 : 2 * cw // 3]
        if mid.size == 0:
            continue
        m = mid.mean(axis=(0, 1))
        mr, mg, mb = float(m[0]), float(m[1]), float(m[2])
        key = None
        if mr > 180 and mg > 140 and mb < 90:
            key = "resource_food"  # corn yellow
        elif mr > 120 and mg > 80 and mb < 70 and mr > mb + 40:
            key = "resource_wood"
        elif abs(mr - mg) < 25 and abs(mg - mb) < 25 and 90 < mr < 180:
            key = "resource_stone"
        elif mr > 170 and mg > 130 and mb < 80:
            key = "resource_gold"
        if key and named[key] is None:
            named[key] = (x0 - pad, y0 - pad, x1 + pad, y1 + pad)
    for key, box in named.items():
        if box:
            save_crop(rgb, key, *box)

    # Alliance help green bubble in city
    green = (g > 150) & (g > r + 35) & (g > b + 15) & (r < 130)
    green[: int(h * 0.2), :] = False
    green[int(h * 0.75) :, :] = False
    helps = find_blobs(green, min_px=60, cell=20, limit=3)
    if helps:
        _, cx, cy, x0, y0, x1, y1 = helps[0]
        save_crop(rgb, "alliance_gift", x0 - 6, y0 - 6, x1 + 6, y1 + 6)


def main() -> None:
    cfg = load_config()
    inst = next(i for i in parse_bluestacks_conf(cfg["bluestacks_conf"]) if i.name == "Pie64_1")
    adb = AdbDevice(
        cfg["adb_path"],
        instance_serial(inst, cfg),
        input_backend="win32",
        window_title=inst.name,
    )
    adb.connect()
    rgb = adb.screenshot()
    cv2.imwrite(str(ROOT / "captures" / "tpl_work.png"), cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))
    crop_city_hud(rgb)

    # Interact to capture more
    h, w = rgb.shape[:2]
    print("=== Abrindo Prefeitura para upgrade/confirm ===")
    pts = (cfg.get("instances") or {}).get("Pie64_1", {}).get("building_points") or {}
    if "city_hall" in pts:
        nx, ny = pts["city_hall"]
        adb.tap(int(round(nx * w)), int(round(ny * h)))
        time.sleep(1.2)
        rgb2 = adb.screenshot()
        cv2.imwrite(str(ROOT / "captures" / "tpl_cityhall.png"), cv2.cvtColor(rgb2, cv2.COLOR_RGB2BGR))
        # action buttons under selected building ~ center
        # green upgrade often center of action row
        r = rgb2[:, :, 0].astype(np.int16)
        g = rgb2[:, :, 1].astype(np.int16)
        b = rgb2[:, :, 2].astype(np.int16)
        # green circular upgrade in lower-mid
        mask = (g > 140) & (g > r + 30) & (b < 120) & (r < 120)
        mask[: int(h * 0.35), :] = False
        mask[int(h * 0.85) :, :] = False
        mask[:, : int(w * 0.25)] = False
        mask[:, int(w * 0.75) :] = False
        blobs = find_blobs(mask, min_px=80, cell=18, limit=5)
        if blobs:
            _, cx, cy, x0, y0, x1, y1 = blobs[0]
            save_crop(rgb2, "upgrade", x0 - 4, y0 - 4, x1 + 4, y1 + 4)
            # click upgrade to open confirm panel
            adb.tap(cx, cy)
            time.sleep(1.0)
            rgb3 = adb.screenshot()
            cv2.imwrite(str(ROOT / "captures" / "tpl_upgrade_panel.png"), cv2.cvtColor(rgb3, cv2.COLOR_RGB2BGR))
            # blue confirm button
            r = rgb3[:, :, 0].astype(np.int16)
            g = rgb3[:, :, 1].astype(np.int16)
            b = rgb3[:, :, 2].astype(np.int16)
            blue = (b > 150) & (b > r + 40) & (b > g + 20) & (r < 120)
            blue[: int(h * 0.45), :] = False
            blues = find_blobs(blue, min_px=200, cell=28, limit=3)
            if blues:
                _, cx, cy, x0, y0, x1, y1 = blues[0]
                save_crop(rgb3, "confirm", x0 - 8, y0 - 8, x1 + 8, y1 + 8)
            # red X close
            red = (r > 160) & (g < 90) & (b < 90) & (r > g + 60)
            red[int(h * 0.35) :, :] = False
            reds = find_blobs(red, min_px=20, cell=12, limit=4)
            for item in reds:
                _, cx, cy, x0, y0, x1, y1 = item
                if int(w * 0.55) < cx < int(w * 0.90) and cy < int(h * 0.25):
                    save_crop(rgb3, "close", x0 - 6, y0 - 6, x1 + 6, y1 + 6)
                    adb.tap(cx, cy)
                    time.sleep(0.6)
                    break
            else:
                # close with estimated X
                adb.tap(int(w * 0.78), int(h * 0.10))
                time.sleep(0.5)
        # deselect
        adb.tap(int(w * 0.50), int(h * 0.14))
        time.sleep(0.4)

    print("=== Indo ao mapa para search ===")
    adb.tap(int(w * 0.055), int(h * 0.92))
    time.sleep(1.5)
    rgb_m = adb.screenshot()
    cv2.imwrite(str(ROOT / "captures" / "tpl_map.png"), cv2.cvtColor(rgb_m, cv2.COLOR_RGB2BGR))
    # search magnifier usually bottom-left above city button
    save_crop(rgb_m, "search", int(w * 0.01), int(h * 0.72), int(w * 0.12), int(h * 0.88))
    save_crop(rgb_m, "city_button", int(w * 0.01), int(h * 0.82), int(w * 0.12), int(h * 0.99))
    # click search
    adb.tap(int(w * 0.055), int(h * 0.80))
    time.sleep(1.0)
    rgb_s = adb.screenshot()
    cv2.imwrite(str(ROOT / "captures" / "tpl_search.png"), cv2.cvtColor(rgb_s, cv2.COLOR_RGB2BGR))
    # resource type icons in search panel - approximate row
    save_crop(rgb_s, "search_food", int(w * 0.22), int(h * 0.45), int(w * 0.34), int(h * 0.62))
    save_crop(rgb_s, "search_wood", int(w * 0.34), int(h * 0.45), int(w * 0.46), int(h * 0.62))
    save_crop(rgb_s, "search_stone", int(w * 0.46), int(h * 0.45), int(w * 0.58), int(h * 0.62))
    save_crop(rgb_s, "search_gold", int(w * 0.58), int(h * 0.45), int(w * 0.70), int(h * 0.62))
    save_crop(rgb_s, "search_barbarian", int(w * 0.70), int(h * 0.45), int(w * 0.82), int(h * 0.62))
    # close search
    r = rgb_s[:, :, 0].astype(np.int16)
    g = rgb_s[:, :, 1].astype(np.int16)
    b = rgb_s[:, :, 2].astype(np.int16)
    red = (r > 160) & (g < 90) & (b < 90)
    red[int(h * 0.35) :, :] = False
    reds = find_blobs(red, min_px=18, cell=12, limit=5)
    closed = False
    for item in reds:
        _, cx, cy, x0, y0, x1, y1 = item
        if cx > int(w * 0.55):
            save_crop(rgb_s, "close", x0 - 6, y0 - 6, x1 + 6, y1 + 6)
            adb.tap(cx, cy)
            closed = True
            time.sleep(0.6)
            break
    if not closed:
        adb.tap(int(w * 0.78), int(h * 0.12))
        time.sleep(0.5)

    # back to city
    adb.tap(int(w * 0.055), int(h * 0.92))
    time.sleep(1.4)

    print("=== Quest panel ===")
    adb.tap(int(w * 0.04), int(h * 0.38))
    time.sleep(1.2)
    rgb_q = adb.screenshot()
    cv2.imwrite(str(ROOT / "captures" / "tpl_quest.png"), cv2.cvtColor(rgb_q, cv2.COLOR_RGB2BGR))
    r = rgb_q[:, :, 0].astype(np.int16)
    g = rgb_q[:, :, 1].astype(np.int16)
    b = rgb_q[:, :, 2].astype(np.int16)
    # green/claim buttons often
    green = (g > 150) & (g > r + 25) & (b < 140)
    green[: int(h * 0.2), :] = False
    greens = find_blobs(green, min_px=120, cell=24, limit=4)
    if greens:
        _, cx, cy, x0, y0, x1, y1 = greens[0]
        save_crop(rgb_q, "claim", x0 - 6, y0 - 6, x1 + 6, y1 + 6)
        save_crop(rgb_q, "collect", x0 - 6, y0 - 6, x1 + 6, y1 + 6)
    blue = (b > 150) & (b > r + 40) & (b > g + 15) & (r < 130)
    blue[: int(h * 0.25), :] = False
    blues = find_blobs(blue, min_px=150, cell=26, limit=3)
    if blues and not greens:
        _, cx, cy, x0, y0, x1, y1 = blues[0]
        save_crop(rgb_q, "claim", x0 - 6, y0 - 6, x1 + 6, y1 + 6)
        save_crop(rgb_q, "collect", x0 - 6, y0 - 6, x1 + 6, y1 + 6)
    red = (r > 160) & (g < 90) & (b < 90)
    red[int(h * 0.35) :, :] = False
    for item in find_blobs(red, min_px=18, cell=12, limit=5):
        _, cx, cy, x0, y0, x1, y1 = item
        if cx > int(w * 0.55):
            save_crop(rgb_q, "close", x0 - 6, y0 - 6, x1 + 6, y1 + 6)
            adb.tap(cx, cy)
            time.sleep(0.6)
            break

    print("=== Academia research / hospital heal ===")
    rgb = adb.screenshot()
    if "academy" in pts:
        nx, ny = pts["academy"]
        adb.tap(int(round(nx * w)), int(round(ny * h)))
        time.sleep(1.0)
        rgb_a = adb.screenshot()
        cv2.imwrite(str(ROOT / "captures" / "tpl_academy.png"), cv2.cvtColor(rgb_a, cv2.COLOR_RGB2BGR))
        # try crop action icons row
        save_crop(rgb_a, "research", int(w * 0.42), int(h * 0.55), int(w * 0.58), int(h * 0.78))
        adb.tap(int(w * 0.50), int(h * 0.14))
        time.sleep(0.4)
    if "hospital" in pts:
        nx, ny = pts["hospital"]
        adb.tap(int(round(nx * w)), int(round(ny * h)))
        time.sleep(1.0)
        rgb_h = adb.screenshot()
        cv2.imwrite(str(ROOT / "captures" / "tpl_hospital.png"), cv2.cvtColor(rgb_h, cv2.COLOR_RGB2BGR))
        save_crop(rgb_h, "heal", int(w * 0.42), int(h * 0.55), int(w * 0.58), int(h * 0.78))
        adb.tap(int(w * 0.50), int(h * 0.14))
        time.sleep(0.4)
    if "barracks" in pts:
        nx, ny = pts["barracks"]
        adb.tap(int(round(nx * w)), int(round(ny * h)))
        time.sleep(1.0)
        rgb_b = adb.screenshot()
        save_crop(rgb_b, "train", int(w * 0.42), int(h * 0.55), int(w * 0.58), int(h * 0.78))
        adb.tap(int(w * 0.50), int(h * 0.14))
        time.sleep(0.4)

    # Try gather/attack/march labels as placeholders from map search food flow
    print("=== Tentando gather/march via search food ===")
    adb.tap(int(w * 0.055), int(h * 0.92))  # map
    time.sleep(1.3)
    adb.tap(int(w * 0.055), int(h * 0.80))  # search
    time.sleep(0.9)
    adb.tap(int(w * 0.28), int(h * 0.55))  # food
    time.sleep(0.4)
    adb.tap(int(w * 0.55), int(h * 0.78))  # search button
    time.sleep(1.5)
    rgb_g = adb.screenshot()
    cv2.imwrite(str(ROOT / "captures" / "tpl_gather_target.png"), cv2.cvtColor(rgb_g, cv2.COLOR_RGB2BGR))
    # gather button often green near bottom-center of node menu
    r = rgb_g[:, :, 0].astype(np.int16)
    g = rgb_g[:, :, 1].astype(np.int16)
    b = rgb_g[:, :, 2].astype(np.int16)
    green = (g > 140) & (g > r + 20) & (b < 150)
    green[: int(h * 0.4), :] = False
    greens = find_blobs(green, min_px=100, cell=22, limit=4)
    if greens:
        _, cx, cy, x0, y0, x1, y1 = greens[0]
        save_crop(rgb_g, "gather", x0 - 6, y0 - 6, x1 + 6, y1 + 6)
        adb.tap(cx, cy)
        time.sleep(1.0)
        rgb_march = adb.screenshot()
        cv2.imwrite(str(ROOT / "captures" / "tpl_march.png"), cv2.cvtColor(rgb_march, cv2.COLOR_RGB2BGR))
        r = rgb_march[:, :, 0].astype(np.int16)
        g = rgb_march[:, :, 1].astype(np.int16)
        b = rgb_march[:, :, 2].astype(np.int16)
        blue = (b > 145) & (b > r + 35) & (b > g + 10)
        blue[: int(h * 0.5), :] = False
        blues = find_blobs(blue, min_px=150, cell=26, limit=3)
        if blues:
            _, cx, cy, x0, y0, x1, y1 = blues[0]
            save_crop(rgb_march, "march", x0 - 6, y0 - 6, x1 + 6, y1 + 6)
            # don't send march - close
        red = (r > 160) & (g < 90) & (b < 90)
        red[int(h * 0.4) :, :] = False
        for item in find_blobs(red, min_px=18, cell=12, limit=5):
            _, cx, cy, *_rest = item
            if cx > int(w * 0.5):
                adb.tap(cx, cy)
                time.sleep(0.5)
                break
    # close leftover and return city
    for _ in range(3):
        adb.tap(int(w * 0.78), int(h * 0.10))
        time.sleep(0.4)
    adb.tap(int(w * 0.055), int(h * 0.92))
    time.sleep(1.0)

    # barbarian/attack: open search barbarian only for icon crop (already have search_barbarian)
    # duplicate attack as green if we can find on map - skip sending

    files = sorted(OUT.glob("*.png"))
    print(f"\n=== TOTAL {len(files)} templates em {OUT} ===")
    for f in files:
        print(" ", f.name)


if __name__ == "__main__":
    main()
