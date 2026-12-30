from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from src.paths import DATA


@dataclass(frozen=True)
class BuildingPlan:
    building: str
    level: int
    reason: str


# Ordem de ocupação do 2º construtor quando um pré-requisito já está subindo
FILLER_BUILDINGS: tuple[str, ...] = (
    "academy",
    "barracks",
    "archery_range",
    "stable",
    "siege_workshop",
)


def _load_table() -> dict:
    path = DATA / "city_hall.json"
    return json.loads(path.read_text(encoding="utf-8"))


def city_hall_requirements(next_ch: int) -> list[BuildingPlan]:
    """Pré-requisitos diretos para alcançar o nível `next_ch` da Prefeitura."""
    table = _load_table()
    requirements = table.get("city_hall_requirements", {}).get(str(int(next_ch)), [])
    return [
        BuildingPlan(
            item["building"],
            int(item["level"]),
            f"Pré-requisito de City Hall {next_ch}",
        )
        for item in requirements
    ]


def full_requirements(next_ch: int) -> list[BuildingPlan]:
    """Todos os prédios (diretos + transitivos) para a Prefeitura chegar a
    ``next_ch``, conforme a lista do usuário (30/12).

    O painel da Prefeitura mostra só os requisitos diretos (ex.: CH 7 pede
    Muralha 6 e Armazém 6). A cadeia do jogo desce pelos pré-requisitos
    (Muralha → Taberna → Pedreira etc.); esta lista cobre esse caminho e é
    usada para validar que o bot não está seguindo um prédio fora do rush.
    """
    table = _load_table()
    requirements = table.get("full_requirements", {}).get(str(int(next_ch)), [])
    return [
        BuildingPlan(
            item["building"],
            int(item["level"]),
            f"Requisito (cadeia) da Prefeitura {next_ch}",
        )
        for item in requirements
    ]


def rush_chain(city_hall: int) -> list[BuildingPlan]:
    """
    Cadeia para rush de CH: pré-requisitos do próximo nível, depois a própria Prefeitura.
    Ordem: requisitos primeiro (podem precisar de várias subidas), CH por último.
    """
    current = max(1, int(city_hall))
    nxt = current + 1
    if nxt > 25:
        return []
    plans = list(city_hall_requirements(nxt))
    plans.append(BuildingPlan("city_hall", nxt, f"Upar Prefeitura para {nxt}"))
    return plans


def filler_targets(city_hall: int) -> list[BuildingPlan]:
    """Academia e postos de tropa para manter o 2º construtor ocupado."""
    current = max(1, int(city_hall))
    table = _load_table()
    plans: list[BuildingPlan] = []
    extras = table.get("always_keep_busy", [])
    by_name = {item["building"]: item for item in extras}
    for name in FILLER_BUILDINGS:
        item = by_name.get(name)
        if item is None:
            plans.append(BuildingPlan(name, current, "Fila contínua"))
            continue
        if int(item.get("from_ch", 1)) <= current:
            plans.append(
                BuildingPlan(name, current, item.get("reason", "Fila contínua"))
            )
    return plans


def rush_targets(city_hall: int) -> list[BuildingPlan]:
    """Compat: cadeia de CH + fillers."""
    return rush_chain(city_hall) + filler_targets(city_hall)


def next_upgrades(city_hall: int, limit: int = 8) -> list[BuildingPlan]:
    seen: set[tuple[str, int]] = set()
    ordered: list[BuildingPlan] = []
    for plan in rush_targets(city_hall):
        key = (plan.building, plan.level)
        if key in seen:
            continue
        seen.add(key)
        ordered.append(plan)
        if len(ordered) >= limit:
            break
    return ordered
