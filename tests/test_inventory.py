from __future__ import annotations

from src.vision.inventory import CRITICAL_TEMPLATES, template_status


class FakeMatcher:
    def __init__(self, present: set[str]) -> None:
        self.present = present

    def has_template(self, name: str) -> bool:
        return name in self.present


def test_status_splits_present_and_missing() -> None:
    matcher = FakeMatcher({"close", "gather"})
    status = template_status(matcher, CRITICAL_TEMPLATES)
    assert "close" in status.present
    assert "gather" in status.present
    assert "confirm" in status.missing
    assert status.ratio == "2/10"
    assert not status.ok


def test_status_ok_when_complete() -> None:
    matcher = FakeMatcher(set(CRITICAL_TEMPLATES))
    status = template_status(matcher, CRITICAL_TEMPLATES)
    assert status.ok
    assert status.missing == ()
