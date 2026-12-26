from __future__ import annotations

from src.tasks.gather import GatherTask
from src.vision.gather_ui import levels_to_try, normalize_gather_queues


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
