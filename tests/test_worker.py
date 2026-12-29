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


def test_task_wants_zoom_uses_module_config() -> None:
    worker = _worker()
    task = next(t for t in worker._group_tasks({})[1] if t.name == "train")
    assert worker._task_wants_zoom(task) is True  # Treino agora usa zoom por padrão
    worker.config["modules"] = {"train": {"use_zoom": False}}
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
    assert worker._task_cooldown("upgrade") == 300.0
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


def test_run_tasks_marks_cycle_block_when_city_view_unavailable() -> None:
    """Vista indisponível não pode contar como ciclo completo para trocar."""
    worker = _worker({"popups": True, "train": True})
    ctx = _FakeCtx()
    ctx.cycle_blocks = []  # type: ignore[attr-defined]
    called: list[int] = []

    class _T(_FakeTask):
        def run(self, shot, ctx):
            called.append(1)
            return True

    worker._ensure_view_for_task = lambda task, ctx: False  # type: ignore[method-assign]
    acted, _city = worker._run_tasks([_T("train", "Treino")], ctx)

    assert acted is False
    assert called == []
    assert any("vista da cidade indisponível" in b for b in ctx.cycle_blocks)


def test_run_tasks_marks_cycle_block_on_exception() -> None:
    worker = _worker({"popups": True, "train": True})
    ctx = _FakeCtx()
    ctx.cycle_blocks = []  # type: ignore[attr-defined]

    class _Boom(_FakeTask):
        def run(self, shot, ctx):
            raise RuntimeError("boom")

    worker._ensure_view_for_task = lambda task, ctx: True  # type: ignore[method-assign]
    worker._run_tasks([_Boom("train", "Treino")], ctx)

    assert any("erro (boom)" in b for b in ctx.cycle_blocks)


def test_run_tasks_marks_cycle_block_when_gather_fails_without_skipped_reason() -> None:
    worker = _worker({"popups": True, "gather": True})
    ctx = _FakeCtx()
    ctx.cycle_blocks = []  # type: ignore[attr-defined]

    class _GatherFail(_FakeTask):
        skipped_reason = None

    worker._run_tasks([_GatherFail("gather", "Coleta", result=False)], ctx)

    assert any("Coleta" in b and "falhou" in b for b in ctx.cycle_blocks)


def test_run_tasks_does_not_block_gather_when_skipped_reason_is_expected() -> None:
    worker = _worker({"popups": True, "gather": True})
    ctx = _FakeCtx()
    ctx.cycle_blocks = []  # type: ignore[attr-defined]

    class _GatherActive(_FakeTask):
        skipped_reason = "active_gathers"

    worker._run_tasks([_GatherActive("gather", "Coleta", result=False)], ctx)

    assert ctx.cycle_blocks == []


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


def test_security_tasks_always_enabled_even_without_flags() -> None:
    """Captcha e pop-ups não podem ser desligados por tasks/flags."""
    worker = _worker({"train": True})
    assert worker._enabled("captcha") is True
    assert worker._enabled("popups") is True
    always, _city, _map = worker._group_tasks({})
    assert [t.name for t in always] == ["captcha", "popups"]


class _VerificationCtx(_FakeCtx):
    def __init__(self, hit: bool) -> None:
        super().__init__()
        self.hit = hit
        self.checks = 0

    def shot(self, refresh: bool = False):
        return object()

    def is_verification(self, shot):
        self.checks += 1
        return (self.hit, "captcha" if self.hit else "")


def test_verification_between_phases_pauses_instead_of_clicking() -> None:
    """Se o captcha aparecer depois da cidade, a fase do mapa pausa."""
    from src.tasks.popups import CaptchaError

    worker = _worker({"gather": True})
    ctx = _VerificationCtx(True)
    try:
        worker._run_tasks([_FakeTask("scout", "Escoteiros")], ctx)
    except CaptchaError:
        pass
    else:
        raise AssertionError("deveria pausar no captcha entre fases")
    assert ctx.checks == 1


def test_no_verification_between_phases_runs_tasks() -> None:
    worker = _worker({"gather": True})
    ctx = _VerificationCtx(False)
    acted, _ = worker._run_tasks([_FakeTask("scout", "Escoteiros")], ctx)
    assert acted is True
    assert ctx.checks == 1


