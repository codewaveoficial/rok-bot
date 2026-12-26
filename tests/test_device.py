from __future__ import annotations

import io

import pytest
from PIL import Image

from src.adb.device import AdbDevice


def _png_bytes() -> bytes:
    img = Image.new("RGB", (64, 48), color=(10, 20, 30))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _fake_run(self, args, binary: bool = False):
    self.calls.append(list(args))  # type: ignore[attr-defined]
    if list(args) == ["devices"]:
        return "127.0.0.1:5555\tdevice\n"
    if binary:
        return _png_bytes()
    return ""


def test_screenshot_decodes_png(monkeypatch: pytest.MonkeyPatch) -> None:
    device = AdbDevice("adb.exe", "127.0.0.1:5555", input_backend="adb")
    device.calls = []  # type: ignore[attr-defined]
    monkeypatch.setattr(AdbDevice, "_run", _fake_run)
    shot = device.screenshot()
    assert shot.shape == (48, 64, 3)
    assert shot[0, 0].tolist() == [10, 20, 30]


def test_tap_adb_uses_coordinates(monkeypatch: pytest.MonkeyPatch) -> None:
    device = AdbDevice("adb.exe", "127.0.0.1:5555", input_backend="adb")
    device.calls = []  # type: ignore[attr-defined]
    monkeypatch.setattr(AdbDevice, "_run", _fake_run)
    device.tap(123, 456)
    assert device.calls[-1] == [  # type: ignore[attr-defined]
        "-s",
        "127.0.0.1:5555",
        "shell",
        "input",
        "tap",
        "123",
        "456",
    ]


def test_is_online_parses_devices() -> None:
    device = AdbDevice("adb.exe", "127.0.0.1:5555")
    device._run = lambda args, binary=False: "127.0.0.1:5555\tdevice\n"  # type: ignore[method-assign]
    assert device.is_online() is True


def test_wake_up_sends_unlock_sequence(monkeypatch: pytest.MonkeyPatch) -> None:
    device = AdbDevice("adb.exe", "127.0.0.1:5555")
    calls: list[list[str]] = []

    def fake_run(self, args, binary: bool = False):
        calls.append(list(args))
        return ""

    monkeypatch.setattr(AdbDevice, "_run", fake_run)
    result = device.wake_up()
    assert "WAKEUP" in result
    assert "swipe up" in result
    joined = [" ".join(c) for c in calls]
    assert any("keyevent 224" in c for c in joined)
    assert any("keyevent 82" in c for c in joined)
    assert any("dismiss-keyguard" in c for c in joined)


def test_boot_completed_reads_prop(monkeypatch: pytest.MonkeyPatch) -> None:
    device = AdbDevice("adb.exe", "127.0.0.1:5555")
    monkeypatch.setattr(AdbDevice, "_run", lambda self, args, binary=False: "1\n")
    assert device.boot_completed() is True
    monkeypatch.setattr(AdbDevice, "_run", lambda self, args, binary=False: "")
    assert device.boot_completed() is False
