"""Testes unitários — rodam sem emulador, sem Windows e sem OCR."""

from __future__ import annotations

import json
from pathlib import Path

from src.config import DEFAULTS, _deep_merge, load_config, migrate_config, validate_config


def test_first_run_uses_ldplayer_defaults(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.json"
    cfg = load_config(cfg_path)
    assert cfg["emulator"] == "ldplayer"
    assert "LDPlayer" in cfg["adb_path"]
    # Não pode nascer apontando para o executável legado do BlueStacks
    assert "HD-Adb" not in cfg["adb_path"]
    assert cfg["config_version"] >= 2


def test_first_run_does_not_copy_legacy_example(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.json"
    cfg = load_config(cfg_path)
    # O exemplo legado tem instâncias Pie64; o primeiro uso não deve herdá-las
    assert "Pie64" not in (cfg.get("instances") or {})


def test_deep_merge_keeps_user_overrides() -> None:
    base = {"tasks": {"train": True, "gather": False}, "x": 1}
    out = _deep_merge(base, {"tasks": {"gather": True}})
    assert out["tasks"]["train"] is True
    assert out["tasks"]["gather"] is True
    assert out["x"] == 1


def test_migrate_clamps_threshold_and_sets_version() -> None:
    cfg = {"match_threshold": 5, "config_version": 0, "min_delay_ms": -10}
    out = migrate_config(cfg)
    assert out["config_version"] >= 2
    assert 0.5 <= out["match_threshold"] <= 0.99
    assert out["min_delay_ms"] >= 0


def test_sequential_defaults_and_visit_timeout_clamp() -> None:
    assert DEFAULTS["sequential_instances"] is True
    assert DEFAULTS["sequential_visit_timeout_s"] == 600.0
    out = migrate_config({"config_version": 2, "sequential_visit_timeout_s": 99999})
    assert out["sequential_visit_timeout_s"] == 3600.0
    out = migrate_config({"config_version": 2, "sequential_visit_timeout_s": 1})
    assert out["sequential_visit_timeout_s"] == 30.0
    out = migrate_config({"config_version": 2, "sequential_instances": False})
    assert out["sequential_instances"] is False


def test_hibernate_minutes_default_and_clamp() -> None:
    assert DEFAULTS["gather_hibernate_minutes"] == 5.0
    assert DEFAULTS["gather_hibernate_max_minutes"] == 10.0
    cfg = {"config_version": 2, "gather_hibernate_minutes": 9999}
    out = migrate_config(cfg)
    assert out["gather_hibernate_minutes"] == 720.0
    assert out["gather_hibernate_max_minutes"] == 720.0
    cfg = {"config_version": 2, "gather_hibernate_minutes": -3}
    out = migrate_config(cfg)
    assert out["gather_hibernate_minutes"] == 0.0
    assert out["gather_hibernate_max_minutes"] == 0.0
    cfg = {"config_version": 2, "gather_hibernate_minutes": "abc"}
    out = migrate_config(cfg)
    assert out["gather_hibernate_minutes"] == 5.0
    # Sem máximo no config, máximo = mínimo (5.0).
    assert out["gather_hibernate_max_minutes"] == 5.0
    cfg = {"config_version": 2, "gather_hibernate_minutes": 0}
    out = migrate_config(cfg)
    assert out["gather_hibernate_minutes"] == 0.0
    # Config antiga só com o mínimo: máximo = mínimo (comportamento fixo).
    cfg = {"config_version": 2, "gather_hibernate_minutes": 10}
    out = migrate_config(cfg)
    assert out["gather_hibernate_minutes"] == 10.0
    assert out["gather_hibernate_max_minutes"] == 10.0


def test_hibernate_range_swap_and_clamp() -> None:
    out = migrate_config(
        {"config_version": 2, "gather_hibernate_minutes": 10, "gather_hibernate_max_minutes": 5}
    )
    assert out["gather_hibernate_minutes"] == 5.0
    assert out["gather_hibernate_max_minutes"] == 10.0
    out = migrate_config(
        {"config_version": 2, "gather_hibernate_minutes": 5, "gather_hibernate_max_minutes": 9999}
    )
    assert out["gather_hibernate_max_minutes"] == 720.0
    out = migrate_config(
        {"config_version": 2, "gather_hibernate_minutes": 5, "gather_hibernate_max_minutes": "x"}
    )
    assert out["gather_hibernate_max_minutes"] == 5.0


def test_validate_config_reports_missing_adb(tmp_path: Path) -> None:
    cfg = dict(DEFAULTS)
    cfg["adb_path"] = str(tmp_path / "nao-existe.exe")
    cfg["ldplayer_path"] = str(tmp_path / "nao-existe")
    cfg["instances"] = {}
    cfg["tasks"] = {"popups": True}
    warnings = validate_config(cfg)
    assert any("adb_path" in w for w in warnings)
    assert any("Nenhum módulo" in w for w in warnings)


def test_load_config_merges_existing_file(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps({"game_language": "en", "tasks": {"train": False}}))
    cfg = load_config(cfg_path)
    assert cfg["game_language"] == "en"
    assert cfg["tasks"]["train"] is False
    assert cfg["tasks"]["popups"] is True  # default preservado


def test_migrate_uses_detected_ldplayer(tmp_path: Path, monkeypatch) -> None:
    fake = tmp_path / "LDPlayer9"
    fake.mkdir()
    (fake / "adb.exe").write_bytes(b"")
    monkeypatch.setattr("src.adb.ldplayer.detect_ldplayer_dir", lambda: fake)

    cfg = {
        "config_version": 0,
        "ldplayer_path": str(tmp_path / "nao-existe"),
        "adb_path": str(tmp_path / "velho" / "HD-Adb.exe"),
    }
    out = migrate_config(cfg)
    assert out["ldplayer_path"] == str(fake)
    assert out["adb_path"] == str(fake / "adb.exe")
    assert out["ldplayer_vms_config"] == str(fake / "vms" / "config")


def test_detect_ldplayer_dir_is_safe_off_windows() -> None:
    from src.adb.ldplayer import detect_ldplayer_dir

    # Pode achar uma instalação real (Windows com LDPlayer) ou retornar None
    # (Linux/CI). O importante é nunca lançar exceção.
    result = detect_ldplayer_dir()
    assert result is None or result.exists()


def test_detect_ldplayer_dir_uses_env(tmp_path: Path, monkeypatch) -> None:
    from src.adb.ldplayer import detect_ldplayer_dir

    fake = tmp_path / "LDPlayer9"
    fake.mkdir()
    (fake / "adb.exe").write_bytes(b"")
    monkeypatch.setenv("LDPLAYER_HOME", str(fake))
    assert detect_ldplayer_dir() == fake
