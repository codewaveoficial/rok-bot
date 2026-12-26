from __future__ import annotations

from src.planner.city_hall import (
    FILLER_BUILDINGS,
    city_hall_requirements,
    filler_targets,
    rush_chain,
    rush_targets,
)


def test_requirements_for_ch5() -> None:
    reqs = city_hall_requirements(5)
    names = {(r.building, r.level) for r in reqs}
    assert ("wall", 4) in names
    assert ("hospital", 4) in names


def test_requirements_unknown_level_is_empty() -> None:
    assert city_hall_requirements(99) == []


def test_rush_chain_includes_next_city_hall() -> None:
    plans = rush_chain(7)
    assert plans[-1].building == "city_hall"
    assert plans[-1].level == 8


def test_filler_targets_are_valid_buildings() -> None:
    plans = filler_targets(10)
    assert plans
    assert all(p.building in FILLER_BUILDINGS for p in plans)


def test_rush_targets_deduplicates() -> None:
    plans = rush_targets(8)
    keys = [(p.building, p.level) for p in plans]
    assert len(keys) == len(set(keys))
