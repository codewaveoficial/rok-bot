from __future__ import annotations

import threading

from src.adb.ldplayer import EmulatorInstance
from src.config import DEFAULTS
from src.engine.worker import InstanceWorker


def _worker(tasks: dict | None = None) -> InstanceWorker:
    inst = EmulatorInstance(
        name="leidian0",
        display_name="Farm_1",
        adb_port=5555,
        width=1280,
        height=720,
        dpi=240,
    )
    cfg = {"tasks": dict(tasks or {"popups": True, "train": True})}
    return InstanceWorker(inst, cfg, threading.Event(), lambda _i, _m: None)


def test_group_tasks_respects_priority() -> None:
    worker = _worker()
    always, city, map_tasks = worker._group_tasks({})
    assert [t.name for t in always] == ["captcha", "popups"]
    assert "train" in [t.name for t in city]
    assert all(t.name != "train" for t in map_tasks)


def test_group_tasks_puts_gather_on_map() -> None:
    worker = _worker({"popups": True, "gather": True})
    _always, _city, map_tasks = worker._group_tasks({})
    assert "gather" in [t.name for t in map_tasks]


def test_should_switch_requires_two_characters() -> None:
    worker = _worker()
    instance_cfg = {"switch_characters": True, "characters": [{"id": "a", "enabled": True}]}
    assert worker._should_switch(instance_cfg) is False
    instance_cfg["characters"].append({"id": "b", "enabled": True})
    worker.loops_on_character = 99
    assert worker._should_switch(instance_cfg) is True


def test_task_wants_zoom_uses_module_config() -> None:
    worker = _worker()
    task = next(t for t in worker._group_tasks({})[1] if t.name == "train")
    assert worker._task_wants_zoom(task) is False
