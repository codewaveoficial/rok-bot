from __future__ import annotations

import numpy as np
import pytest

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


def test_ocr_fallback_detects_verification(monkeypatch) -> None:
    """Sem templates, o OCR de palavras fortes ainda detecta o desafio."""
    import src.vision.captcha as captcha_mod

    monkeypatch.setattr(
        captcha_mod,
        "find_text",
        lambda *a, **k: ("verificação", (100, 100, 300, 140), 0.9),
    )
    hit, detail = VerificationDetector(FakeMatcher(False)).check(
        np.zeros((720, 1280, 3), dtype=np.uint8)
    )
    assert hit is True
    assert "ocr" in detail


def test_captcha_task_saves_frame_and_pauses() -> None:
    """Ao detectar, salva o frame real (para extrair template) e pausa."""
    from src.tasks.popups import CaptchaError, CaptchaWatchTask

    class _Ctx:
        def __init__(self) -> None:
            self.saved: list[tuple[str, object]] = []
            self.logs: list[str] = []

        def is_verification(self, shot):
            return True, "ocr 'verificação'"

        def log(self, msg: str) -> None:
            self.logs.append(msg)

        def save_debug_frame(self, shot, label: str):
            self.saved.append((label, shot))
            return "logs/verificacao_teste.png"

    ctx = _Ctx()
    img = np.zeros((720, 1280, 3), dtype=np.uint8)
    with pytest.raises(CaptchaError):
        CaptchaWatchTask().run(img, ctx)
    assert ctx.saved and ctx.saved[0][0] == "verificacao"
    assert any("Verificacao detectada" in m for m in ctx.logs)
