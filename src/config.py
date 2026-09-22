from __future__ import annotations

import json
import shutil
from copy import deepcopy
from pathlib import Path
from typing import Any

from src.paths import CONFIG_EXAMPLE, CONFIG_PATH, ensure_runtime_dirs

DEFAULTS: dict[str, Any] = {
    "ui_language": "pt",
    "game_language": "pt",
    "emulator": "ldplayer",
    "adb_path": r"C:\LDPlayer\LDPlayer9\adb.exe",
    "ldplayer_path": r"C:\LDPlayer\LDPlayer9",
    "ldplayer_vms_config": r"C:\LDPlayer\LDPlayer9\vms\config",
    # Legado (ignorado se LDPlayer ativo)
    "bluestacks_conf": r"C:\ProgramData\BlueStacks_nxt\bluestacks.conf",
    "bluestacks_path": r"C:\Program Files\BlueStacks_nxt",
    "desired_farms": 1,
    "min_delay_ms": 400,
    "max_delay_ms": 1200,
    "match_threshold": 0.82,
    "loop_sleep_s": 2.5,
    "recommended_width": 1280,
    "recommended_height": 720,
    "recommended_dpi": 240,
    "tasks": {
        "popups": True,
        "city_collect": False,
        "quests": False,
        "vip_tavern": False,
        "alliance": False,
        "upgrade": False,
        "research": False,
        "train": True,
        "heal": False,
        "scout": False,
        "gather": False,
        "barbarians": False,
    },
    "barbarians": {"min_level": 1, "max_level": 8},
    "gather_marches": 5,
    "gather_order": ["search_food", "search_wood", "search_stone", "search_gold"],
    "gather_queues": [
        {"enabled": False, "resource": "food", "level": 1},
        {"enabled": False, "resource": "wood", "level": 1},
        {"enabled": False, "resource": "stone", "level": 1},
        {"enabled": False, "resource": "gold", "level": 1},
        {"enabled": False, "resource": "food", "level": 1},
    ],
    "idle_after_cycles": 2,
    "idle_sleep_s": 45,
    "aggressive_close": True,
    "input_backend": "win32",
    "city_zoom_out": True,
    "city_zoom_out_steps": 1,
    "city_zoom_wheel_delta": -120,
    # Zoom por módulo (sobrescreve o default de cada BotModule)
    "modules": {
        "train": {"use_zoom": False},
        "upgrade": {"use_zoom": True},
        "gather": {"use_zoom": False},
        "research": {"use_zoom": True},
    },
    "use_ocr_buttons": True,
    "auto_locate_buildings": False,
    "instances": {},
}


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def city_zoom_params(config: dict[str, Any]) -> tuple[bool, int, int]:
    """Mesmos parâmetros de zoom usados pelo worker e pela marcação de prédios."""
    enabled = bool(config.get("city_zoom_out", True))
    try:
        steps = int(config.get("city_zoom_out_steps", 1))
    except (TypeError, ValueError):
        steps = 1
    steps = max(0, min(steps, 2))
    try:
        delta = int(config.get("city_zoom_wheel_delta", -120))
    except (TypeError, ValueError):
        delta = -120
    if delta == 0:
        delta = -120
    return enabled, steps, delta


def load_config(path: Path | None = None) -> dict[str, Any]:
    ensure_runtime_dirs()
    target = path or CONFIG_PATH
    if not target.exists():
        if CONFIG_EXAMPLE.exists():
            shutil.copy(CONFIG_EXAMPLE, target)
        else:
            target.write_text(json.dumps(DEFAULTS, indent=2), encoding="utf-8")
    raw = json.loads(target.read_text(encoding="utf-8"))
    merged = _deep_merge(DEFAULTS, raw)
    # Evita zoom absurdo se a GUI gravou valor antigo na memoria
    try:
        steps = int(merged.get("city_zoom_out_steps", 1))
    except (TypeError, ValueError):
        steps = 1
    merged["city_zoom_out_steps"] = max(0, min(steps, 2))
    from src.engine.modules import ensure_modules_config, sync_modules_from_tasks

    ensure_modules_config(merged)
    sync_modules_from_tasks(merged)
    return merged


def save_config(config: dict[str, Any], path: Path | None = None) -> None:
    target = path or CONFIG_PATH
    try:
        steps = int(config.get("city_zoom_out_steps", 1))
    except (TypeError, ValueError):
        steps = 1
    config["city_zoom_out_steps"] = max(0, min(steps, 2))
    target.write_text(json.dumps(config, indent=2, ensure_ascii=False), encoding="utf-8")
