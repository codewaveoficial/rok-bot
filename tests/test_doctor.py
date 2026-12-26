from __future__ import annotations

from src.config import DEFAULTS
from src.doctor import format_report, run_doctor


def test_doctor_quick_runs_without_emulator() -> None:
    cfg = dict(DEFAULTS)
    lines, problems = run_doctor(cfg, deep=False)
    assert any("Python" in line for line in lines)
    # Neste ambiente Linux sem LDPlayer, é esperado apontar problemas
    assert problems


def test_format_report_has_verdict() -> None:
    report = format_report(["linha"], ["problema"])
    assert any("Corrija" in line for line in report)
    report_ok = format_report(["linha"], [])
    assert any("Tudo pronto" in line for line in report_ok)
