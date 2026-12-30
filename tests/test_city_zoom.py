"""Conferência do zoom da cidade contra a captura de calibração do Treino.

Regressão do teste do usuário (29/12): o Ctrl+wheel às vezes não deixa a
cidade na mesma altura em que os campos foram marcados. A conferência compara
recortes dos 4 campos com a referência salva ao marcar; se não alinhar, o bot
abre o mapa, volta à cidade e reaplica o zoom.
"""
from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from src.tasks.base import TaskContext
from src.vision import city_zoom as cz

FIX = Path(__file__).parent / "fixtures"

# Pontos reais da conta nova (calibrados pelo usuário em 29/12).
POINTS = {
    "barracks": [0.5545, 0.2081],
    "archery_range": [0.617, 0.2808],
    "stable": [0.6989, 0.3556],
    "siege_workshop": [0.758, 0.4343],
}
POINTS_PX = {
    name: (int(round(point[0] * 1280)), int(round(point[1] * 720)))
    for name, point in POINTS.items()
}


def _load(name: str) -> np.ndarray:
    image = cv2.imread(str(FIX / name), cv2.IMREAD_COLOR)
    assert image is not None, name
    return cv2.cvtColor(image, cv2.COLOR_BGR2RGB)


def _ref() -> dict:
    return cz.build_train_zoom_ref(
        _load("city_zoom_ref_l0.png"), POINTS, steps=1, wheel_delta=-120
    )


def _other_zoom(shot: np.ndarray, scale: float) -> np.ndarray:
    h, w = shot.shape[:2]
    matrix = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), 0.0, scale)
    return cv2.warpAffine(shot, matrix, (w, h), borderMode=cv2.BORDER_REFLECT)


def test_zoom_reference_matches_calibrated_view_and_training_overlay() -> None:
    ref = _ref()
    assert set(ref["patches"]) == set(POINTS)
    assert ref["steps"] == 1 and ref["wheel_delta"] == -120
    # Compacto o bastante para ficar no config (não é uma imagem inteira).
    assert len(json.dumps(ref)) < 4096

    same = cz.verify_train_zoom(_load("city_zoom_ref_l0.png"), POINTS, ref)
    assert same.ok is True
    assert same.matched == 4 and same.total == 4 and same.need == 2
    assert min(same.scores.values()) >= 0.99

    # Captura real do treino com o menu radial do Quartel aberto: os outros
    # campos continuam alinhados e o Quartel ainda pontua acima do limiar.
    training = cz.verify_train_zoom(_load("city_zoom_menu_l0.png"), POINTS, ref)
    assert training.ok is True
    assert training.matched >= 3
    assert training.scores["stable"] >= 0.9
    assert training.scores["siege_workshop"] >= 0.9


def test_zoom_reference_rejects_other_camera_height_and_pan() -> None:
    ref = _ref()
    shot = _load("city_zoom_ref_l0.png")
    for scale in (0.8, 1.2):
        check = cz.verify_train_zoom(_other_zoom(shot, scale), POINTS, ref)
        assert check.ok is False, scale
        assert check.matched < check.need
        assert check.total == 4

    shifted = np.roll(shot, 70, axis=1)
    shifted = np.roll(shifted, 40, axis=0)
    assert cz.verify_train_zoom(shifted, POINTS, ref).ok is False


def test_zoom_reference_is_tied_to_zoom_settings() -> None:
    ref = _ref()
    assert cz.ref_matches_settings(ref, steps=1, wheel_delta=-120) is True
    assert cz.ref_matches_settings(ref, steps=2, wheel_delta=-120) is False
    assert cz.ref_matches_settings(ref, steps=1, wheel_delta=-240) is False
    assert cz.ref_matches_settings(None, steps=1, wheel_delta=-120) is False
    assert cz.ref_matches_settings({"patches": {}}, steps=1, wheel_delta=-120) is False


