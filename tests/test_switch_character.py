from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from src.tasks.switch_character import StarDiscovery, SwitchCharacterTask
from src.vision import character_ui as ui
from src.vision.character_ui import CharacterCard


FIX = Path(__file__).parent / "fixtures"


def _load(name: str) -> np.ndarray:
    image = cv2.imread(str(FIX / name), cv2.IMREAD_COLOR)
    assert image is not None, name
    return cv2.cvtColor(image, cv2.COLOR_BGR2RGB)


def _card(name: str, *, star: bool = True, active: bool = False) -> CharacterCard:
    return CharacterCard(x=179, y=210, w=452, h=116, name=name, is_star=star, is_active=active)


class _ClickCtx:
    def __init__(self, frames: list[np.ndarray]) -> None:
        self.frames = frames
        self.index = 0
        self.taps: list[tuple[int, int, str]] = []
        self.logs: list[str] = []

    def shot(self, refresh: bool = False) -> np.ndarray:
        return self.frames[min(self.index, len(self.frames) - 1)]

    def tap_xy(self, x: int, y: int, label: str = "", **_kw) -> bool:
        self.taps.append((x, y, label))
        self.index = min(self.index + 1, len(self.frames) - 1)
        return True

    def wait(self, _seconds: float) -> None:
        return None

    def aborted(self) -> bool:
        return False

    def log(self, message: str) -> None:
        self.logs.append(message)


class _FramesCtx:
    """Ctx mínimo para páginas sintéticas (sem ADB/OCR)."""

    def __init__(self, frames: list[np.ndarray]) -> None:
        self.frames = frames
        self.index = 0
        self.logs: list[str] = []

    def shot(self, refresh: bool = False) -> np.ndarray:
        return self.frames[min(self.index, len(self.frames) - 1)]

    def wait(self, _seconds: float) -> None:
        return None

    def aborted(self) -> bool:
        return False

    def log(self, message: str) -> None:
        self.logs.append(message)


def test_click_card_confirms_only_cyan_sim_with_real_frames() -> None:
    task = SwitchCharacterTask()
    list_shot = _load("character_list_top_l0.png")
    dialog = _load("character_login_dialog_l0.png")
    ctx = _ClickCtx([list_shot, dialog])
    card = CharacterCard(x=179, y=210, w=452, h=116, name="rksA001", is_star=True)

    assert task._click_card_and_confirm(ctx, card) is True

    assert len(ctx.taps) == 2
    assert ctx.taps[0][:2] == card.center
    # Segundo toque = SIM ciano real (813,510), nunca o NÃO vermelho (~477,510).
    assert ctx.taps[1][0] >= 700
    assert abs(ctx.taps[1][0] - 813) <= 10
    assert abs(ctx.taps[1][1] - 510) <= 10
    assert "SIM" in ctx.taps[1][2]


def test_find_target_card_scrolls_until_target(monkeypatch) -> None:
    task = SwitchCharacterTask()
    target = _card("RKS Murok 2")
    page1 = [_card("rksA001")]
    page2 = [_card("rksA001"), target]
    f0 = np.zeros((720, 1280, 3), dtype=np.uint8)
    f1 = np.ones((720, 1280, 3), dtype=np.uint8)
    ctx = _FramesCtx([f0, f1])
    from src.tasks import switch_character as sc

    monkeypatch.setattr(
        sc.ui,
        "detect_character_cards",
        lambda shot: page1 if shot is f0 else page2,
    )
    monkeypatch.setattr(task, "_scroll_down", lambda c: setattr(c, "index", 1))
    monkeypatch.setattr(task, "_changed", lambda _a, _b: 10.0)

    found = task._find_target_card(ctx, target)
    assert found is not None
    assert found.same_as(target)
    assert ctx.index == 1


def test_find_target_card_returns_none_when_not_present(monkeypatch) -> None:
    task = SwitchCharacterTask()
    page = [_card("rksA001")]
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    ctx = _FramesCtx([frame])
    from src.tasks import switch_character as sc

    monkeypatch.setattr(sc.ui, "detect_character_cards", lambda shot: page)
    monkeypatch.setattr(task, "_scroll_down", lambda c: None)
    monkeypatch.setattr(task, "_changed", lambda _a, _b: 10.0)

    assert task._find_target_card(ctx, _card("RKS Murok 2")) is None


def test_scan_all_pages_orders_dedupes_and_reads_active(monkeypatch) -> None:
    task = SwitchCharacterTask()
    a = _card("rksA001", active=True)
    b = _card("RKS Murok 2")
    c = _card("Drogon BR")
    normal = _card("Governador23444040", star=False)
    page1 = [a, b, normal]
    page2 = [b, c, normal]
    f0 = np.zeros((720, 1280, 3), dtype=np.uint8)
    f1 = np.ones((720, 1280, 3), dtype=np.uint8)
    ctx = _FramesCtx([f0, f1])
    from src.tasks import switch_character as sc

    monkeypatch.setattr(sc.ui, "detect_character_cards", lambda shot: page1 if shot is f0 else page2)
    monkeypatch.setattr(sc.ui, "read_star_section_count", lambda _shot: 3)
    monkeypatch.setattr(task, "_scroll_down", lambda c: setattr(c, "index", 1))
    monkeypatch.setattr(task, "_scroll_top", lambda c, attempts=5: True)
    monkeypatch.setattr(task, "_changed", lambda _a, _b: 10.0)

    disc = task._scan_all_pages(ctx)

    assert [card.name for card in disc.stars] == ["rksA001", "RKS Murok 2", "Drogon BR"]
    assert disc.expected == 3
    assert disc.complete is True
    assert disc.active is not None and disc.active.name == "rksA001"


