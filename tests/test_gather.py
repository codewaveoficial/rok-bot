"""Testes do fluxo de coleta: abertura do painel de busca entre filas."""
from __future__ import annotations

import numpy as np

from src.tasks.gather import GatherTask


class _FakeCtx:
    def __init__(self) -> None:
        self.taps: list[tuple[int, int, str]] = []
        self.logs: list[str] = []

    def shot(self, refresh: bool = False) -> np.ndarray:
        return np.zeros((720, 1280, 3), dtype=np.uint8)

    def size(self, screenshot=None) -> tuple[int, int]:
        return 1280, 720

    def tap_xy(self, x: int, y: int, label: str = "") -> bool:
        self.taps.append((int(x), int(y), label))
        return True

    def wait(self, _s: float) -> None:
        pass

    def log(self, msg: str) -> None:
        self.logs.append(msg)

    def aborted(self) -> bool:
        return False


class _RunCtx(_FakeCtx):
    def __init__(self, queues):
        super().__init__()
        self.instance_cfg = {"gather_queues": queues}
        self.config = {"gather_queues": queues}
        self.calls: list[str] = []

    def aborted(self) -> bool:
        return False

    def go_city(self) -> bool:
        self.calls.append("go_city")
        return True

    def has_blocking_overlay(self, shot=None) -> bool:
        return False

    def clear_ui(self, rounds: int = 1) -> bool:
        self.calls.append("clear_ui")
        return False

    def is_on_map(self, shot=None) -> bool:
        return True

    def is_in_city(self, shot=None) -> bool:
        return False


def test_two_queues_stops_on_no_troops_and_returns_to_city(monkeypatch) -> None:
    """1ª fila envia; 2ª sem tropas cancela as restantes e volta à cidade."""
    task = GatherTask()
    queues = [
        {"enabled": True, "resource": "wood", "level": 2},
        {"enabled": True, "resource": "wood", "level": 1},
        {"enabled": True, "resource": "food", "level": 1},
    ]
    ctx = _RunCtx(queues)
    seen: list[str] = []
    results = iter(["sent", "no_troops", "sent"])

    monkeypatch.setattr(task, "_ensure_on_map", lambda c: (seen.append("ensure_map"), True)[1])
    monkeypatch.setattr(task, "_open_search", lambda c: (seen.append("open_search"), True)[1])
    monkeypatch.setattr(task, "_select_resource", lambda c, r: (seen.append("resource"), True)[1])
    monkeypatch.setattr(task, "_set_level_from_one", lambda c, lvl: (seen.append("level"), True)[1])
    monkeypatch.setattr(
        task,
        "_search_and_march",
        lambda c, queue_no, label, level: (seen.append(f"march{queue_no}"), next(results))[1],
    )
    monkeypatch.setattr(task, "_cancel_march_ui", lambda c: seen.append("cancel"))

    assert task.run(np.zeros((720, 1280, 3), dtype=np.uint8), ctx) is True
    # _ensure_on_map: uma vez no início + uma antes da 2ª fila
    assert seen.count("ensure_map") == 2
    # Tentou a 1ª e a 2ª fila; a 3ª foi cancelada após no_troops
    assert "march1" in seen and "march2" in seen and "march3" not in seen
    assert "cancel" in seen
    assert "go_city" in ctx.calls
    assert any("1/3 fila(s) enviada(s)" in m for m in ctx.logs)


def _exit_dialog_ctx():
    from src.tasks.base import TaskContext

    ctx = TaskContext(
        device=None,  # type: ignore[arg-type]
        matcher=None,  # type: ignore[arg-type]
        config={},
        instance_cfg={},
        log=lambda _m: None,
    )
    ctx.is_loading_screen = lambda *_a, **_k: False  # type: ignore[method-assign]
    return ctx


