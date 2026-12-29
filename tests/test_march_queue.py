"""Coleta: ler a lista "Tropas" e não reenviar filas já ativas.

O bot abre o painel "Tropas", identifica o que já está coletando POR RECURSO
(barras verdes + miniaturas; "a caminho" pelo texto do alvo) e só então
decide: envia as filas que faltam, ou espera se todas as filas marcadas já
estiverem ativas. Aqui ficam os detectores de widget/painel/barras e o
comportamento de ``_active_gathers`` (compat: True/False/None).
"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from src.tasks.gather import ActiveGathersInfo, GatherTask
from src.vision.gather_ui import (
    MARCH_QUEUE_TOGGLE_ROI,
    find_march_queue_toggle,
    troops_panel_gather_bar_boxes,
    troops_panel_gather_bars,
    troops_panel_open,
)

FIX = Path(__file__).resolve().parent / "fixtures"


def _fixture(name: str) -> np.ndarray:
    img = cv2.imread(str(FIX / name), cv2.IMREAD_COLOR)
    assert img is not None, f"fixture ausente: {name}"
    return cv2.cvtColor(img, cv2.COLOR_BGR2RGB)


def _blank() -> np.ndarray:
    return np.zeros((720, 1280, 3), dtype=np.uint8)


def _with_widget() -> np.ndarray:
    """Botão azul de expandir o widget de marchas em ~(1176, 145)."""
    shot = _blank()
    shot[127:163, 1158:1194] = (70, 170, 230)
    return shot


def _with_sky() -> np.ndarray:
    """Céu azul grande no canto superior direito (como na tela de login)."""
    shot = _blank()
    x0 = int(1280 * MARCH_QUEUE_TOGGLE_ROI[0])
    y0 = int(720 * MARCH_QUEUE_TOGGLE_ROI[1])
    x1 = int(1280 * MARCH_QUEUE_TOGGLE_ROI[2])
    y1 = int(720 * MARCH_QUEUE_TOGGLE_ROI[3])
    shot[y0:y1, x0:x1] = (80, 160, 220)
    return shot


def _with_hollow_blue_shape() -> np.ndarray:
    """Mancha azul em 'L' perto do widget real, mas com preenchimento baixo."""
    shot = _blank()
    # L dentro de 35x35 em torno de (1179,147): área ~420, preenchimento ~0,34.
    shot[130:165, 1161:1167] = (70, 170, 230)
    shot[159:165, 1161:1196] = (70, 170, 230)
    return shot


def _with_troops_panel(bars: bool = False) -> np.ndarray:
    """Cabeçalho claro (pergaminho) do painel "Tropas" no topo central."""
    shot = _blank()
    x0 = int(1280 * 0.13)
    x1 = int(1280 * 0.87)
    y0 = int(720 * 0.075)
    y1 = int(720 * 0.14)
    shot[y0:y1, x0:x1] = (200, 195, 180)
    if bars:
        # Três barras verdes de progresso (coleta) como no painel real:
        # RGB ~(65,160,3) — verde forte com azul quase zero.
        for y in (272, 415, 557):
            shot[y : y + 14, 492:600] = (65, 160, 3)
    return shot


class _Ctx:
    """Contexto mínimo: widget → painel Tropas → fechado (back)."""

    def __init__(
        self,
        initial: np.ndarray,
        closed: np.ndarray | None = None,
        *,
        panel: np.ndarray | None = None,
        bars: bool = False,
    ) -> None:
        self.initial = initial
        self.panel = panel if panel is not None else _with_troops_panel(bars=bars)
        self.closed = closed if closed is not None else _blank()
        self.state = "idle"
        self.taps: list[tuple[int, int, str]] = []
        self.logs: list[str] = []
        self.back_calls = 0
        self.device = self
        self.instance_cfg = {
            "gather_queues": [{"enabled": True, "resource": "wood", "level": 2}]
        }
        self.config = {"gather_queues": self.instance_cfg["gather_queues"]}

    def shot(self, refresh: bool = False) -> np.ndarray:
        if self.state == "idle":
            return self.initial
        if self.state == "panel":
            return self.panel
        return self.closed

    def tap_xy(self, x: int, y: int, label: str = "", **_kwargs) -> bool:
        self.taps.append((int(x), int(y), label))
        if label == "lista de marchas":
            self.state = "panel"
        return True

    def back(self) -> None:
        self.back_calls += 1
        if self.state == "panel":
            self.state = "closed"

    def wait(self, _s: float) -> None:
        pass

    def log(self, msg: str) -> None:
        self.logs.append(msg)

    def aborted(self) -> bool:
        return False


# --------------------------------------------------------------- detectores
def test_find_march_queue_toggle_without_widget_returns_none() -> None:
    assert find_march_queue_toggle(_blank()) is None


def test_find_march_queue_toggle_finds_blue_expand_button() -> None:
    pt = find_march_queue_toggle(_with_widget())
    assert pt is not None
    x0 = int(1280 * MARCH_QUEUE_TOGGLE_ROI[0])
    y0 = int(720 * MARCH_QUEUE_TOGGLE_ROI[1])
    assert x0 <= pt[0] <= int(1280 * MARCH_QUEUE_TOGGLE_ROI[2])
    assert y0 <= pt[1] <= int(720 * MARCH_QUEUE_TOGGLE_ROI[3])
    assert abs(pt[0] - 1176) <= 3 and abs(pt[1] - 145) <= 3


def test_find_march_queue_toggle_rejects_blue_sky_like_login() -> None:
    """Regressão: céu azul do login não pode virar 'widget de marchas'."""
    assert find_march_queue_toggle(_with_sky()) is None


def test_find_march_queue_toggle_rejects_low_fill_blob() -> None:
    assert find_march_queue_toggle(_with_hollow_blue_shape()) is None


def test_troops_panel_open_detects_light_header() -> None:
    assert troops_panel_open(_with_troops_panel()) is True
    assert troops_panel_open(_blank()) is False
    assert troops_panel_open(_with_widget()) is False


def test_troops_panel_gather_bars_detects_green_progress_bars() -> None:
    assert troops_panel_gather_bars(_with_troops_panel(bars=True)) >= 20
    assert troops_panel_gather_bars(_with_troops_panel(bars=False)) == 0
    assert troops_panel_gather_bars(_blank()) == 0


def test_troops_panel_gather_bar_boxes_real_fixtures() -> None:
    """Barras reais: 3 linhas coletando, 2 linhas + 1 a caminho, 1 retirada."""
    three = _fixture("troops_panel_3gathers.jpg")
    path = _fixture("troops_panel_path_food.jpg")
    retreat = _fixture("troops_panel_retreat.jpg")
    boxes = troops_panel_gather_bar_boxes(three)
    assert len(boxes) == 3
    assert [box[1] for box in boxes] == [268, 412, 556]
    assert all(box[2] >= 80 and 10 <= box[3] <= 24 for box in boxes)
    assert len(troops_panel_gather_bar_boxes(path)) == 2
    assert troops_panel_gather_bar_boxes(retreat) == []


# ------------------------------------------------------- _active_gathers
def _one_text(monkeypatch, text: str) -> None:
    import src.vision.ocr_buttons as ocr

    monkeypatch.setattr(ocr, "ocr_available", lambda: True)
    monkeypatch.setattr(ocr, "read_text", lambda *a, **k: text)


def test_active_gathers_true_from_bars_and_thumbnails_even_if_ocr_garbles(
    monkeypatch,
) -> None:
    """OCR pode embaralhar 'Coleta'; barras + miniaturas identificam as linhas."""
    _one_text(
        monkeypatch,
        "guia de movimento de tropas irrestrito\n"
        "unidades 22.581\nunidades 32.562\nunidades 13.597",
    )
    ctx = _Ctx(_with_widget(), panel=_fixture("troops_panel_3gathers.jpg"))
    assert GatherTask()._active_gathers(ctx) is True  # type: ignore[arg-type]
    assert any("3 coleta(s) ativa(s)" in m for m in ctx.logs)
    assert any("Comida 1, Madeira 1, Pedra 1" in m for m in ctx.logs)
    assert ctx.back_calls >= 1


def test_active_gathers_true_when_list_shows_coleta(monkeypatch) -> None:
    _one_text(
        monkeypatch,
        "guia de movimento de tropas irrestrito\n"
        "unidades 19.340\ncoleta 00:54:37",
    )
    ctx = _Ctx(_with_widget(), panel=_fixture("troops_panel_3gathers.jpg"))
    result = GatherTask()._active_gathers(ctx)  # type: ignore[arg-type]
    assert result is True
    assert any("lista de marchas" in lab for _x, _y, lab in ctx.taps)
    assert ctx.back_calls >= 1  # fechou o painel com back
    assert any("coleta(s) ativa(s)" in m for m in ctx.logs)


def test_active_gathers_false_when_only_other_marches(monkeypatch) -> None:
    _one_text(
        monkeypatch,
        "guia de movimento de tropas irrestrito\n"
        "unidades 10.605\nbatendo em retirada 00:00:15\nsua cidade",
    )
    ctx = _Ctx(_with_widget(), panel=_fixture("troops_panel_retreat.jpg"))
    assert GatherTask()._active_gathers(ctx) is False  # type: ignore[arg-type]
    assert any("nenhuma coleta ativa" in m for m in ctx.logs)


def test_active_gathers_none_when_ocr_unreadable(monkeypatch) -> None:
    _one_text(monkeypatch, "")
    ctx = _Ctx(_with_widget())
    assert GatherTask()._active_gathers(ctx) is None  # type: ignore[arg-type]
    assert ctx.back_calls >= 1  # mesmo sem OCR, fecha o painel
    assert any("não reconheci o texto" in m for m in ctx.logs)


def test_active_gathers_without_toggle_is_false_and_takes_no_action() -> None:
    ctx = _Ctx(_blank())
    assert GatherTask()._active_gathers(ctx) is False  # type: ignore[arg-type]
    assert ctx.taps == []
    assert ctx.back_calls == 0


def test_active_gathers_without_ocr_is_uncertain(monkeypatch) -> None:
    """Sem OCR não dá para afirmar o que está ativo: não envia às cegas."""
    import src.vision.ocr_buttons as ocr

    monkeypatch.setattr(ocr, "ocr_available", lambda: False)
    monkeypatch.setattr(ocr, "read_text", lambda *a, **k: "")
    ctx = _Ctx(_with_widget(), panel=_fixture("troops_panel_3gathers.jpg"))
    assert GatherTask()._active_gathers(ctx) is None  # type: ignore[arg-type]
    assert any("OCR indisponível" in m for m in ctx.logs)


def test_run_does_not_resend_when_all_queues_already_active() -> None:
    """Coleta ativa cobrindo TODAS as filas marcadas: espera o retorno."""
    task = GatherTask()
    ctx = _Ctx(_blank(), panel=_fixture("troops_panel_3gathers.jpg"))
    task._ensure_on_map = lambda c: True  # type: ignore[method-assign]
    task._inspect_active_gathers = lambda c: ActiveGathersInfo(  # type: ignore[method-assign]
        active=True,
        by_resource={"wood": 1},
        total=1,
        bars=1,
    )

    def boom(_ctx):
        raise AssertionError("não deveria abrir a busca com a fila já ativa")

    task._open_search = boom  # type: ignore[method-assign]
    assert task.run(np.zeros((720, 1280, 3), dtype=np.uint8), ctx) is False  # type: ignore[arg-type]
    assert task.skipped_reason == "active_gathers"
    assert any("todas as 1 fila(s) marcada(s) já estão coletando" in m for m in ctx.logs)


def test_run_does_not_send_when_active_gathers_uncertain() -> None:
    """Incerteza na lista de marchas: fica no mapa, mas não envia filas."""
    task = GatherTask()
    ctx = _Ctx(_blank(), panel=_fixture("troops_panel_3gathers.jpg"))
    task._inspect_active_gathers = lambda c: ActiveGathersInfo(  # type: ignore[method-assign]
        active=None, total=1, unknown=1
    )

    def boom(_ctx):
        raise AssertionError("não deveria abrir a busca com coleta incerta")

    task._ensure_on_map = lambda c: True  # type: ignore[method-assign]
    task._open_search = boom  # type: ignore[method-assign]
    assert task.run(np.zeros((720, 1280, 3), dtype=np.uint8), ctx) is False  # type: ignore[arg-type]
    assert task.skipped_reason == "uncertain"
    assert any("não confirmei a lista de marchas" in m for m in ctx.logs)


def test_run_proceeds_when_no_active_gather() -> None:
    task = GatherTask()
    ctx = _Ctx(_blank())
    task._inspect_active_gathers = lambda c: ActiveGathersInfo(  # type: ignore[method-assign]
        active=False
    )
    calls = {"ensure": 0}

    def fake_ensure(c):
        calls["ensure"] += 1
        return False

    task._ensure_on_map = fake_ensure  # type: ignore[method-assign]
    assert task.run(np.zeros((720, 1280, 3), dtype=np.uint8), ctx) is False  # type: ignore[arg-type]
    assert calls["ensure"] == 1
    assert any("não consegui abrir o mapa" in m for m in ctx.logs)


def test_active_gathers_does_not_tap_widget_outside_map() -> None:
    """Defesa extra: fora do mapa, nem toca no widget; retorna None (incerto)."""

    class _CtxForaDoMapa(_Ctx):
        def _map_hud(self, shot=None) -> bool:
            return False

    ctx = _CtxForaDoMapa(_with_widget())
    assert GatherTask()._active_gathers(ctx) is None  # type: ignore[arg-type]
    assert ctx.taps == []
    assert any("fora do mapa" in m for m in ctx.logs)
