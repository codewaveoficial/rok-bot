from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest

from src.vision.matcher import TemplateMatcher


def test_find_locates_synthetic_template(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Arrange: fundo escuro + quadrado claro em (100, 80)
    rng = np.random.default_rng(0)
    template = rng.integers(0, 255, size=(48, 64, 3), dtype=np.uint8)
    shot = np.zeros((240, 320, 3), dtype=np.uint8)
    shot[80:128, 100:164] = template

    assets = tmp_path / "assets" / "pt"
    assets.mkdir(parents=True)
    cv2.imwrite(str(assets / "square.png"), cv2.cvtColor(template, cv2.COLOR_RGB2BGR))

    monkeypatch.setattr("src.vision.matcher.ASSETS", tmp_path / "assets")
    matcher = TemplateMatcher("pt", 0.9)
    match = matcher.find(shot, "square")
    assert match is not None
    assert match.score > 0.95
    assert abs(match.center[0] - 132) <= 2
    assert abs(match.center[1] - 104) <= 2


def test_find_returns_none_when_absent(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assets = tmp_path / "assets" / "pt"
    assets.mkdir(parents=True)
    rng = np.random.default_rng(1)
    template = rng.integers(0, 255, size=(48, 64, 3), dtype=np.uint8)
    cv2.imwrite(str(assets / "square.png"), cv2.cvtColor(template, cv2.COLOR_RGB2BGR))
    monkeypatch.setattr("src.vision.matcher.ASSETS", tmp_path / "assets")

    shot = np.zeros((240, 320, 3), dtype=np.uint8)
    matcher = TemplateMatcher("pt", 0.99)
    assert matcher.find(shot, "square") is None
