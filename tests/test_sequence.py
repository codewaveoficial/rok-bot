"""Ordem correta dos módulos dentro da instância (fonte: engine.sequence)."""

from __future__ import annotations

from src.engine.modules import MODULES
from src.engine.sequence import (
    CYCLE_ORDER,
    CYCLE_STEPS,
    active_plan,
    group_tasks,
    order_tasks,
    plan_by_phase,
    plan_line,
    validate_cycle,
)
from src.tasks import TASKS


def test_cycle_order_exact() -> None:
    assert list(CYCLE_ORDER) == [
        "captcha",
        "popups",
        "alliance",
        "city_collect",
        "train",
        "heal",
        "quests",
        "vip_tavern",
        "upgrade",
        "research",
        "scout",
        "barbarians",
        "gather",
    ]


def test_cycle_invariants_are_valid() -> None:
    assert validate_cycle() == []


def test_tasks_registry_follows_cycle_order() -> None:
    assert [task.name for task in TASKS] == list(CYCLE_ORDER)


def test_modules_cards_follow_cycle_order_without_captcha_card() -> None:
    # Captcha é sempre ativo e não tem cartão/checkbox; os demais seguem o ciclo.
    assert [mod.task for mod in MODULES] == [
        name for name in CYCLE_ORDER if name != "captcha"
    ]


def test_phases_security_then_city_then_map() -> None:
    phases = [step.phase for step in CYCLE_STEPS]
    assert phases[:2] == ["security", "security"]
    assert phases.index("city") > 1
    assert phases.index("map") > max(i for i, p in enumerate(phases) if p == "city")
    assert phases[-1] == "map"


def test_gather_is_always_last() -> None:
    assert CYCLE_ORDER[-1] == "gather"
    assert all(name != "gather" for name in CYCLE_ORDER[:-1])


def test_city_no_zoom_modules_come_before_zoom_modules() -> None:
    """Hospital/Missões/VIP antes de Construções/Pesquisa (menos troca de zoom)."""
    from src.engine.modules import MODULES_BY_TASK

    city = [step.task for step in CYCLE_STEPS if step.phase == "city"]
    zoom = [MODULES_BY_TASK[name].use_zoom for name in city if name in MODULES_BY_TASK]
    assert len(zoom) == len(city), "módulo de cidade desconhecido"
    first_zoom = zoom.index(True)
    assert not any(zoom[:first_zoom])
    assert all(zoom[first_zoom:]), "módulo sem zoom depois de um com zoom"


def test_order_tasks_sorts_any_input_by_cycle() -> None:
    tasks = list(reversed(TASKS))
    assert [task.name for task in order_tasks(tasks)] == list(CYCLE_ORDER)


def test_group_tasks_separates_phases_in_order() -> None:
    always, city, map_tasks = group_tasks(list(reversed(TASKS)))
    assert [t.name for t in always] == ["captcha", "popups"]
    assert [t.name for t in city] == [
        "alliance",
        "city_collect",
        "train",
        "heal",
        "quests",
        "vip_tavern",
        "upgrade",
        "research",
    ]
    assert [t.name for t in map_tasks] == ["scout", "barbarians", "gather"]


def test_active_plan_only_enabled_and_security_always() -> None:
    plan = active_plan({"train": True, "gather": True, "heal": False})
    assert [step.task for step in plan] == ["captcha", "popups", "train", "gather"]
    # segurança não depende de flag
    assert [s.task for s in active_plan([])] == ["captcha", "popups"]
    # lista de nomes também funciona
    assert [s.task for s in active_plan(["alliance", "gather"])] == [
        "captcha",
        "popups",
        "alliance",
        "gather",
    ]


def test_plan_line_for_log_and_gui() -> None:
    assert plan_line({"alliance": True, "city_collect": True, "gather": True}) == (
        "Verificação/captcha → Pop-ups → Aliança → Coleta cidade → Coleta"
    )


def test_plan_by_phase() -> None:
    groups = plan_by_phase({"train": True, "upgrade": True, "gather": True})
    assert [s.task for s in groups["security"]] == ["captcha", "popups"]
    assert [s.task for s in groups["city"]] == ["train", "upgrade"]
    assert [s.task for s in groups["map"]] == ["gather"]