def test_is_exit_dialog_false_on_march_panel() -> None:
    """Painel de marcha com botão cinza não pode virar 'CANCELAR sair' (768,432)."""
    shot = np.zeros((720, 1280, 3), dtype=np.uint8)
    # botão MARCHAR cinza no lugar (painel de marcha aberto)
    ay, ax = int(720 * 0.88), int(1280 * 0.82)
    shot[ay - 14 : ay + 14, ax - 14 : ax + 14] = (150, 150, 150)
    # regiões vermelha (esquerda) e azul (direita) que disparavam o falso positivo
    shot[int(720 * 0.55) : int(720 * 0.66), int(1280 * 0.32) : int(1280 * 0.48)] = (200, 40, 40)
    shot[int(720 * 0.55) : int(720 * 0.66), int(1280 * 0.52) : int(1280 * 0.68)] = (40, 60, 200)
    assert _exit_dialog_ctx().is_exit_dialog(shot) is False


def test_is_exit_dialog_true_on_real_dialog() -> None:
    shot = np.zeros((720, 1280, 3), dtype=np.uint8)
    shot[int(720 * 0.55) : int(720 * 0.66), int(1280 * 0.32) : int(1280 * 0.48)] = (200, 40, 40)
    shot[int(720 * 0.55) : int(720 * 0.66), int(1280 * 0.52) : int(1280 * 0.68)] = (40, 60, 200)
    assert _exit_dialog_ctx().is_exit_dialog(shot) is True


def _patch(monkeypatch, *, buscar, lupa=(60, 541), minus=False):
    task = GatherTask()
    monkeypatch.setattr(task, "_buscar_template_hit", lambda ctx, shot: buscar)
    monkeypatch.setattr(task, "_find_lupa_point", lambda ctx, shot: lupa)
    monkeypatch.setattr(
        task, "_find_level_template", lambda ctx, shot, name, prefer_left=True: (499, 418) if minus else None
    )
    monkeypatch.setattr(task, "_resource_bar_visible", lambda ctx, shot: False)
    monkeypatch.setattr("src.tasks.gather.looks_like_search_panel", lambda shot: False)
    return task


def test_open_search_returns_false_when_panel_never_opens(monkeypatch) -> None:
    """Regressão: sem painel, _open_search não pode retornar True (cliques às cegas)."""
    task = _patch(monkeypatch, buscar=None, minus=False)
    ctx = _FakeCtx()
    assert task._open_search(ctx) is False
    # Tentou a lupa duas vezes (retry)
    assert sum(1 for _x, _y, lab in ctx.taps if lab.startswith("lupa")) == 2
    assert any("não abriu após 2 tentativas" in m for m in ctx.logs)


def test_open_search_true_when_already_open(monkeypatch) -> None:
    task = _patch(monkeypatch, buscar=(640, 500))
    ctx = _FakeCtx()
    assert task._open_search(ctx) is True
    assert ctx.taps == []  # já estava aberto: não clica na lupa


def test_open_search_retries_lupa_once_then_succeeds(monkeypatch) -> None:
    """A 1ª tentativa não confirma; a 2ª abre o painel (−/+ visível)."""
    task = GatherTask()
    calls = {"n": 0}

    def fake_buscar(ctx, shot):
        calls["n"] += 1
        return None  # template BUSCAR nunca confirma

    state = {"minus": False}

    def fake_minus(ctx, shot, name, prefer_left=True):
        # Só "aparece" depois do segundo clique na lupa
        return (499, 418) if state["minus"] else None

    orig_tap = _FakeCtx.tap_xy

    def tap_xy(self, x, y, label=""):
        orig_tap(self, x, y, label)
        if "retry" in label:
            state["minus"] = True
        return True

    monkeypatch.setattr(task, "_buscar_template_hit", fake_buscar)
    monkeypatch.setattr(task, "_find_lupa_point", lambda ctx, shot: (60, 541))
    monkeypatch.setattr(task, "_find_level_template", fake_minus)
    monkeypatch.setattr(task, "_resource_bar_visible", lambda ctx, shot: False)
    monkeypatch.setattr("src.tasks.gather.looks_like_search_panel", lambda shot: False)
    monkeypatch.setattr(_FakeCtx, "tap_xy", tap_xy)

    ctx = _FakeCtx()
    assert task._open_search(ctx) is True
    assert sum(1 for _x, _y, lab in ctx.taps if lab.startswith("lupa")) == 2
    assert any("painel de busca aberto (−/+)" in m for m in ctx.logs)
