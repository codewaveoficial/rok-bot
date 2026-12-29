from __future__ import annotations

import numpy as np

from src.vision.close_button import (
    find_close_button,
    find_close_buttons,
    looks_like_promo_panel,
)


def _draw_x(img: np.ndarray, x: int, y: int, color: tuple[int, int, int], half: int = 12) -> None:
    for i in range(-half, half + 1):
        img[y + i, x + i] = color
        img[y + i, x + i + 1] = color
        img[y + i, x - i] = color
        img[y + i, x - i + 1] = color


def _promo_frame(
    x: int = 900,
    y: int = 200,
    color: tuple[int, int, int] = (200, 200, 200),
) -> np.ndarray:
    """Popup de evento sintético: painel colorido, fundo escurecido e X no canto."""
    img = np.zeros((720, 1280, 3), dtype=np.uint8)
    img[90:610, 100:1000] = (120, 40, 140)  # painel roxo
    img[110:200, 130:970] = (240, 200, 60)  # faixa dourada
    img[520:580, 400:700] = (60, 200, 80)  # botão Grátis
    img[y - 30 : y + 30, x - 30 : x + 30] = (25, 25, 25)  # canto escuro do X
    _draw_x(img, x, y, color)
    return img


def _city_frame() -> np.ndarray:
    """Cidade sintética: fundo verde e HUD claro nas bordas (não é popup)."""
    img = np.zeros((720, 1280, 3), dtype=np.uint8)
    img[:, :] = (70, 120, 70)
    img[:40, :] = (200, 200, 200)
    img[660:, :] = (190, 190, 190)
    img[:, :50] = (180, 180, 180)
    img[:, -50:] = (180, 180, 180)
    return img


def test_finds_gray_x_on_promo_popup() -> None:
    hit = find_close_button(_promo_frame())
    assert hit is not None
    assert abs(hit.x - 900) <= 6
    assert abs(hit.y - 200) <= 6
    assert hit.score >= 0.40


def test_finds_red_x() -> None:
    hit = find_close_button(_promo_frame(color=(220, 40, 40)))
    assert hit is not None
    assert abs(hit.x - 900) <= 8
    assert abs(hit.y - 200) <= 8


def test_rejects_circle_and_plus() -> None:
    img = np.zeros((720, 1280, 3), dtype=np.uint8)
    img[:, :] = (30, 30, 30)
    # círculo (O) — não é X
    yy, xx = np.mgrid[0:720, 0:1280]
    circle = ((xx - 900) ** 2 + (yy - 200) ** 2) <= 13**2
    circle &= ((xx - 900) ** 2 + (yy - 200) ** 2) >= 9** 2
    img[circle] = (220, 220, 220)
    assert find_close_buttons(img) == []

    # sinal de + — não é X
    img = np.zeros((720, 1280, 3), dtype=np.uint8)
    img[:, :] = (30, 30, 30)
    img[188:212, 198:202] = (220, 220, 220)
    img[198:202, 188:212] = (220, 220, 220)
    assert find_close_buttons(img) == []


def test_promo_panel_is_detected_and_city_is_not() -> None:
    assert looks_like_promo_panel(_promo_frame()) is True
    assert looks_like_promo_panel(_city_frame()) is False


def test_locator_uses_small_filter_for_close() -> None:
    from src.vision.locator import SMALL_TEMPLATES, Locator

    seen: dict[str, bool] = {}

    class _Matcher:
        threshold = 0.82

        def is_usable(self, name: str, *, allow_small: bool = False) -> bool:
            seen["allow_small"] = allow_small
            return False

        def load(self, name: str, *, allow_small: bool = False):
            return None

    assert "close" in SMALL_TEMPLATES
    Locator(_Matcher(), use_ocr=False).find_all(np.zeros((20, 20, 3), np.uint8), "close")
    assert seen["allow_small"] is True


