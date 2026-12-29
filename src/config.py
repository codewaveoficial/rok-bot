from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

from src.paths import CONFIG_PATH, ensure_runtime_dirs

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
        "city_collect": True,
        "quests": False,
        "vip_tavern": False,
        "alliance": True,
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
    "adb_boot_timeout_s": 90,
    "idle_after_cycles": 2,
    "idle_sleep_s": 45,
    # Hibernação após a coleta: depois de enviar as marchas e voltar para a
    # cidade, o bot dorme N minutos antes de rodar de novo. 0 = desligado.
    # No modo sequencial é também a pausa entre rodadas (emuladores fechados).
    # Cada rodada sorteia um tempo entre o mínimo e o máximo (5–10 min padrão).
    "gather_hibernate_minutes": 5.0,
    "gather_hibernate_max_minutes": 10.0,
    # Modo sequencial: processa UMA instância por vez (abre o LDPlayer, roda uma
    # rodada, fecha e passa para a próxima). False = modo paralelo antigo.
    "sequential_instances": True,
    # Tempo máximo de uma visita (rodada de uma instância) no modo sequencial.
    "sequential_visit_timeout_s": 600.0,
    # Com troca automática de personagens ESTRELA, a visita percorre todos e
    # volta ao primeiro; o timeout efetivo é o maior entre o acima e este.
    "sequential_visit_timeout_switch_s": 1800.0,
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


CONFIG_VERSION = 2


def migrate_config(config: dict[str, Any]) -> dict[str, Any]:
    """Migra configs antigas (BlueStacks) para o LDPlayer sem perder dados do usuário."""
    try:
        version = int(config.get("config_version", 0) or 0)
    except (TypeError, ValueError):
        version = 0

    if version < 2:
        # Projeto migrou de BlueStacks para LDPlayer: garanta os caminhos novos.
        config.setdefault("emulator", "ldplayer")
        ld_dir = str(config.get("ldplayer_path") or "")
        if not Path(ld_dir).exists():
            from src.adb.ldplayer import detect_ldplayer_dir

            detected = detect_ldplayer_dir()
            if detected is not None:
                config["ldplayer_path"] = str(detected)
                config["ldplayer_vms_config"] = str(detected / "vms" / "config")
                ld_dir = str(detected)
        adb = str(config.get("adb_path") or "")
        if not Path(adb).exists() and ld_dir:
            candidate = Path(ld_dir) / "adb.exe"
            if candidate.exists():
                config["adb_path"] = str(candidate)
        config["config_version"] = CONFIG_VERSION

    # Sanitização de valores que quebram o bot em runtime
    try:
        thr = float(config.get("match_threshold", 0.82))
    except (TypeError, ValueError):
        thr = 0.82
    config["match_threshold"] = max(0.5, min(0.99, thr))
    for key in ("min_delay_ms", "max_delay_ms"):
        try:
            config[key] = max(0, int(config.get(key, 400)))
        except (TypeError, ValueError):
            config[key] = 400
    try:
        config["loop_sleep_s"] = max(0.0, float(config.get("loop_sleep_s", 2.5)))
    except (TypeError, ValueError):
        config["loop_sleep_s"] = 2.5
    try:
        config["idle_sleep_s"] = max(1.0, float(config.get("idle_sleep_s", 45)))
    except (TypeError, ValueError):
        config["idle_sleep_s"] = 45.0
    try:
        hib = float(
            config.get("gather_hibernate_minutes", DEFAULTS["gather_hibernate_minutes"])
            or 0
        )
    except (TypeError, ValueError):
        hib = float(DEFAULTS["gather_hibernate_minutes"])
    config["gather_hibernate_minutes"] = max(0.0, min(720.0, hib))
    raw_max = config.get("gather_hibernate_max_minutes")
    if raw_max is None:
        hib_max = config["gather_hibernate_minutes"]
    else:
        try:
            hib_max = float(raw_max or 0)
        except (TypeError, ValueError):
            hib_max = config["gather_hibernate_minutes"]
        hib_max = max(0.0, min(720.0, hib_max))
    if hib_max < config["gather_hibernate_minutes"]:
        # Faixa invertida: troca para o usuário não ficar com mínimo > máximo.
        config["gather_hibernate_minutes"], hib_max = (
            hib_max,
            config["gather_hibernate_minutes"],
        )
    config["gather_hibernate_max_minutes"] = hib_max
    try:
        visit = float(config.get("sequential_visit_timeout_s", 600.0) or 600)
    except (TypeError, ValueError):
        visit = 600.0
    config["sequential_visit_timeout_s"] = max(30.0, min(3600.0, visit))
    try:
        visit_switch = float(
            config.get("sequential_visit_timeout_switch_s", 1800.0) or 1800
        )
    except (TypeError, ValueError):
        visit_switch = 1800.0
    config["sequential_visit_timeout_switch_s"] = max(60.0, min(7200.0, visit_switch))
    config["sequential_instances"] = bool(config.get("sequential_instances", True))
    return config


def validate_config(config: dict[str, Any]) -> list[str]:
    """Retorna avisos legíveis sobre config que impedem o primeiro uso."""
    warnings: list[str] = []
    adb = str(config.get("adb_path") or "")
    if not Path(adb).exists():
        warnings.append(f"adb_path não existe: {adb}")
    ld = str(config.get("ldplayer_path") or "")
    if not Path(ld).exists():
        warnings.append(f"ldplayer_path não existe: {ld}")
    tasks = config.get("tasks") or {}
    if not any(bool(v) for k, v in tasks.items() if k != "popups"):
        warnings.append("Nenhum módulo ativo em tasks (só popups).")
    instances = config.get("instances") or {}
    if not any(bool((b or {}).get("enabled", True)) for b in instances.values()):
        warnings.append("Nenhuma instância habilitada em instances.")
    for name in instances:
        if not str(name).startswith("leidian"):
            warnings.append(
                f"instância '{name}' não parece LDPlayer (esperado leidian0, leidian1...). "
                "Remova se for configuração legada do BlueStacks."
            )
    return warnings


def load_config(path: Path | None = None) -> dict[str, Any]:
    ensure_runtime_dirs()
    target = path or CONFIG_PATH
    if not target.exists():
        # Primeiro uso: sempre DEFAULTS (LDPlayer). Nunca copiar o exemplo
        # legado do BlueStacks — ele aponta para HD-Adb.exe e instâncias Pie64.
        target.write_text(
            json.dumps(DEFAULTS, indent=2, ensure_ascii=False), encoding="utf-8"
        )
    raw = json.loads(target.read_text(encoding="utf-8"))
    merged = _deep_merge(DEFAULTS, raw)
    migrate_config(merged)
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
    config["config_version"] = CONFIG_VERSION
    try:
        steps = int(config.get("city_zoom_out_steps", 1))
    except (TypeError, ValueError):
        steps = 1
    config["city_zoom_out_steps"] = max(0, min(steps, 2))
    target.write_text(json.dumps(config, indent=2, ensure_ascii=False), encoding="utf-8")
