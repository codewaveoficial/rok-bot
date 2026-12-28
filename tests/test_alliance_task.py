"""Tarefa de ajuda automática da aliança.

Regra do jogo (validada ao vivo): tocar no aperto de mão da Ajuda da Aliança
ajuda todos os membros de uma vez — toast "Você ajudou todos os membros." — e
o widget some. O bot confirma pelo toast e/ou pelo desaparecimento do botão;
se o toque não registrar, repete uma vez; se não confirmar, NÃO declara sucesso.
"""
from __future__ import annotations

import numpy as np

import src.tasks.alliance as alliance
from src.tasks.alliance import AllianceTask, help_toast_indicates
from src.vision.alliance_help import AllianceHelpButton

SHOT = np.zeros((720, 1280, 3), dtype=np.uint8)
BUTTON = AllianceHelpButton(1146, 670, 1.0, 420)


class _Ctx:
    def __init__(
        self,
        *,
        pending=True,
        ignore_taps=0,
        keep_help=False,
        toast=False,
        overlay=False,
        hammer=True,
        toggle=True,
    ):
        self.pending = pending
        self.ignore_taps = ignore_taps
        self.keep_help = keep_help
        self.toast = toast
        self.overlay = overlay
        self.hammer = hammer
        self.toggle = toggle
        self.logs: list[str] = []
        self.taps: list[tuple[int, int, str]] = []
        self.clears = 0
        self.config = {"game_language": "pt"}

    # -- estado do jogo simulado -----------------------------------------
    def button(self):
        return BUTTON if self.pending else None

    def shot(self, refresh: bool = False):
        return SHOT

    def tap_xy(self, x: int, y: int, label: str = "") -> bool:
        self.taps.append((int(x), int(y), label))
        if self.ignore_taps > 0:
            self.ignore_taps -= 1
            return True
        if not self.keep_help:
            self.pending = False
        return True

    def wait(self, _s: float) -> None:
        pass

    def log(self, msg: str) -> None:
        self.logs.append(msg)

    def aborted(self) -> bool:
        return False

    def has_blocking_overlay(self, shot=None) -> bool:
        return self.overlay

    def clear_ui(self, rounds: int = 1) -> bool:
        self.clears += 1
        return False

    def _has_builder_hammer(self, shot) -> bool:
        return self.hammer

    def _has_map_city_toggle(self, shot) -> bool:
        return self.toggle

    def is_loading_screen(self, shot=None) -> bool:
        return False

    def _looks_like_modal(self, shot) -> bool:
        return False


def _task(monkeypatch, ctx: _Ctx) -> AllianceTask:
    monkeypatch.setattr(
        alliance,
        "find_alliance_help",
        lambda shot, game_language="pt": ctx.button(),
    )
    monkeypatch.setattr(alliance, "find_login_start", lambda *a, **k: None)
    monkeypatch.setattr(
        alliance,
        "help_toast_text",
        lambda shot: "voce ajudou todos os membros." if ctx.toast else "",
    )
    return AllianceTask()


def test_toast_text_detection() -> None:
    assert help_toast_indicates("voce ajudou todos os membros.")
    assert help_toast_indicates("ajudou todos")
    assert help_toast_indicates("you helped all members")
    assert not help_toast_indicates("voce recebeu um novo email")
    assert not help_toast_indicates("")


def test_can_run_only_with_help_pending(monkeypatch) -> None:
    task = AllianceTask()
    monkeypatch.setattr(alliance, "find_login_start", lambda *a, **k: None)
    ctx = _Ctx(pending=True)
    monkeypatch.setattr(alliance, "find_alliance_help", lambda *a, **k: ctx.button())
    assert task.can_run(SHOT, ctx) is True  # type: ignore[arg-type]
    ctx.pending = False
    assert task.can_run(SHOT, ctx) is False  # type: ignore[arg-type]


def test_run_taps_handshake_and_confirms_disappearance(monkeypatch) -> None:
    ctx = _Ctx()
    task = _task(monkeypatch, ctx)
    assert task.run(SHOT, ctx) is True  # type: ignore[arg-type]
    assert ctx.taps == [(1146, 670, "ajuda aliança")]
    assert ctx.pending is False
    assert any("ajuda enviada — o botão de ajuda sumiu" in m for m in ctx.logs)


def test_retry_when_first_tap_is_swallowed(monkeypatch) -> None:
    ctx = _Ctx(ignore_taps=1)
    task = _task(monkeypatch, ctx)
    assert task.run(SHOT, ctx) is True  # type: ignore[arg-type]
    assert [lab for _x, _y, lab in ctx.taps] == ["ajuda aliança", "ajuda aliança retry"]
    assert any("repetindo o toque" in m for m in ctx.logs)
    assert any("ajuda enviada" in m for m in ctx.logs)


def test_toast_confirms_even_if_button_stays(monkeypatch) -> None:
    """Novos pedidos podem chegar logo após ajudar: o toast confirma."""
    ctx = _Ctx(keep_help=True, toast=True)
    task = _task(monkeypatch, ctx)
    assert task.run(SHOT, ctx) is True  # type: ignore[arg-type]
    assert len(ctx.taps) == 1
    assert any("toast 'Você ajudou todos os membros.'" in m for m in ctx.logs)


def test_failure_is_not_reported_as_success(monkeypatch) -> None:
    ctx = _Ctx(ignore_taps=99)
    task = _task(monkeypatch, ctx)
    assert task.run(SHOT, ctx) is False  # type: ignore[arg-type]
    assert len(ctx.taps) == 2
    assert any("não consegui confirmar a ajuda" in m for m in ctx.logs)


def test_unexpected_panel_is_closed_and_not_confirmed(monkeypatch) -> None:
    ctx = _Ctx(overlay=True)
    task = _task(monkeypatch, ctx)
    assert task.run(SHOT, ctx) is False  # type: ignore[arg-type]
    assert ctx.clears == 1
    assert any("painel inesperado" in m for m in ctx.logs)


def test_requires_city_hud(monkeypatch) -> None:
    ctx = _Ctx(hammer=False, toggle=False)
    task = _task(monkeypatch, ctx)
    assert task.run(SHOT, ctx) is False  # type: ignore[arg-type]
    assert ctx.taps == []
    assert any("HUD da cidade não confirmada" in m for m in ctx.logs)


def test_no_pending_help_does_nothing(monkeypatch) -> None:
    ctx = _Ctx(pending=False)
    task = _task(monkeypatch, ctx)
    assert task.run(SHOT, ctx) is False  # type: ignore[arg-type]
    assert ctx.taps == []
    assert any("nenhuma ajuda pendente" in m for m in ctx.logs)


def test_login_screen_never_runs_or_taps(monkeypatch) -> None:
    ctx = _Ctx()
    task = _task(monkeypatch, ctx)
    monkeypatch.setattr(alliance, "find_login_start", lambda *a, **k: (641, 606))
    assert task.can_run(SHOT, ctx) is False  # type: ignore[arg-type]
    assert task.run(SHOT, ctx) is False  # type: ignore[arg-type]
    assert ctx.taps == []
    assert any("tela de login" in m for m in ctx.logs)
