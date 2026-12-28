"""Confirmação de mapa aberto (go_map): só vale com HUD real (lupa/castelo).

Regressão ao vivo (boot a frio): o `go_map` antigo assumia o mapa quando o
martelo sumia, mesmo sem a lupa/castelo na tela. A coleta então clicava no
layout da lupa (60,541), que na cidade cai sobre o botão do martelo, e a
fila falhava. Agora só retorna True com sinal visual forte de HUD do mapa.
"""
from __future__ import annotations

import numpy as np

from src.tasks.base import TaskContext

SHOT = np.zeros((720, 1280, 3), dtype=np.uint8)


class _FakeMatcher:
    def has_template(self, name: str) -> bool:
        return False


def _ctx():
    logs: list[str] = []
    ctx = TaskContext(
        device=None,  # type: ignore[arg-type]
        matcher=_FakeMatcher(),  # type: ignore[arg-type]
        config={},
        instance_cfg={},
        log=logs.append,
    )
    ctx.last_screenshot = SHOT
    return ctx, logs


def _patch_go_map(monkeypatch, ctx, *, hud_after_click: bool, hammer_after_click: bool):
    """Cenário: cidade sem sinal de mapa; clique no botão do mapa."""
    taps: list[tuple[int, int, str]] = []
    waits: list[float] = []
    monkeypatch.setattr(ctx, "shot", lambda refresh=False: SHOT)
    monkeypatch.setattr(ctx, "wait", lambda s: waits.append(s))
    monkeypatch.setattr(ctx, "fix_view", lambda kind: None)
    monkeypatch.setattr(ctx, "has_blocking_overlay", lambda shot: False)
    monkeypatch.setattr(ctx, "is_loading_screen", lambda shot=None: False)
    monkeypatch.setattr(ctx, "_view_kind", lambda shot: "city")
    monkeypatch.setattr(ctx, "_view_kind_vision", lambda shot: "unknown")
    monkeypatch.setattr(ctx, "_find_search_lupa", lambda shot: None)
    monkeypatch.setattr(ctx, "_has_castle_button", lambda shot: False)
    monkeypatch.setattr(ctx, "_map_hud", lambda shot: hud_after_click)
    monkeypatch.setattr(ctx, "_has_map_city_toggle", lambda shot: True)
    monkeypatch.setattr(ctx, "_has_builder_hammer", lambda shot: hammer_after_click)
    monkeypatch.setattr(
        ctx,
        "tap_xy",
        lambda x, y, label="": (taps.append((int(x), int(y), label)), True)[1],
    )
    return taps, waits


def test_wait_map_hud_returns_quietly_when_hammer_still_visible(monkeypatch) -> None:
    """Cidade ainda na tela: não espera os 75 s, retorna logo para o retry."""
    ctx, _ = _ctx()
    sleeps: list[float] = []
    monkeypatch.setattr(ctx, "shot", lambda refresh=False: SHOT)
    monkeypatch.setattr(ctx, "_map_hud", lambda shot: False)
    monkeypatch.setattr(ctx, "_has_builder_hammer", lambda shot: True)
    monkeypatch.setattr(ctx, "wait", lambda s: sleeps.append(s))
    opened, _shot = ctx._wait_map_hud(75.0)
    assert opened is False
    assert sleeps == []


def test_wait_map_hud_polls_until_signal_appears(monkeypatch) -> None:
    """Transição lenta: segue esperando até a lupa/castelo aparecer."""
    ctx, _ = _ctx()
    sleeps: list[float] = []
    calls = {"n": 0}

    def fake_map_hud(shot):
        calls["n"] += 1
        return calls["n"] >= 3

    monkeypatch.setattr(ctx, "shot", lambda refresh=False: SHOT)
    monkeypatch.setattr(ctx, "_map_hud", fake_map_hud)
    monkeypatch.setattr(ctx, "_has_builder_hammer", lambda shot: False)
    monkeypatch.setattr(ctx, "wait", lambda s: sleeps.append(s))
    opened, _shot = ctx._wait_map_hud(75.0)
    assert opened is True
    assert len(sleeps) == 2


def test_go_map_does_not_assume_map_when_only_hammer_disappears(monkeypatch) -> None:
    """Regressão: martelo sumiu e HUD não veio => False (nunca 'mapa assumido')."""
    ctx, logs = _ctx()
    taps, _waits = _patch_go_map(
        monkeypatch, ctx, hud_after_click=False, hammer_after_click=False
    )
    monkeypatch.setattr(ctx, "_wait_map_hud", lambda timeout: (False, SHOT))
    assert ctx.go_map() is False
    assert any("não vou assumir o mapa" in m for m in logs)
    assert not any("Mapa assumido" in m for m in logs)
    assert any(lab.startswith("mapa") for _x, _y, lab in taps)


def test_go_map_returns_true_only_with_real_hud(monkeypatch) -> None:
    """HUD (lupa/castelo) confirmada depois da espera => mapa aberto."""
    ctx, logs = _ctx()
    _taps, _waits = _patch_go_map(
        monkeypatch, ctx, hud_after_click=True, hammer_after_click=False
    )
    monkeypatch.setattr(ctx, "_wait_map_hud", lambda timeout: (True, SHOT))
    assert ctx.go_map() is True
    assert any("Mapa aberto (HUD do mapa confirmada)" in m for m in logs)


def test_go_map_retries_tap_then_confirms_hud(monkeypatch) -> None:
    """1º toque não abriu (martelo ainda visível); retry abre e confirma HUD."""
    ctx, logs = _ctx()
    taps, _waits = _patch_go_map(
        monkeypatch, ctx, hud_after_click=True, hammer_after_click=True
    )
    results = iter([(False, SHOT), (True, SHOT)])
    monkeypatch.setattr(ctx, "_wait_map_hud", lambda timeout: next(results))
    assert ctx.go_map() is True
    assert any("Mapa aberto no retry (HUD confirmada)" in m for m in logs)
    labels = [lab for _x, _y, lab in taps]
    assert any(lab == "mapa [retry]" for lab in labels)


def test_go_map_returns_false_when_retry_stays_in_city(monkeypatch) -> None:
    """Retry também não abriu: falha explícita, sem fingir que está no mapa."""
    ctx, logs = _ctx()
    taps, _waits = _patch_go_map(
        monkeypatch, ctx, hud_after_click=False, hammer_after_click=True
    )
    monkeypatch.setattr(ctx, "_wait_map_hud", lambda timeout: (False, SHOT))
    assert ctx.go_map() is False
    assert any("Ainda na cidade após o retry" in m for m in logs)
    assert any(lab == "mapa [retry]" for _x, _y, lab in taps)
