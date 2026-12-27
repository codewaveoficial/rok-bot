from __future__ import annotations

import numpy as np

from src.tasks.gather import GatherTask
from src.vision.gather_ui import (
    enabled_gather_queues,
    find_search_buscar,
    levels_to_try,
    normalize_gather_queues,
    queues_from_resource_selection,
    resource_selection,
)


def test_levels_to_try_falls_back_to_one() -> None:
    assert levels_to_try(5) == (5, 4, 3, 2, 1)
    assert levels_to_try(1) == (1,)
    assert levels_to_try(0) == (1,)
    assert levels_to_try(20) == tuple(range(12, 0, -1))


def test_normalize_gather_queues_accepts_level_12() -> None:
    queues = normalize_gather_queues(
        [{"enabled": True, "resource": "wood", "level": 12}]
    )
    assert queues[0]["level"] == 12


def test_minus_safety_covers_max_level() -> None:
    # O jogo vai até o nível 12: − precisa zerar a partir de qualquer nível.
    assert GatherTask._MINUS_SAFETY >= 12


def test_find_search_buscar_ignores_reunir_on_right() -> None:
    """Regressão: o botão REUNIR (azul, à direita) não pode ser confundido com BUSCAR.

    No print real o REUNIR fica em ~(826..1036, 433..523). A ROI de BUSCAR vai
    até 0.72w=921 e o recorte deixa o centroide em ~(873, 478) = 0.68w — que a
    faixa antiga (até 0.70w) aceitava, fazendo o "BUSCAR retry via cor" clicar no
    REUNIR e abrir "Novas tropas" (o fluxo saía do roteiro e não achava mais o
    REUNIR).
    """
    shot = np.zeros((720, 1280, 3), dtype=np.uint8)
    shot[440:500, 826:1036] = (50, 140, 230)
    assert find_search_buscar(shot) is None


def test_find_search_buscar_finds_centered_button() -> None:
    shot = np.zeros((720, 1280, 3), dtype=np.uint8)
    shot[458:518, 560:720] = (50, 140, 230)  # BUSCAR central ~ (640, 488)
    pt = find_search_buscar(shot)
    assert pt is not None
    assert 600 <= pt[0] <= 690


def test_resource_selection_shows_enabled_resource_and_level() -> None:
    """A aba Coletas mostra 1 linha por recurso: ativo + nível do ativo."""
    raw = [
        {"enabled": False, "resource": "food", "level": 3},
        {"enabled": True, "resource": "wood", "level": 2},
        {"enabled": False, "resource": "wood", "level": 5},
        {"enabled": False, "resource": "stone", "level": 4},
        {"enabled": True, "resource": "gold", "level": 6},
    ]
    sel = resource_selection(raw)
    assert sel["food"] == {"enabled": False, "level": 3}
    assert sel["wood"] == {"enabled": True, "level": 2}
    assert sel["stone"] == {"enabled": False, "level": 4}
    assert sel["gold"] == {"enabled": True, "level": 6}


def test_queues_from_resource_selection_roundtrip() -> None:
    selection = {
        "food": {"enabled": False, "level": 1},
        "wood": {"enabled": True, "level": 2},
        "stone": {"enabled": False, "level": 4},
        "gold": {"enabled": True, "level": 12},
    }
    queues = queues_from_resource_selection(selection)
    assert len(queues) == 5
    assert [(q["resource"], q["level"], q["enabled"]) for q in queues] == [
        ("food", 1, False),
        ("wood", 2, True),
        ("stone", 4, False),
        ("gold", 12, True),
        ("food", 1, False),
    ]
    # Só os marcados viram marcha, na ordem da lista.
    active = enabled_gather_queues({"gather_queues": queues})
    assert [q["resource"] for q in active] == ["wood", "gold"]


def test_queues_from_resource_selection_clamps_and_handles_garbage() -> None:
    selection = {
        "food": {"enabled": True, "level": 99},
        "wood": {"enabled": True, "level": "abc"},
        "stone": {"enabled": False, "level": 0},
        "gold": {"enabled": True, "level": "7"},
    }
    queues = queues_from_resource_selection(selection)
    # As 4 primeiras filas são Comida/Madeira/Pedra/Ouro; a 5ª é a sobra.
    by_res = {q["resource"]: q for q in queues[:4]}
    assert by_res["food"]["level"] == 12
    assert by_res["wood"]["level"] == 1
    assert by_res["stone"]["level"] == 1
    assert by_res["gold"]["level"] == 7


def test_resource_selection_keeps_level_when_unchecked() -> None:
    """Desmarcar um recurso não pode zerar o nível escolhido na GUI."""
    raw = [{"enabled": False, "resource": "stone", "level": 9}]
    sel = resource_selection(raw)
    assert sel["stone"] == {"enabled": False, "level": 9}
