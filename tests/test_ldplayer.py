from __future__ import annotations

import json
from pathlib import Path

from src.adb.ldplayer import (
    _parse_list2_line,
    instance_serial,
    parse_emulator_instances,
    parse_ldplayer_vms,
)


def test_parse_list2_line() -> None:
    line = "0,Farm_1,1234,5678,1,999,888,1280,720,240"
    inst = _parse_list2_line(line)
    assert inst is not None
    assert inst.name == "leidian0"
    assert inst.display_name == "Farm_1"
    assert inst.adb_port == 5555
    assert inst.resolution_ok(1280, 720, 240)


def test_parse_list2_line_rejects_short_line() -> None:
    assert _parse_list2_line("0,Farm_1") is None


def test_parse_vm_config(tmp_path: Path) -> None:
    cfg = {
        "statusSettings.playerName": "Farm_2",
        "advancedSettings.resolution": {"width": 1280, "height": 720},
        "advancedSettings.resolutionDpi": 240,
    }
    (tmp_path / "leidian1.config").write_text(json.dumps(cfg), encoding="utf-8")
    instances = parse_ldplayer_vms(tmp_path)
    assert len(instances) == 1
    assert instances[0].name == "leidian1"
    assert instances[0].adb_port == 5557
    assert instances[0].display_name == "Farm_2"


def test_parse_emulator_instances_falls_back_to_vms(tmp_path: Path, monkeypatch) -> None:
    cfg = {
        "statusSettings.playerName": "Farm_3",
        "advancedSettings.resolution": {"width": 1280, "height": 720},
        "advancedSettings.resolutionDpi": 240,
    }
    (tmp_path / "leidian0.config").write_text(json.dumps(cfg), encoding="utf-8")
    monkeypatch.setattr("src.adb.ldplayer.list_instances_via_console", lambda config=None: [])
    instances = parse_emulator_instances({"ldplayer_vms_config": str(tmp_path)})
    assert [i.display_name for i in instances] == ["Farm_3"]


def test_instance_serial_override() -> None:
    line = "0,Farm_1,1,2,1,3,4,1280,720,240"
    inst = _parse_list2_line(line)
    assert inst is not None
    assert instance_serial(inst, {"adb_serial_overrides": {"leidian0": "127.0.0.1:7777"}}) == (
        "127.0.0.1:7777"
    )


def test_parse_vm_config_honors_adb_port(tmp_path: Path) -> None:
    cfg = {
        "statusSettings.playerName": "Farm_9",
        "advancedSettings.resolution": {"width": 1280, "height": 720},
        "advancedSettings.resolutionDpi": 240,
        "advancedSettings.adbPort": 5575,
    }
    (tmp_path / "leidian3.config").write_text(json.dumps(cfg), encoding="utf-8")
    instances = parse_ldplayer_vms(tmp_path)
    assert instances[0].adb_port == 5575
    assert instances[0].serial == "127.0.0.1:5575"


def test_parse_list_legacy_7_fields() -> None:
    inst = _parse_list2_line("2,Farm_3,0,0,1,111,222")
    assert inst is not None
    assert inst.name == "leidian2"
    assert inst.display_name == "Farm_3"
    assert inst.adb_port == 5559


def test_parse_list_strips_quotes() -> None:
    inst = _parse_list2_line('0,"Farm_1",0,0,1,1,2,1280,720,240')
    assert inst is not None
    assert inst.display_name == "Farm_1"


def test_parse_emulator_instances_merges_vm_port(tmp_path: Path, monkeypatch) -> None:
    cfg = {
        "statusSettings.playerName": "Farm_4",
        "advancedSettings.resolution": {"width": 1280, "height": 720},
        "advancedSettings.resolutionDpi": 240,
        "advancedSettings.adbPort": 5585,
    }
    (tmp_path / "leidian0.config").write_text(json.dumps(cfg), encoding="utf-8")
    console_inst = _parse_list2_line("0,Farm_4,0,0,1,1,2,1280,720,240")
    monkeypatch.setattr(
        "src.adb.ldplayer.list_instances_via_console", lambda config=None: [console_inst]
    )
    instances = parse_emulator_instances({"ldplayer_vms_config": str(tmp_path)})
    assert instances[0].adb_port == 5585
