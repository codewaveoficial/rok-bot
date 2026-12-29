from __future__ import annotations

import threading
import time

from src.adb.ldplayer import EmulatorInstance
from src.engine.characters import ensure_characters, sync_star_characters
from src.engine.worker import InstanceWorker
from src.tasks.switch_character import StarDiscovery
from src.vision.character_ui import CharacterCard


def _card(name: str, *, star: bool = True, active: bool = False, y: int = 0) -> CharacterCard:
    return CharacterCard(
        x=179,
        y=y,
        w=452,
        h=116,
        name=name,
        is_star=star,
        is_active=active,
    )


class _Ctx:
    instance_cfg = {}

    def __init__(self, cfg: dict | None = None) -> None:
        self.instance_cfg = cfg or {}

    def aborted(self) -> bool:
        return False


class _SwitchStub:
    def __init__(self, *, discovery=None, switch_ok: bool = True) -> None:
        self.discovery = discovery
        self.switch_ok = switch_ok
        self.switch_calls: list[str] = []
        self.closed = 0

    def discover_stars(self, ctx):
        return self.discovery

    def switch_to(self, ctx, target, *, verify: bool = True) -> bool:
        self.switch_calls.append(target.name)
        return self.switch_ok

    def _close_to_city(self, ctx) -> bool:
        self.closed += 1
        return True


def _worker(instance_cfg: dict | None = None) -> tuple[InstanceWorker, list[str]]:
    inst = EmulatorInstance(
        name="leidian0",
        display_name="Farm_1",
        adb_port=5555,
        width=1280,
        height=720,
        dpi=240,
    )
    cfg = {"tasks": {"popups": True}, "instances": {"leidian0": instance_cfg or {}}}
    logs: list[str] = []
    worker = InstanceWorker(inst, cfg, threading.Event(), lambda _i, m: logs.append(m))
    return worker, logs


def test_init_starts_on_first_star_when_already_active() -> None:
    worker, logs = _worker()
    stub = _SwitchStub(
        discovery=StarDiscovery(
            stars=[_card("rksA001", active=True), _card("RKS Murok 2")],
            active=_card("rksA001", active=True),
            expected=2,
            complete=True,
        )
    )
    worker.switch_task = stub
    cfg = {"city_hall": 1, "characters": [{"id": "char_1", "label": "LDPlayer", "enabled": True}]}

    worker._init_character_rotation(_Ctx(), cfg)

    assert stub.switch_calls == []
    assert [c["label"] for c in cfg["characters"][:2]] == ["rksA001", "RKS Murok 2"]
    assert cfg["active_character_id"] == cfg["characters"][0]["id"]
    assert worker._rotation_index == 0
    assert len(worker._rotation_targets) == 2
    assert any("já está ativo" in line for line in logs)


def test_init_switches_to_first_star_when_another_is_active() -> None:
    worker, logs = _worker()
    murok = _card("RKS Murok 2", active=True)
    stub = _SwitchStub(
        discovery=StarDiscovery(
            stars=[_card("rksA001"), murok],
            active=murok,
            expected=2,
            complete=True,
        )
    )
    worker.switch_task = stub
    cfg = {"city_hall": 1, "characters": [{"id": "char_1", "label": "LDPlayer", "enabled": True}]}

    worker._init_character_rotation(_Ctx(), cfg)

    assert stub.switch_calls == ["rksA001"]
    assert cfg["active_character_id"] == cfg["characters"][0]["id"]
    assert not worker._rotation_abort
    assert any("trocando para o primeiro" in line for line in logs)


def test_init_aborts_rotation_when_first_switch_not_confirmed() -> None:
    worker, logs = _worker()
    murok = _card("RKS Murok 2", active=True)
    stub = _SwitchStub(
        discovery=StarDiscovery(
            stars=[_card("rksA001"), murok],
            active=murok,
            expected=2,
            complete=True,
        ),
        switch_ok=False,
    )
    worker.switch_task = stub
    cfg = {"city_hall": 1, "characters": [{"id": "char_1", "label": "LDPlayer", "enabled": True}]}

    worker._init_character_rotation(_Ctx(), cfg)

    assert worker._rotation_abort
    assert worker._rotation_targets == []
    # O personagem ativo conhecido (Murok) continua sendo o config ativo.
    assert cfg["active_character_id"] == cfg["characters"][1]["id"]
    assert cfg["characters"][1]["label"] == "RKS Murok 2"
    assert any("não confirmei a troca" in line for line in logs)


