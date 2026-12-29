"""Faixa de hibernação (mín–máx) e sorteio do tempo de pausa.

Config:
  gather_hibernate_minutes      mínimo em minutos (0 = desligado)
  gather_hibernate_max_minutes  máximo em minutos (ausente = igual ao mínimo)

Config antiga (só ``gather_hibernate_minutes``) continua fixa: máximo = mínimo.
Cada rodada sorteia um valor entre o mínimo e o máximo (passos de 0,1 min).
"""
from __future__ import annotations

import random
from typing import Any

MAX_HIBERNATE_MINUTES = 720.0


def _clamp(value: Any, default: float) -> float:
    try:
        minutes = float(value)
    except (TypeError, ValueError):
        minutes = default
    return max(0.0, min(MAX_HIBERNATE_MINUTES, minutes))


def hibernate_range(config: dict[str, Any] | None) -> tuple[float, float]:
    """Retorna (mínimo, máximo) em minutos; normaliza invertido/ inválido."""
    cfg = config or {}
    lo = _clamp(cfg.get("gather_hibernate_minutes", 0.0), 0.0)
    raw_max = cfg.get("gather_hibernate_max_minutes")
    if raw_max is None:
        hi = lo
    else:
        hi = _clamp(raw_max, lo)
    if hi < lo:
        lo, hi = hi, lo
    return lo, hi


def hibernate_enabled(config: dict[str, Any] | None) -> bool:
    """True se a faixa permite hibernar (máximo > 0)."""
    return hibernate_range(config)[1] > 0.0


def pick_hibernate_minutes(
    config: dict[str, Any] | None, *, rng: random.Random | None = None
) -> float:
    """Sorteia um tempo (min) dentro da faixa; fixo se mínimo == máximo."""
    lo, hi = hibernate_range(config)
    if hi <= lo:
        return lo
    source = rng if rng is not None else random
    value = round(source.uniform(lo, hi), 1)
    # round pode sair um décimo fora em faixas muito estreitas (0,04–0,05).
    return max(lo, min(hi, value))