def test_zoom_reference_patch_update_and_removal() -> None:
    ref = _ref()
    menu = _load("city_zoom_menu_l0.png")
    updated = cz.update_train_zoom_ref_patch(
        ref, menu, "barracks", POINTS["barracks"], steps=1, wheel_delta=-120
    )
    assert updated is not None
    # O descritor do Quartel passa a ser o da captura com o menu aberto.
    a = cz.verify_train_zoom(menu, POINTS, ref)
    b = cz.verify_train_zoom(menu, POINTS, updated)
    assert b.scores["barracks"] >= a.scores["barracks"]

    changed = {**ref, "patches": dict(ref["patches"])}
    changed["patches"].pop("barracks")
    removed = cz.remove_train_zoom_ref_patch(updated, "barracks")
    assert "barracks" not in removed["patches"]
    # Campo removido do ref deixa de contar na conferência (3 restantes).
    check = cz.verify_train_zoom(menu, POINTS, removed)
    assert check.total == 3 and check.ok is True


def test_zoom_reference_without_points_cannot_confirm() -> None:
    ref = _ref()
    assert cz.verify_train_zoom(_load("city_zoom_ref_l0.png"), {}, ref).ok is False
    assert cz.verify_train_zoom(_load("city_zoom_ref_l0.png"), POINTS, None).ok is False


def test_relocate_train_fields_finds_f2_positions_in_city() -> None:
    """O F2 tem os mesmos campos, mas ~10–25 px deslocados do F1."""
    ref = _ref()
    f2 = _load("city_zoom_f2_l0.png")
    relocated = cz.relocate_train_fields(f2, POINTS, ref)

    assert relocated.ok is True
    assert relocated.source == "local"
    assert relocated.total == 4
    assert set(relocated.pixels) == set(cz.TRAIN_FIELDS)
    assert all(score >= cz.RELOCATE_MIN_SCORE for score in relocated.scores.values())
    assert relocated.mean_score >= cz.RELOCATE_MIN_MEAN_SCORE
    assert relocated.partial_ok is True
    assert relocated.reason == ""
    # Limiar calibrado: o pior campo real do F2 (Cerco) fica em 0.630 e a
    # média em 0.727 — acima de 0.60/0.70, sem aceitar o Quartel ~0.50 do run.
    assert min(relocated.scores.values()) >= 0.60
    assert relocated.mean_score >= 0.70
    # Posições reais do F2 (achadas pela imagem, não herdadas do F1).
    expected = {
        "barracks": (705, 126),
        "archery_range": (790, 181),
        "stable": (902, 239),
        "siege_workshop": (982, 301),
    }
    for name, (ex, ey) in expected.items():
        px, py = relocated.pixels[name]
        assert abs(px - ex) <= 6, (name, px, ex)
        assert abs(py - ey) <= 6, (name, py, ey)
        assert relocated.deltas[name][1] < 0  # o layout do F2 está mais acima

    # A mesma referência confirma o zoom nos pontos novos.
    check = cz.verify_train_zoom(f2, {**POINTS, **relocated.points}, ref)
    assert check.ok is True
    assert check.matched == 4


def test_relocate_train_fields_global_fallback_when_points_are_far() -> None:
    """Se o ponto configurado estiver longe, procura na cidade inteira."""
    ref = _ref()
    f2 = _load("city_zoom_f2_l0.png")
    far = {
        name: [max(0.05, min(0.95, p[0] - 0.30)), min(0.90, p[1] + 0.20)]
        for name, p in POINTS.items()
    }
    relocated = cz.relocate_train_fields(f2, far, ref)

    assert relocated.ok is True
    assert relocated.source == "global"
    # Continua achando os campos reais do F2, apesar dos pontos falsos.
    assert abs(relocated.pixels["barracks"][0] - 705) <= 6
    assert abs(relocated.pixels["barracks"][1] - 126) <= 6
    assert abs(relocated.pixels["siege_workshop"][0] - 982) <= 6


def test_relocate_train_fields_rejects_non_city_screen() -> None:
    ref = _ref()
    unrelated = _load("character_list_f1_f2_l0.png")
    relocated = cz.relocate_train_fields(unrelated, POINTS, ref)
    assert relocated.ok is False
    assert len(relocated.pixels) < 4


def test_playable_area_excludes_hud_and_contains_real_fields() -> None:
    # 0.16h = 115px: acima disso é HUD/topo; o "Quartel" de 20:50 estava em
    # y=74 (0.10h). Os campos reais do F2 (y>=126) e do F1 (y>=150) cabem.
    x0, y0, x1, y1 = cz.playable_pixel_bounds(1280, 720)
    assert (x0, y0, x1, y1) == (154, 115, 1126, 590)
    assert y0 == int(round(720 * 0.16))
    assert not cz._in_playable_area(577, 74, 1280, 720)
    for x, y in ((705, 126), (790, 181), (902, 239), (982, 301), (710, 150)):
        assert cz._in_playable_area(x, y, 1280, 720), (x, y)


