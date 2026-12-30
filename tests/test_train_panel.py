"""Validação do painel de treino antes de clicar TREINAR (P1-c/e do run 29/12).

Em 20:37/20:38 o Quartel abriu um painel com T1 detectado em (772,161) e
TREINAR em (740,557), fora do padrão (630,175)/(989,590) e sem train_confirm;
os cliques no botão não confirmaram. Aqui garantimos que esse layout seja
abortado sem cliques, enquanto o painel real (fixture de 28/12) passa.
"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

import src.tasks.train as train_mod
import src.vision.train_ui as ui
from src.tasks.train import TrainTask
from src.vision.matcher import TemplateMatcher

FIX = Path(__file__).resolve().parent / "fixtures"


def _load(name: str) -> np.ndarray:
    image = cv2.imread(str(FIX / name), cv2.IMREAD_COLOR)
    assert image is not None, f"fixture ausente: {name}"
    return cv2.cvtColor(image, cv2.COLOR_BGR2RGB)


class _Ctx:
    def __init__(self, shot: np.ndarray, *, matcher=None, instance_cfg=None) -> None:
        self._shot = shot
        self.matcher = matcher
        self.instance_cfg = instance_cfg or {}
        self.logs: list[str] = []
        self.taps: list[tuple[int, int, str]] = []
        self.debug: list[str] = []

    def shot(self, refresh: bool = False):
        return self._shot

    def size(self) -> tuple[int, int]:
        return 1280, 720

    def tap_xy(self, x: int, y: int, label: str = "", **kwargs) -> bool:
        self.taps.append((int(x), int(y), label))
        return True

    def wait(self, _s: float) -> None:
        pass

    def log(self, msg: str) -> None:
        self.logs.append(msg)

    def save_debug_frame(self, shot, label: str, **kwargs):
        self.debug.append(label)
        return None


def _bad_20_37_slots() -> list[tuple[int, int]]:
    """T1 detectado em (772,161), contra o layout (630,175) do painel real."""
    return [(772, 161), (872, 161), (972, 161), (1072, 161), (1172, 161)]


def test_clean_real_panel_passes_layout_and_button_validation() -> None:
    shot = _load("train_panel_archery_ok.png")
    matcher = TemplateMatcher("pt", 0.82)

    assert ui.looks_like_train_panel(shot) is True
    assert ui.panel_primary_action(shot) == "treinar"

    ok_tiers, why_tiers = ui.validate_train_tier_layout(
        shot, matcher=matcher, cfg={}
    )
    assert ok_tiers is True, why_tiers

    multi = ui._match_template_multiscale(
        shot,
        matcher,
        ui.TRAIN_CONFIRM_TEMPLATE,
        near=None,
        search_radius=10**9,
        threshold=0.70,
        scales=(0.85, 0.95, 1.00, 1.10, 1.20),
    )
    assert multi is not None
    assert multi[2] >= ui.TRAIN_CONFIRM_MIN_SCORE
    ok_btn, why_btn = ui.validate_train_button(
        shot, (multi[0], multi[1]), template_score=multi[2]
    )
    assert ok_btn is True, why_btn

    # Mesmo sem template (OCR/botão azul), o centro detectado cai no layout.
    btn = ui.resolve_treinar_click(shot, {})
    assert btn is not None
    ok_layout, why_layout = ui.validate_train_button(shot, btn, template_score=None)
    assert ok_layout is True, why_layout


def test_validate_train_button_layout_and_template_cases() -> None:
    shot = _load("train_panel_archery_ok.png")
    assert ui.validate_train_button(shot, (740, 557), template_score=None)[0] is False
    assert ui.validate_train_button(shot, (740, 557), template_score=0.50)[0] is False
    assert ui.validate_train_button(shot, (989, 590), template_score=None)[0] is True
    assert ui.validate_train_button(shot, (984, 590), template_score=None)[0] is True
    # T2 antigo com train_confirm 0.84 (16:47): aceito pelo template forte.
    assert ui.validate_train_button(shot, (836, 590), template_score=0.84)[0] is True
    assert ui.validate_train_button(shot, (836, 590), template_score=None)[0] is False
    assert ui.validate_train_button(shot, None)[0] is False


def test_detected_tiers_outside_layout_are_rejected() -> None:
    ok, why = ui._train_tier_layout_ok(
        _bad_20_37_slots(), "detectado", width=1280, height=720
    )
    assert ok is False
    assert "T1 em (772,161)" in why
    assert "(630,175)" in why

    # Linha detectada praticamente no layout real: aceita.
    good = [(630, 173), (730, 175), (830, 175), (930, 175), (1030, 175)]
    assert ui._train_tier_layout_ok(
        good, "detectado", width=1280, height=720
    )[0] is True
    # Calibração do usuário e template são confiáveis por origem.
    assert ui._train_tier_layout_ok(
        _bad_20_37_slots(), "calibrado", width=1280, height=720
    )[0] is True
    assert ui._train_tier_layout_ok(
        _bad_20_37_slots(), "template", width=1280, height=720
    )[0] is True


def test_pick_tier_and_train_aborts_before_any_click_on_bad_tier_layout(
    monkeypatch,
) -> None:
    """20:37: T1 em (772,161) → aborta sem clicar no tier nem no TREINAR."""
    shot = _load("train_panel_archery_ok.png")
    ctx = _Ctx(shot)
    monkeypatch.setattr(
        ui,
        "resolve_tier_slots",
        lambda *a, **k: (_bad_20_37_slots(), "detectado"),
    )

    assert TrainTask()._pick_tier_and_train(ctx, "Quartel", building="barracks") is False  # type: ignore[arg-type]
    assert ctx.taps == []
    assert any("layout inesperado" in m and "T1 em (772,161)" in m for m in ctx.logs)
    assert any("abortando sem clicar" in m for m in ctx.logs)
    assert "treino_painel_layout" in ctx.debug


def test_click_treinar_rejects_button_outside_layout_without_strong_template(
    monkeypatch,
) -> None:
    """20:37: TREINAR em (740,557), sem train_confirm → não clica."""
    shot = _load("train_panel_archery_ok.png")
    ctx = _Ctx(shot)
    monkeypatch.setattr(train_mod, "looks_like_train_panel", lambda s: True)
    monkeypatch.setattr(train_mod, "resolve_treinar_click", lambda *a, **k: (740, 557))

    assert TrainTask()._click_treinar(ctx, shot, "Quartel", tier=1) is False  # type: ignore[arg-type]
    assert ctx.taps == []
    assert any(
        "TREINAR em (740,557) fora do layout esperado (989,590)" in m
        and "não clico no TREINAR" in m
        for m in ctx.logs
    )
    assert "treino_painel_layout" in ctx.debug


def test_pick_tier_and_train_does_not_click_bad_train_button(monkeypatch) -> None:
    """Layout dos tiers ok, mas botão fora do padrão: só o T1 é tocado."""
    shot = _load("train_panel_archery_ok.png")
    ctx = _Ctx(shot)
    monkeypatch.setattr(train_mod, "resolve_treinar_click", lambda *a, **k: (740, 557))

    assert TrainTask()._pick_tier_and_train(ctx, "Quartel", building="barracks") is False  # type: ignore[arg-type]
    assert ctx.taps == [(630, 175, "tier T1")]
    assert any("fora do layout esperado (989,590)" in m for m in ctx.logs)
    assert any("TREINAR não disponível após selecionar T1" in m for m in ctx.logs)
    assert "treino_painel_layout" in ctx.debug


def test_click_treinar_with_real_panel_uses_template_and_clicks(monkeypatch) -> None:
    """Painel real: train_confirm 0.96 em (989,590); clica e confirma a saída."""
    shot = _load("train_panel_archery_ok.png")
    matcher = TemplateMatcher("pt", 0.82)
    ctx = _Ctx(shot, matcher=matcher)
    state = {"open": True}

    def fake_tap(x: int, y: int, label: str = "", **kwargs) -> bool:
        ctx.taps.append((int(x), int(y), label))
        if label.startswith("TREINAR"):
            state["open"] = False  # painel fechou após o toque
        return True

    ctx.tap_xy = fake_tap  # type: ignore[method-assign]
    monkeypatch.setattr(train_mod, "looks_like_train_panel", lambda s: state["open"])

    assert TrainTask()._click_treinar(ctx, shot, "Quartel", tier=1) is True  # type: ignore[arg-type]
    assert ctx.taps == [(989, 590, "TREINAR")]
    assert any("train_confirm tpl" in m for m in ctx.logs)
    assert any("botão TREINAR validado (train_confirm" in m for m in ctx.logs)
