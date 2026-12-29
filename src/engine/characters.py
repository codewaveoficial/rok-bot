from __future__ import annotations

from copy import deepcopy
from difflib import SequenceMatcher
import re
import unicodedata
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
    instance_cfg.setdefault("switch_wait_s", 120)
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


# ---------------------------------------------------------------- estrelas
def _fold_name(value: str) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def _name_similarity(a: str, b: str) -> float:
    ka, kb = _fold_name(a), _fold_name(b)
    if not ka or not kb:
        return 0.0
    if ka == kb:
        return 1.0
    return SequenceMatcher(None, ka, kb).ratio()


def match_character_by_name(
    instance_cfg: dict[str, Any],
    name: str,
    *,
    exclude_ids: set[str] | None = None,
    threshold: float = 0.62,
) -> dict[str, Any] | None:
    """Acha a entrada de config de um personagem lido no jogo (tolerante a OCR)."""
    if not str(name or "").strip():
        return None
    excluded = exclude_ids or set()
    best: tuple[float, dict[str, Any]] | None = None
    for char in ensure_characters(instance_cfg):
        cid = str(char.get("id") or "")
        if cid in excluded:
            continue
        candidates = [
            char.get("label"),
            char.get("game_name"),
            char.get("discovered_name"),
            cid,
        ]
        score = max(
            (_name_similarity(name, str(c)) for c in candidates if c),
            default=0.0,
        )
        if score >= threshold and (best is None or score > best[0]):
            best = (score, char)
    return best[1] if best else None


def _new_star_entry(
    instance_cfg: dict[str, Any],
    index: int,
    name: str,
    used_ids: set[str],
) -> dict[str, Any]:
    entry = default_character(index)
    label = str(name or "").strip() or f"Estrela {index + 1}"
    slug = _fold_name(label)[:24] or f"estrela{index + 1}"
    candidate = f"auto_{slug}"
    n = 2
    while candidate in used_ids:
        candidate = f"auto_{slug}_{n}"
        n += 1
    used_ids.add(candidate)
    entry["id"] = candidate
    entry["label"] = label
    entry["star"] = True
    entry["auto"] = True
    entry["game_name"] = label
    # Herda os defaults da instância para o personagem novo não começar sem
    # configuração (CH/pontos/filas/treino). O usuário pode ajustar depois.
    entry["city_hall"] = int(instance_cfg.get("city_hall", 1))
    for key in (
        "building_points",
        "gather_queues",
        "train_tiers",
        "train_tier_points",
    ):
        value = instance_cfg.get(key)
        if value:
            entry[key] = deepcopy(value)
    return entry


def sync_star_characters(
    instance_cfg: dict[str, Any],
    names: list[str],
    *,
    active_name: str | None = None,
) -> list[dict[str, Any]]:
    """Alinha a config aos personagens ESTRELA lidos no jogo.

    Devolve as entradas na ordem da lista do jogo (a mesma que o bot percorre).
    Entradas configuradas com o mesmo nome são reaproveitadas (CH, pontos,
    tarefas); estrelas novas ganham uma entrada herdando os defaults da
    instância. Entradas antigas que não estão entre as estrelas ficam depois,
    preservadas, mas fora da rotação. Não grava o config (quem persiste é a GUI
    ou o comando explícito).
    """
    chars = ensure_characters(instance_cfg)
    used_ids: set[str] = set()
    matched: list[dict[str, Any]] = []
    for idx, raw in enumerate(names):
        name = str(raw or "").strip()
        entry = match_character_by_name(instance_cfg, name, exclude_ids=used_ids)
        if entry is None:
            entry = _new_star_entry(instance_cfg, idx, name or f"Estrela {idx + 1}", used_ids)
            chars.append(entry)
        entry["star"] = True
        if name:
            entry["discovered_name"] = name
            # Se a entrada ainda tem o rótulo genérico da instância, usa o nome
            # real do jogo; se o usuário já nomeou, preserva o rótulo dele.
            generic = str(instance_cfg.get("label") or "").strip()
            if (
                not entry.get("game_name")
                and (not entry.get("label") or entry.get("label") == generic)
            ):
                entry["label"] = name
            entry.setdefault("game_name", name)
        used_ids.add(str(entry.get("id") or ""))
        matched.append(entry)

    matched_ids = {str(e.get("id") or "") for e in matched}
    others = [c for c in chars if str(c.get("id") or "") not in matched_ids]
    instance_cfg["characters"] = matched + others
    if matched:
        active_entry: dict[str, Any] | None = None
        if active_name:
            best_score = 0.0
            for entry in matched:
                # Pega o nome MAIS parecido (não o primeiro acima do limiar):
                # com "... F1" e "... F2" ativos, o primeiro daria falso match.
                candidates = [
                    entry.get("discovered_name"),
                    entry.get("label"),
                    entry.get("game_name"),
                    entry.get("id"),
                ]
                score = max(
                    (_name_similarity(active_name, str(c)) for c in candidates if c),
                    default=0.0,
                )
                if score > best_score:
                    best_score, active_entry = score, entry
            if best_score < 0.62:
                active_entry = None
        if active_entry is None:
            active_entry = matched[0]
        instance_cfg["active_character_id"] = active_entry.get("id")
    return matched
