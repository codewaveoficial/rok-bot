from __future__ import annotations

from src.engine.characters import (
    apply_character,
    ensure_characters,
    next_character,
)


def test_ensure_characters_creates_fallback() -> None:
    bucket = {"label": "Farm_1", "city_hall": 7, "building_points": {"city_hall": [0.5, 0.5]}}
    chars = ensure_characters(bucket)
    assert len(chars) == 1
    assert chars[0]["city_hall"] == 7
    assert chars[0]["building_points"] == {"city_hall": [0.5, 0.5]}


def test_next_character_wraps() -> None:
    bucket = {
        "active_character_id": "a",
        "characters": [
            {"id": "a", "enabled": True},
            {"id": "b", "enabled": True},
        ],
    }
    assert next_character(bucket)["id"] == "b"
    bucket["active_character_id"] = "b"
    assert next_character(bucket)["id"] == "a"


def test_next_character_none_with_single() -> None:
    bucket = {"active_character_id": "a", "characters": [{"id": "a", "enabled": True}]}
    assert next_character(bucket) is None


def test_apply_character_merges_settings() -> None:
    bucket = {"building_points": {"wall": [0.1, 0.2]}, "gather_queues": []}
    char = {
        "id": "c1",
        "label": "Farm",
        "city_hall": 12,
        "building_points": {"city_hall": [0.5, 0.5]},
        "gather_queues": [{"resource": "food", "level": 3}],
    }
    eff = apply_character(bucket, char)
    assert eff["city_hall"] == 12
    assert eff["building_points"]["city_hall"] == [0.5, 0.5]
    assert eff["gather_queues"][0]["level"] == 3
    assert eff["character_label"] == "Farm"
