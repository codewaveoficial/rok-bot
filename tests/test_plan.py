"""CLI --plan: ordem do ciclo + pré-requisitos sem abrir o emulador."""

from __future__ import annotations

from src.cli import cmd_plan


def _cfg(**tasks: bool) -> dict:
    base_tasks = {
        "popups": True,
        "alliance": True,
        "city_collect": True,
        "train": False,
        "gather": True,
    }
    base_tasks.update(tasks)
    return {
        "game_language": "pt",
        "match_threshold": 0.82,
        "tasks": base_tasks,
        "instances": {
            "leidian0": {
                "label": "Farm_1",
                "enabled": True,
                "building_points": {},
                "gather_queues": [
                    {"resource": "wood", "level": 2, "enabled": True}
                ],
            }
        },
    }


def test_plan_prints_active_order_and_requirements(capsys) -> None:
    rc = cmd_plan(_cfg(), None)
    out = capsys.readouterr().out
    assert rc == 0
    assert "Ordem do ciclo" in out
    assert "Verificação/captcha → Pop-ups → Aliança → Coleta cidade → Coleta" in out
    assert "Filas de coleta — 1 fila(s)" in out
    assert "Nenhuma pendência bloqueante" in out


def test_plan_shows_train_blocker_without_marks(capsys) -> None:
    rc = cmd_plan(_cfg(train=True), "Farm_1")
    out = capsys.readouterr().out
    assert rc == 0
    assert "Treino [cidade]" in out
    assert "✖ Campos de treino" in out
    assert "pendência(s) bloqueante" in out


def test_plan_unknown_instance_returns_error(capsys) -> None:
    rc = cmd_plan(_cfg(), "nao-existe")
    out = capsys.readouterr().out
    assert rc == 1
    assert "não encontrada" in out
