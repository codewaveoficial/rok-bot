"""Auditoria completa do bot — estado, templates, live UI."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.adb.bluestacks import instance_serial, parse_bluestacks_conf
from src.adb.device import AdbDevice
from src.adb import win_input as wi
from src.config import load_config
from src.paths import ASSETS
from src.tasks.base import TaskContext
from src.vision.matcher import TemplateMatcher


def main() -> None:
    cfg = load_config()
    print("=== CONFIG ===")
    for k in [
        "input_backend",
        "city_zoom_out",
        "city_zoom_out_steps",
        "city_zoom_wheel_delta",
        "match_threshold",
        "game_language",
        "aggressive_close",
        "idle_after_cycles",
        "idle_sleep_s",
        "loop_sleep_s",
    ]:
        print(f"  {k}: {cfg.get(k)}")
    tasks = {k: v for k, v in (cfg.get("tasks") or {}).items() if v}
    print("  active tasks:", tasks)

    insts = parse_bluestacks_conf(cfg["bluestacks_conf"])
    print("=== INSTANCES ===")
    for i in insts:
        b = (cfg.get("instances") or {}).get(i.name) or {}
        pts = b.get("building_points") or {}
        print(
            f"  {i.name} enabled={b.get('enabled')} serial={instance_serial(i, cfg)} "
            f"res={i.resolution_label} CH={b.get('city_hall')} buildings={list(pts.keys())}"
        )

    lang = cfg.get("game_language", "pt")
    root = ASSETS / lang
    pngs = sorted(root.glob("*.png")) if root.exists() else []
    print(f"=== TEMPLATES {lang} count={len(pngs)} ===")
    print(" ", [p.stem for p in pngs])

    needed = [
        "map_button",
        "close",
        "confirm",
        "claim",
        "collect",
        "upgrade",
        "search",
        "alliance_help",
        "quest",
        "heal",
        "train",
        "gather",
        "march",
        "attack",
        "research",
        "vip_chest",
    ]
    have = {p.stem for p in pngs}
    missing = [n for n in needed if n not in have]
    print("  missing critical:", missing)

    target = next(
        (i for i in insts if (cfg.get("instances") or {}).get(i.name, {}).get("enabled")),
        insts[0] if insts else None,
    )
    if not target:
        print("Nenhuma instancia")
        return

    adb = AdbDevice(
        cfg["adb_path"],
        instance_serial(target, cfg),
        input_backend=str(cfg.get("input_backend", "win32")),
        window_title=target.name,
    )
    print(f"=== LIVE {target.name} online={adb.is_online()} ===")
    shot = adb.screenshot()
    h, w = shot.shape[:2]
    print(f"  shot {w}x{h}")
    found = wi.find_bluestacks_window(target.name)
    if not found:
        print("  janela BlueStacks nao encontrada")
        return
    hwnd, title = found
    hd = wi.find_hd_player_rect(hwnd)
    print(f"  window={title!r} hd-player={hd}")

    matcher = TemplateMatcher(lang, float(cfg.get("match_threshold", 0.82)))
    bucket = (cfg.get("instances") or {}).get(target.name) or {}
    ctx = TaskContext(
        device=adb,
        matcher=matcher,
        config=cfg,
        instance_cfg=bucket,
        log=lambda m: print(f"  LOG {m}"),
    )
    print(
        f"  city={ctx.is_in_city(shot)} map={ctx.is_on_map(shot)} "
        f"overlay={ctx._looks_like_overlay(shot)} chat={ctx._looks_like_alliance_chat(shot)} "
        f"parchment={ctx._looks_like_parchment_panel(shot)}"
    )
    print(f"  red_x={ctx.find_red_close_button(shot)} bubbles={len(ctx.find_resource_bubbles(shot))}")

    print("=== TEMPLATE MATCHES ===")
    for n in needed:
        m = matcher.find_any(shot, [n])
        if m:
            print(f"  {n}: {m.score:.2f} @ {m.center}")
        else:
            print(f"  {n}: —")

    print("=== CLEAR_UI DRY ===")
    before = shot.copy()
    acted = ctx.clear_ui(rounds=4)
    after = ctx.shot(refresh=True)
    import numpy as np

    mad = float(np.mean(np.abs(before.astype("f4") - after.astype("f4"))))
    print(f"  acted={acted} mad={mad:.2f} city_after={ctx.is_in_city(after)} overlay_after={ctx._looks_like_overlay(after)}")


if __name__ == "__main__":
    main()
