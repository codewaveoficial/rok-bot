"""Construções MVP: leitura fail-closed do painel + cadeia do planner (frames reais)."""

from __future__ import annotations

from pathlib import Path

import cv2

from src.tasks.upgrade import UpgradeTask
from src.vision.upgrade_flow import (
    ActionButton,
    building_for_name,
    classify_upgrade_panel,
    find_build_timer,
    find_radial_green_button,
    parse_title,
    read_panel_title,
    read_upgrade_panel,
)

FIX = Path(__file__).resolve().parent / "fixtures"


def _load(name: str):
    img = cv2.imread(str(FIX / name), cv2.IMREAD_COLOR)
    assert img is not None, name
    return cv2.cvtColor(img, cv2.COLOR_BGR2RGB)


def test_prefeitura_panel_ir_is_detected() -> None:
    panel = read_upgrade_panel(_load("upgrade_panel_ir_l1.png"))
    assert panel.state == "ir"
    assert panel.building == "city_hall"
    assert panel.target_level == 17
    assert panel.ir is not None
    assert panel.allow is None
    assert "hospital" in panel.status


def test_hospital_ready_panel_picks_aprimorar_not_instant() -> None:
    panel = read_upgrade_panel(_load("upgrade_panel_ready_hospital_l1.png"))
    assert panel.state == "ready"
    assert panel.building == "hospital"
    assert panel.target_level == 15
    assert panel.allow is not None
    assert "aprimor" in panel.allow.text
    # O botão laranja "Instantâneo" não entra na lista de ações (nunca é allow).
    assert all(b.kind != "instant" for b in panel.buttons)
    assert panel.allow.x > 900 and panel.allow.y > 500


def test_radial_green_detected_and_in_progress_has_none() -> None:
    assert find_radial_green_button(_load("upgrade_cityhall_radial2_l1.png")) is not None
    assert find_radial_green_button(_load("upgrade_cityhall_radial_l1.png")) is not None
    assert find_radial_green_button(_load("upgrade_cityhall_ir_to_hospital_radial_l1.png")) is not None
    # Em obra: radial só tem Info + laranja de acelerar → sem seta verde.
    assert find_radial_green_button(_load("upgrade_radial_inprogress_l1.png")) is None


def test_timer_after_start_is_evidence() -> None:
    after = _load("upgrade_after_start_hospital_l1.png")
    assert find_build_timer(after, (641, 516)) is not None
    after_barracks = _load("upgrade_after_start_barracks_l1.png")
    assert find_build_timer(after_barracks, (641, 516)) == "11:10:33"
    assert find_build_timer(_load("upgrade_cityhall_radial2_l1.png"), (536, 359)) is None
    assert find_build_timer(_load("upgrade_panel_ready_hospital_l1.png"), (641, 516)) is None


def test_queue_full_and_denied_win_over_allow() -> None:
    allow = ActionButton("allow", 900, 550, "Aprimorar")
    ir = ActionButton("ir", 860, 570, "Ir")
    deny = ActionButton("deny", 900, 550, "Comprar")
    title = "Aprimorar Prefeitura para o nível 17"
    assert classify_upgrade_panel(title, [allow], "Construtores ocupados").state == "queue_full"
    assert classify_upgrade_panel(title, [allow, deny], "Nível 16 → 17").state == "denied"
    assert classify_upgrade_panel(title, [allow, ir]).state == "ir"
    assert classify_upgrade_panel("Acelerar Hospital", [allow]).state == "in_progress"
    assert classify_upgrade_panel(title, [allow], expected_building="hospital").state == "other_building"
    assert classify_upgrade_panel("", [allow]).state == "unknown"
    assert classify_upgrade_panel(title, []).state == "unknown"


def test_planner_chain_excludes_fillers() -> None:
    from src.planner.city_hall import rush_chain

    chain = rush_chain(16)
    ids = [p.building for p in chain]
    assert ids[-1] == "city_hall"
    assert "hospital" in ids
    assert "academy" not in ids and "barracks" not in ids


