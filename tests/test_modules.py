from __future__ import annotations

from src.engine.modules import (
    MODULES,
    ensure_modules_config,
    module_use_zoom,
    sync_modules_from_tasks,
    sync_tasks_from_modules,
)


def test_defaults_match_module_table() -> None:
    cfg: dict = {"tasks": {}}
    ensure_modules_config(cfg)
    for mod in MODULES:
        assert module_use_zoom(cfg, mod.task) is mod.use_zoom


def test_config_overrides_zoom() -> None:
    cfg: dict = {"tasks": {}, "modules": {"train": {"use_zoom": True}}}
    ensure_modules_config(cfg)
    assert module_use_zoom(cfg, "train") is True


def test_sync_tasks_from_modules() -> None:
    cfg = {"tasks": {}, "modules": {"gather": {"enabled": True, "use_zoom": False}}}
    ensure_modules_config(cfg)
    sync_tasks_from_modules(cfg)
    assert cfg["tasks"]["gather"] is True


def test_sync_modules_from_tasks() -> None:
    cfg = {"tasks": {"train": True, "gather": False}, "modules": {}}
    ensure_modules_config(cfg)
    sync_modules_from_tasks(cfg)
    assert cfg["modules"]["train"]["enabled"] is True
    assert cfg["modules"]["gather"]["enabled"] is False


def test_all_modules_have_unique_ids() -> None:
    ids = [m.id for m in MODULES]
    assert len(ids) == len(set(ids))


def test_all_modules_have_valid_status() -> None:
    from src.engine.modules import MODULES, MODULE_STATUS_LABELS

    assert MODULES
    for mod in MODULES:
        assert mod.status in MODULE_STATUS_LABELS, mod.id
        assert mod.prereq, mod.id