def test_relocation_ignores_hud_copy_of_barracks() -> None:
    """Cópia perfeita do Quartel na HUD (score ~1.0) não pode virar o campo."""
    ref = _ref()
    shot = _load("city_zoom_f2_l0.png").copy()
    ref_shot = _load("city_zoom_ref_l0.png")
    hw, hh = cz.PATCH_HALF_W, cz.PATCH_HALF_H
    # Copia o recorte do Quartel da referência (centro 710,150) para (577,74),
    # exatamente o falso positivo aceito às 20:50.
    shot[74 - hh : 74 + hh, 577 - hw : 577 + hw] = ref_shot[
        150 - hh : 150 + hh, 710 - hw : 710 + hw
    ]
    relocated = cz.relocate_train_fields(shot, POINTS, ref)

    assert relocated.ok is True
    assert relocated.pixels["barracks"] != (577, 74)
    assert abs(relocated.pixels["barracks"][0] - 705) <= 6
    assert abs(relocated.pixels["barracks"][1] - 126) <= 6
    assert "Quartel (705,126" in relocated.summary()
    x0, y0, x1, y1 = cz.playable_pixel_bounds(1280, 720)
    for name, (px, py) in relocated.pixels.items():
        assert x0 <= px <= x1 and y0 <= py <= y1, (name, px, py)


# Scores reais do run de 29/12 (revisao_20261229.md / console_ate_2206.log):
# (score, px, py) por campo. 20:50 teve o Quartel em (577,74), na HUD.
_RUN_SCORE_CASES = [
    (
        "20:37",
        {
            "barracks": (0.53, 698, 167),
            "archery_range": (0.70, 918, 182),
            "stable": (0.96, 1025, 235),
            "siege_workshop": (0.99, 1101, 291),
        },
        False,
        True,
    ),
    (
        "20:50",
        {
            "barracks": (0.50, 577, 74),
            "archery_range": (0.59, 757, 303),
            "stable": (0.73, 915, 247),
            "siege_workshop": (0.65, 994, 308),
        },
        False,
        False,
    ),
    (
        "21:27",
        {
            "barracks": (0.50, 762, 290),
            "archery_range": (0.63, 802, 189),
            "stable": (0.90, 915, 247),
            "siege_workshop": (0.82, 994, 308),
        },
        False,
        True,
    ),
    (
        "21:43",
        {
            "barracks": (0.49, 738, 290),
            "archery_range": (0.59, 787, 183),
            "stable": (0.91, 902, 239),
            "siege_workshop": (0.84, 982, 300),
        },
        False,
        True,
    ),
    (
        "19:25 (após reset+reaplicar)",
        {
            "barracks": (0.77, 704, 129),
            "archery_range": (0.93, 788, 184),
            "stable": (0.66, 899, 241),
            "siege_workshop": (0.68, 978, 302),
        },
        True,
        True,
    ),
]


@pytest.mark.parametrize(
    "label, scores, expected_ok, expected_partial",
    _RUN_SCORE_CASES,
    ids=[case[0] for case in _RUN_SCORE_CASES],
)
def test_relocation_confidence_calibrated_with_run_scores(
    monkeypatch, label: str, scores: dict, expected_ok: bool, expected_partial: bool
) -> None:
    """Aceita 19:25 (mín 0.66/média 0.76) e rejeita Quartel 0.49–0.53 do run."""
    ref = _ref()
    f2 = _load("city_zoom_f2_l0.png")
    peaks = {POINTS_PX[name]: value for name, value in scores.items()}

    def fake_peak(gray, ref_desc, cx, cy, *, radius, bounds, step=4):
        return peaks.get((cx, cy), (-2.0, cx, cy))

    monkeypatch.setattr(cz, "_best_relocation_peak", fake_peak)
    relocated = cz.relocate_train_fields(f2, POINTS, ref)

    assert set(relocated.scores) == set(cz.TRAIN_FIELDS)
    assert relocated.ok is expected_ok, (label, relocated.reason)
    assert relocated.partial_ok is expected_partial, (label, relocated.reason)
    if expected_ok:
        assert set(relocated.pixels) == set(cz.TRAIN_FIELDS)
        assert min(relocated.scores.values()) >= 0.60
        assert relocated.mean_score == pytest.approx(0.76, abs=0.005)
    else:
        # O Quartel ~0.50 nunca é aceito como ponto de treino.
        assert "barracks" not in relocated.pixels, label
        assert "Quartel" in relocated.reason, (label, relocated.reason)
        assert relocated.scores["barracks"] in (0.49, 0.50, 0.53)
        assert relocated.mean_score >= 0.0
    if label == "20:50":
        # além da confiança, o ponto do Quartel está fora da área jogável
        assert "fora da área jogável" in relocated.reason
        assert "Quartel (577,74)" in relocated.reason
        assert relocated.partial_ok is False  # 2 campos, média 0.69 < 0.70


