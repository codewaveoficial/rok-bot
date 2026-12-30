"""Travas da coleta: sem tropas, recurso bloqueado e fechamento seguro.

Regressões do teste do usuário (29/12, 19:35–19:38):
- a 2ª fila (Madeira) abriu "Novas tropas" com "Nenhuma tropa para enviar em
  marcha" e "Unidades: 0/11.000"; o botão MARCHAR continuava laranja, então o
  bot tentava MARCHAR e não conseguia fechar o modal;
- Pedra/Ouro ainda não liberados aparecem cinzas no Search; clicar neles não
  troca a aba e o bot seguia ajustando nível/BUSCAR no painel errado.
- No run longo de 29/12: a Madeira da leidian1 (colorida) foi bloqueada por
  falso positivo do layout fixo; o modal sem tropas fechou com back às 21:51,
  mas o detector de painel deu falso positivo no mapa e o bot procurou um X
  genérico na barra de eventos; a 2ª fila abortou às 20:44 com o mapa sem HUD.
"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from src.tasks.gather import ActiveGathersInfo, GatherTask
from src.vision import gather_ui as g
from src.vision.matcher import MatchResult, TemplateMatcher

FIX = Path(__file__).parent / "fixtures"


def _load(name: str) -> np.ndarray:
    image = cv2.imread(str(FIX / name), cv2.IMREAD_COLOR)
    assert image is not None, name
    return cv2.cvtColor(image, cv2.COLOR_BGR2RGB)


def _blank() -> np.ndarray:
    return np.zeros((720, 1280, 3), dtype=np.uint8)


class _SimpleCtx:
    def __init__(self, frames, *, device=None) -> None:
        self._frames = list(frames)
        self.device = device
        self.taps: list[tuple[int, int, str]] = []
        self.logs: list[str] = []
        self.matcher = None
        self.config = {}
        self.instance_cfg = {}

    def shot(self, refresh: bool = False):
        return self._frames.pop(0) if len(self._frames) > 1 else self._frames[0]

    def size(self, screenshot=None):
        return 1280, 720

    def tap_xy(self, x: int, y: int, label: str = "") -> bool:
        self.taps.append((int(x), int(y), label))
        return True

    def wait(self, _s: float) -> None:
        return None

    def log(self, message: str) -> None:
        self.logs.append(message)

    def aborted(self) -> bool:
        return False

    def clear_ui(self, rounds: int = 1) -> bool:
        self.logs.append(f"clear_ui({rounds})")
        return False

    def find_red_close_button(self, shot=None):
        return None

    def tap_ratio(self, nx: float, ny: float, label: str = "") -> bool:
        self.taps.append((int(round(nx * 1280)), int(round(ny * 720)), label))
        return True

    def find_ui(self, *args, **kwargs):
        return None


class _BackDevice:
    def __init__(self, ctx, *, close: bool) -> None:
        self.ctx = ctx
        self.close = close
        self.calls = 0

    def back(self) -> None:
        self.calls += 1
        if self.close:
            self.ctx._frames = [_blank()]


def test_no_troops_panel_real_frame_detected_by_text_not_by_color() -> None:
    shot = _load("gather_no_troops_l0.png")
    # A cor do botão continua "pronta"; por isso a cor sozinha não resolve.
    assert g.march_panel_open(shot) is True
    assert g.march_button_is_ready(shot) is True
    assert g.has_selectable_troops(shot) is True

    assert g.no_troops_to_send(shot) is True
    assert g.is_novas_tropas_panel(shot) is True
    close = g.find_novas_tropas_close(shot)
    assert close is not None
    assert abs(close[0] - 1116) <= 8 and abs(close[1] - 44) <= 8


def test_no_troops_detection_is_false_on_other_panels() -> None:
    assert g.no_troops_to_send(_load("gather_search_wood_l0.png")) is False
    assert g.no_troops_to_send(_blank()) is False
    assert g.is_novas_tropas_panel(_blank()) is False
    assert g.find_novas_tropas_close(_blank()) is None
    # Painel real com tropas (2.570/12.500): não pode ser confundido.
    available = _load("gather_troops_available_l0.png")
    assert g.is_novas_tropas_panel(available) is True
    assert g.no_troops_to_send(available) is False
    close = g.find_novas_tropas_close(available)
    assert close is not None and abs(close[0] - 1116) <= 8 and abs(close[1] - 44) <= 8


def test_no_troops_does_not_retry_march_click() -> None:
    shot = _load("gather_no_troops_l0.png")
    ctx = _SimpleCtx([shot])
    result = GatherTask()._await_march_sent(
        ctx,  # type: ignore[arg-type]
        queue_no=2,
        label="Madeira",
        level=1,
        march_pt=(928, 631),
        timeout_s=0.5,
        retry_after_s=0.05,
    )
    assert result == "no_troops"
    assert ctx.taps == []
    assert any("não repito o clique" in line for line in ctx.logs)


def test_new_troops_panel_without_units_returns_no_troops_before_march() -> None:
    """Fluxo real do modal: REUNIR → Novas tropas → detecta 0 unidades."""
    shot = _load("gather_no_troops_l0.png")
    task = GatherTask()
    ctx = _SimpleCtx([shot])
    ctx.last_screenshot = shot
    task._level_buttons = lambda c: None  # type: ignore[method-assign]
    task._find_buscar_button = lambda c, s: ((641, 487), "teste")  # type: ignore[method-assign]
    task._click_buscar_and_wait = lambda c, b, m: True  # type: ignore[method-assign]
    task._locate_reunir = lambda c, node, w, h: ((979, 487), "cor")  # type: ignore[method-assign]
    task._looks_like_resource_card = lambda c: True  # type: ignore[method-assign]
    task._find_novas_tropas = lambda c, w, h: ((1000, 144), "template")  # type: ignore[method-assign]
    saved: list[str] = []
    task._save_reunir_debug = lambda c, pt, note: saved.append(note)  # type: ignore[method-assign]

    result = task._search_and_march(ctx, queue_no=2, label="Madeira", level=1)  # type: ignore[arg-type]

    assert result == "no_troops"
    labels = [t[2] for t in ctx.taps]
    assert labels == ["REUNIR", "Novas tropas"]
    assert not any("Marchar" in label for label in labels)
    assert "sem_tropas" in saved
    assert any("sem tropas disponíveis" in line for line in ctx.logs)


def test_cancel_panel_uses_android_back_first_without_top_clicks() -> None:
    shot = _load("gather_no_troops_l0.png")
    ctx = _SimpleCtx([shot, shot])
    dev = _BackDevice(ctx, close=True)
    ctx.device = dev

    GatherTask()._cancel_march_ui(ctx)  # type: ignore[arg-type]

    assert dev.calls == 1
    assert ctx.taps == []  # não clicou no topo/barra de eventos
    assert any("fechado com back do Android" in line for line in ctx.logs)


def test_cancel_panel_falls_back_to_verified_novas_tropas_x() -> None:
    shot = _load("gather_no_troops_l0.png")
    ctx = _SimpleCtx([shot])
    dev = _BackDevice(ctx, close=False)
    ctx.device = dev
    original_tap = ctx.tap_xy

    def _tap(x: int, y: int, label: str = "") -> bool:
        original_tap(x, y, label)
        if label == "X Novas tropas":
            ctx._frames = [_blank()]
        return True

    ctx.tap_xy = _tap  # type: ignore[method-assign]

    GatherTask()._cancel_march_ui(ctx)  # type: ignore[arg-type]

    assert dev.calls == 1
    assert ctx.taps == [(1116, 44, "X Novas tropas")]
    assert any("fechado pelo X do cabeçalho" in line for line in ctx.logs)


def test_locked_resources_real_frames_and_unlocked_old_account() -> None:
    new_locked = _load("gather_search_locked_l0.png")
    new_wood = _load("gather_search_wood_l0.png")
    old_unlocked = _load("gather_search_stone_unlocked_l1.png")

    # Conta nova (Idade do Bronze): Pedra e Ouro ainda não liberados.
    for shot in (new_locked, new_wood):
        assert g.resource_icon_locked(shot, "food") is False
        assert g.resource_icon_locked(shot, "wood") is False
        assert g.resource_icon_locked(shot, "stone") is True
        assert g.resource_icon_locked(shot, "gold") is True

    # Conta antiga: Pedra já liberada (ícone colorido) — não pode bloquear.
    for res in ("food", "wood", "stone", "gold"):
        assert g.resource_icon_locked(old_unlocked, res) is False


def test_select_resource_refuses_locked_stone_without_tapping() -> None:
    task = GatherTask()
    ctx = _SimpleCtx([_load("gather_search_locked_l0.png")])

    assert task._select_resource(ctx, "stone") is False  # type: ignore[arg-type]

    assert task._last_resource_blocked == "stone"
    assert ctx.taps == []
    assert any("ainda não está liberado" in line for line in ctx.logs)


def test_leidian1_madeira_is_colorful_at_real_icon_center() -> None:
    """Regressão 22:03 (29/12): Madeira colorida não pode ser bloqueada.

    O layout fixo (659,619) fica ~21 px à direita do ícone real; medindo no
    centro do hit do template (638,640 → ícone em 638,620) a Madeira tem
    saturação ~106 e ~66% de pixels coloridos. Pedra e Ouro seguem cinzas.
    """
    wood = _load("gather_search_leidian1_wood.png")
    stone_frame = _load("gather_search_leidian1_stone.png")
    matcher = TemplateMatcher("pt", 0.82)
    hit = matcher.find_any(wood, ["search_wood"], threshold=0.5)
    assert hit is not None
    center = (int(hit.center[0]), int(hit.center[1]) - 20)
    info = g.resource_icon_colorfulness(wood, "wood", center=center)
    assert info is not None
    assert info[0] >= 90 and info[1] >= 0.60
    assert g.resource_icon_locked(wood, "wood", center=center) is False
    # Mesmo o fallback de layout, com os limiares novos, não bloqueia a Madeira.
    assert g.resource_icon_locked(wood, "wood") is False

    for frame, res, name in (
        (wood, "stone", "search_stone"),
        (wood, "gold", "search_gold"),
        (stone_frame, "stone", "search_stone"),
        (stone_frame, "gold", "search_gold"),
    ):
        h = matcher.find_any(frame, [name], threshold=0.5)
        assert h is not None, name
        c = (int(h.center[0]), int(h.center[1]) - 20)
        assert g.resource_icon_locked(frame, res, center=c) is True


def test_select_resource_measures_at_hit_center_and_taps_the_icon() -> None:
    """Falso bloqueio da Madeira: mede no hit, libera e toca no ícone real."""
    shot = _load("gather_search_leidian1_wood.png")

    class _HitCtx(_SimpleCtx):
        def find_ui(self, shot, names, *, near=None, roi=None):
            return MatchResult("search_wood", 578, 575, 0.90, 120, 130)

    ctx = _HitCtx([shot])
    task = GatherTask()
    assert task._select_resource(ctx, "wood") is True  # type: ignore[arg-type]
    assert task._last_resource_blocked is None
    assert task._current_resource == "wood"
    assert task._current_resource_x == 638
    assert ctx.taps == [(638, 640, "recurso Madeira")]
    assert not any("não está liberado" in line for line in ctx.logs)


def test_select_resource_still_refuses_leidian1_stone() -> None:
    shot = _load("gather_search_leidian1_stone.png")

    class _HitCtx(_SimpleCtx):
        def find_ui(self, shot, names, *, near=None, roi=None):
            return MatchResult("search_stone", 771, 579, 0.85, 120, 130)

    ctx = _HitCtx([shot])
    task = GatherTask()
    assert task._select_resource(ctx, "stone") is False  # type: ignore[arg-type]
    assert task._last_resource_blocked == "stone"
    assert ctx.taps == []
    assert any("Pedra ainda não está liberado" in line for line in ctx.logs)


class _RunCtx(_SimpleCtx):
    def __init__(self, queues) -> None:
        super().__init__([_blank()])
        self.instance_cfg = {"gather_queues": queues}
        self.config = {"gather_queues": queues}
        self.calls: list[str] = []

    def go_city(self) -> bool:
        self.calls.append("go_city")
        return True

    def has_blocking_overlay(self, shot=None) -> bool:
        return False

    def is_on_map(self, shot=None) -> bool:
        return True

    def is_in_city(self, shot=None) -> bool:
        return False


def _queue(resource: str, level: int = 2) -> dict:
    return {"enabled": True, "resource": resource, "level": level}


def test_run_skips_locked_queue_closes_search_and_sends_next(monkeypatch) -> None:
    """Fila de Pedra bloqueada não pode impedir a fila de Comida seguinte."""
    task = GatherTask()
    ctx = _RunCtx([_queue("stone", 2), _queue("food", 1)])
    seen: list[str] = []

    monkeypatch.setattr(task, "_ensure_on_map", lambda c: True)
    monkeypatch.setattr(task, "_inspect_active_gathers", lambda c: ActiveGathersInfo(False))
    monkeypatch.setattr(task, "_open_search", lambda c: (seen.append("search"), True)[1])
    monkeypatch.setattr(task, "_set_level_from_one", lambda c, level: True)
    monkeypatch.setattr(task, "_save_reunir_debug", lambda *a, **k: None)

    def _select(c, resource: str) -> bool:
        seen.append(f"select:{resource}")
        task._last_resource_blocked = resource if resource == "stone" else None
        return resource != "stone"

    monkeypatch.setattr(task, "_select_resource", _select)
    monkeypatch.setattr(task, "_close_search_panel", lambda c: seen.append("close_search") or True)

    def _march(c, *, queue_no, label, level):
        seen.append(f"march:{queue_no}:{label}:{level}")
        return "sent"

    monkeypatch.setattr(task, "_search_and_march", _march)

    assert task.run(np.zeros((720, 1280, 3), dtype=np.uint8), ctx) is True  # type: ignore[arg-type]
    assert "select:stone" in seen and "select:food" in seen
    assert "close_search" in seen
    assert "march:2:Comida:1" in seen
    assert not any(item.startswith("march:1:") for item in seen)
    assert any("Pedra ainda não está liberado" in line for line in ctx.logs)
    assert "go_city" in ctx.calls


def test_run_all_locked_marks_clean_skip_not_cycle_failure(monkeypatch) -> None:
    task = GatherTask()
    ctx = _RunCtx([_queue("stone", 2)])
    monkeypatch.setattr(task, "_ensure_on_map", lambda c: True)
    monkeypatch.setattr(task, "_inspect_active_gathers", lambda c: ActiveGathersInfo(False))
    monkeypatch.setattr(task, "_open_search", lambda c: True)
    monkeypatch.setattr(task, "_save_reunir_debug", lambda *a, **k: None)
    monkeypatch.setattr(task, "_close_search_panel", lambda c: True)

    def _select(c, resource: str) -> bool:
        task._last_resource_blocked = resource
        return False

    monkeypatch.setattr(task, "_select_resource", _select)

    assert task.run(np.zeros((720, 1280, 3), dtype=np.uint8), ctx) is False  # type: ignore[arg-type]
    assert task.skipped_reason == "resource_blocked"
    assert any("nenhum recurso liberado" in line for line in ctx.logs)
    assert ctx.calls == ["go_city"]


def test_march_panel_confirmed_rejects_old_grey_false_positives() -> None:
    """O cinza na âncora do MARCHAR não é painel: 14 capturas davam falso positivo."""
    for name in (
        "gather_search_leidian1_wood.png",
        "gather_search_leidian1_stone.png",
    ):
        shot = _load(name)
        assert g.march_panel_open(shot) is True  # detector antigo
        assert g.march_panel_confirmed(shot) is False  # sinal forte
    for name in (
        "gather_no_troops_l0.png",
        "gather_troops_available_l0.png",
        "gather_troops_available_l1.png",
    ):
        assert g.march_panel_confirmed(_load(name)) is True


def test_cancel_panel_accepts_grey_map_after_back() -> None:
    """Regressão 21:51 (29/12): back fechou o modal, mas o mapa tinha cinza na
    âncora do MARCHAR. O detector antigo achava o painel aberto e o bot ia
    procurar um X genérico na barra de eventos. O fechamento deve aceitar o
    mapa pelo sinal forte e não tocar em nada."""
    modal = _load("gather_no_troops_l0.png")
    grey_map = _blank()
    ay, ax = int(720 * 0.88), int(1280 * 0.82)
    grey_map[ay - 20 : ay + 20, ax - 60 : ax + 60] = (150, 150, 150)
    assert g.march_panel_open(grey_map) is True
    assert g.march_panel_confirmed(grey_map) is False

    class _GreyMapCtx(_SimpleCtx):
        def _map_hud(self, shot) -> bool:
            return shot is grey_map

    ctx = _GreyMapCtx([modal, modal])

    class _GreyBack(_BackDevice):
        def back(self) -> None:
            self.calls += 1
            self.ctx._frames = [grey_map]

    dev = _GreyBack(ctx, close=True)
    ctx.device = dev
    GatherTask()._cancel_march_ui(ctx)  # type: ignore[arg-type]

    assert dev.calls == 1
    assert ctx.taps == []  # nada de X genérico / barra de eventos
    assert not any("clear_ui" in line for line in ctx.logs)
    assert any("fechado com back do Android" in line for line in ctx.logs)
    assert not any("continua aberto" in line for line in ctx.logs)


def test_cancel_panel_keeps_saved_header_x_when_title_disappears() -> None:
    """Se o título sumir no frame pós-back, usa o X guardado antes do back."""
    modal = _load("gather_no_troops_l0.png")
    # Frame pós-back ainda com o painel amarelo na âncora, mas sem título OCR.
    panel_like = _blank()
    ay, ax = int(720 * 0.88), int(1280 * 0.82)
    panel_like[ay - 30 : ay + 30, ax - 100 : ax + 100] = (240, 190, 40)
    ctx = _SimpleCtx([modal, modal])

    class _YellowBack(_BackDevice):
        def back(self) -> None:
            self.calls += 1
            self.ctx._frames = [panel_like]

    dev = _YellowBack(ctx, close=False)
    ctx.device = dev
    original_tap = ctx.tap_xy

    def _tap(x: int, y: int, label: str = "") -> bool:
        original_tap(x, y, label)
        if label == "X Novas tropas":
            ctx._frames = [_blank()]
        return True

    ctx.tap_xy = _tap  # type: ignore[method-assign]
    GatherTask()._cancel_march_ui(ctx)  # type: ignore[arg-type]

    assert ctx.taps == [(1116, 44, "X Novas tropas")]
    assert any("fechado pelo X do cabeçalho" in line for line in ctx.logs)
    assert not any("continua aberto" in line for line in ctx.logs)


class _MapCtx:
    """Contexto mínimo para _ensure_on_map / HUD do mapa."""

    def __init__(self, hud: list[bool], *, on_map=True, city=False, go_map_ok=True):
        self.hud = list(hud)
        self._on_map = on_map
        self._city = city
        self._go_map_ok = go_map_ok
        self.go_map_calls = 0
        self.overlay = False
        self.clear_calls = 0
        self.logs: list[str] = []
        self.matcher = None
        self._frames = [_blank()]

    def shot(self, refresh: bool = False):
        return self._frames[0]

    def _map_hud(self, shot) -> bool:
        return self.hud.pop(0) if len(self.hud) > 1 else self.hud[0]

    def is_on_map(self, shot=None) -> bool:
        return self._on_map

    def is_in_city(self, shot=None) -> bool:
        return self._city

    def go_map(self) -> bool:
        self.go_map_calls += 1
        return self._go_map_ok

    def has_blocking_overlay(self, shot=None) -> bool:
        return self.overlay

    def clear_ui(self, rounds: int = 1) -> bool:
        self.clear_calls += 1
        return False

    def wait(self, _s: float) -> None:
        return None

    def log(self, message: str) -> None:
        self.logs.append(message)


def test_ensure_on_map_waits_for_real_hud_after_march(monkeypatch) -> None:
    """20:44: hint dizia mapa, HUD não aparecia; espera em vez de abortar."""
    ctx = _MapCtx([False, False, True])
    task = GatherTask()
    assert task._ensure_on_map(ctx) is True  # type: ignore[arg-type]
    assert ctx.go_map_calls == 0
    assert any("HUD do mapa confirmada" in line for line in ctx.logs)


def test_ensure_on_map_failure_saves_debug_and_does_not_loop(monkeypatch) -> None:
    ctx = _MapCtx([False], on_map=True, go_map_ok=False)
    task = GatherTask()
    saved: list[str] = []
    monkeypatch.setattr(
        task, "_save_reunir_debug", lambda c, pt, note: saved.append(note)
    )
    assert task._ensure_on_map(ctx) is False  # type: ignore[arg-type]
    assert "mapa_nao_confirmado" in saved


def test_return_to_city_failure_saves_debug(monkeypatch) -> None:
    class _NoCity(_SimpleCtx):
        def go_city(self) -> bool:
            return False

    task = GatherTask()
    saved: list[str] = []
    monkeypatch.setattr(
        task, "_save_reunir_debug", lambda c, pt, note: saved.append(note)
    )
    ctx = _NoCity([_blank()])
    assert task._return_to_city(ctx) is False  # type: ignore[arg-type]
    assert "go_city_falhou" in saved
    assert any("não consegui voltar para a cidade" in line for line in ctx.logs)


def test_run_retries_map_once_between_queues(monkeypatch) -> None:
    """20:44: HUD do mapa sumiu após a 1ª marcha; tenta de novo em vez de abortar."""
    task = GatherTask()
    ctx = _RunCtx([_queue("food", 2), _queue("wood", 2)])
    calls = {"ensure": 0, "march": []}

    def _ensure(c) -> bool:
        calls["ensure"] += 1
        return calls["ensure"] != 2  # 1ª (início) ok; 1ª da 2ª fila falha; retry ok

    def _march(c, *, queue_no, label, level):
        calls["march"].append((queue_no, label, level))
        return "sent"

    monkeypatch.setattr(task, "_ensure_on_map", _ensure)
    monkeypatch.setattr(
        task, "_inspect_active_gathers", lambda c: ActiveGathersInfo(False)
    )
    monkeypatch.setattr(task, "_open_search", lambda c: True)
    monkeypatch.setattr(task, "_select_resource", lambda c, r: True)
    monkeypatch.setattr(task, "_set_level_from_one", lambda c, l: True)
    monkeypatch.setattr(task, "_search_and_march", _march)

    assert task.run(np.zeros((720, 1280, 3), dtype=np.uint8), ctx) is True  # type: ignore[arg-type]
    assert calls["ensure"] == 3
    assert calls["march"] == [(1, "Comida", 2), (2, "Madeira", 2)]
    assert not any("não consegui garantir o mapa" in line for line in ctx.logs)


def test_run_recovers_when_map_hud_missing_on_open_search(monkeypatch) -> None:
    """Se a lupa recusar por HUD ausente, recupera o mapa e tenta de novo."""
    task = GatherTask()
    ctx = _RunCtx([_queue("food", 1)])
    calls = {"open": 0, "ensure": 0, "march": 0}

    def _ensure(c) -> bool:
        calls["ensure"] += 1
        return True

    def _open(c) -> bool:
        calls["open"] += 1
        if calls["open"] == 1:
            task._open_search_hud_blocked = True
            return False
        task._open_search_hud_blocked = False
        return True

    def _march(c, *, queue_no, label, level):
        calls["march"] += 1
        return "sent"

    monkeypatch.setattr(task, "_ensure_on_map", _ensure)
    monkeypatch.setattr(
        task, "_inspect_active_gathers", lambda c: ActiveGathersInfo(False)
    )
    monkeypatch.setattr(task, "_open_search", _open)
    monkeypatch.setattr(task, "_select_resource", lambda c, r: True)
    monkeypatch.setattr(task, "_set_level_from_one", lambda c, l: True)
    monkeypatch.setattr(task, "_search_and_march", _march)

    assert task.run(np.zeros((720, 1280, 3), dtype=np.uint8), ctx) is True  # type: ignore[arg-type]
    assert calls == {"open": 2, "ensure": 2, "march": 1}
    assert any("HUD do mapa ainda ausente" in line for line in ctx.logs)
    assert any("lupa aberta após recuperar o mapa" in line for line in ctx.logs)


def test_live_map_is_not_a_march_panel_even_with_yellow_blob() -> None:
    """Captura ao vivo 30/12: o mapa tem blob amarelo na região do MARCHAR.

    O detector antigo (e o ``march_button_present``) davam verdadeiro; o sinal
    forte (estrutura/título) dá falso. Com a HUD do mapa visível, não é painel.
    """
    map_shot = _load("gather_map_leidian1.png")
    assert g.march_panel_open(map_shot) is True
    assert g.march_button_present(map_shot) is not None
    assert g.march_panel_confirmed(map_shot) is False

    task = GatherTask()

    class _MapHudCtx(_SimpleCtx):
        def _map_hud(self, shot) -> bool:
            return True

    assert task._march_panel_still_open(_MapHudCtx([map_shot]), map_shot) is False
    # Stub sem _map_hud (testes antigos): mantém o fallback legado.
    assert task._march_panel_still_open(_SimpleCtx([map_shot]), map_shot) is True


def test_await_march_sent_confirms_on_live_map_after_modal() -> None:
    """Depois de MARCHAR o modal fecha no mapa real (que dispara o detector
    antigo). O bot tem de confirmar o envio, não repetir o clique no mapa."""
    modal = _load("gather_troops_available_l1.png")
    map_shot = _load("gather_map_leidian1.png")

    class _MapHudCtx(_SimpleCtx):
        def _map_hud(self, shot) -> bool:
            return shot is map_shot

    ctx = _MapHudCtx([modal, map_shot, map_shot])
    result = GatherTask()._await_march_sent(
        ctx,  # type: ignore[arg-type]
        queue_no=1,
        label="Madeira",
        level=2,
        march_pt=(928, 632),
        timeout_s=2.0,
        retry_after_s=0.4,
    )
    assert result == "sent"
    assert not any("repetir" in label for _x, _y, label in ctx.taps)
    assert any("marcha enviada" in line for line in ctx.logs)


def test_advisor_tutorial_detected_only_on_live_tutorial_frame() -> None:
    tutorial = _load("gather_advisor_leidian1.png")
    assert g.is_advisor_tutorial(tutorial) is True
    for name in (
        "gather_card_leidian1.png",
        "gather_map_leidian1.png",
        "gather_search_leidian1_live.png",
        "gather_troops_available_l1.png",
        "gather_no_troops_l0.png",
        "gather_search_locked_l0.png",
    ):
        assert g.is_advisor_tutorial(_load(name)) is False, name


def test_wait_card_dismisses_advisor_tutorial_and_finds_reunir() -> None:
    """Tutorial de 4 passos cobrindo o card: avança a seta até o REUNIR aparecer."""
    tutorial = _load("gather_advisor_leidian1.png")
    card = _load("gather_card_leidian1.png")
    ctx = _SimpleCtx([tutorial, card])
    task = GatherTask()
    task._locate_reunir = lambda c, *, node, w, h: ((920, 478), "template")  # type: ignore[method-assign]

    result = task._wait_card_or_dismiss_advisor(
        ctx,  # type: ignore[arg-type]
        node=(640, 345),
        w=1280,
        h=720,
    )

    assert result == ((920, 478), "template")
    assert ctx.taps == [
        (
            int(1280 * g.ADVISOR_CONTINUE[0]),
            int(720 * g.ADVISOR_CONTINUE[1]),
            "Conselheiro (continuar)",
        )
    ]
    assert any("tutorial 'Conselheiro'" in line for line in ctx.logs)
