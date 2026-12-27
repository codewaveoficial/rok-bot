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


def test_train_has_cooldown_after_running() -> None:
    """Treino não deve reabrir os 4 campos logo no ciclo seguinte ao que treinou."""
    worker = _worker({"popups": True, "train": True})
    calls: list[int] = []

    class _Task:
        name = "train"
        title = "Treinar tropas"

        def can_run(self, shot, ctx):
            return True

        def run(self, shot, ctx):
            calls.append(1)
            return True

    class _Ctx:
        instance_cfg = {}
        last_screenshot = None
        city_view_ready = False

        def shot(self, refresh: bool = False):
            return None

        def log(self, _m: str) -> None:
            pass

    ctx = _Ctx()
    worker._ensure_view_for_task = lambda task, ctx: True  # type: ignore[method-assign]
    worker._task_next_run.clear()

    worker._run_tasks([_Task()], ctx)
    assert len(calls) == 1  # 1º ciclo: treinou
    assert worker._in_cooldown("train") is True

    worker._run_tasks([_Task()], ctx)
    assert len(calls) == 1  # ciclo seguinte: pulado pelo cooldown

    worker._task_next_run["train"] = 0.0
    worker._run_tasks([_Task()], ctx)
    assert len(calls) == 2  # expirou o cooldown: revalida/reabre


def test_cooldown_is_configurable() -> None:
    worker = _worker({"train": True})
    assert worker._task_cooldown("train") == 180.0
    worker.config["task_cooldowns_s"] = {"train": 30}
    assert worker._task_cooldown("train") == 30.0
    assert worker._task_cooldown("gather") == 0.0
