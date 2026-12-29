"""Módulos do bot: cada um define se usa zoom da cidade."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal


Zone = Literal["always", "city", "map"]


ModuleStatus = Literal["pronto", "parcial", "incompleto"]

MODULE_STATUS_LABELS: dict[str, str] = {
    "pronto": "✅ Pronto",
    "parcial": "⚠️ Parcial",
    "incompleto": "❌ Incompleto",
}


@dataclass(frozen=True)
class BotModule:
    id: str
    title: str
    task: str  # nome da task em tasks{}
    zone: Zone
    use_zoom: bool
    description: str = ""
    status: ModuleStatus = "parcial"
    prereq: str = ""


# Ordem = ordem de execução no ciclo (ver src/engine/sequence.py):
# segurança → cidade (ajuda → coleta → treino → hospital → missões → VIP/taverna
# → construções → pesquisa) → mapa (escoteiros → bárbaros → coleta).
# O captcha é sempre ativo e não tem cartão (não é um módulo desligável).
MODULES: tuple[BotModule, ...] = (
    BotModule(
        "popups",
        "Pop-ups",
        "popups",
        "always",
        False,
        "Fecha avisos, promoções e pausa no captcha",
        "pronto",
        "Templates close/confirm ajudam; detector de X por forma",
    ),
    BotModule("alliance", "Aliança", "alliance", "city", False, "Ajuda da aliança (1 toque ajuda todos)",
              "pronto", "Nenhum"),
    BotModule("city_collect", "Coleta cidade", "city_collect", "city", False,
              "Coleta bolhas de recurso na cidade", "pronto", "Nenhum"),
    BotModule("heal", "Hospital", "heal", "city", False, "Cura tropas feridas", "parcial",
              "Templates heal/hospital_wounded ou marcar Hospital"),
    BotModule("quests", "Missões", "quests", "city", False, "Coleta recompensas de missões",
              "parcial", "Templates quest/daily_quest"),
    BotModule("vip_tavern", "VIP / Taverna", "vip_tavern", "city", False,
              "Baú do VIP e taverna", "parcial", "Templates vip_chest/tavern_*"),
    BotModule(
        "train",
        "Treino",
        "train",
        "city",
        True,
        "Treina tropas COM zoom da cidade — acha o campo em qualquer lugar",
        "pronto",
        "Marcar os 4 campos + lugar vazio na mesma vista do módulo",
    ),
    BotModule(
        "upgrade",
        "Construções",
        "upgrade",
        "city",
        True,
        "Rush da Prefeitura pelo planner (só pré-requisitos; sem gemas/speedups)",
        "parcial",
        "Marcar Prefeitura + nível atual; OCR; ver docs/PLANO_MODULOS.md",
    ),
    BotModule("research", "Pesquisa", "research", "city", True, "Pesquisa na Academia",
              "incompleto", "Marcar Academia; template research; corrigir gate/fluxo"),
    BotModule("scout", "Escoteiros", "scout", "map", False, "Envia escoteiros",
              "incompleto", "Templates scout/explore + marcar campo"),
    BotModule(
        "barbarians",
        "Bárbaros",
        "barbarians",
        "map",
        False,
        "Ataca bárbaros no mapa — nível pelos botões −/+",
        "parcial",
        "Sem template (visão); template search_barbarian melhora a aba",
    ),
    BotModule(
        "gather",
        "Coletas",
        "gather",
        "map",
        False,
        "Coleta no mapa — sem zoom de cidade",
        "pronto",
        "Filas na aba Coletas + templates de busca",
    ),
)

MODULES_BY_ID: dict[str, BotModule] = {m.id: m for m in MODULES}
MODULES_BY_TASK: dict[str, BotModule] = {m.task: m for m in MODULES}

# Defaults gravados em config["modules"]
DEFAULT_MODULE_ZOOM: dict[str, bool] = {m.id: m.use_zoom for m in MODULES}


def ensure_modules_config(config: dict[str, Any]) -> dict[str, Any]:
    """Garante config['modules'][id] = {enabled?, use_zoom}."""
    bucket = config.setdefault("modules", {})
    tasks = config.get("tasks") or {}
    for mod in MODULES:
        entry = bucket.setdefault(mod.id, {})
        if not isinstance(entry, dict):
            entry = {}
            bucket[mod.id] = entry
        if "use_zoom" not in entry:
            entry["use_zoom"] = bool(mod.use_zoom)
        # Espelha enabled a partir de tasks se ainda não houver
        if "enabled" not in entry and mod.task in tasks:
            entry["enabled"] = bool(tasks[mod.task])
    return bucket


def module_use_zoom(config: dict[str, Any], task_name: str) -> bool:
    """Zoom da cidade exigido por esta task/módulo."""
    ensure_modules_config(config)
    mod = MODULES_BY_TASK.get(task_name)
    if mod is None:
        return False
    entry = (config.get("modules") or {}).get(mod.id) or {}
    if "use_zoom" in entry:
        return bool(entry["use_zoom"])
    return bool(mod.use_zoom)


def module_for_task(task_name: str) -> BotModule | None:
    return MODULES_BY_TASK.get(task_name)


def sync_tasks_from_modules(config: dict[str, Any]) -> None:
    """Copia modules.*.enabled → tasks.* (quando presente)."""
    ensure_modules_config(config)
    tasks = config.setdefault("tasks", {})
    for mod in MODULES:
        entry = (config.get("modules") or {}).get(mod.id) or {}
        if "enabled" in entry:
            tasks[mod.task] = bool(entry["enabled"])


def sync_modules_from_tasks(config: dict[str, Any]) -> None:
    """Copia tasks.* → modules.*.enabled."""
    ensure_modules_config(config)
    tasks = config.get("tasks") or {}
    bucket = config.setdefault("modules", {})
    for mod in MODULES:
        entry = bucket.setdefault(mod.id, {})
        if not isinstance(entry, dict):
            entry = {"use_zoom": mod.use_zoom}
            bucket[mod.id] = entry
        if mod.task in tasks:
            entry["enabled"] = bool(tasks[mod.task])
        entry.setdefault("use_zoom", mod.use_zoom)
