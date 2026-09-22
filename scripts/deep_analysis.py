"""Analise profunda do estado do bot."""
from __future__ import annotations

import sys
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.adb import win_input as wi
from src.adb.bluestacks import instance_serial, parse_bluestacks_conf
from src.adb.device import AdbDevice
from src.config import load_config
from src.paths import ASSETS
from src.tasks import TASKS
from src.tasks.base import TaskContext
from src.vision.matcher import TemplateMatcher


def main() -> None:
    cfg = load_config()
    print("=== CONFIG ===")
    for k in [
        "input_backend",
        "city_zoom_out",
        "city_zoom_out_steps",
        "match_threshold",
        "game_language",
        "idle_after_cycles",
        "idle_sleep_s",
        "loop_sleep_s",
    ]:
        print(f"  {k}: {cfg.get(k)}")
    print("  tasks on:", [k for k, v in (cfg.get("tasks") or {}).items() if v])

    out = ASSETS / "pt"
    pngs = sorted(out.glob("*.png")) if out.exists() else []
    print(f"\n=== TEMPLATES ({len(pngs)}) ===")
    critical = [
        "close",
        "confirm",
        "claim",
        "collect",
        "upgrade",
        "search",
        "gather",
        "march",
        "attack",
        "alliance_help",
        "quest",
        "heal",
        "train",
        "research",
        "map_button",
        "city_button",
        "vip_chest",
        "governor_avatar",
        "resource_food",
        "more",
    ]
    for n in critical:
        p = out / f"{n}.png"
        if not p.exists():
            print(f"  MISSING {n}")
            continue
        im = cv2.imread(str(p))
        if im is None:
            print(f"  BROKEN {n}")
            continue
        # qualidade grosseira: variancia baixa = crop solido/ruim
        var = float(im.var())
        flag = " OK" if var > 200 and min(im.shape[:2]) >= 36 else " WEAK"
        print(f"  {n:18s} {im.shape[1]:4d}x{im.shape[0]:<4d} var={var:8.1f}{flag}")

    inst = next(i for i in parse_bluestacks_conf(cfg["bluestacks_conf"]) if i.name == "Pie64_1")
    bucket = (cfg.get("instances") or {}).get(inst.name) or {}
    pts = bucket.get("building_points") or {}
    print(f"\n=== INSTANCE {inst.name} ===")
    print(f"  res={inst.resolution_label} CH={bucket.get('city_hall')} buildings={len(pts)}")
    print(f"  calibrated: {sorted(pts.keys())}")

    adb = AdbDevice(
        cfg["adb_path"],
        instance_serial(inst, cfg),
        input_backend="win32",
        window_title=inst.name,
    )
    print("  connect:", adb.connect())
    print("  online:", adb.is_online())
    shot = adb.screenshot()
    h, w = shot.shape[:2]
    cv2.imwrite(str(ROOT / "captures" / "analysis_now.png"), cv2.cvtColor(shot, cv2.COLOR_RGB2BGR))
    found = wi.find_bluestacks_window(inst.name)
    hd = wi.find_hd_player_rect(found[0]) if found else None
    print(f"  shot={w}x{h} window={found[1] if found else None} hd={hd}")

    thr = float(cfg.get("match_threshold", 0.82))
    m = TemplateMatcher("pt", thr)
    ctx = TaskContext(device=adb, matcher=m, config=cfg, instance_cfg=bucket, log=lambda _x: None)

    print("\n=== LIVE STATE ===")
    print(f"  city={ctx.is_in_city(shot)} map={ctx.is_on_map(shot)} overlay={ctx._looks_like_overlay(shot)}")
    print(
        f"  chat={ctx._looks_like_alliance_chat(shot)} parchment={ctx._looks_like_parchment_panel(shot)} "
        f"blue_panel={ctx._looks_like_blue_panel(shot)} reward={ctx._looks_like_reward_modal(shot)}"
    )
    print(
        f"  bubbles={len(ctx.find_resource_bubbles(shot))} helps={len(ctx.find_help_icons(shot))} "
        f"arrows={len(ctx.find_upgrade_arrows(shot))} heal_icons={len(ctx.find_heal_icons(shot))}"
    )
    print(f"  red_x={ctx.find_red_close_button(shot)}")

    print(f"\n=== MATCH @{thr:.2f} ===")
    hits = 0
    for n in critical:
        hit = m.find(shot, n)
        if hit:
            hits += 1
            print(f"  {n:18s} {hit.score:.2f} @ {hit.center}")
        else:
            print(f"  {n:18s} MISS")
    print(f"  hits {hits}/{len(critical)}")

    print("\n=== MATCH @0.70 ===")
    m2 = TemplateMatcher("pt", 0.70)
    hits2 = 0
    for n in critical:
        hit = m2.find(shot, n)
        if hit:
            hits2 += 1
            print(f"  {n:18s} {hit.score:.2f} @ {hit.center}")
    print(f"  hits {hits2}/{len(critical)}")

    # Match against clean city capture if exists
    base = ROOT / "captures" / "tpl_base.png"
    if base.exists():
        base_rgb = cv2.cvtColor(cv2.imread(str(base)), cv2.COLOR_BGR2RGB)
        print("\n=== MATCH vs tpl_base (cidade limpa salva) @0.82 ===")
        hb = 0
        for n in critical:
            hit = m.find(base_rgb, n)
            if hit:
                hb += 1
                print(f"  {n:18s} {hit.score:.2f} @ {hit.center}")
        print(f"  hits {hb}/{len(critical)}")

    print("\n=== TASK can_run (tela atual) ===")
    for t in TASKS:
        try:
            ok = bool(t.can_run(shot, ctx))
        except Exception as exc:  # noqa: BLE001
            print(f"  {t.name:14s} ERROR {exc}")
            continue
        miss = t.missing_templates(m)
        print(f"  {t.name:14s} can_run={str(ok):5s} missing={miss[:5]}")

    print("\n=== GAPS / RISCOS ===")
    weak = []
    for n in critical:
        p = out / f"{n}.png"
        if not p.exists():
            weak.append(f"{n}: ausente")
            continue
        im = cv2.imread(str(p))
        if im is None or float(im.var()) < 200 or min(im.shape[:2]) < 36:
            weak.append(f"{n}: recorte fraco/ruim")
    for witem in weak:
        print(f"  - {witem}")
    if not ctx.is_in_city(shot) and not ctx.is_on_map(shot):
        print("  - Tela atual NAO e cidade/mapa RoK (loja/pacote/overlay?)")
    if hd is None:
        print("  - HD-Player nao encontrado (janela errada?)")
    if hits < 5:
        print("  - Poucos templates batem na tela atual — recortes ou estado de UI")
    map_needed = ["search", "gather", "march", "attack"]
    if any(not (out / f"{n}.png").exists() or float(cv2.imread(str(out / f'{n}.png')).var()) < 200 for n in map_needed if (out / f"{n}.png").exists()):
        print("  - Templates de mapa (search/gather/march/attack) incompletos/fracos")
    print("  - Sem templates bons de close/confirm o clear_ui depende so de heuristics")
    print("  - Coleta/upgrade/ajuda sem template ainda usam cor (mais falso positivo)")


if __name__ == "__main__":
    main()
