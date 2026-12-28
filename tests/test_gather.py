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
    monkeypatch.setattr(task, "_save_reunir_debug", lambda *a, **k: None)
    return task


def test_open_search_returns_false_when_panel_never_opens(monkeypatch) -> None:
    """Regressão: sem painel, _open_search não pode retornar True (cliques às cegas)."""
    task = _patch(monkeypatch, buscar=None, minus=False)
    ctx = _FakeCtx()
    assert task._open_search(ctx) is False
    # Tentou a lupa três vezes (2 retries)
    assert sum(1 for _x, _y, lab in ctx.taps if lab.startswith("lupa")) == 3
    assert any("não abriu após 3 tentativas" in m for m in ctx.logs)


def test_open_search_layout_fallback_uses_real_lupa_position(monkeypatch) -> None:
    """Fallback de layout da lupa tem de cair no botão real (60, 541).

    Regressão ao vivo: logo após abrir o mapa, template e cor falharam e o
    fallback antigo (57, 518) errava o botão; a 1ª fila de coleta falhava.
    """
    from src.tasks.gather import LUPA_LAYOUT

    assert int(1280 * LUPA_LAYOUT[0]) == 60
    assert int(720 * LUPA_LAYOUT[1]) == 541
    task = _patch(monkeypatch, buscar=None, minus=False, lupa=None)
    ctx = _FakeCtx()
    assert task._open_search(ctx) is False
    lupa_taps = [(x, y) for x, y, lab in ctx.taps if lab.startswith("lupa")]
    assert lupa_taps == [(60, 541), (60, 541), (60, 541)]


def test_open_search_waits_for_lupa_hud_before_layout(monkeypatch) -> None:
    """Mapa recém-aberto: espera a lupa aparecer em vez de clicar às cegas."""
    from src.tasks.gather import GatherTask

    task = GatherTask()
    calls = {"n": 0}

    def fake_lupa(ctx, shot):
        calls["n"] += 1
        return (60, 541) if calls["n"] >= 2 else None

    monkeypatch.setattr(task, "_find_lupa_point", fake_lupa)
    monkeypatch.setattr(task, "_buscar_template_hit", lambda ctx, shot: None)
    monkeypatch.setattr(
        task,
        "_find_level_template",
        lambda ctx, shot, name, prefer_left=True: (499, 418),
    )
    monkeypatch.setattr(task, "_resource_bar_visible", lambda ctx, shot: False)
    monkeypatch.setattr("src.tasks.gather.looks_like_search_panel", lambda shot: False)
    ctx = _FakeCtx()
    assert task._open_search(ctx) is True
    assert calls["n"] >= 2  # esperou e reencontrou a lupa
    assert ctx.taps[0][:2] == (60, 541)
    assert ctx.taps[0][2] == "lupa"  # não caiu no fallback [layout]


def test_open_search_refuses_to_tap_layout_when_map_not_confirmed(monkeypatch) -> None:
    """Trava: sem HUD de mapa, não clica em (60,541) — na cidade é o martelo."""
    task = _patch(monkeypatch, buscar=None, minus=False, lupa=None)
    ctx = _FakeCtx()
    ctx._map_hud = lambda shot: False  # type: ignore[attr-defined]
    assert task._open_search(ctx) is False
    assert ctx.taps == []
    assert any("mapa não confirmado" in m for m in ctx.logs)


def test_search_and_march_skips_node_clicks_when_search_stays_open(monkeypatch) -> None:
    """Painel aberto após BUSCAR = sem campo no nível; não clica em nós."""
    task = GatherTask()
    monkeypatch.setattr(
        task, "_level_buttons", lambda ctx: ((449, 418), (730, 418), "template")
    )
    monkeypatch.setattr(
        task, "_find_buscar_button", lambda ctx, shot: ((449, 487), "template/1.00")
    )
    monkeypatch.setattr(task, "_click_buscar_and_wait", lambda ctx, buscar, matcher: False)
    located = {"n": 0}

    def fake_locate(*_a, **_k):
        located["n"] += 1
        return None, ""

    monkeypatch.setattr(task, "_locate_reunir", fake_locate)
    ctx = _FakeCtx()
    result = task._search_and_march(ctx, queue_no=1, label="Madeira", level=2)
    assert result == "not_found"
    assert located["n"] == 0
    assert any("não fechou após BUSCAR" in m for m in ctx.logs)


def test_wait_search_panel_closed_returns_true_when_panel_closes(monkeypatch) -> None:
    """Painel que demora 2 frames para fechar (emulador lento) é aceito."""
    import src.tasks.gather as gather_mod

    frames = iter([True, True, False, False])
    monkeypatch.setattr(
        gather_mod,
        "is_search_panel_really_open",
        lambda shot, matcher=None: next(frames, False),
    )
    ctx = _FakeCtx()
    assert GatherTask()._wait_search_panel_closed(ctx, None, timeout_s=2.0) is True


def test_click_buscar_retries_same_point_and_never_clicks_color(monkeypatch) -> None:
    """Regressão ao vivo (leidian1): retry do BUSCAR não pode clicar em 520,561.

    Após BUSCAR o painel demorou >1,5 s para fechar; o retry antigo usava o
    detector por cor e achava um blob azul errado. Agora reclicla no MESMO
    ponto validado do BUSCAR.
    """
    task = GatherTask()
    waits = {"n": 0}

    def fake_wait(ctx, matcher, *, timeout_s):
        waits["n"] += 1
        return waits["n"] >= 2  # 1ª espera não fechou; 2ª fechou

    monkeypatch.setattr(task, "_wait_search_panel_closed", fake_wait)
    ctx = _FakeCtx()
    assert task._click_buscar_and_wait(ctx, (641, 487), None) is True
    assert [(x, y, lab) for x, y, lab in ctx.taps] == [
        (641, 487, "BUSCAR"),
        (641, 487, "BUSCAR retry"),
    ]
    assert any("fechou após BUSCAR" in m for m in ctx.logs)


def test_click_buscar_gives_up_without_wrong_taps(monkeypatch) -> None:
    task = GatherTask()
    monkeypatch.setattr(task, "_wait_search_panel_closed", lambda ctx, matcher, *, timeout_s: False)
    ctx = _FakeCtx()
    assert task._click_buscar_and_wait(ctx, (641, 487), None) is False
    assert all((x, y) == (641, 487) for x, y, _lab in ctx.taps)
    assert len(ctx.taps) == 2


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
