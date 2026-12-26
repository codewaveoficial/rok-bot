from __future__ import annotations

import numpy as np

from src.vision.screen_state import is_black_frame


def test_black_frame_is_detected() -> None:
    shot = np.zeros((720, 1280, 3), dtype=np.uint8)
    assert is_black_frame(shot) is True


def test_noise_frame_is_not_black() -> None:
    rng = np.random.default_rng(0)
    shot = rng.integers(0, 255, size=(240, 320, 3), dtype=np.uint8)
    assert is_black_frame(shot) is False


def test_game_frame_with_content_is_not_black() -> None:
    shot = np.zeros((240, 320, 3), dtype=np.uint8)
    shot[60:180, 80:240] = (30, 90, 160)
    assert is_black_frame(shot) is False