def test_task_that_swallows_captcha_still_pauses() -> None:
    """Se a tarefa capturar a exceção do tap_xy, o worker pausa pela flag."""
    from src.tasks.popups import CaptchaError

    worker = _worker({"gather": True})

    class _Task:
        name = "scout"
        title = "Escoteiros"

        def can_run(self, shot, ctx):
            return True

        def run(self, shot, ctx):
            ctx.captcha_detected = True  # simula o tap_xy bloqueando o toque
            return True

    ctx = _FakeCtx()
    try:
        worker._run_tasks([_Task()], ctx)
    except CaptchaError:
        pass
    else:
        raise AssertionError("o worker deveria pausar pela flag captcha_detected")


def test_wait_captcha_requires_two_negative_reads(monkeypatch) -> None:
    """Uma leitura negativa isolada do OCR não retoma os cliques."""
    import src.engine.worker as worker_mod

    worker = _worker({"gather": True})
    logs: list[str] = []
    calls = {"n": 0}
    hits = [(True, "template captcha"), (False, ""), (False, "")]

    class _Detector:
        def __init__(self, matcher) -> None:
            pass

        def check(self, shot):
            i = min(calls["n"], len(hits) - 1)
            calls["n"] += 1
            return hits[i]

    class _Dev:
        def screenshot(self):
            return object()

    class _Stop:
        def is_set(self) -> bool:
            return False

        def wait(self, timeout: float) -> bool:
            return False

    monkeypatch.setattr(worker_mod, "VerificationDetector", _Detector)
    worker.stop_event = _Stop()  # type: ignore[assignment]
    worker.log = logs.append  # type: ignore[method-assign]
    worker._wait_captcha(_Dev(), matcher=None)  # type: ignore[arg-type]
    assert calls["n"] == 3  # 1 positiva + 2 negativas
    assert worker.paused_captcha is False
    assert any("Retomando" in line for line in logs)
    assert any("confirmando na próxima leitura" in line for line in logs)


def test_tasks_cycle_order() -> None:
    """Ciclo: segurança → ajuda → coleta cidade → treino → módulos → mapa → coleta."""
    from src.tasks import TASKS

    names = [t.name for t in TASKS]
    assert names == [
        "captcha",
        "popups",
        "alliance",
        "city_collect",
        "heal",
        "quests",
        "vip_tavern",
        "train",
        "upgrade",
        "research",
        "scout",
        "barbarians",
        "gather",
    ]


def test_group_tasks_keeps_cycle_order_and_gather_last() -> None:
    all_tasks = {
        "popups": True,
        "alliance": True,
        "city_collect": True,
        "train": True,
        "heal": True,
        "upgrade": True,
        "research": True,
        "quests": True,
        "vip_tavern": True,
        "scout": True,
        "barbarians": True,
        "gather": True,
    }
    worker = _worker(all_tasks)
    always, city, map_tasks = worker._group_tasks({})
    assert [t.name for t in always] == ["captcha", "popups"]
    assert [t.name for t in city] == [
        "alliance",
        "city_collect",
        "heal",
        "quests",
        "vip_tavern",
        "train",
        "upgrade",
        "research",
    ]
    assert [t.name for t in map_tasks] == ["scout", "barbarians", "gather"]


def test_hibernate_minutes_range_and_enabled() -> None:
    worker = _worker()
    worker.config.update(
        {"gather_hibernate_minutes": 5, "gather_hibernate_max_minutes": 10}
    )
    values = [worker._hibernate_minutes() for _ in range(30)]
    assert all(5.0 <= value <= 10.0 for value in values)
    assert len(set(values)) > 1  # sorteia, não é fixo
    assert worker._hibernate_enabled() is True

    worker.config.update(
        {"gather_hibernate_minutes": 0, "gather_hibernate_max_minutes": 0}
    )
    assert worker._hibernate_minutes() == 0.0
    assert worker._hibernate_enabled() is False

    # Faixa 0–5: ainda hiberna (o máximo > 0 decide), mesmo se o sorteio der 0.
    worker.config.update(
        {"gather_hibernate_minutes": 0, "gather_hibernate_max_minutes": 5}
    )
    assert worker._hibernate_enabled() is True
