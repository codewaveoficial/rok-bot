"""Teste rapido dos detectores automaticos (sem templates)."""
from __future__ import annotations

import sys
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.adb.bluestacks import instance_serial, parse_bluestacks_conf, probe_all_instances
from src.adb.device import AdbDevice
from src.config import load_config
from src.paths import CAPTURES
from src.tasks.base import TaskContext
from src.vision.auto import (
    ActionKind,
    find_action,
    find_blue_button,
    find_help_badges,
    find_map_toggle,
    find_resource_bubbles,
    find_search_hud,
    find_upgrade_arrows,
)
from src.vision.matcher import TemplateMatcher


def fmt(hits) -> str:
    if hits is None:
        return "MISS"
    if isinstance(hits, list):
        if not hits:
            return "MISS"
        pts = ", ".join(f"({h.x},{h.y})" for h in hits[:5])
        return f"{len(hits)}x {pts}"
    return f"({hits.x},{hits.y}) [{hits.source} score={hits.score:.2f}]"


def main() -> None:
    cfg = load_config()
    CAPTURES.mkdir(exist_ok=True)
    insts = parse_bluestacks_conf(cfg["bluestacks_conf"])
    probes = probe_all_instances(insts, cfg["adb_path"])

    print("=== INSTANCIAS ===")
    for p in probes:
        status = "ONLINE" if p.online else "offline"
        print(f"  {p.instance.name}: {status} {p.instance.serial}")

    online = [p for p in probes if p.online]
    if not online:
        print("Nenhuma instancia online. Abra o BlueStacks com RoK na cidade e rode de novo.")
        return

    inst = online[0].instance
    for p in online:
        if p.instance.name == "Pie64_1":
            inst = p.instance
            break

    print(f"\nTestando em {inst.name}...")
    device = AdbDevice(
        cfg["adb_path"],
        instance_serial(inst, cfg),
        input_backend="win32",
        window_title=inst.name,
    )
    device.connect()
    shot = device.screenshot()
    live_path = CAPTURES / "vision_test_live.png"
    cv2.imwrite(str(live_path), cv2.cvtColor(shot, cv2.COLOR_RGB2BGR))
    print(f"Screenshot: {live_path} ({shot.shape[1]}x{shot.shape[0]})")

    matcher = TemplateMatcher(cfg.get("game_language", "pt"), float(cfg.get("match_threshold", 0.82)))
    ctx = TaskContext(
        device=device,
        matcher=matcher,
        config=cfg,
        instance_cfg=(cfg.get("instances") or {}).get(inst.name) or {},
        log=print,
    )
    ctx.last_screenshot = shot

    print("\n=== ESTADO ===")
    print(f"  loading: {ctx.is_loading_screen(shot)}")
    print(f"  city:    {ctx.is_in_city(shot)}")
    print(f"  map:     {ctx.is_on_map(shot)}")
    print(f"  overlay: {ctx._looks_like_overlay(shot)}")
    print(f"  state:   {ctx.screen_state(shot).value}")

    bubbles = find_resource_bubbles(shot)
    arrows = find_upgrade_arrows(shot)
    helps = find_help_badges(shot)
    mapa = find_map_toggle(shot)
    search = find_search_hud(shot)
    blue = find_blue_button(shot)
    confirm = find_action(shot, ActionKind.CONFIRM)
    attack = find_action(shot, ActionKind.ATTACK)
    gather = find_action(shot, ActionKind.GATHER)
    march = find_action(shot, ActionKind.MARCH)

    print("\n=== DETECTORES AUTO ===")
    print(f"  bolhas recurso: {fmt(bubbles)}")
    print(f"  setas upgrade:  {fmt(arrows)}")
    print(f"  ajuda badge:    {fmt(helps)}")
    print(f"  mapa/cidade:    {fmt(mapa)}")
    print(f"  search HUD:     {fmt(search)}")
    print(f"  botao azul:     {fmt(blue)}")
    print(f"  confirm:        {fmt(confirm)}")
    print(f"  attack:         {fmt(attack)}")
    print(f"  gather:         {fmt(gather)}")
    print(f"  march:          {fmt(march)}")

    vis = shot.copy()
    for h in bubbles:
        cv2.circle(vis, (h.x, h.y), 18, (255, 220, 0), 2)
        cv2.putText(vis, "bubble", (h.x - 20, h.y - 22), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 220, 0), 1)
    for h in arrows:
        cv2.circle(vis, (h.x, h.y), 14, (0, 255, 80), 2)
        cv2.putText(vis, "upgrade", (h.x - 24, h.y - 18), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 80), 1)
    for h in helps:
        cv2.circle(vis, (h.x, h.y), 16, (255, 60, 60), 2)
        cv2.putText(vis, "help", (h.x - 16, h.y - 18), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 60, 60), 1)
    if mapa:
        cv2.circle(vis, (mapa.x, mapa.y), 20, (80, 160, 255), 2)
        cv2.putText(vis, "map", (mapa.x - 14, mapa.y - 24), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (80, 160, 255), 1)
    if search:
        cv2.circle(vis, (search.x, search.y), 16, (180, 180, 255), 2)
        cv2.putText(vis, "search", (search.x - 22, search.y - 20), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (180, 180, 255), 1)
    if blue:
        cv2.circle(vis, (blue.x, blue.y), 22, (100, 200, 255), 2)
        cv2.putText(vis, "blue", (blue.x - 16, blue.y - 26), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (100, 200, 255), 1)

    ann = CAPTURES / "vision_test_annotated.png"
    cv2.imwrite(str(ann), cv2.cvtColor(vis, cv2.COLOR_RGB2BGR))
    print(f"\nImagem anotada: {ann}")
    print("Abra o PNG para conferir os circulos sobre a cidade.")


if __name__ == "__main__":
    main()