def test_init_falls_back_to_current_without_stars_or_incomplete_list() -> None:
    for discovery in (
        StarDiscovery(stars=[], active=None, expected=0, complete=True),
        StarDiscovery(
            stars=[_card("rksA001")],
            active=None,
            expected=2,
            complete=False,
        ),
        None,
    ):
        worker, logs = _worker()
        worker.switch_task = _SwitchStub(discovery=discovery)
        cfg = {
            "city_hall": 1,
            "active_character_id": "char_1",
            "characters": [{"id": "char_1", "label": "LDPlayer", "enabled": True}],
        }
        worker._init_character_rotation(_Ctx(), cfg)

        assert worker._rotation_targets == []
        assert not worker._rotation_abort
        assert cfg["active_character_id"] == "char_1"
        assert [c["label"] for c in cfg["characters"]] == ["LDPlayer"]


def test_advance_switches_next_then_returns_to_first_and_resets_state() -> None:
    worker, logs = _worker()
    stub = _SwitchStub()
    worker.switch_task = stub
    cfg = {"characters": [{"id": "a"}, {"id": "b"}], "active_character_id": "a"}
    worker._rotation_targets = [
        (_card("rksA001"), cfg["characters"][0]),
        (_card("RKS Murok 2"), cfg["characters"][1]),
    ]
    worker._rotation_index = 0
    worker._task_next_run["train"] = time.monotonic() + 999
    worker.city_zoom_on = True
    worker.city_view_ready = True

    result = worker._advance_character_rotation(_Ctx(), cfg, "rksA001")

    assert result == "switched"
    assert stub.switch_calls == ["RKS Murok 2"]
    assert worker._rotation_index == 1
    assert cfg["active_character_id"] == "b"
    # Cooldown/zoom do personagem anterior não vazam para o próximo.
    assert worker._task_next_run == {}
    assert worker.city_zoom_on is None
    assert worker.city_view_ready is False

    worker._task_next_run["train"] = time.monotonic() + 999
    result = worker._advance_character_rotation(_Ctx(), cfg, "RKS Murok 2")

    assert result == "finished"
    assert stub.switch_calls == ["RKS Murok 2", "rksA001"]
    assert worker._rotation_index == 0
    assert cfg["active_character_id"] == "a"
    assert worker._task_next_run == {}
    assert any("todos os 2 personagem(ns) ESTRELA passaram" in line for line in logs)


def test_advance_aborts_when_switch_not_confirmed() -> None:
    worker, _logs = _worker()
    stub = _SwitchStub(switch_ok=False)
    worker.switch_task = stub
    cfg = {"characters": [{"id": "a"}, {"id": "b"}], "active_character_id": "a"}
    worker._rotation_targets = [
        (_card("rksA001"), cfg["characters"][0]),
        (_card("RKS Murok 2"), cfg["characters"][1]),
    ]

    result = worker._advance_character_rotation(_Ctx(), cfg, "rksA001")

    assert result == "abort"
    assert worker._rotation_abort
    # Não declara o próximo como ativo sem ✓ verde confirmado.
    assert cfg["active_character_id"] == "a"
    assert worker._rotation_index == 0


def test_sync_star_characters_reuses_config_and_orders_by_game() -> None:
    cfg = {
        "label": "Conta",
        "city_hall": 7,
        "building_points": {"city_hall": [0.4, 0.3]},
        "characters": [
            {"id": "char_1", "label": "Conta", "enabled": True, "city_hall": 7},
            {"id": "murok", "label": "RKS Murok 2", "enabled": True, "city_hall": 16},
        ],
    }
    entries = sync_star_characters(
        cfg,
        ["rksA001", "RKS Murok 2"],
        active_name="RKS Murok 2",
    )

    assert [e["label"] for e in entries] == ["rksA001", "RKS Murok 2"]
    assert entries[0]["city_hall"] == 7  # herdou o default da instância
    assert entries[0]["building_points"] == {"city_hall": [0.4, 0.3]}
    assert entries[1]["id"] == "murok"  # entrada existente reaproveitada
    assert entries[1]["city_hall"] == 16
    assert [c["label"] for c in cfg["characters"]] == [
        "rksA001",
        "RKS Murok 2",
        "Conta",  # entrada antiga preservada, mas fora da rotação
    ]
    assert cfg["active_character_id"] == "murok"
    assert all(e.get("star") for e in entries)


def test_sync_tolerates_ocr_name_noise_and_empty_list() -> None:
    cfg = {
        "characters": [
            {"id": "gov", "label": "Governador2344405", "enabled": True},
            {"id": "rks", "label": "rksA001", "enabled": True},
        ]
    }
    entries = sync_star_characters(
        cfg,
        ["Governador23444040", "rksA001 o"],
        active_name=None,
    )
    assert [e["id"] for e in entries] == ["gov", "rks"]
    assert cfg["active_character_id"] == "gov"  # sem ✓: começa pelo primeiro

    before = list(cfg["characters"])
    assert sync_star_characters(cfg, []) == []
    assert cfg["characters"] == before
    assert ensure_characters(cfg) is cfg["characters"]


def test_worker_rotation_flags_are_off_by_default() -> None:
    worker, _ = _worker()
    assert worker._auto_characters is False
    assert worker._rotation_targets == []
    assert worker._rotation_ready is False
