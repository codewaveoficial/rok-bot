"""Faixa de hibernação (mín–máx) e sorteio do tempo de pausa."""

from __future__ import annotations

import random

from src.engine.hibernation import (
    hibernate_enabled,
    hibernate_range,
    pick_hibernate_minutes,
)


def test_range_fixed_when_only_min_is_configured() -> None:
    """Config antiga (só gather_hibernate_minutes) continua com tempo fixo."""
    assert hibernate_range({"gather_hibernate_minutes": 10}) == (10.0, 10.0)


def test_range_5_to_10() -> None:
    cfg = {"gather_hibernate_minutes": 5, "gather_hibernate_max_minutes": 10}
    assert hibernate_range(cfg) == (5.0, 10.0)


def test_range_swaps_inverted_and_clamps() -> None:
    cfg = {"gather_hibernate_minutes": 10, "gather_hibernate_max_minutes": 5}
    assert hibernate_range(cfg) == (5.0, 10.0)
    cfg = {"gather_hibernate_minutes": -5, "gather_hibernate_max_minutes": 9999}
    assert hibernate_range(cfg) == (0.0, 720.0)
    assert hibernate_range({"gather_hibernate_minutes": "x"}) == (0.0, 0.0)


def test_pick_is_within_range_and_varies() -> None:
    cfg = {"gather_hibernate_minutes": 5, "gather_hibernate_max_minutes": 10}
    values = [pick_hibernate_minutes(cfg, rng=random.Random(seed)) for seed in range(30)]
    assert all(5.0 <= value <= 10.0 for value in values)
    assert len(set(values)) > 1


def test_pick_fixed_when_min_equals_max() -> None:
    cfg = {"gather_hibernate_minutes": 7, "gather_hibernate_max_minutes": 7}
    assert pick_hibernate_minutes(cfg) == 7.0
    assert pick_hibernate_minutes(cfg, rng=random.Random(1)) == 7.0


def test_enabled_uses_maximum() -> None:
    assert hibernate_enabled({"gather_hibernate_minutes": 0, "gather_hibernate_max_minutes": 5}) is True
    assert hibernate_enabled({"gather_hibernate_minutes": 0, "gather_hibernate_max_minutes": 0}) is False
    assert hibernate_enabled({"gather_hibernate_minutes": 10}) is True
    assert hibernate_enabled({}) is False
