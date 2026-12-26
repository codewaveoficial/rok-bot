"""Worker explica por que um módulo não rodou (sem repetir o mesmo motivo)."""

from __future__ import annotations

from src.engine.worker import InstanceWorker
from src.tasks import TASKS


class _Matcher:
    def __init__(self, names):
        self._names = set(names)

    def has_template(self, name):
        return name in self._names


class _Ctx:
    def __init__(self, templates=()):
        self.matcher = _Matcher(templates)
        self.instance_cfg = {"building_points": {}}


def _worker(config=None):
    return InstanceWorker.__new__(InstanceWorker)


def _task(name):
    return next(t for t in TASKS if t.name == name)


def test_blocked_reason_names_the_missing_bit():
    w = _worker({"barbarians": {"min_level": 1}})
    w._blocked_logged = {}
    w.log = lambda msg: w.__dict__.setdefault("lines", []).append(msg)
    w._log_task_blocked(_task("upgrade"), _Ctx())
    assert w.lines and "Prefeitura" in w.lines[0]


def test_blocked_reason_is_logged_once_per_reason():
    w = _worker({"barbarians": {"min_level": 1}})
    w._blocked_logged = {}
    w.log = lambda msg: w.__dict__.setdefault("lines", []).append(msg)
    ctx = _Ctx()
    w._log_task_blocked(_task("research"), ctx)
    w._log_task_blocked(_task("research"), ctx)
    assert len(w.lines) == 1


def test_no_blocker_falls_back_to_generic_message():
    w = _worker({"barbarians": {"min_level": 1}})
    w._blocked_logged = {}
    w.log = lambda msg: w.__dict__.setdefault("lines", []).append(msg)
    w._log_task_blocked(_task("gather"), _Ctx())
    assert w.lines == ["… Coleta no mapa: condição ainda não pronta"]


def test_ready_module_logs_nothing():
    w = _worker({"barbarians": {"min_level": 1}})
    w._blocked_logged = {}
    w.log = lambda msg: w.__dict__.setdefault("lines", []).append(msg)
    w._log_task_blocked(_task("city_collect"), _Ctx())
    assert w.lines == ["… Coletar recursos da cidade: condição ainda não pronta"]