def test_clear_ui_taps_shape_x() -> None:
    from src.tasks.base import TaskContext
    from src.vision.matcher import TemplateMatcher

    frame = _promo_frame()
    taps: list[tuple[int, int]] = []
    logs: list[str] = []

    class _Device:
        def screenshot(self) -> np.ndarray:
            return frame.copy()

        def tap(self, x: int, y: int) -> str:
            taps.append((x, y))
            return "ok"

    ctx = TaskContext(
        device=_Device(),  # type: ignore[arg-type]
        matcher=TemplateMatcher("pt", 0.82),
        config={},
        instance_cfg={},
        log=logs.append,
    )
    assert ctx.clear_ui(rounds=1) is True
    assert any(abs(x - 900) <= 8 and abs(y - 200) <= 8 for x, y in taps), taps
    assert any("forma" in line for line in logs), logs


def test_popup_task_runs_on_promo_frame() -> None:
    from src.tasks.base import TaskContext
    from src.tasks.popups import PopupTask
    from src.vision.matcher import TemplateMatcher

    ctx = TaskContext(
        device=None,  # type: ignore[arg-type]
        matcher=TemplateMatcher("pt", 0.82),
        config={},
        instance_cfg={},
        log=lambda _msg: None,
    )
    assert PopupTask().can_run(_promo_frame(), ctx) is True


def test_popup_task_does_not_run_on_login_screen() -> None:
    """Login não é popup: back/X ali poderia sair do jogo."""
    from pathlib import Path

    import cv2

    from src.tasks.base import TaskContext
    from src.tasks.popups import PopupTask
    from src.vision.matcher import TemplateMatcher

    img = cv2.imread(str(Path(__file__).resolve().parent / "fixtures" / "login_pt.jpg"))
    assert img is not None
    shot = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    ctx = TaskContext(
        device=None,  # type: ignore[arg-type]
        matcher=TemplateMatcher("pt", 0.82),
        config={},
        instance_cfg={},
        log=lambda _msg: None,
    )
    assert PopupTask().can_run(shot, ctx) is False


def test_promo_back_returns_false_when_popup_persists() -> None:
    """Popup que não fecha não pode ser reportado como 'ação feita'."""
    from src.tasks.popups import PopupTask

    class _Dev:
        def __init__(self, ctx) -> None:
            self.ctx = ctx

        def back(self) -> str:
            self.ctx.backs += 1
            return "ok"

    class _Ctx:
        def __init__(self) -> None:
            self.logs: list[str] = []
            self.backs = 0
            self.saved = 0
            self.device = _Dev(self)

        def shot(self, refresh: bool = False):
            return np.zeros((720, 1280, 3), dtype=np.uint8)

        def log(self, msg: str) -> None:
            self.logs.append(msg)

        def wait(self, _seconds: float) -> None:
            pass

        def _looks_like_modal(self, _shot) -> bool:
            return True

        def save_debug_frame(self, _shot, _name: str) -> None:
            self.saved += 1

    ctx = _Ctx()
    assert PopupTask()._close_promo_with_back(ctx, _promo_frame()) is False  # type: ignore[arg-type]
    assert ctx.backs >= 1
    assert ctx.saved == 1
    assert any("continua aberto" in line for line in ctx.logs)


def test_corner_x_wins_over_text_x_in_the_middle() -> None:
    img = _promo_frame()
    _draw_x(img, 500, 350, (230, 230, 230), half=20)  # "X" de texto no meio do painel
    hit = find_close_button(img)
    assert hit is not None
    assert abs(hit.x - 900) <= 8
    assert abs(hit.y - 200) <= 8


def _ctx():
    from src.tasks.base import TaskContext
    from src.vision.matcher import TemplateMatcher

    return TaskContext(
        device=None,  # type: ignore[arg-type]
        matcher=TemplateMatcher("pt", 0.82),
        config={},
        instance_cfg={},
        log=lambda _msg: None,
    )


def test_promo_popup_is_not_mistaken_for_loading() -> None:
    assert _ctx().is_loading_screen(_promo_frame()) is False


def test_real_loading_bar_is_detected() -> None:
    img = np.zeros((720, 1280, 3), dtype=np.uint8)
    img[:, :] = (20, 20, 25)
    img[int(720 * 0.84) : int(720 * 0.88), int(1280 * 0.30) : int(1280 * 0.70)] = (40, 80, 220)
    assert _ctx().is_loading_screen(img) is True
