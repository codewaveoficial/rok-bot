"""Treino: sequência campo → vazio → campo e limpeza de UI de outro campo.

Ao vivo (leidian1/leidian0): o menu radial de um campo (info / >> / treinar /
alvo) fica aberto na cidade; se sobrar aberto, o clique no campo seguinte cai
num botão dele (ex.: o "i" de informações do Estábulo quando o alvo era o
campo de arqueiros). Também há o caso de tropas prontas para coletar: o 1º
toque abre a coleta; o clique no vazio fecha; o 2º toque abre o treino.

Cobertura: validação do ponto vazio (real, grama vs prédio/botões), o
fechamento de UI (`_clear_field_ui`), a sequência (`_prime_field`) e o
encadeamento no `run`.
"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

import src.tasks.train as train_mod
import src.vision.train_ui as train_ui_mod
from src.tasks.train import TrainTask

FIX = Path(__file__).resolve().parent / "fixtures"
SHOT = np.zeros((720, 1280, 3), dtype=np.uint8)


def _load(name: str) -> np.ndarray:
    image = cv2.imread(str(FIX / name), cv2.IMREAD_COLOR)
    assert image is not None, f"fixture ausente: {name}"
    return cv2.cvtColor(image, cv2.COLOR_BGR2RGB)


def _green_city() -> np.ndarray:
    return np.full((720, 1280, 3), (100, 140, 80), dtype=np.uint8)


def test_empty_point_is_terrain_and_buildings_are_rejected() -> None:
    """Captura real da cidade: (278,256) é grama; os 4 campos são prédios."""
    shot = _load("train_city_l0.jpg")
    assert TrainTask._patch_looks_empty(shot, 278, 256) is True
    for x, y in ((855, 446), (862, 246), (721, 321), (998, 334)):
        assert TrainTask._patch_looks_empty(shot, x, y) is False, (x, y)


def test_empty_point_is_terrain_and_radial_buttons_are_rejected() -> None:
    """Frame real com menu radial aberto: vazio passa; info/upgrade/alvo não."""
    shot = _load("train_radial_l0.jpg")
    assert TrainTask._patch_looks_empty(shot, 278, 256) is True
    for x, y in ((594, 458), (720, 458), (847, 458)):
        assert TrainTask._patch_looks_empty(shot, x, y) is False, (x, y)


class _Ctx:
    def __init__(self, shot=None, instance_cfg=None, *, is_panel=False, overlay=False):
        self._shot = SHOT if shot is None else shot
        self.instance_cfg = instance_cfg or {}
        self.config = {}
        self.matcher = None
        self.last_screenshot = None
        self.is_panel = is_panel
        self.overlay = overlay
        self.taps: list[tuple[int, int, str]] = []
        self.logs: list[str] = []
        self.panel_closed = 0
        self.cleared = 0
        self.zoom_calls: list[bool | None] = []
        self.went_city = 0
        self.train_skip_fields: set[str] = set()

    def size(self, screenshot=None) -> tuple[int, int]:
        return 1280, 720

    def shot(self, refresh: bool = False):
        return self._shot

    def tap_xy(self, x: int, y: int, label: str = "", **kwargs) -> bool:
        self.taps.append((int(x), int(y), label))
        return True

    def wait(self, _s: float) -> None:
        pass

    def log(self, msg: str) -> None:
        self.logs.append(msg)

    def aborted(self) -> bool:
        return False

    def is_train_panel(self, shot) -> bool:
        return self.is_panel

    def close_train_panel(self) -> None:
        self.panel_closed += 1
        self.is_panel = False

    def has_blocking_overlay(self, shot=None) -> bool:
        return self.overlay

    def _looks_like_modal(self, shot) -> bool:
        return False

    def clear_ui(self, rounds: int = 1) -> bool:
        self.cleared += 1
        self.overlay = False
        return True

    def is_in_city(self, shot=None) -> bool:
        return True

    def prepare_city_view(self, *, zoom=None) -> bool:
        self.zoom_calls.append(zoom)
        return True

    def go_city(self) -> bool:
        self.went_city += 1
        return True


def _quiet_selection(monkeypatch) -> None:
    """Neutraliza os detectores visuais para isolar a lógica do clique."""
    monkeypatch.setattr(train_mod, "looks_like_train_panel", lambda shot: False)
    monkeypatch.setattr(train_mod, "find_radial_speedup_button", lambda *a, **k: None)
    monkeypatch.setattr(train_ui_mod, "find_floating_train_menu_button", lambda *a, **k: None)


def test_deselect_clicks_validated_empty_point(monkeypatch) -> None:
    _quiet_selection(monkeypatch)
    cfg = {
        "ui_points": {"empty_click": [0.2173, 0.3556]},
        "building_points": {"barracks": [0.6682, 0.6202]},
    }
    ctx = _Ctx(_green_city(), instance_cfg=cfg)
    TrainTask()._deselect_field(ctx)  # type: ignore[arg-type]
    assert ctx.taps == [(278, 256, "desmarcar (ponto vazio)")]


def test_train_uses_city_zoom_by_default_and_honors_module_toggle() -> None:
    """Treino liga o zoom por padrão; modules.train.use_zoom=false desliga."""
    task = TrainTask()
    ctx = _Ctx(_green_city())
    assert task._wants_zoom(ctx) is True  # type: ignore[arg-type]
    assert task._ensure_city_for_training(ctx) is True  # type: ignore[arg-type]
    assert ctx.zoom_calls == [True]

    ctx.config = {"modules": {"train": {"use_zoom": False}}}
    assert task._wants_zoom(ctx) is False  # type: ignore[arg-type]
    assert task._ensure_city_for_training(ctx) is True  # type: ignore[arg-type]
    assert ctx.zoom_calls == [True, False]


def test_deselect_never_clicks_marked_point_on_building(monkeypatch) -> None:
    """Se o 'vazio' marcado caiu em prédio/UI, não clica nele."""
    _quiet_selection(monkeypatch)
    cfg = {
        "ui_points": {"empty_click": [0.2173, 0.3556]},
        "building_points": {"barracks": [0.6682, 0.6202]},
    }
    shot = _green_city()
    shot[236:276, 258:298] = (60, 150, 230)  # prédio/botão azul no ponto marcado
    ctx = _Ctx(shot, instance_cfg=cfg)
    TrainTask()._deselect_field(ctx)  # type: ignore[arg-type]
    assert all((x, y) != (278, 256) for x, y, _lab in ctx.taps)
    assert any("caiu em prédio/UI — não clico nele" in m for m in ctx.logs)


def test_deselect_skips_when_no_safe_empty_point(monkeypatch) -> None:
    _quiet_selection(monkeypatch)
    cfg = {"ui_points": {"empty_click": [0.2173, 0.3556]}, "building_points": {}}
    ctx = _Ctx(np.full((720, 1280, 3), (60, 150, 230), dtype=np.uint8), instance_cfg=cfg)
    TrainTask()._deselect_field(ctx)  # type: ignore[arg-type]
    assert ctx.taps == []


def test_clear_field_ui_closes_panel_overlay_and_empty(monkeypatch) -> None:
    task = TrainTask()
    calls: list[str] = []
    monkeypatch.setattr(task, "_deselect_field", lambda ctx, near=None: calls.append(f"empty:{near}"))
    monkeypatch.setattr(train_mod, "looks_like_train_panel", lambda shot: False)
    ctx = _Ctx(is_panel=True, overlay=True)
    task._clear_field_ui(ctx, near=(855, 446))  # type: ignore[arg-type]
    assert ctx.panel_closed == 1
    assert ctx.cleared == 1
    assert calls == ["empty:(855, 446)"]


def test_prime_field_sequence_field_empty_field(monkeypatch) -> None:
    """Ordem: limpa → 1º toque → vazio → 2º toque → espera menu radial."""
    task = TrainTask()
    calls: list[str] = []

    monkeypatch.setattr(
        task, "_clear_field_ui", lambda ctx, near=None: calls.append(f"clear:{near}")
    )

    def fake_click(ctx, shot, building, near, label):
        calls.append(f"click:{building}:{label}")
        return (855, 446)

    monkeypatch.setattr(task, "_click_train_field", fake_click)

    def fake_wait(ctx, near, matcher):
        calls.append(f"radial:{near}")
        return SHOT

    monkeypatch.setattr(task, "_wait_for_radial_menu", fake_wait)

    ctx = _Ctx()
    near, shot = task._prime_field(ctx, "barracks", "Quartel", (855, 446), SHOT)  # type: ignore[arg-type]
    assert near == (855, 446)
    assert shot is SHOT
    assert calls == [
        "clear:(855, 446)",
        "click:barracks:Quartel (1º toque)",
        "clear:(855, 446)",
        "click:barracks:Quartel",
        "radial:(855, 446)",
    ]


def test_prime_field_stops_if_field_not_found(monkeypatch) -> None:
    task = TrainTask()
    calls: list[str] = []
    monkeypatch.setattr(task, "_clear_field_ui", lambda ctx, near=None: calls.append("clear"))
    monkeypatch.setattr(task, "_click_train_field", lambda *a, **k: None)
    monkeypatch.setattr(
        task,
        "_wait_for_radial_menu",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("não deveria esperar radial")),
    )
    ctx = _Ctx()
    near, shot = task._prime_field(ctx, "barracks", "Quartel", (855, 446), SHOT)  # type: ignore[arg-type]
    assert near is None and shot is None
    assert calls == ["clear"]


def test_run_primes_each_field_and_cleans_before_start(monkeypatch) -> None:
    """run limpa UI antes do loop e chama _prime_field para cada campo marcado."""
    task = TrainTask()
    cfg = {
        "building_points": {
            "barracks": [0.6682, 0.6202],
            "archery_range": [0.5636, 0.4465],
        }
    }
    ctx = _Ctx(SHOT, instance_cfg=cfg)
    clears: list[object] = []
    primes: list[tuple[str, str]] = []
    monkeypatch.setattr(
        task, "_clear_field_ui", lambda c, near=None: clears.append(near)
    )

    def fake_prime(c, building, label, near, city_shot):
        primes.append((building, label))
        return None, None

    monkeypatch.setattr(task, "_prime_field", fake_prime)
    assert task.run(SHOT, ctx) is False  # type: ignore[arg-type]
    assert clears == [None]  # limpeza inicial antes do loop
    assert primes == [("barracks", "Quartel"), ("archery_range", "Campo de arqueiros")]
    assert any("Treino: verificando 2 campo(s)" in m for m in ctx.logs)


def test_run_skips_fields_without_location_confirmation(monkeypatch) -> None:
    """Campo sem confirmação de localização não é clicado; os outros seguem."""
    task = TrainTask()
    cfg = {
        "building_points": {
            "barracks": [0.6682, 0.6202],
            "archery_range": [0.5636, 0.4465],
        }
    }
    ctx = _Ctx(SHOT, instance_cfg=cfg)
    ctx.train_skip_fields = {"barracks"}
    clears: list[object] = []
    primes: list[tuple[str, str]] = []
    monkeypatch.setattr(
        task, "_clear_field_ui", lambda c, near=None: clears.append(near)
    )

    def fake_prime(c, building, label, near, city_shot):
        primes.append((building, label))
        return None, None

    monkeypatch.setattr(task, "_prime_field", fake_prime)

    assert task.run(SHOT, ctx) is False  # type: ignore[arg-type]
    assert clears == [None]
    assert primes == [("archery_range", "Campo de arqueiros")]
    assert any(
        "pulando campo(s) sem confirmação de localização" in m and "Quartel" in m
        for m in ctx.logs
    )
    assert any("Quartel: sem confirmação de localização" in m for m in ctx.logs)
