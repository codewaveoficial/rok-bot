"""Travas da coleta: sem tropas, recurso bloqueado e fechamento seguro.

Regressões do teste do usuário (29/12, 19:35–19:38):
- a 2ª fila (Madeira) abriu "Novas tropas" com "Nenhuma tropa para enviar em
  marcha" e "Unidades: 0/11.000"; o botão MARCHAR continuava laranja, então o
  bot tentava MARCHAR e não conseguia fechar o modal;
- Pedra/Ouro ainda não liberados aparecem cinzas no Search; clicar neles não
  troca a aba e o bot seguia ajustando nível/BUSCAR no painel errado.
"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from src.tasks.gather import ActiveGathersInfo, GatherTask
from src.vision import gather_ui as g

FIX = Path(__file__).parent / "fixtures"


def _load(name: str) -> np.ndarray:
    image = cv2.imread(str(FIX / name), cv2.IMREAD_COLOR)
    assert image is not None, name
    return cv2.cvtColor(image, cv2.COLOR_BGR2RGB)


def _blank() -> np.ndarray:
    return np.zeros((720, 1280, 3), dtype=np.uint8)


class _SimpleCtx:
    def __init__(self, frames, *, device=None) -> None:
        self._frames = list(frames)
        self.device = device
        self.taps: list[tuple[int, int, str]] = []
        self.logs: list[str] = []
        self.matcher = None
        self.config = {}
        self.instance_cfg = {}

    def shot(self, refresh: bool = False):
        return self._frames.pop(0) if len(self._frames) > 1 else self._frames[0]

    def size(self, screenshot=None):
        return 1280, 720

    def tap_xy(self, x: int, y: int, label: str = "") -> bool:
        self.taps.append((int(x), int(y), label))
        return True

    def wait(self, _s: float) -> None:
        return None

    def log(self, message: str) -> None:
        self.logs.append(message)

    def aborted(self) -> bool:
        return False

    def clear_ui(self, rounds: int = 1) -> bool:
        self.logs.append(f"clear_ui({rounds})")
        return False

    def find_red_close_button(self, shot=None):
        return None

    def tap_ratio(self, nx: float, ny: float, label: str = "") -> bool:
        self.taps.append((int(round(nx * 1280)), int(round(ny * 720)), label))
        return True

    def find_ui(self, *args, **kwargs):
        return None


class _BackDevice:
    def __init__(self, ctx, *, close: bool) -> None:
        self.ctx = ctx
        self.close = close
        self.calls = 0

    def back(self) -> None:
        self.calls += 1
        if self.close:
            self.ctx._frames = [_blank()]


def test_no_troops_panel_real_frame_detected_by_text_not_by_color() -> None:
    shot = _load("gather_no_troops_l0.png")
    # A cor do botão continua "pronta"; por isso a cor sozinha não resolve.
    assert g.march_panel_open(shot) is True
    assert g.march_button_is_ready(shot) is True
    assert g.has_selectable_troops(shot) is True

    assert g.no_troops_to_send(shot) is True
    assert g.is_novas_tropas_panel(shot) is True
    close = g.find_novas_tropas_close(shot)
    assert close is not None
    assert abs(close[0] - 1116) <= 8 and abs(close[1] - 44) <= 8


def test_no_troops_detection_is_false_on_other_panels() -> None:
    assert g.no_troops_to_send(_load("gather_search_wood_l0.png")) is False
    assert g.no_troops_to_send(_blank()) is False
    assert g.is_novas_tropas_panel(_blank()) is False
    assert g.find_novas_tropas_close(_blank()) is None
    # Painel real com tropas (2.570/12.500): não pode ser confundido.
    available = _load("gather_troops_available_l0.png")
    assert g.is_novas_tropas_panel(available) is True
    assert g.no_troops_to_send(available) is False
    close = g.find_novas_tropas_close(available)
    assert close is not None and abs(close[0] - 1116) <= 8 and abs(close[1] - 44) <= 8


def test_no_troops_does_not_retry_march_click() -> None:
    shot = _load("gather_no_troops_l0.png")
    ctx = _SimpleCtx([shot])
    result = GatherTask()._await_march_sent(
        ctx,  # type: ignore[arg-type]
        queue_no=2,
        label="Madeira",
        level=1,
        march_pt=(928, 631),
        timeout_s=0.5,
        retry_after_s=0.05,
    )
    assert result == "no_troops"
    assert ctx.taps == []
    assert any("não repito o clique" in line for line in ctx.logs)


def test_new_troops_panel_without_units_returns_no_troops_before_march() -> None:
    """Fluxo real do modal: REUNIR → Novas tropas → detecta 0 unidades."""
    shot = _load("gather_no_troops_l0.png")
    task = GatherTask()
    ctx = _SimpleCtx([shot])
    ctx.last_screenshot = shot
    task._level_buttons = lambda c: None  # type: ignore[method-assign]
    task._find_buscar_button = lambda c, s: ((641, 487), "teste")  # type: ignore[method-assign]
    task._click_buscar_and_wait = lambda c, b, m: True  # type: ignore[method-assign]
    task._locate_reunir = lambda c, node, w, h: ((979, 487), "cor")  # type: ignore[method-assign]
    task._looks_like_resource_card = lambda c: True  # type: ignore[method-assign]
    task._find_novas_tropas = lambda c, w, h: ((1000, 144), "template")  # type: ignore[method-assign]
    saved: list[str] = []
    task._save_reunir_debug = lambda c, pt, note: saved.append(note)  # type: ignore[method-assign]

    result = task._search_and_march(ctx, queue_no=2, label="Madeira", level=1)  # type: ignore[arg-type]

    assert result == "no_troops"
    labels = [t[2] for t in ctx.taps]
    assert labels == ["REUNIR", "Novas tropas"]
    assert not any("Marchar" in label for label in labels)
    assert "sem_tropas" in saved
    assert any("sem tropas disponíveis" in line for line in ctx.logs)


def test_cancel_panel_uses_android_back_first_without_top_clicks() -> None:
    shot = _load("gather_no_troops_l0.png")
    ctx = _SimpleCtx([shot, shot])
    dev = _BackDevice(ctx, close=True)
    ctx.device = dev

    GatherTask()._cancel_march_ui(ctx)  # type: ignore[arg-type]

    assert dev.calls == 1
    assert ctx.taps == []  # não clicou no topo/barra de eventos
    assert any("fechado com back do Android" in line for line in ctx.logs)


def test_cancel_panel_falls_back_to_verified_novas_tropas_x() -> None:
    shot = _load("gather_no_troops_l0.png")
    ctx = _SimpleCtx([shot])
    dev = _BackDevice(ctx, close=False)
    ctx.device = dev
    original_tap = ctx.tap_xy

    def _tap(x: int, y: int, label: str = "") -> bool:
        original_tap(x, y, label)
        if label == "X Novas tropas":
            ctx._frames = [_blank()]
        return True

    ctx.tap_xy = _tap  # type: ignore[method-assign]

    GatherTask()._cancel_march_ui(ctx)  # type: ignore[arg-type]

    assert dev.calls == 1
    assert ctx.taps == [(1116, 44, "X Novas tropas")]
    assert any("fechado pelo X do cabeçalho" in line for line in ctx.logs)


def test_locked_resources_real_frames_and_unlocked_old_account() -> None:
    new_locked = _load("gather_search_locked_l0.png")
    new_wood = _load("gather_search_wood_l0.png")
    old_unlocked = _load("gather_search_stone_unlocked_l1.png")

    # Conta nova (Idade do Bronze): Pedra e Ouro ainda não liberados.
    for shot in (new_locked, new_wood):
        assert g.resource_icon_locked(shot, "food") is False
        assert g.resource_icon_locked(shot, "wood") is False
        assert g.resource_icon_locked(shot, "stone") is True
        assert g.resource_icon_locked(shot, "gold") is True

    # Conta antiga: Pedra já liberada (ícone colorido) — não pode bloquear.
    for res in ("food", "wood", "stone", "gold"):
        assert g.resource_icon_locked(old_unlocked, res) is False


def test_select_resource_refuses_locked_stone_without_tapping() -> None:
    task = GatherTask()
    ctx = _SimpleCtx([_load("gather_search_locked_l0.png")])

    assert task._select_resource(ctx, "stone") is False  # type: ignore[arg-type]

    assert task._last_resource_blocked == "stone"
    assert ctx.taps == []
    assert any("ainda não está liberado" in line for line in ctx.logs)


class _RunCtx(_SimpleCtx):
    def __init__(self, queues) -> None:
        super().__init__([_blank()])
        self.instance_cfg = {"gather_queues": queues}
        self.config = {"gather_queues": queues}
        self.calls: list[str] = []

    def go_city(self) -> bool:
        self.calls.append("go_city")
        return True

    def has_blocking_overlay(self, shot=None) -> bool:
        return False

    def is_on_map(self, shot=None) -> bool:
        return True

    def is_in_city(self, shot=None) -> bool:
        return False


def _queue(resource: str, level: int = 2) -> dict:
    return {"enabled": True, "resource": resource, "level": level}


def test_run_skips_locked_queue_closes_search_and_sends_next(monkeypatch) -> None:
    """Fila de Pedra bloqueada não pode impedir a fila de Comida seguinte."""
    task = GatherTask()
    ctx = _RunCtx([_queue("stone", 2), _queue("food", 1)])
    seen: list[str] = []

    monkeypatch.setattr(task, "_ensure_on_map", lambda c: True)
    monkeypatch.setattr(task, "_inspect_active_gathers", lambda c: ActiveGathersInfo(False))
    monkeypatch.setattr(task, "_open_search", lambda c: (seen.append("search"), True)[1])
    monkeypatch.setattr(task, "_set_level_from_one", lambda c, level: True)
    monkeypatch.setattr(task, "_save_reunir_debug", lambda *a, **k: None)

    def _select(c, resource: str) -> bool:
        seen.append(f"select:{resource}")
        task._last_resource_blocked = resource if resource == "stone" else None
        return resource != "stone"

    monkeypatch.setattr(task, "_select_resource", _select)
    monkeypatch.setattr(task, "_close_search_panel", lambda c: seen.append("close_search") or True)

    def _march(c, *, queue_no, label, level):
        seen.append(f"march:{queue_no}:{label}:{level}")
        return "sent"

    monkeypatch.setattr(task, "_search_and_march", _march)

    assert task.run(np.zeros((720, 1280, 3), dtype=np.uint8), ctx) is True  # type: ignore[arg-type]
    assert "select:stone" in seen and "select:food" in seen
    assert "close_search" in seen
    assert "march:2:Comida:1" in seen
    assert not any(item.startswith("march:1:") for item in seen)
    assert any("Pedra ainda não está liberado" in line for line in ctx.logs)
    assert "go_city" in ctx.calls


def test_run_all_locked_marks_clean_skip_not_cycle_failure(monkeypatch) -> None:
    task = GatherTask()
    ctx = _RunCtx([_queue("stone", 2)])
    monkeypatch.setattr(task, "_ensure_on_map", lambda c: True)
    monkeypatch.setattr(task, "_inspect_active_gathers", lambda c: ActiveGathersInfo(False))
    monkeypatch.setattr(task, "_open_search", lambda c: True)
    monkeypatch.setattr(task, "_save_reunir_debug", lambda *a, **k: None)
    monkeypatch.setattr(task, "_close_search_panel", lambda c: True)

    def _select(c, resource: str) -> bool:
        task._last_resource_blocked = resource
        return False

    monkeypatch.setattr(task, "_select_resource", _select)

    assert task.run(np.zeros((720, 1280, 3), dtype=np.uint8), ctx) is False  # type: ignore[arg-type]
    assert task.skipped_reason == "resource_blocked"
    assert any("nenhum recurso liberado" in line for line in ctx.logs)
    assert ctx.calls == ["go_city"]