class _ChainCtx:
    """Ctx fake roteirizado: cada toque troca o frame para o próximo estado real."""

    def __init__(self, frames: list, *, radial_pref) -> None:
        import numpy as np

        self._frames = list(frames)
        self._frame = radial_pref
        self.taps: list[tuple[int, int, str]] = []
        self.logs: list[str] = []
        self.config = {"modules": {"upgrade": {"use_zoom": True}}, "game_language": "pt"}
        self.instance_cfg = {
            "city_hall": 16,
            "building_points": {"city_hall": [0.46875, 0.3472]},
            "characters": [],
        }
        self.last_screenshot = None
        self.device = self._Dev(self)
        self._np = np

    class _Dev:
        def __init__(self, outer) -> None:
            self.outer = outer

        def back(self) -> str:
            return "ok"

    def shot(self, refresh: bool = False):
        return self._frame

    def wait(self, _s: float) -> None:
        pass

    def log(self, msg: str) -> None:
        self.logs.append(msg)

    def aborted(self) -> bool:
        return False

    def is_loading_screen(self, shot=None) -> bool:
        return False

    def prepare_city_view(self, zoom: bool | None = None) -> bool:
        return True

    def go_map(self) -> bool:
        return True

    def go_city(self) -> bool:
        return True

    def click_building(self, name: str) -> bool:
        assert name == "city_hall"
        return True

    def tap_xy(self, x: int, y: int, label: str = "tap", **kw) -> bool:
        self.taps.append((x, y, label))
        if self._frames:
            self._frame = self._frames.pop(0)
        return True


def test_full_chain_prefeitura_to_hospital_start() -> None:
    """Cidade → Prefeitura radial → painel Ir → Hospital radial → painel → Aprimorar → timer."""
    ctx = _ChainCtx(
        frames=[
            _load("upgrade_panel_ir_l1.png"),  # após seta da Prefeitura
            _load("upgrade_cityhall_ir_to_hospital_radial_l1.png"),  # após Ir
            _load("upgrade_panel_ready_hospital_l1.png"),  # após seta do Hospital
            _load("upgrade_after_start_hospital_l1.png"),  # após Aprimorar
        ],
        radial_pref=_load("upgrade_cityhall_radial2_l1.png"),
    )
    ok = UpgradeTask().run(ctx.shot(), ctx)  # type: ignore[arg-type]
    assert ok is True
    labels = [t[2] for t in ctx.taps]
    assert any("seta nível (Prefeitura)" in l for l in labels)
    assert any(l == "Ir (pré-requisito)" for l in labels)
    assert any("seta nível (pré-requisito)" in l for l in labels)
    assert any(l == "Aprimorar (seguro)" for l in labels)
    # Nunca clicou em Instantâneo/Acelerar/Comprar: o único tap da direita é o allow.
    assert sum(1 for _x, _y, l in ctx.taps if l == "Aprimorar (seguro)") == 1
    assert any("obra iniciada" in line for line in ctx.logs)
    assert any("pré-requisito da lista direta do planner" in line for line in ctx.logs)


def test_in_progress_prefeitura_stops_without_clicks() -> None:
    """Se a Prefeitura já está em obra (sem seta verde), não clica em nada."""
    ctx = _ChainCtx(
        frames=[],
        radial_pref=_load("upgrade_radial_inprogress_l1.png"),
    )
    ok = UpgradeTask().run(ctx.shot(), ctx)  # type: ignore[arg-type]
    assert ok is False
    assert ctx.taps == []
    assert any("sem seta verde" in line for line in ctx.logs)


