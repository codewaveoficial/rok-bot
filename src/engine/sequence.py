"""Ordem correta dos módulos dentro de uma rodada da instância.

Este módulo é a **fonte única de verdade** da sequência do ciclo. O worker usa
para agrupar/ordenar as tarefas, a GUI usa para mostrar a ordem ativa e os
testes travam as regras. A ordem é:

1. **Segurança** — verificação/captcha e pop-ups (sempre primeiro; agem só se
   houver algo aberto).
2. **Cidade** — ajuda da aliança → coleta de bolhas → treino → demais módulos.
   Nos "demais", primeiro os que rodam na vista normal da cidade (hospital,
   missões, VIP/taverna) e depois os que usam **zoom** (construções e pesquisa).
   Assim o bot não fica aplicando/removendo zoom a cada módulo.
3. **Mapa** — escoteiros → bárbaros → coleta (mapa). A coleta é SEMPRE a última:
   no modo sequencial é ela que encerra a instância.

Regras que os testes garantem (``validate_cycle``):
- captcha é o primeiro passo e segurança vem antes de cidade/mapa;
- a aliança abre a cidade e a coleta fecha o mapa;
- ``gather`` é o último passo;
- dentro da cidade, os módulos sem zoom (default) vêm antes dos com zoom;
- todo módulo de ``src.engine.modules.MODULES`` tem um passo aqui.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any, Literal, TypeVar

Phase = Literal["security", "city", "map"]
Zone = Literal["always", "city", "map"]

T = TypeVar("T")


@dataclass(frozen=True)
class CycleStep:
    """Um passo da rodada (uma task de ``src.tasks``)."""

    task: str
    label: str
    phase: Phase
    zone: Zone


# Ordem canônica do ciclo. NÃO reordene sem atualizar docs/PLANO_MODULOS.md,
# os testes e a tabela "Ordem do ciclo" do README.
CYCLE_STEPS: tuple[CycleStep, ...] = (
    # -- segurança (sempre ativa) -----------------------------------------
    CycleStep("captcha", "Verificação/captcha", "security", "always"),
    CycleStep("popups", "Pop-ups", "security", "always"),
    # -- cidade ------------------------------------------------------------
    # Ordem pedida pelo usuário: ajuda → coleta cidade → treino → demais.
    CycleStep("alliance", "Aliança", "city", "city"),
    CycleStep("city_collect", "Coleta cidade", "city", "city"),
    CycleStep("train", "Treino", "city", "city"),
    # Demais módulos: primeiro os que NÃO usam zoom (vista normal da cidade).
    CycleStep("heal", "Hospital", "city", "city"),
    CycleStep("quests", "Missões", "city", "city"),
    CycleStep("vip_tavern", "VIP/Taverna", "city", "city"),
    # Os que usam zoom ficam juntos no fim da cidade (evita alternar a vista).
    CycleStep("upgrade", "Construções", "city", "city"),
    CycleStep("research", "Pesquisa", "city", "city"),
    # -- mapa --------------------------------------------------------------
    CycleStep("scout", "Escoteiros", "map", "map"),
    CycleStep("barbarians", "Bárbaros", "map", "map"),
    # A coleta é a última: no modo sequencial encerra a instância.
    CycleStep("gather", "Coleta", "map", "map"),
)

CYCLE_ORDER: tuple[str, ...] = tuple(step.task for step in CYCLE_STEPS)
CYCLE_STEPS_BY_TASK: dict[str, CycleStep] = {step.task: step for step in CYCLE_STEPS}
_RANK: dict[str, int] = {name: i for i, name in enumerate(CYCLE_ORDER)}

ALWAYS_TASKS: frozenset[str] = frozenset(
    step.task for step in CYCLE_STEPS if step.phase == "security"
)
CITY_TASKS: frozenset[str] = frozenset(
    step.task for step in CYCLE_STEPS if step.phase == "city"
)
MAP_TASKS: frozenset[str] = frozenset(
    step.task for step in CYCLE_STEPS if step.phase == "map"
)
GATHER_TASK = "gather"


def step_for(task_name: str) -> CycleStep | None:
    """Passo canônico da task (``None`` se a task não participa do ciclo)."""
    return CYCLE_STEPS_BY_TASK.get(str(task_name))


def phase_of(task_name: str) -> Phase | None:
    """Fase da task: ``security``, ``city``, ``map`` ou ``None``."""
    step = step_for(task_name)
    return step.phase if step is not None else None


def steps_in_phase(phase: Phase) -> tuple[CycleStep, ...]:
    return tuple(step for step in CYCLE_STEPS if step.phase == phase)


def _task_name(task: Any) -> str:
    return str(getattr(task, "name", task))


def order_tasks(tasks: Iterable[T]) -> list[T]:
    """Ordena tasks (objetos com ``.name`` ou strings) pela ordem canônica.

    Tasks desconhecidas ficam no fim, preservando a ordem de entrada.
    """
    return sorted(list(tasks), key=lambda task: _RANK.get(_task_name(task), len(_RANK)))


def group_tasks(tasks: Iterable[T]) -> tuple[list[T], list[T], list[T]]:
    """Separa (segurança, cidade, mapa) já na ordem canônica do ciclo."""
    ordered = order_tasks(tasks)
    always = [t for t in ordered if phase_of(_task_name(t)) == "security"]
    city = [t for t in ordered if phase_of(_task_name(t)) == "city"]
    map_tasks = [t for t in ordered if phase_of(_task_name(t)) == "map"]
    return always, city, map_tasks


def enabled_names(
    enabled: Mapping[str, bool] | Iterable[str] | None = None,
) -> set[str]:
    """Nomes habilitados a partir de ``tasks`` (dict) ou de uma lista.

    Segurança (captcha/pop-ups) é sempre incluída: são passos que só agem se
    houver desafio/pop-up na tela e não podem ser desligados na GUI.
    """
    if enabled is None:
        names = set(CYCLE_ORDER)
    elif isinstance(enabled, Mapping):
        names = {str(name) for name, on in enabled.items() if on}
    else:
        names = {str(name) for name in enabled}
    names.update(ALWAYS_TASKS)
    return names


def active_plan(
    enabled: Mapping[str, bool] | Iterable[str] | None = None,
) -> list[CycleStep]:
    """Passos que realmente rodam na instância, na ordem do ciclo."""
    names = enabled_names(enabled)
    return [step for step in CYCLE_STEPS if step.task in names]


def plan_by_phase(
    enabled: Mapping[str, bool] | Iterable[str] | None = None,
) -> dict[Phase, list[CycleStep]]:
    """Ordem ativa separada por fase (para GUI/docs)."""
    plan = active_plan(enabled)
    out: dict[Phase, list[CycleStep]] = {"security": [], "city": [], "map": []}
    for step in plan:
        out[step.phase].append(step)
    return out


def plan_line(
    enabled: Mapping[str, bool] | Iterable[str] | None = None,
    *,
    sep: str = " → ",
) -> str:
    """Uma linha legível com a ordem ativa (usada no log e na GUI)."""
    return sep.join(step.label for step in active_plan(enabled))


def available_task_names() -> tuple[str, ...]:
    """Todas as tasks que o ciclo conhece (para validação/testes)."""
    return CYCLE_ORDER


def validate_cycle() -> list[str]:
    """Confere as regras da sequência; retorna a lista de problemas (vazia = ok)."""
    problems: list[str] = []

    if len(CYCLE_ORDER) != len(set(CYCLE_ORDER)):
        problems.append("task repetida na ordem do ciclo")

    if not CYCLE_STEPS or CYCLE_STEPS[0].task != "captcha":
        problems.append("captcha deve ser o primeiro passo")
    if GATHER_TASK not in CYCLE_ORDER or CYCLE_ORDER[-1] != GATHER_TASK:
        problems.append("gather deve ser o último passo")
    if phase_of("alliance") != "city":
        problems.append("alliance deve estar na fase city")
    if step_for("alliance") is not None and step_for("city_collect") is not None:
        if _RANK["alliance"] >= _RANK["city_collect"]:
            problems.append("alliance deve vir antes de city_collect")

    phase_order = {"security": 0, "city": 1, "map": 2}
    seen_max = -1
    for step in CYCLE_STEPS:
        rank = phase_order[step.phase]
        if rank < seen_max:
            problems.append(f"fase {step.phase} fora de ordem em {step.task}")
        seen_max = max(seen_max, rank)

    # Dentro da cidade, módulos sem zoom (default) antes dos que usam zoom.
    try:
        from src.engine.modules import MODULES_BY_TASK

        zoom_seen = False
        for step in CYCLE_STEPS:
            if step.phase != "city":
                continue
            mod = MODULES_BY_TASK.get(step.task)
            if mod is None:
                problems.append(f"módulo ausente em MODULES: {step.task}")
                continue
            if mod.use_zoom:
                zoom_seen = True
            elif zoom_seen:
                problems.append(
                    f"{step.task} (sem zoom) vem depois de um módulo com zoom"
                )
        for mod in MODULES_BY_TASK.values():
            if mod.task != "captcha" and mod.task not in CYCLE_STEPS_BY_TASK:
                problems.append(f"módulo sem passo no ciclo: {mod.task}")
    except Exception as exc:  # pragma: no cover - defesa contra import quebrado
        problems.append(f"não consegui validar MODULES: {exc}")

    return problems