def test_relocation_rejects_low_mean_and_colliding_positions(monkeypatch) -> None:
    ref = _ref()
    f2 = _load("city_zoom_f2_l0.png")

    def fake_factory(peaks):
        def fake_peak(gray, ref_desc, cx, cy, *, radius, bounds, step=4):
            return peaks.get((cx, cy), (-2.0, cx, cy))

        return fake_peak

    # Todos os campos >= 0.60, mas média 0.62 < 0.70: não aceita como conjunto.
    f2_px = {
        "barracks": (705, 126),
        "archery_range": (790, 181),
        "stable": (902, 239),
        "siege_workshop": (982, 301),
    }
    low_mean = {
        POINTS_PX[name]: (0.62, x, y) for name, (x, y) in f2_px.items()
    }
    monkeypatch.setattr(cz, "_best_relocation_peak", fake_factory(low_mean))
    relocated = cz.relocate_train_fields(f2, POINTS, ref)
    assert relocated.ok is False
    assert relocated.partial_ok is False
    assert len(relocated.scores) == 4
    assert "média 0.62 < 0.70" in relocated.reason

    # Dois campos no mesmo pixel (Estábulo/Cerco a ~7 px): ambos são ambíguos
    # e ficam de fora; os outros dois ainda podem ser usados com confiança.
    colliding = {
        POINTS_PX["barracks"]: (0.90, 705, 126),
        POINTS_PX["archery_range"]: (0.90, 790, 181),
        POINTS_PX["stable"]: (0.90, 900, 250),
        POINTS_PX["siege_workshop"]: (0.90, 905, 255),
    }
    monkeypatch.setattr(cz, "_best_relocation_peak", fake_factory(colliding))
    relocated = cz.relocate_train_fields(f2, POINTS, ref)
    assert relocated.ok is False
    assert set(relocated.pixels) == {"barracks", "archery_range"}
    assert "posições coincidentes" in relocated.reason
    assert relocated.partial_ok is True


def _zoom_ctx(
    frames: list[np.ndarray],
    ref: dict | None,
    *,
    character: dict | None = None,
    points: dict | None = None,
) -> tuple[TaskContext, dict, list[str]]:
    state = {"frame": frames[0], "zooms": 0, "resets": 0, "auto": 0, "debug": []}
    logs: list[str] = []

    class _Dev:
        def zoom_out(self, *, steps: int, wheel_delta: int) -> str:
            idx = min(state["zooms"], len(frames) - 1)
            state["frame"] = frames[idx]
            state["zooms"] += 1
            return f"zoom simulado x{steps} delta={wheel_delta} ({idx + 1})"

    instance_cfg: dict = {"building_points": dict(points or POINTS)}
    if character is not None:
        instance_cfg["character"] = character
        instance_cfg["character_label"] = character.get("label", "FD F2")
        instance_cfg["building_points"] = dict(
            character.get("building_points") or points or POINTS
        )
    if ref is not None:
        instance_cfg["train_zoom_ref"] = ref
    ctx = TaskContext(
        device=_Dev(),  # type: ignore[arg-type]
        matcher=None,  # type: ignore[arg-type]
        config={
            "city_zoom_out": True,
            "city_zoom_out_steps": 1,
            "city_zoom_wheel_delta": -120,
        },
        instance_cfg=instance_cfg,
        log=logs.append,
    )
    ctx.shot = lambda refresh=True: state["frame"]  # type: ignore[method-assign]
    ctx.is_in_city = lambda *_a, **_k: True  # type: ignore[method-assign]
    ctx.is_exit_dialog = lambda *_a, **_k: False  # type: ignore[method-assign]
    ctx.is_on_map = lambda *_a, **_k: False  # type: ignore[method-assign]
    ctx.auto_scan_buildings = lambda overwrite=False: state.__setitem__(  # type: ignore[method-assign]
        "auto", state["auto"] + 1
    )
    ctx.save_debug_frame = (  # type: ignore[method-assign]
        lambda shot, label, **_k: state["debug"].append(label) or f"debug/{label}.png"
    )

    def _reset() -> bool:
        state["resets"] += 1
        return True

    ctx._reset_city_to_default = _reset  # type: ignore[method-assign]
    return ctx, state, logs