def test_recursive_chain_follows_barracks_outside_planner() -> None:
    """Cadeia real: Prefeitura → Hospital 16 → Quartel 11 (fora da lista direta)."""
    ctx = _ChainCtx(
        frames=[
            _load("upgrade_panel_ir_l1.png"),  # seta Prefeitura → painel 16→17 (Ir)
            _load("upgrade_cityhall_ir_to_hospital_radial_l1.png"),  # Ir → radial Hospital
            _load("upgrade_panel_hospital_16_ir_l1.png"),  # seta Hospital → painel 15→16 (Ir)
            _load("upgrade_cityhall_ir_to_hospital_radial_l1.png"),  # Ir → radial Quartel (proxy)
            _load("upgrade_panel_barracks_11_ready_l1.png"),  # seta Quartel → painel 10→11 (pronto)
            _load("upgrade_after_start_barracks_l1.png"),  # Aprimorar → timer 11:10:33
        ],
        radial_pref=_load("upgrade_cityhall_radial2_l1.png"),
    )
    ok = UpgradeTask().run(ctx.shot(), ctx)  # type: ignore[arg-type]
    assert ok is True
    assert any("fora da lista direta do planner" in line for line in ctx.logs)
    assert any("seguindo a cadeia real do jogo" in line for line in ctx.logs)
    assert any("Ir abriu barracks" in line for line in ctx.logs)
    assert any("obra iniciada em barracks" in line for line in ctx.logs)
    assert sum(1 for _x, _y, l in ctx.taps if l == "Aprimorar (seguro)") == 1
    assert sum(1 for _x, _y, l in ctx.taps if l == "Ir (pré-requisito)") == 2


def test_can_run_requires_point_and_target() -> None:
    task = UpgradeTask()
    ctx = _ChainCtx(frames=[], radial_pref=_load("upgrade_cityhall_radial2_l1.png"))
    assert task.can_run(ctx.shot(), ctx) is True  # type: ignore[arg-type]
    ctx.instance_cfg["building_points"] = {}
    assert task.can_run(ctx.shot(), ctx) is False  # type: ignore[arg-type]
    ctx.instance_cfg["building_points"] = {"city_hall": [0.46, 0.34]}
    ctx.instance_cfg["city_hall"] = 25
    assert task.can_run(ctx.shot(), ctx) is False  # type: ignore[arg-type]


def test_building_names_from_user_list_are_recognized() -> None:
    """Lista de 30/12: o jogo mostra "Taberna" (com B) e "Pedreira"; antes o
    mapa só tinha "taverna" (com V) e não conhecia Pedreira/Fazenda/etc."""
    cases = {
        "Taberna": "tavern",
        "Taverna": "tavern",
        "Pedreira": "quarry",
        "Fazenda": "farm",
        "Madeireira": "lumber_mill",
        "Serraria": "lumber_mill",
        "Mina de Ouro": "gold_mine",
        "Muralha": "wall",
        "Armazém": "storehouse",
        "Quartel": "barracks",
        "Estábulo": "stable",
        "Campo de Arqueiros": "archery_range",
        "Oficina de Cerco": "siege_workshop",
        "Hospital": "hospital",
        "Academia": "academy",
        "Centro de Aliança": "alliance_center",
        "Posto de Comércio": "trading_post",
        "Campo de Escoteiros": "scout_camp",
    }
    for pt, building in cases.items():
        assert building_for_name(pt) == building, pt
    assert parse_title("Aprimorar Taberna para o nível 6") == ("tavern", 6)
    assert parse_title("Aprimorar Pedreira para o nível 6") == ("quarry", 6)
    assert parse_title("Aprimorar Fazenda para o nível 7") == ("farm", 7)


def test_taberna_and_pedreira_panels_classify_as_expected() -> None:
    ir = ActionButton("ir", 862, 574, "Ir")
    panel = classify_upgrade_panel(
        "Aprimorar Taberna para o nível 6", [ir], "Nível 6 Pedreira"
    )
    assert panel.building == "tavern"
    assert panel.target_level == 6
    assert panel.state == "ir"

    allow = ActionButton("allow", 989, 590, "Aprimorar")
    ready = classify_upgrade_panel(
        "Aprimorar Pedreira para o nível 6", [allow], "Nível 5 → 6"
    )
    assert ready.building == "quarry"
    assert ready.target_level == 6
    assert ready.state == "ready"


