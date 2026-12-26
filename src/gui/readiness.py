"""Verificação de prontidão: o que pode quebrar antes de o bot rodar.

A ideia é simples: em vez de descobrir o problema no meio da execução, o painel
"Pronto para rodar" mostra ✔/⚠/✖ para cada pré-requisito dos módulos ativos.
A mesma lógica é usada para gerar linhas de log (ver ``checks_to_log``), então o
console explica exatamente qual item está faltando.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Iterable

OK = "ok"
WARN = "warn"
ERR = "err"
SKIP = "skip"

HasTemplate = Callable[[str], bool]


@dataclass(frozen=True)
class Check:
    """Um item de prontidão (instância, módulo, template…)."""

    id: str
    label: str
    status: str
    detail: str = ""

    @property
    def icon(self) -> str:
        return {"ok": "✔", "warn": "⚠", "err": "✖"}.get(self.status, "·")


def _enabled_tasks(config: dict[str, Any]) -> dict[str, bool]:
    tasks = dict(config.get("tasks") or {})
    tasks["popups"] = True  # sempre rodando
    return tasks


def _point_ok(value: Any) -> bool:
    try:
        x, y = float(value[0]), float(value[1])
    except (TypeError, ValueError, IndexError):
        return False
    return x >= 0 and y >= 0


def evaluate_readiness(
    config: dict[str, Any],
    *,
    instance_selected: bool = True,
    building_points: dict[str, Any] | None = None,
    has_template: HasTemplate = lambda _name: False,
    queues_enabled: int = 0,
    tiers_calibrated: bool | None = None,
) -> list[Check]:
    """Retorna a lista de verificações de prontidão dos módulos ativos."""
    points = building_points or {}
    tasks = _enabled_tasks(config)
    checks: list[Check] = [
        Check(
            "instance",
            "Farm selecionada",
            OK if instance_selected else ERR,
            "" if instance_selected else "Selecione uma farm na lista ao lado.",
        )
    ]

    active = [name for name, on in tasks.items() if on and name != "popups"]
    if not active:
        checks.append(
            Check("modules", "Módulos ativos", ERR, "Ative pelo menos um módulo de ação.")
        )
    else:
        checks.append(Check("modules", "Módulos ativos", OK, f"{len(active)} ativo(s)"))

    checks.append(Check("popups", "Pop-ups (sempre ativo)", OK, "Fecha telas que travam o fluxo."))

    if tasks.get("train"):
        marked = sum(1 for name in ("barracks", "archery", "stable", "siege") if _point_ok(points.get(name)))
        tmpl = all(has_template(f"train_menu_{s}") for s in ("barracks", "archery", "stable", "siege"))
        if marked or tmpl:
            detail = f"{marked}/4 campos marcados" if marked else "templates train_menu_* completos"
            checks.append(Check("train", "Treino", OK, detail))
        else:
            checks.append(
                Check(
                    "train",
                    "Treino",
                    ERR,
                    "Nenhum campo marcado e faltam templates train_menu_* — aba Treino.",
                )
            )
        if tiers_calibrated is False:
            checks.append(
                Check(
                    "train_tiers",
                    "Ícones de tier (T1–T5)",
                    WARN,
                    "Sem calibração: o bot usa a posição padrão do painel.",
                )
            )

    if tasks.get("gather"):
        if queues_enabled > 0:
            checks.append(Check("gather", "Coletas", OK, f"{queues_enabled} fila(s) ligada(s)"))
        else:
            checks.append(
                Check("gather", "Coletas", ERR, "Nenhuma fila ligada — aba Coletas.")
            )

    if tasks.get("upgrade"):
        if "city_hall" in points:
            checks.append(Check("upgrade", "Construções", OK, "Prefeitura marcada."))
        else:
            checks.append(
                Check("upgrade", "Construções", ERR, "Prefeitura não marcada — aba Construções.")
            )

    if tasks.get("research"):
        ok = has_template("research")
        checks.append(
            Check(
                "research",
                "Pesquisa",
                OK if ok else ERR,
                "Template research ok." if ok else "Falta o template research (botão PESQUISAR).",
            )
        )

    if tasks.get("scout"):
        ok = any(has_template(n) for n in ("scout", "explore", "village", "cave"))
        checks.append(
            Check(
                "scout",
                "Escoteiros",
                OK if ok else ERR,
                "Template scout/explore ok." if ok else "Falta o template scout/explore.",
            )
        )

    return checks


def summarize(checks: Iterable[Check]) -> tuple[int, int, int]:
    """(ok, warn, err) — contagens para o resumo do painel."""
    ok = warn = err = 0
    for check in checks:
        if check.status == OK:
            ok += 1
        elif check.status == WARN:
            warn += 1
        elif check.status == ERR:
            err += 1
    return ok, warn, err


def checks_to_log(checks: Iterable[Check]) -> list[tuple[str, str]]:
    """Converte verificações em linhas de log ``(nivel, mensagem)``.

    Só entra o que não está OK: o console fica limpo e aponta direto o que
    pode quebrar.
    """
    out: list[tuple[str, str]] = []
    for check in checks:
        if check.status == ERR:
            out.append(("err", f"Pronto para rodar · ✖ {check.label}: {check.detail}"))
        elif check.status == WARN:
            out.append(("warn", f"Pronto para rodar · ⚠ {check.label}: {check.detail}"))
    return out