def test_zoom_bad_view_resets_via_map_city_and_reapplies(monkeypatch) -> None:
    ref = _ref()
    correct = _load("city_zoom_ref_l0.png")
    wrong = _other_zoom(correct, 1.2)
    # 1º Ctrl+wheel deixa a cidade errada; após mapa→cidade, o 2º acerta.
    ctx, state, logs = _zoom_ctx([wrong, correct], ref)
    relocate_calls: list[int] = []
    monkeypatch.setattr(
        cz,
        "relocate_train_fields",
        lambda *a, **k: relocate_calls.append(state["resets"])
        or cz.FieldRelocation(ok=False, total=4),
    )

    assert ctx._apply_city_zoom() is True

    assert state["resets"] == 1
    assert state["zooms"] == 2
    # O reset + reaplicar veio ANTES de qualquer tentativa de localizar.
    assert relocate_calls == []
    assert ctx._zoom_applied is True
    assert state["auto"] == 1
    assert ctx.train_skip_fields == set()
    assert "treino_zoom_falhou" in state["debug"]
    assert any("Zoom NÃO confere" in line for line in logs)
    assert any("resetar a câmera" in line and "antes de tentar localizar" in line for line in logs)
    assert any("abrindo o mapa" in line and "reaplicando" in line for line in logs)
    assert any("Zoom conferido: 4/4" in line for line in logs)


def test_zoom_never_confirms_and_does_not_continue_wrong(monkeypatch) -> None:
    ref = _ref()
    wrong = _other_zoom(_load("city_zoom_ref_l0.png"), 1.2)
    ctx, state, logs = _zoom_ctx([wrong, wrong, wrong], ref)
    monkeypatch.setattr(
        cz,
        "relocate_train_fields",
        lambda *a, **k: cz.FieldRelocation(ok=False, total=4),
    )

    assert ctx._apply_city_zoom() is False

    assert state["resets"] == 2  # tentativas 2 e 3
    assert state["zooms"] == 3
    assert ctx._zoom_applied is False
    assert state["auto"] == 0
    assert any("não confirmado após 3 tentativas" in line for line in logs)
    assert any("não sigo com a vista errada" in line for line in logs)


def test_zoom_relocates_fields_for_second_character_after_reset() -> None:
    """F2 herda os pontos do F1: reset+reaplicar primeiro, depois localiza."""
    ref = _ref()
    f2 = _load("city_zoom_f2_l0.png")
    ctx, state, logs = _zoom_ctx([f2], ref)
    character = {
        "id": "auto_f2",
        "label": "FD F2",
        "building_points": dict(POINTS),
    }
    ctx.instance_cfg["character"] = character
    ctx.instance_cfg["character_label"] = "FD F2"

    assert ctx._apply_city_zoom() is True

    # A conferência inicial falha nos pontos do F1; o reset+reaplicar vem
    # antes de localizar (política do run de 29/12).
    assert state["resets"] == 1
    assert state["zooms"] == 2
    assert state["auto"] == 1
    assert "treino_zoom_falhou" in state["debug"]
    assert ctx.train_skip_fields == set()
    assert "train_unconfirmed_fields" not in character
    assert any("Zoom NÃO confere" in line for line in logs)
    assert any("Campos localizados pela imagem (4/4" in line for line in logs)
    assert any("Pontos de treino atualizados para FD F2" in line for line in logs)
    assert any("Zoom conferido após localizar os campos" in line for line in logs)
    # O personagem ativo (F2) fica com os pontos novos; a cópia efetiva também.
    for points in (ctx.instance_cfg["building_points"], character["building_points"]):
        assert abs(points["barracks"][0] * 1280 - 705) <= 6
        assert abs(points["barracks"][1] * 720 - 126) <= 6
        assert abs(points["siege_workshop"][0] * 1280 - 982) <= 6
        assert abs(points["siege_workshop"][1] * 720 - 301) <= 6


