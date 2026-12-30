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


def _zoom_ctx(frames: list[np.ndarray], ref: dict | None) -> tuple[TaskContext, dict, list[str]]:
    state = {"frame": frames[0], "zooms": 0, "resets": 0, "auto": 0}
    logs: list[str] = []

    class _Dev:
        def zoom_out(self, *, steps: int, wheel_delta: int) -> str:
            idx = min(state["zooms"], len(frames) - 1)
            state["frame"] = frames[idx]
            state["zooms"] += 1
            return f"zoom simulado x{steps} delta={wheel_delta} ({idx + 1})"

    instance_cfg: dict = {"building_points": dict(POINTS)}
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
    monkeypatch.setattr(
        cz,
        "relocate_train_fields",
        lambda *a, **k: cz.FieldRelocation(ok=False, total=4),
    )

    assert ctx._apply_city_zoom() is True

    assert state["resets"] == 1
    assert state["zooms"] == 2
    assert ctx._zoom_applied is True
    assert state["auto"] == 1
    assert any("Zoom NÃO confere" in line for line in logs)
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


def test_zoom_relocates_fields_for_second_character_without_reset() -> None:
    """F2 herda os pontos do F1: a imagem reencontra os campos e treina."""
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

    assert state["resets"] == 0  # não precisou resetar: os campos estavam lá
    assert state["zooms"] == 1
    assert state["auto"] == 1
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
