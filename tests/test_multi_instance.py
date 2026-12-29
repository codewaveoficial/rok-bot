"""Testes de multi-instância e das correções de vista do treino."""
from __future__ import annotations

import threading

import numpy as np

from src.adb.ldplayer import EmulatorInstance
from src.engine.worker import InstanceWorker
from src.tasks.base import TaskContext
from src.tasks.train import TrainTask


def _inst(name: str = "leidian0", index: int = 0) -> EmulatorInstance:
    return EmulatorInstance(
        name=name,
        display_name=f"Farm_{index + 1}",
        adb_port=5555 + 2 * index,
        width=1280,
        height=720,
        dpi=240,
        index=index,
    )


def test_worker_task_flags_are_per_instance() -> None:
    cfg = {"tasks": {"train": True, "gather": True, "popups": True}}
    stop = threading.Event()
    log = lambda _i, _m: None  # noqa: E731
    w_train = InstanceWorker(_inst("leidian0"), cfg, stop, log, task_flags={"train": True})
    w_gather = InstanceWorker(
        _inst("leidian1", 1), cfg, stop, log, task_flags={"gather": True}
    )
    # Cada worker segue suas próprias flags, não o config global
    assert w_train._enabled("train") is True
    assert w_train._enabled("gather") is False
    assert w_gather._enabled("train") is False
    assert w_gather._enabled("gather") is True
    # captcha/switch_character nunca são desligados
    assert w_train._enabled("captcha") is True


def test_worker_task_flags_default_to_config() -> None:
    cfg = {"tasks": {"train": True, "gather": False}}
    w = InstanceWorker(_inst(), cfg, threading.Event(), lambda _i, _m: None)
    assert w._enabled("train") is True
    assert w._enabled("gather") is False


def test_character_tasks_override_instance_flags() -> None:
    cfg = {"tasks": {"train": True}}
    w = InstanceWorker(
        _inst(), cfg, threading.Event(), lambda _i, _m: None, task_flags={"train": False}
    )
    assert w._enabled("train", {"tasks": {"train": True}}) is True


class _FakeCtx:
    def __init__(self, *, in_city: bool, go_city_ok: bool = True) -> None:
        self.instance_cfg = {"building_points": {}}
        self.config = {}
        self.matcher = None
        self.last_screenshot = None
        self.logs: list[str] = []
        self.go_city_called = False
        self.prepare_called = False
        self._in_city = in_city
        self._go_city_ok = go_city_ok

    def log(self, msg: str) -> None:
        self.logs.append(msg)

    def is_train_panel(self, shot) -> bool:
        return False

    def is_in_city(self, shot=None) -> bool:
        return self._in_city

    def go_city(self) -> bool:
        self.go_city_called = True
        self._in_city = self._go_city_ok
        return self._go_city_ok

    def wait(self, _s: float) -> None:
        pass

    def shot(self, refresh: bool = False):
        return None

    def prepare_city_view(self, *, zoom=None) -> bool:
        self.prepare_called = True
        return True


def test_train_returns_to_city_before_training() -> None:
    # Começa no mapa: precisa ir para a cidade antes de qualquer preparo de treino
    ctx = _FakeCtx(in_city=False, go_city_ok=True)
    TrainTask().run(None, ctx)
    assert ctx.go_city_called is True
    assert ctx.prepare_called is True
    assert any("não estou na cidade" in m for m in ctx.logs)


def test_train_aborts_when_city_is_unreachable() -> None:
    ctx = _FakeCtx(in_city=False, go_city_ok=False)
    assert TrainTask().run(None, ctx) is False
    assert ctx.go_city_called is True
    assert ctx.prepare_called is False
    assert any("não consegui voltar para a cidade" in m for m in ctx.logs)


def test_worker_command_includes_serve_and_instance() -> None:
    from src.cli import worker_command

    cmd = worker_command("leidian1", "gather,popups")
    assert "--serve" in cmd
    assert cmd[cmd.index("--serve") + 1] == "leidian1"
    assert "--only" in cmd
    assert cmd[cmd.index("--only") + 1] == "gather,popups"


def test_worker_command_once_flag() -> None:
    from src.cli import worker_command

    cmd = worker_command("leidian0", "popups,gather", once=True)
    assert "--once" in cmd
    assert cmd[cmd.index("--only") + 1] == "popups,gather"
    # sem once o comando antigo continua igual
    assert "--once" not in worker_command("leidian0", "popups")


