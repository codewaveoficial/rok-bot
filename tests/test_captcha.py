from __future__ import annotations

import numpy as np

from src.vision.captcha import VerificationDetector, looks_like_verification


class FakeMatcher:
    def __init__(self, hit: bool) -> None:
        self.hit = hit

    def find_any(self, screenshot, names):
        if not self.hit:
            return None

        class Hit:
            name = "captcha"
            score = 0.95

        return Hit()


def test_template_hit_detects_verification() -> None:
    img = np.zeros((32, 32, 3), dtype=np.uint8)
    assert VerificationDetector(FakeMatcher(True)).check(img)[0] is True


def test_no_templates_no_text_is_not_verification() -> None:
    img = np.zeros((32, 32, 3), dtype=np.uint8)
    hit, detail = VerificationDetector(FakeMatcher(False)).check(img)
    assert hit is False
    assert detail == ""


def test_detector_caches_by_frame() -> None:
    img = np.zeros((32, 32, 3), dtype=np.uint8)
    det = VerificationDetector(FakeMatcher(False))
    assert det.check(img) == det.check(img)


def test_convenience_function() -> None:
    img = np.zeros((32, 32, 3), dtype=np.uint8)
    assert looks_like_verification(img, FakeMatcher(False))[0] is False
