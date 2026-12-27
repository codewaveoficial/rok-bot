from __future__ import annotations

from pathlib import Path

from src.config import DEFAULTS
from src.doctor import format_report, run_doctor


def test_doctor_quick_runs_without_emulator(monkeypatch) -> None:
    import src.doctor as doctor

    cfg = dict(DEFAULTS)
    # Ambiente determinístico: sem LDPlayer/ADB, independente da máquina
    monkeypatch.setattr(doctor, "adb_path_from_config", lambda _c: r"C:\nao-existe\adb.exe")
    monkeypatch.setattr(doctor, "console_path", lambda _c: Path(r"C:\nao-existe\ldconsole.exe"))
    monkeypatch.setattr(doctor, "parse_emulator_instances", lambda _c: [])
    lines, problems = run_doctor(cfg, deep=False)
    assert any("Python" in line for line in lines)
    # Sem ADB/instâncias o checklist deve apontar problemas
    assert problems


def test_format_report_has_verdict() -> None:
    report = format_report(["linha"], ["problema"])
    assert any("Corrija" in line for line in report)
    report_ok = format_report(["linha"], [])
    assert any("Tudo pronto" in line for line in report_ok)
