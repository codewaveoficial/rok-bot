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


class _ScreenCtx:
    """Ctx mínimo para o portão de ciclo (sem ADB/OCR)."""

    def __init__(
        self,
        *,
        city: bool = True,
        on_map: bool = False,
        loading: bool = False,
        overlay: bool = False,
        blocks: list[str] | None = None,
    ) -> None:
        self.city = city
        self.on_map = on_map
        self.loading = loading
        self.overlay = overlay
        self.cycle_blocks = list(blocks or [])

    def shot(self, refresh: bool = False):
        return object()

    def is_loading_screen(self, shot=None) -> bool:
        return self.loading

    def is_loading_or_splash(self, shot=None) -> bool:
        return self.loading

    def is_verification(self, shot=None):
        return (False, "")

    def _looks_like_overlay(self, shot) -> bool:
        return self.overlay

    def is_in_city(self, shot=None) -> bool:
        return self.city

    def is_on_map(self, shot=None) -> bool:
        return self.on_map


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


def test_init_starts_on_active_star_without_switching_before_tasks() -> None:
    """A estrela já ativa roda as tarefas ANTES de qualquer troca.

    A ordem começa nela e segue em círculo; a volta final é para a primeira
    estrela da lista (rksA001), não para a que estava ativa.
    """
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

    assert stub.switch_calls == []
    assert [card.name for card, _entry in worker._rotation_targets] == [
        "RKS Murok 2",
        "rksA001",
    ]
    assert cfg["active_character_id"] == cfg["characters"][1]["id"]
    assert not worker._rotation_abort
    assert worker._rotation_first_pair is not None
    assert worker._rotation_first_pair[0].name == "rksA001"
    assert any("antes de trocar" in line or "começo por ele" in line for line in logs)


def test_init_starts_on_active_f2_with_nearly_identical_names() -> None:
    """Ativo = F2, nomes "... F1"/"... F2": não pode confundir com o F1."""
    worker, logs = _worker()
    f1 = _card("[-FD-]fDKing F1")
    f2 = _card("[-FD-]fDKing F2", active=True)
    stub = _SwitchStub(
        discovery=StarDiscovery(stars=[f1, f2], active=f2, expected=2, complete=True)
    )
    worker.switch_task = stub
    cfg = {"city_hall": 1, "characters": [{"id": "char_1", "label": "LDPlayer", "enabled": True}]}

    worker._init_character_rotation(_Ctx(), cfg)

    assert stub.switch_calls == []
    assert [card.name[-2:] for card, _entry in worker._rotation_targets] == ["F2", "F1"]
    assert worker._rotation_targets[0][1]["label"].endswith("F2")
    assert cfg["active_character_id"] == worker._rotation_targets[0][1]["id"]
    assert any("F2" in line and "já está ativo" in line for line in logs)


def test_init_aborts_rotation_when_first_switch_not_confirmed() -> None:
    worker, logs = _worker()
    stub = _SwitchStub(
        discovery=StarDiscovery(
            stars=[_card("rksA001"), _card("RKS Murok 2")],
            active=None,  # ativo normal/desconhecido: precisa trocar para a 1ª
            expected=2,
            complete=True,
        ),
        switch_ok=False,
    )
    worker.switch_task = stub
    cfg = {
        "city_hall": 1,
        "active_character_id": "char_1",
        "characters": [{"id": "char_1", "label": "LDPlayer", "enabled": True}],
    }

    worker._init_character_rotation(_Ctx(), cfg)

    assert worker._rotation_abort
    assert worker._rotation_targets == []
    assert stub.switch_calls == ["rksA001"]
    assert cfg["active_character_id"] == "char_1"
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


def test_rotation_starting_on_active_second_star_finishes_on_first() -> None:
    worker, logs = _worker()
    stub = _SwitchStub()
    worker.switch_task = stub
    murok = _card("RKS Murok 2", active=True)
    worker.switch_task = _SwitchStub(
        discovery=StarDiscovery(
            stars=[_card("rksA001"), murok],
            active=murok,
            expected=2,
            complete=True,
        )
    )
    stub = worker.switch_task
    cfg = {"city_hall": 1, "characters": [{"id": "char_1", "label": "LDPlayer", "enabled": True}]}
    worker._init_character_rotation(_Ctx(), cfg)

    # B (ativo) primeiro, A depois; nenhuma troca antes das tarefas de B.
    assert stub.switch_calls == []
    assert [c.name for c, _e in worker._rotation_targets] == ["RKS Murok 2", "rksA001"]
    res = worker._advance_character_rotation(_Ctx(), cfg, "RKS Murok 2")
    assert res == "switched"
    assert stub.switch_calls == ["rksA001"]
    assert cfg["active_character_id"] == cfg["characters"][0]["id"]

    # Depois de A (que já é a primeira da lista), encerra na primeira.
    res = worker._advance_character_rotation(_Ctx(), cfg, "rksA001")
    assert res == "finished"
    assert stub.switch_calls == ["rksA001", "rksA001"]
    assert cfg["active_character_id"] == cfg["characters"][0]["id"]
    # Próxima rodada (modo sem --once) recomeça pela primeira da lista.
    assert [c.name for c, _e in worker._rotation_targets] == ["rksA001", "RKS Murok 2"]


def test_auto_cycle_gate_requires_clean_game_screen_and_no_task_blocks() -> None:
    worker, _logs = _worker()

    assert worker._auto_cycle_incomplete_reasons(_ScreenCtx(city=True)) == []
    assert worker._auto_cycle_incomplete_reasons(_ScreenCtx(city=False, on_map=True)) == []
    assert worker._auto_cycle_incomplete_reasons(_ScreenCtx(loading=True))
    assert worker._auto_cycle_incomplete_reasons(_ScreenCtx(overlay=True))
    assert worker._auto_cycle_incomplete_reasons(_ScreenCtx(city=False, on_map=False))
    # Bloqueios de tarefas (vista indisponível/erro) vencem até uma tela limpa.
    reasons = worker._auto_cycle_incomplete_reasons(
        _ScreenCtx(city=True, blocks=["Aliança (ajuda): vista da cidade indisponível"])
    )
    assert reasons == ["Aliança (ajuda): vista da cidade indisponível"]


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


def test_sync_active_picks_best_name_match_not_first_similar() -> None:
    """Ativo F2 com nomes quase iguais: o melhor match é o F2, não o F1."""
    cfg = {
        "characters": [
            {"id": "f1", "label": "[-FD-]fDKing F1", "enabled": True},
            {"id": "f2", "label": "[-FD-]fDKing F2", "enabled": True},
        ]
    }
    entries = sync_star_characters(
        cfg,
        ["[-FD-]fDKing F1", "[-FD-]fDKing F2"],
        active_name="[-FD-]fDKing F2",
    )
    assert [e["id"] for e in entries] == ["f1", "f2"]
    assert cfg["active_character_id"] == "f2"


def test_worker_rotation_flags_are_off_by_default() -> None:
    worker, _ = _worker()
    assert worker._auto_characters is False
    assert worker._rotation_targets == []
    assert worker._rotation_ready is False
