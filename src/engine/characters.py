from __future__ import annotations

from copy import deepcopy
from typing import Any


def default_character(index: int = 0) -> dict[str, Any]:
    return {
        "id": f"char_{index + 1}",
        "enabled": True,
        "label": f"Personagem {index + 1}",
        "kingdom": 0,
        "slot_index": index,
        "city_hall": 1,
        "building_points": {},
        "tap_point": None,
        "tasks": {},
    }


def ensure_characters(instance_cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """Garante lista de personagens. Se vazia, cria 1 a partir do CH/prédios da instância."""
    chars = instance_cfg.get("characters")
    if isinstance(chars, list) and chars:
        return chars
    fallback = default_character(0)
    fallback["label"] = instance_cfg.get("label") or "Personagem 1"
    fallback["city_hall"] = int(instance_cfg.get("city_hall", 1))
    fallback["building_points"] = deepcopy(instance_cfg.get("building_points") or {})
    if instance_cfg.get("train_tiers"):
        fallback["train_tiers"] = deepcopy(instance_cfg.get("train_tiers") or {})
    if instance_cfg.get("train_tier_points"):
        fallback["train_tier_points"] = deepcopy(instance_cfg.get("train_tier_points") or [])
    if instance_cfg.get("gather_queues"):
        fallback["gather_queues"] = deepcopy(instance_cfg.get("gather_queues") or [])
    instance_cfg["characters"] = [fallback]
    instance_cfg.setdefault("switch_characters", False)
    instance_cfg.setdefault("loops_per_character", 8)
    instance_cfg.setdefault("switch_wait_s", 25)
    instance_cfg.setdefault("active_character_id", fallback["id"])
    return instance_cfg["characters"]


def enabled_characters(instance_cfg: dict[str, Any]) -> list[dict[str, Any]]:
    chars = ensure_characters(instance_cfg)
    return [c for c in chars if bool(c.get("enabled", True))]


def find_character(instance_cfg: dict[str, Any], char_id: str | None) -> dict[str, Any] | None:
    for char in ensure_characters(instance_cfg):
        if char.get("id") == char_id:
            return char
    enabled = enabled_characters(instance_cfg)
    return enabled[0] if enabled else None


def active_character(instance_cfg: dict[str, Any]) -> dict[str, Any]:
    current = find_character(instance_cfg, instance_cfg.get("active_character_id"))
    if current is None:
        chars = ensure_characters(instance_cfg)
        current = chars[0]
    instance_cfg["active_character_id"] = current.get("id")
    return current


def next_character(instance_cfg: dict[str, Any]) -> dict[str, Any] | None:
    enabled = enabled_characters(instance_cfg)
    if len(enabled) < 2:
        return None
    current_id = instance_cfg.get("active_character_id")
    ids = [c.get("id") for c in enabled]
    try:
        idx = ids.index(current_id)
    except ValueError:
        idx = 0
    nxt = enabled[(idx + 1) % len(enabled)]
    return nxt


def apply_character(instance_cfg: dict[str, Any], character: dict[str, Any]) -> dict[str, Any]:
    """Mescla settings do personagem na config efetiva usada pelas tasks."""
    effective = deepcopy(instance_cfg)
    effective["active_character_id"] = character.get("id")
    effective["city_hall"] = int(character.get("city_hall", instance_cfg.get("city_hall", 1)))
    points = character.get("building_points")
    if points:
        effective["building_points"] = deepcopy(points)
    else:
        effective["building_points"] = deepcopy(instance_cfg.get("building_points") or {})
    queues = character.get("gather_queues")
    if queues:
        effective["gather_queues"] = deepcopy(queues)
    else:
        effective["gather_queues"] = deepcopy(instance_cfg.get("gather_queues") or [])
    tiers = character.get("train_tiers")
    if tiers:
        effective["train_tiers"] = deepcopy(tiers)
    else:
        effective["train_tiers"] = deepcopy(instance_cfg.get("train_tiers") or {})
    tier_pts = character.get("train_tier_points")
    if tier_pts:
        effective["train_tier_points"] = deepcopy(tier_pts)
    else:
        effective["train_tier_points"] = deepcopy(instance_cfg.get("train_tier_points") or [])
    effective["character_label"] = character.get("label") or character.get("id")
    effective["kingdom"] = character.get("kingdom", 0)
    effective["character"] = character
    return effective


def character_summary(character: dict[str, Any]) -> str:
    kingdom = character.get("kingdom") or "?"
    label = character.get("label") or character.get("id")
    ch = character.get("city_hall", 1)
    return f"{label} (Reino {kingdom}, CH {ch})"