def test_scan_all_pages_marks_incomplete_count(monkeypatch) -> None:
    task = SwitchCharacterTask()
    page = [_card("rksA001"), _card("RKS Murok 2")]
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    ctx = _FramesCtx([frame])
    from src.tasks import switch_character as sc

    monkeypatch.setattr(sc.ui, "detect_character_cards", lambda shot: page)
    monkeypatch.setattr(sc.ui, "read_star_section_count", lambda _shot: 3)
    monkeypatch.setattr(task, "_scroll_down", lambda c: None)
    monkeypatch.setattr(task, "_scroll_top", lambda c, attempts=5: True)
    monkeypatch.setattr(task, "_changed", lambda _a, _b: 10.0)

    disc = task._scan_all_pages(ctx)
    assert len(disc.stars) == 2
    assert disc.expected == 3
    assert disc.complete is False


def test_scan_all_pages_keeps_two_nearly_identical_star_names(monkeypatch) -> None:
    """Cartões "... F1" e "... F2" na mesma página não podem virar 1 estrela.

    Regressão do teste do usuário (29/12): a contagem dizia 2, mas a
    deduplicação por semelhança/hash colapsava os dois nomes quase iguais e o
    bot achava que a lista estava incompleta (1 de 2).
    """
    task = SwitchCharacterTask()
    shot = _load("character_list_f1_f2_l0.png")
    cards = ui.detect_character_cards(shot)
    assert sum(1 for c in cards if c.is_star) == 2
    ctx = _FramesCtx([shot])
    from src.tasks import switch_character as sc

    monkeypatch.setattr(sc.ui, "detect_character_cards", lambda _shot: cards)
    monkeypatch.setattr(sc.ui, "read_star_section_count", lambda _shot: 2)
    monkeypatch.setattr(task, "_scroll_top", lambda c, attempts=5: True)

    disc = task._scan_all_pages(ctx)

    assert [c.name[-2:] for c in disc.stars] == ["F1", "F2"]
    assert disc.expected == 2
    assert disc.complete is True
    assert disc.active is not None and disc.active.name.endswith("F1")


def test_find_target_card_does_not_confuse_f2_with_f1(monkeypatch) -> None:
    task = SwitchCharacterTask()
    shot = _load("character_list_f1_f2_l0.png")
    cards = ui.detect_character_cards(shot)
    target = next(c for c in cards if c.is_star and c.name.endswith("F2"))
    ctx = _FramesCtx([shot])
    from src.tasks import switch_character as sc

    monkeypatch.setattr(sc.ui, "detect_character_cards", lambda _shot: cards)

    found = task._find_target_card(ctx, target)

    assert found is not None
    assert found.name.endswith("F2")
    assert not found.same_as(next(c for c in cards if c.is_star and c.name.endswith("F1")))


def test_switch_to_is_noop_when_target_already_active(monkeypatch) -> None:
    task = SwitchCharacterTask()
    target = _card("rksA001", active=True)
    monkeypatch.setattr(task, "_open_list", lambda ctx: True)
    monkeypatch.setattr(task, "_scroll_top", lambda ctx, attempts=5: True)
    monkeypatch.setattr(task, "_find_target_card", lambda ctx, t: target)
    monkeypatch.setattr(task, "_close_to_city", lambda ctx: True)
    called = {"click": 0}
    monkeypatch.setattr(
        task,
        "_click_card_and_confirm",
        lambda ctx, card: called.__setitem__("click", called["click"] + 1) or True,
    )
    ctx = _FramesCtx([np.zeros((720, 1280, 3), dtype=np.uint8)])
    ctx.log = lambda m: None

    assert task.switch_to(ctx, target, verify=True) is True
    assert called["click"] == 0


def test_switch_to_requires_verification(monkeypatch) -> None:
    task = SwitchCharacterTask()
    target = _card("RKS Murok 2")
    monkeypatch.setattr(task, "_open_list", lambda ctx: True)
    monkeypatch.setattr(task, "_scroll_top", lambda ctx, attempts=5: True)
    monkeypatch.setattr(task, "_find_target_card", lambda ctx, t: target)
    monkeypatch.setattr(task, "_click_card_and_confirm", lambda ctx, card: True)
    monkeypatch.setattr(task, "_settle_after_switch", lambda ctx: True)
    monkeypatch.setattr(task, "_close_to_city", lambda ctx: True)
    ctx = _FramesCtx([np.zeros((720, 1280, 3), dtype=np.uint8)])
    ctx.log = lambda m: None

    monkeypatch.setattr(task, "_verify_active", lambda ctx, t: False)
    assert task.switch_to(ctx, target, verify=True) is False

    monkeypatch.setattr(task, "_verify_active", lambda ctx, t: True)
    assert task.switch_to(ctx, target, verify=True) is True


def test_discovery_dataclass_names() -> None:
    disc = StarDiscovery(stars=[_card("a"), _card("b")], expected=2, complete=True)
    assert disc.names == ["a", "b"]