def test_full_requirements_table_matches_user_list() -> None:
    from src.planner.city_hall import full_requirements

    def mapping(n: int) -> dict[str, int]:
        return {p.building: p.level for p in full_requirements(n)}

    assert mapping(2) == {
        "lumber_mill": 1,
        "archery_range": 1,
        "scout_camp": 1,
    }
    assert mapping(6) == {
        "quarry": 5,
        "tavern": 5,
        "wall": 5,
        "scout_camp": 5,
    }
    assert mapping(7) == {
        "quarry": 6,
        "tavern": 6,
        "wall": 6,
        "storehouse": 6,
    }
    assert mapping(17) == {
        "quarry": 16,
        "tavern": 16,
        "wall": 16,
        "farm": 16,
        "barracks": 16,
        "hospital": 16,
    }
    assert mapping(25) == {
        "quarry": 24,
        "tavern": 24,
        "wall": 24,
        "gold_mine": 24,
        "trading_post": 24,
    }
    # Todos os alvos 2..25 existem, sem repetição, no nível alvo-1 (conforme a
    # lista: Quarry/Tavern/Muralha e os demais prédios exigidos).
    for target in range(2, 26):
        items = full_requirements(target)
        ids = [p.building for p in items]
        assert ids, target
        assert len(ids) == len(set(ids)), target
        assert all(p.level == target - 1 for p in items), (target, items)


def test_live_prefeitura_6_to_7_title_is_read_with_tight_roi() -> None:
    """Frame ao vivo de 30/12: a ROI larga volta vazia; a estreita lê o título."""
    shot = _load("upgrade_cityhall_6to7_live.png")
    title = read_panel_title(shot)
    assert "prefeitura" in title and "nivel 7" in title
    panel = read_upgrade_panel(shot, title=title)
    assert panel.building == "city_hall"
    assert panel.target_level == 7
    assert panel.state == "ir"


def test_stale_config_is_corrected_from_panel_and_chain_is_validated() -> None:
    """Config da leidian1 dizia CH16, mas o painel ao vivo mostra Prefeitura
    nv.6 → 7. O bot corrige em memória e valida a cadeia contra a lista
    completa da Prefeitura: um Hospital (fora de quarry/tavern/wall/storehouse
    para o CH7) não pode ser seguido."""
    ctx = _ChainCtx(
        frames=[
            _load("upgrade_cityhall_6to7_live.png"),  # Prefeitura 6→7 (Ir)
            _load("upgrade_cityhall_ir_to_hospital_radial_l1.png"),  # após Ir
            _load("upgrade_panel_ready_hospital_l1.png"),  # Hospital (fora da lista do CH7)
        ],
        radial_pref=_load("upgrade_cityhall_radial2_l1.png"),
    )
    ok = UpgradeTask().run(ctx.shot(), ctx)  # type: ignore[arg-type]
    assert ok is False
    joined = "\n".join(ctx.logs)
    assert "config diz CH 16" in joined
    assert "Prefeitura nv.6 → 7" in joined
    assert "requisitos completos p/ Prefeitura nv.7" in joined
    assert "quarry nv.6" in joined and "tavern nv.6" in joined
    assert "storehouse nv.6" in joined
    assert "hospital" in joined and "NÃO está nos requisitos completos" in joined
    assert "fail-closed" in joined
    # Não clicou em Aprimorar nenhum prédio.
    assert not any(l == "Aprimorar (seguro)" for _x, _y, l in ctx.taps)


def test_ir_can_open_prerequisite_panel_directly_without_radial() -> None:
    """30/12: o Ir da Taberna pode abrir o painel da Pedreira direto, sem seta."""
    ctx = _ChainCtx(
        frames=[
            _load("upgrade_panel_ir_l1.png"),  # Prefeitura 16→17 (Ir)
            _load("upgrade_panel_ready_hospital_l1.png"),  # após Ir: painel direto
            _load("upgrade_after_start_hospital_l1.png"),  # após Aprimorar
        ],
        radial_pref=_load("upgrade_cityhall_radial2_l1.png"),
    )
    ok = UpgradeTask().run(ctx.shot(), ctx)  # type: ignore[arg-type]
    assert ok is True
    assert any(
        "painel do pré-requisito direto (sem seta verde)" in line
        for line in ctx.logs
    )
    assert any("Ir abriu hospital nv.15" in line for line in ctx.logs)
    assert sum(1 for _x, _y, l in ctx.taps if l == "Aprimorar (seguro)") == 1
    # Não havia seta de pré-requisito: nenhum toque nesse rótulo.
    assert not any(
        l == "seta nível (pré-requisito)" for _x, _y, l in ctx.taps
    )
