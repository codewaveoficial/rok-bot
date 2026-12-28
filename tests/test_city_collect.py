"""Tarefa de coleta das bolhas de recurso da cidade.

Regra do jogo medida ao vivo: tocar em UMA bolha coleta TODAS as bolhas do
mesmo recurso. Por isso a tarefa toca uma por tipo, redetecta antes de cada
toque e nunca clica onde a bolha já sumiu.
"""
from __future__ import annotations

import numpy as np

import src.tasks.city_collect as city_collect
from src.tasks.city_collect import CityCollectTask
from src.vision.city_bubbles import CityBubble

SHOT = np.zeros((720, 1280, 3), dtype=np.uint8)

# 9 bolhas como na captura real: 3 comida, 2 madeira, 2 pedra, 2 ouro.
BUBBLES = [
    CityBubble("food", 677, 410, 0.0, 0.8),
    CityBubble("food", 37, 468, 0.005, 0.8),
    CityBubble("wood", 779, 481, 0.0, 0.71),
    CityBubble("stone", 253, 485, 0.0, 0.86),
    CityBubble("stone", 574, 485, 0.002, 0.87),
    CityBubble("food", 131, 542, 0.005, 0.8),
    CityBubble("gold", 351, 558, 0.0, 0.87),
    CityBubble("gold", 676, 558, 0.0, 0.87),
    CityBubble("wood", 228, 616, 0.002, 0.58),
]


class _Ctx:
    """Cidade falsa: o toque coleta todas as bolhas do recurso tocado."""

    def __init__(
        self,
        bubbles=None,
        *,
        hammer=True,
        toggle=True,
        in_city=True,
        ignore_resources=(),
    ):
        self.bubbles = list(BUBBLES if bubbles is None else bubbles)
        self.hammer = hammer
        self.toggle = toggle
        self.in_city = in_city
        self.ignore_resources = set(ignore_resources)
        self.logs: list[str] = []
        self.taps: list[tuple[int, int, str]] = []
        self.clears = 0
        self.prepares = 0
        self.ignored_taps = 0
        self.config = {"game_language": "pt"}
        self.searches = 0

    def shot(self, refresh: bool = False):
        return SHOT

    def is_in_city(self, shot=None) -> bool:
        return self.in_city

    def prepare_city_view(self, zoom=None) -> bool:
        self.prepares += 1
        return True

    def _has_builder_hammer(self, shot) -> bool:
        return self.hammer

    def _has_map_city_toggle(self, shot) -> bool:
        return self.toggle

    def find_city_bubbles(self, shot=None):
        self.searches += 1
        return list(self.bubbles)

    def tap_xy(self, x: int, y: int, label: str = "") -> bool:
        self.taps.append((int(x), int(y), label))
        if self.ignored_taps > 0:
            self.ignored_taps -= 1
            return True
        if not self.bubbles:
            return True
        target = min(self.bubbles, key=lambda b: (b.x - x) ** 2 + (b.y - y) ** 2)
        if target.resource in self.ignore_resources:
            return True
        # Jogo: um toque coleta todas as bolhas do mesmo recurso.
        self.bubbles = [b for b in self.bubbles if b.resource != target.resource]
        return True

    def wait(self, _s: float) -> None:
        pass

    def log(self, msg: str) -> None:
        self.logs.append(msg)

    def aborted(self) -> bool:
        return False

    def has_blocking_overlay(self, shot=None) -> bool:
        return False

    def clear_ui(self, rounds: int = 1) -> bool:
        self.clears += 1
        return False

    def go_city(self) -> bool:
        self.in_city = True
        return True

    def is_loading_screen(self, shot=None) -> bool:
        return False

    def _looks_like_modal(self, shot) -> bool:
        return False


def test_collects_one_tap_per_resource_type() -> None:
    """9 bolhas -> 4 toques (um por tipo) e tudo some; nunca toca nas que sumiram."""
    ctx = _Ctx()
    task = CityCollectTask()
    assert task.can_run(SHOT, ctx) is True  # type: ignore[arg-type]
    assert task.run(SHOT, ctx) is True  # type: ignore[arg-type]
    assert len(ctx.taps) == 4
    labels = [lab for _x, _y, lab in ctx.taps]
    assert sorted(labels) == ["bolha Comida", "bolha Madeira", "bolha Ouro", "bolha Pedra"]
    assert ctx.bubbles == []
    assert any("coleta confirmada — 9 → 0" in m for m in ctx.logs)
    assert any("um toque coleta as 3 bolha(s) de Comida" in m for m in ctx.logs)
    # Passada 1: detecta (1) e redetecta ao final (2). Só 2 detecções, não 10.
    assert ctx.searches == 2
    assert not any("retry" in lab for _x, _y, lab in ctx.taps)
    assert ctx.prepares == 0  # já estava na cidade: não roda varredura de prédios
    assert ctx.clears == 0


