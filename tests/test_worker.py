from __future__ import annotations

import threading
import time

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


class _FakeTask:
    def __init__(self, name: str, title: str, result: bool = True) -> None:
        self.name = name
        self.title = title
        self.result = result

    def can_run(self, shot, ctx) -> bool:
        return True

    def run(self, shot, ctx) -> bool:
        return self.result


class _FakeCtx:
    instance_cfg: dict = {}
    last_screenshot = None
    city_view_ready = False

    def __init__(self, in_city: bool = True) -> None:
        self.in_city = in_city
        self.went_city = 0

    def shot(self, refresh: bool = False):
        return None

    def is_in_city(self, shot) -> bool:
        return self.in_city

    def go_city(self) -> bool:
        self.went_city += 1
        self.in_city = True
        return True

    def log(self, _m: str) -> None:
        pass


def test_gather_success_requests_hibernation_and_stops_map_tasks() -> None:
    worker = _worker({"popups": True, "gather": True, "scout": True})
    worker.config["gather_hibernate_minutes"] = 10
    ran: list[str] = []

    class _Recording(_FakeTask):
        def run(self, shot, ctx):
            ran.append(self.name)
            return super().run(shot, ctx)

    acted, _ = worker._run_tasks(
        [_Recording("gather", "Coletar"), _Recording("scout", "Escoteiros")],
        _FakeCtx(),
    )
    assert ran == ["gather"]  # scout não roda no mesmo ciclo da coleta
    assert acted is True
    assert worker._hibernate_requested is True


def test_gather_without_action_does_not_hibernate() -> None:
    worker = _worker({"gather": True})
    worker.config["gather_hibernate_minutes"] = 10
    acted, _ = worker._run_tasks([_FakeTask("gather", "Coletar", result=False)], _FakeCtx())
    assert acted is False
    assert worker._hibernate_requested is False


def test_gather_with_hibernate_zero_keeps_normal_flow() -> None:
    worker = _worker({"gather": True, "scout": True})
    worker.config["gather_hibernate_minutes"] = 0
    ctx = _FakeCtx()
    acted, _ = worker._run_tasks(
        [_FakeTask("gather", "Coletar"), _FakeTask("scout", "Escoteiros")], ctx
    )
    assert acted is True
    assert worker._hibernate_requested is False
    assert worker._hibernate_remaining() == 0.0


def test_hibernate_minutes_is_clamped_and_tolerant() -> None:
    worker = _worker()
    worker.config["gather_hibernate_minutes"] = 999
    assert worker._hibernate_minutes() == 720.0
    worker.config["gather_hibernate_minutes"] = -5
    assert worker._hibernate_minutes() == 0.0
    worker.config["gather_hibernate_minutes"] = "abc"
    assert worker._hibernate_minutes() == 0.0
    worker.config["gather_hibernate_minutes"] = "7,5"
    assert worker._hibernate_minutes() == 0.0  # config é número; texto inválido = desligado
    worker.config["gather_hibernate_minutes"] = 0.5
    assert worker._hibernate_minutes() == 0.5


def test_start_hibernation_goes_to_city_and_sets_timer() -> None:
    worker = _worker()
    worker.config["gather_hibernate_minutes"] = 10
    ctx = _FakeCtx(in_city=False)
    worker.idle_streak = 5
    worker._idle_announced = True
    resume = worker._start_hibernation(ctx, 10.0)
    assert ctx.went_city == 1  # garantiu a cidade antes de dormir
    assert worker._hibernate_remaining() > 9 * 60
    assert worker._hibernate_remaining() <= 10 * 60
    assert worker.idle_streak == 0
    assert worker._idle_announced is False
    assert len(resume) == 5 and ":" in resume


def test_start_hibernation_skips_go_city_when_already_there() -> None:
    worker = _worker()
    ctx = _FakeCtx(in_city=True)
    worker._start_hibernation(ctx, 1.0)
    assert ctx.went_city == 0
    assert worker._hibernate_remaining() <= 60


def test_active_gathers_skip_requests_hibernation() -> None:
    """Há coleta em andamento: hiberna de novo em vez de reenviar as filas."""
    worker = _worker({"gather": True})
    worker.config["gather_hibernate_minutes"] = 10

    class _Skipped(_FakeTask):
        skipped_reason = "active_gathers"

        def run(self, shot, ctx) -> bool:
            return False

    acted, _ = worker._run_tasks([_Skipped("gather", "Coleta no mapa")], _FakeCtx())
    assert acted is False
    assert worker._hibernate_requested is True
    assert worker._hibernate_cause == "active_gathers"


def test_active_gathers_without_hibernate_polls_next_cycle() -> None:
    worker = _worker({"gather": True})
    worker.config["gather_hibernate_minutes"] = 0

    class _Skipped(_FakeTask):
        skipped_reason = "active_gathers"

        def run(self, shot, ctx) -> bool:
            return False

    acted, _ = worker._run_tasks([_Skipped("gather", "Coleta no mapa")], _FakeCtx())
    assert acted is False
    assert worker._hibernate_requested is False


def test_start_hibernation_active_cause_message() -> None:
    worker = _worker()
    logs: list[str] = []
    worker.log = lambda msg: logs.append(msg)  # type: ignore[method-assign]
    ctx = _FakeCtx(in_city=True)
    worker._start_hibernation(ctx, 5, cause="active_gathers")
    assert any("Coleta em andamento" in m and "Hibernando por 5 min" in m for m in logs)
    assert worker._hibernate_remaining() > 4 * 60


def test_hibernate_wait_step_keeps_sleeping_in_short_chunks() -> None:
    """Dorme em fatias de até 1s para o botão Parar surtir efeito na hora."""
    worker = _worker()
    waits: list[float] = []
    worker.stop_event.wait = lambda timeout=None: waits.append(timeout) or False  # type: ignore[method-assign]
    worker._hibernate_until = time.monotonic() + 30.0
    assert worker._hibernate_wait_step() is True
    assert waits and waits[0] <= 1.0
    assert worker._hibernate_remaining() > 25.0


def test_hibernate_wait_step_wakes_and_logs() -> None:
    worker = _worker()
    logs: list[str] = []
    worker.log = lambda msg: logs.append(msg)  # type: ignore[method-assign]
    worker.idle_streak = 4
    worker._idle_announced = True
    worker._hibernate_until = time.monotonic() + 0.02
    assert worker._hibernate_wait_step() is True
    time.sleep(0.05)
    assert worker._hibernate_wait_step() is False  # acordou
    assert worker._hibernate_until == 0.0
    assert worker.idle_streak == 0
    assert worker._idle_announced is False
    assert any("Hibernação concluída" in m for m in logs)


def test_hibernate_wait_step_noop_when_awake() -> None:
    worker = _worker()
    assert worker._hibernate_wait_step() is False
    assert worker._hibernate_until == 0.0