def test_zoom_without_reference_resets_camera_before_applying() -> None:
    correct = _load("city_zoom_ref_l0.png")
    ctx, state, logs = _zoom_ctx([correct], None)

    assert ctx._apply_city_zoom() is True

    assert state["resets"] == 1
    assert state["zooms"] == 1
    assert ctx._zoom_applied is True
    assert any("Sem referência de zoom do Treino" in line for line in logs)
    assert any("sem referência para conferir" in line for line in logs)


def test_calibration_capture_resets_before_zoom_and_does_not_verify() -> None:
    correct = _load("city_zoom_ref_l0.png")
    ctx, state, _logs = _zoom_ctx([correct], _ref())
    calls: list[str] = []
    ctx._close_unknown_overlay = lambda: False  # type: ignore[method-assign]
    ctx.is_loading_screen = lambda *_a, **_k: False  # type: ignore[method-assign]
    ctx.has_blocking_overlay = lambda *_a, **_k: False  # type: ignore[method-assign]

    def _reset() -> bool:
        calls.append("reset")
        return True

    def _apply(**kwargs) -> bool:
        calls.append(f"zoom:{kwargs.get('fresh')}:{kwargs.get('verify')}")
        return True

    ctx._reset_city_to_default = _reset  # type: ignore[method-assign]
    ctx._apply_city_zoom = _apply  # type: ignore[method-assign]

    assert ctx.prepare_city_view_for_marking(zoom=True) is True
    assert calls == ["reset", "zoom:True:False"]


def test_reset_city_to_default_requires_actual_map_roundtrip() -> None:
    shot = _load("city_zoom_ref_l0.png")
    ctx, _state, logs = _zoom_ctx([shot], None)
    # Remove o stub de _zoom_ctx para exercitar o método real da base.
    del ctx._reset_city_to_default  # type: ignore[attr-defined]
    events: list[str] = []
    ctx.shot = lambda refresh=True: shot  # type: ignore[method-assign]
    ctx.go_map = lambda: events.append("map") or True  # type: ignore[method-assign]
    ctx.go_city = lambda: events.append("city") or True  # type: ignore[method-assign]
    ctx.is_in_city = lambda *_a, **_k: True  # type: ignore[method-assign]

    assert ctx._reset_city_to_default() is True
    assert events == ["map", "city"]
    assert any("Resetando câmera" in line for line in logs)


def test_zoom_low_confidence_relocation_does_not_commit_or_train(
    monkeypatch,
) -> None:
    """20:50: 2 campos aceitos com média 0.69 não bastam; nada é atualizado."""
    ref = _ref()
    wrong = _other_zoom(_load("city_zoom_ref_l0.png"), 1.2)
    character = {"id": "auto_f1", "label": "FD F1", "building_points": dict(POINTS)}
    ctx, state, logs = _zoom_ctx([wrong, wrong, wrong], ref, character=character)
    fake = cz.FieldRelocation(
        ok=False,
        points={"stable": [0.7148, 0.3431], "siege_workshop": [0.7766, 0.4278]},
        pixels={"stable": (915, 247), "siege_workshop": (994, 308)},
        scores={
            "barracks": 0.50,
            "archery_range": 0.59,
            "stable": 0.73,
            "siege_workshop": 0.65,
        },
        deltas={"stable": (20, -9), "siege_workshop": (24, -5)},
        total=4,
        source="local",
        reason=(
            "confiança baixa (< 0.60): Quartel 0.50, Campo de arqueiros 0.59; "
            "fora da área jogável: Quartel (577,74)"
        ),
        mean_score=0.69,
    )
    calls: list[int] = []

    def fake_relocate(*args, **kwargs):
        calls.append(state["resets"])
        return fake

    monkeypatch.setattr(cz, "relocate_train_fields", fake_relocate)

    assert ctx._apply_city_zoom() is False

    # Tentativa 1 não localiza (só reseta); tenta localizar nas 2 e 3, já
    # depois do reset (resets == 1 e 2).
    assert calls == [1, 2]
    assert state["resets"] == 2
    assert state["zooms"] == 3
    assert state["auto"] == 0
    assert ctx.train_skip_fields == set()
    assert "train_unconfirmed_fields" not in character
    assert character["building_points"] == POINTS
    assert "treino_zoom_falhou" in state["debug"]
    assert "treino_localizacao_falhou" in state["debug"]
    assert "treino_campos_falhou" in state["debug"]
    assert any("Não localizei campos de treino confiáveis" in line for line in logs)
    assert any("não sigo com a vista errada" in line for line in logs)