def test_retries_tap_when_emulator_swallows_the_first_one() -> None:
    """1º toque engolido: os outros tipos vão na passada 1; comida na passada 2."""
    ctx = _Ctx()
    ctx.ignored_taps = 1
    task = CityCollectTask()
    assert task.run(SHOT, ctx) is True  # type: ignore[arg-type]
    # 4 tipos na passada 1 (comida ignorada) + retry de comida na passada 2.
    assert len(ctx.taps) == 5
    assert sum(1 for _x, _y, lab in ctx.taps if lab == "bolha Comida retry") == 1
    assert any("ainda restam 3 bolha(s) (Comida x3)" in m for m in ctx.logs)
    assert any("coleta confirmada — 9 → 0" in m for m in ctx.logs)
    assert ctx.bubbles == []


def test_stops_when_bubble_does_not_disappear_after_retry() -> None:
    """Se nem a 2ª passada coleta, para e não confirma a coleta."""
    ctx = _Ctx()
    ctx.ignored_taps = 99  # nenhum toque registra
    task = CityCollectTask()
    assert task.run(SHOT, ctx) is False  # type: ignore[arg-type]
    # Passada 1: 4 toques; passada 2: no máximo mais 2 (MAX_TAPS=6) e para.
    assert len(ctx.taps) == 6
    assert sum(1 for _x, _y, lab in ctx.taps if "retry" in lab) == 2
    assert any("nenhuma bolha sumiu" in m for m in ctx.logs)
    assert len(ctx.bubbles) == 9


def test_partial_success_reports_the_type_that_stayed() -> None:
    """Comida não coleta (ex.: toque bloqueado); os outros 3 tipos coletam."""
    ctx = _Ctx(ignore_resources={"food"})
    task = CityCollectTask()
    assert task.run(SHOT, ctx) is True  # type: ignore[arg-type]
    # 4 tipos na passada 1 + 1 retry de comida na passada 2.
    assert len(ctx.taps) == 5
    assert [b.resource for b in ctx.bubbles] == ["food", "food", "food"]
    assert any("não confirmou: Comida" in m for m in ctx.logs)
    assert any("coleta confirmada — 9 → 3" in m for m in ctx.logs)


def test_no_bubbles_means_no_action() -> None:
    ctx = _Ctx(bubbles=[])
    task = CityCollectTask()
    assert task.run(SHOT, ctx) is False  # type: ignore[arg-type]
    assert ctx.taps == []
    assert any("nenhuma bolha de recurso visível" in m for m in ctx.logs)


def test_requires_city_hud_before_tapping() -> None:
    """Sem martelo/globo (painel/outra tela), não toca em nada."""
    ctx = _Ctx(hammer=False, toggle=False)
    task = CityCollectTask()
    assert task.run(SHOT, ctx) is False  # type: ignore[arg-type]
    assert ctx.taps == []
    assert any("HUD da cidade não confirmada" in m for m in ctx.logs)


def test_login_screen_never_runs_or_taps(monkeypatch) -> None:
    ctx = _Ctx()
    monkeypatch.setattr(city_collect, "find_login_start", lambda *a, **k: (641, 606))
    task = CityCollectTask()
    assert task.can_run(SHOT, ctx) is False  # type: ignore[arg-type]
    assert task.run(SHOT, ctx) is False  # type: ignore[arg-type]
    assert ctx.taps == []
    assert any("tela de login" in m for m in ctx.logs)


def test_goes_back_to_city_when_starting_on_map() -> None:
    """Se não está na cidade, tenta voltar (prepare_city_view) antes de coletar."""
    ctx = _Ctx(in_city=False)
    task = CityCollectTask()
    assert task.run(SHOT, ctx) is True  # type: ignore[arg-type]
    assert ctx.prepares == 1
    assert len(ctx.taps) == 4