def test_run_all_sequential_uses_orchestrator_with_enabled_instances(monkeypatch) -> None:
    """Com sequential_instances=True, --run-all delega ao orquestrador sequencial."""
    import src.cli as cli
    import src.engine.sequential as seq

    instances = [_inst("leidian0", 0), _inst("leidian1", 1)]
    monkeypatch.setattr(cli, "_instances", lambda _config: instances)
    seen: dict = {}

    def fake_rounds(targets, config, **kwargs):
        seen["targets"] = [t[0].name for t in targets]
        seen["only"] = [t[1] for t in targets]
        seen["config"] = config
        return 1

    monkeypatch.setattr(seq, "run_sequential_rounds", fake_rounds)
    cfg = {
        "sequential_instances": True,
        "instances": {"leidian0": {"enabled": True}, "leidian1": {"enabled": False}},
    }
    assert cli.cmd_run_all(cfg, 1) == 0
    assert seen["targets"] == ["leidian0"]
    assert seen["only"] == [None]


def test_run_all_spawns_one_process_per_enabled_instance(monkeypatch) -> None:
    """Multi-instância em processos: um Popen por instância habilitada."""
    import src.cli as cli

    instances = [_inst("leidian0", 0), _inst("leidian1", 1)]
    monkeypatch.setattr(cli, "_instances", lambda _config: instances)

    calls: list[list[str]] = []

    class _FakeProc:
        pid = 12345

        def __init__(self, cmd):
            self.cmd = cmd
            self.stdout = None

        def poll(self):
            return 0  # termina imediatamente

        def terminate(self):
            pass

        def wait(self, timeout=None):
            return 0

        def kill(self):
            pass

    def fake_popen(cmd, **kwargs):
        calls.append(list(cmd))
        return _FakeProc(cmd)

    monkeypatch.setattr(cli.subprocess, "Popen", fake_popen)
    cfg = {
        "instances": {
            "leidian0": {"enabled": True},
            "leidian1": {"enabled": False},
        }
    }
    rc = cli.cmd_run_all(cfg, 1)
    assert rc == 0
    assert len(calls) == 1
    assert "--serve" in calls[0]
    assert calls[0][calls[0].index("--serve") + 1] == "leidian0"


def test_run_all_includes_all_enabled_instances(monkeypatch) -> None:
    import src.cli as cli

    instances = [_inst("leidian0", 0), _inst("leidian1", 1)]
    monkeypatch.setattr(cli, "_instances", lambda _config: instances)
    spawned: list[str] = []

    class _FakeProc:
        pid = 999

        def __init__(self, cmd):
            self.cmd = cmd
            self.stdout = None

        def poll(self):
            return 0

        def terminate(self):
            pass

        def wait(self, timeout=None):
            return 0

        def kill(self):
            pass

    def fake_popen(cmd, **kwargs):
        spawned.append(cmd[cmd.index("--serve") + 1])
        return _FakeProc(cmd)

    monkeypatch.setattr(cli.subprocess, "Popen", fake_popen)
    cfg = {"instances": {"leidian0": {"enabled": True}, "leidian1": {"enabled": True}}}
    assert cli.cmd_run_all(cfg, 1) == 0
    assert spawned == ["leidian0", "leidian1"]


def test_prepare_city_view_goes_to_city_even_with_gather_enabled() -> None:
    """Regressão: gather ligado + upgrade desligado não pode pular o go_city."""
    shot = np.zeros((720, 1280, 3), dtype=np.uint8)

    class _Dev:
        def screenshot(self):
            return shot

    ctx = TaskContext(
        device=_Dev(),  # type: ignore[arg-type]
        matcher=None,  # type: ignore[arg-type]
        config={"tasks": {"gather": True, "upgrade": False}},
        instance_cfg={},
        log=lambda _m: None,
    )
    state = {"in_city": False, "go_city_calls": 0, "scans": 0}
    ctx.is_loading_screen = lambda *_a, **_k: False  # type: ignore[method-assign]
    ctx.has_blocking_overlay = lambda *_a, **_k: False  # type: ignore[method-assign]
    ctx.is_in_city = lambda *_a, **_k: state["in_city"]  # type: ignore[method-assign]

    def _go_city() -> bool:  # type: ignore[no-untyped-def]
        state["go_city_calls"] += 1
        state["in_city"] = True
        return True

    ctx.go_city = _go_city  # type: ignore[method-assign]
    ctx.auto_scan_buildings = lambda overwrite=False: state.__setitem__("scans", state["scans"] + 1)  # type: ignore[method-assign]
    ctx._apply_city_zoom = lambda: True  # type: ignore[method-assign]

    assert ctx.prepare_city_view(zoom=False) is True
    assert state["go_city_calls"] == 1