def test_zoom_partial_relocation_skips_only_unconfirmed_field_and_rechecks(
    monkeypatch,
) -> None:
    """20:37: 3 campos confiáveis treinam; Quartel incerto é pulado, não chutado.

    No ciclo seguinte a pendência força reset+localização (mesmo que 3/4 já
    passassem na conferência padrão), em vez de clicar no ponto antigo.
    """
    ref = _ref()
    f2 = _load("city_zoom_f2_l0.png")
    real_relocate = cz.relocate_train_fields
    real = real_relocate(f2, POINTS, ref)
    assert real.ok is True
    accepted_names = ("archery_range", "stable", "siege_workshop")
    partial = cz.FieldRelocation(
        ok=False,
        points={name: real.points[name] for name in accepted_names},
        pixels={name: real.pixels[name] for name in accepted_names},
        scores=dict(real.scores),
        deltas={name: real.deltas[name] for name in accepted_names},
        total=4,
        source="local",
        reason="confiança baixa (< 0.60): Quartel 0.53",
        mean_score=sum(real.scores[name] for name in accepted_names)
        / len(accepted_names),
    )
    character = {"id": "auto_f2", "label": "FD F2", "building_points": dict(POINTS)}
    ctx, state, logs = _zoom_ctx([f2], ref, character=character)
    relocate_calls: list[int] = []

    def fake_relocate(*args, **kwargs):
        relocate_calls.append(state["resets"])
        return partial

    monkeypatch.setattr(cz, "relocate_train_fields", fake_relocate)

    assert ctx._apply_city_zoom() is True

    assert relocate_calls == [1]  # só depois de resetar e reaplicar
    assert state["resets"] == 1
    assert state["zooms"] == 2
    assert ctx.train_skip_fields == {"barracks"}
    assert character["train_unconfirmed_fields"] == ["barracks"]
    # O Quartel incerto mantém o ponto antigo, mas o Treino vai pular o campo.
    assert character["building_points"]["barracks"] == POINTS["barracks"]
    for name in accepted_names:
        assert abs(character["building_points"][name][0] * 1280 - real.pixels[name][0]) <= 6
        assert abs(character["building_points"][name][1] * 720 - real.pixels[name][1]) <= 6
    assert any("Campos localizados pela imagem (3/4 com confiança" in line for line in logs)
    assert any("pulando campo(s) sem confirmação: Quartel" in line for line in logs)
    assert any("Zoom conferido nos campos localizados: 3/4" in line for line in logs)
    assert "treino_campos_falhou" not in state["debug"]

    # Ciclo seguinte, mesmo personagem: os 3 pontos do F2 já estão certos e a
    # conferência padrão (2/4) passaria, mas o Quartel está pendente. O bot
    # reseta, reaplica e localiza de novo; o F2 real confirma os 4 e limpa a
    # pendência.
    monkeypatch.setattr(cz, "relocate_train_fields", real_relocate)
    ctx2, state2, logs2 = _zoom_ctx(
        [f2], ref, character=character, points=character["building_points"]
    )
    assert ctx2._apply_city_zoom() is True
    assert state2["resets"] == 1  # reset forçado pela pendência
    assert state2["zooms"] == 2
    assert ctx2.train_skip_fields == set()
    assert "train_unconfirmed_fields" not in character
    assert abs(character["building_points"]["barracks"][0] * 1280 - 705) <= 6
    assert abs(character["building_points"]["barracks"][1] * 720 - 126) <= 6
    assert any("pendente(s) de confirmação" in line for line in logs2)
    assert any("Zoom conferido após localizar os campos: 4/4" in line for line in logs2)
    assert "treino_zoom_pendente" in state2["debug"]
