"""Coleta: identificar coletas ativas por recurso e preencher as filas restantes.

Cenário real (Farm_2): a conta tem 3 vagas de marcha e já havia uma Madeira
coletando. O bot antigo via "qualquer coleta ativa" e encerrava a rodada sem
enviar as outras filas marcadas. Agora ele lê a lista "Tropas", descobre o que
já está ativo (barras verdes + miniaturas; "a caminho" pelo texto do alvo) e
envia somente as filas que faltam.
"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from src.tasks.gather import ActiveGathersInfo, GatherTask
from src.vision import gather_ui
from src.vision.gather_ui import (
    classify_troops_panel,
    troops_panel_gather_bar_boxes,
)

FIX = Path(__file__).resolve().parent / "fixtures"

PANEL_3 = "troops_panel_3gathers.jpg"
PANEL_PATH = "troops_panel_path_food.jpg"
PANEL_RETREAT = "troops_panel_retreat.jpg"
PANEL_GOLD = "troops_panel_gold.jpg"
PANEL_GOLD_PATH = "troops_panel_gold_path.jpg"
PANEL_MIXED = "troops_panel_mixed_l1.jpg"
PANEL_DARK3 = "troops_panel_dark3.jpg"
PANEL_DARK3_FOOD = "troops_panel_dark3_food.jpg"
PANEL_2 = "troops_panel_2_l1.jpg"
PANEL_2_DARK2 = "troops_panel_2_dark_wood2.png"


def _fixture(name: str) -> np.ndarray:
    img = cv2.imread(str(FIX / name), cv2.IMREAD_COLOR)
    assert img is not None, f"fixture ausente: {name}"
    return cv2.cvtColor(img, cv2.COLOR_BGR2RGB)


# ------------------------------------------------------ classificação (visão)
def test_classify_three_gathering_rows_by_thumbnail() -> None:
    """3 linhas 'Coleta' reais: Pedra, Madeira e Comida (miniaturas reais)."""
    info = classify_troops_panel(
        _fixture(PANEL_3),
        "guia de movimento de tropas irrestrito\n"
        "unidades 22.581\nunidades 32.562\nunidades 13.597",
    )
    assert info["bars"] == 3
    assert info["by_resource"] == {"food": 1, "wood": 1, "stone": 1}
    assert info["unknown"] == 0
    assert info["total"] == 3
    assert info["path_rows"] == 0
    assert [row["resource"] for row in info["bar_rows"]] == ["stone", "wood", "food"]
    assert all(row["score"] >= 0.80 for row in info["bar_rows"])


def test_classify_path_row_uses_target_text() -> None:
    """Linha 'A caminho de coletar' não tem barra: recurso vem do texto do alvo.

    Captura real: Tamar a caminho de Terra de Cultivo (comida), Gaius
    coletando comida e Joana coletando madeira → comida 2, madeira 1.
    """
    info = classify_troops_panel(
        _fixture(PANEL_PATH),
        "guia de movimento de tropas irrestrito\n"
        "unidades 19.340\n"
        "a caminho de coletar 00:02:24 @ nv. 2 terra de cultivo\n"
        "unidades 33.053\nunidades 13.597",
    )
    assert info["bars"] == 2
    assert info["path_rows"] == 1
    assert info["by_resource"] == {"food": 2, "wood": 1}
    assert info["unknown"] == 0
    assert info["total"] == 3


def test_classify_retreating_march_is_not_gathering() -> None:
    info = classify_troops_panel(
        _fixture(PANEL_RETREAT),
        "guia de movimento de tropas irrestrito\n"
        "unidades 10.605\nbatendo em retirada 00:00:15\nsua cidade",
    )
    assert info["bars"] == 0
    assert info["by_resource"] == {}
    assert info["unknown"] == 0
    assert info["total"] == 0


def test_path_row_without_target_name_is_unknown() -> None:
    """Viu 'a caminho de coletar' mas não o recurso: não dá para classificar."""
    info = classify_troops_panel(
        _fixture(PANEL_PATH),
        "guia de movimento de tropas irrestrito\n"
        "unidades 19.340\n"
        "a caminho de coletar 00:02:24\n"
        "unidades 33.053\nunidades 13.597",
    )
    assert info["path_rows"] == 1
    assert info["targets"] == {}
    assert info["unknown"] == 1


def test_green_bars_without_recognized_thumbnail_are_unknown() -> None:
    """Barra verde presente, miniatura fora do padrão → não inventa recurso."""
    shot = np.zeros((720, 1280, 3), dtype=np.uint8)
    shot[420:436, 492:600] = (65, 160, 3)
    info = classify_troops_panel(shot, "guia de movimento de tropas\nunidades 1.000")
    assert info["bars"] == 1
    assert info["by_resource"] == {}
    assert info["unknown"] == 1


def test_target_keywords_cover_all_resources_without_double_count() -> None:
    counts = gather_ui._resource_target_counts(
        "nv. 2 terra de cultivo\n"
        "nv. 3 campo madeireiro\n"
        "nv. 4 deposito de pedra\n"
        "nv. 5 deposito de ouro\n"
        "nv. 1 terra de cultivo"
    )
    assert counts == {"food": 2, "wood": 1, "stone": 1, "gold": 1}


def test_target_keyword_english_variants() -> None:
    counts = gather_ui._resource_target_counts(
        "farmland\nlumber mill\nstone deposit\ngold deposit"
    )
    assert counts == {"food": 1, "wood": 1, "stone": 1, "gold": 1}


def test_path_and_coleta_hints() -> None:
    text = (
        "a caminho de coletar 00:02:24 @ nv. 2 terra de cultivo\n"
        "coleta 00:54:37\ncoleta 00:50:12"
    )
    assert gather_ui._troops_path_row_hints(text) == 1
    # "coletar" não conta como status "Coleta" (é linha a caminho)
    assert gather_ui._troops_coleta_row_hints(text) == 2


# ------------------------------------------------------------------- ouro
def test_classify_gold_gathering_with_tiny_progress_bar() -> None:
    """No início de uma coleta longa a barra verde é só um sliver (7–11 px).

    Captura real (leidian1, Ouro nv.3, "Coleta 01:48:20"): a barra tem 11x17
    e a miniatura da mina é dourada. O detector de barras precisa achá-la e
    o template troops_gold precisa identificar o recurso.
    """
    shot = _fixture(PANEL_GOLD)
    boxes = troops_panel_gather_bar_boxes(shot)
    assert len(boxes) == 1
    assert boxes[0][2] <= 20 and 10 <= boxes[0][3] <= 24  # sliver, não barra cheia
    info = classify_troops_panel(
        shot,
        "guia de movimento de tropas irrestrito\nunidades 5.303\ncoleta 01:48:20",
    )
    assert info["bars"] == 1
    assert info["by_resource"] == {"gold": 1}
    assert info["unknown"] == 0
    assert info["total"] == 1
    assert info["bar_rows"][0]["resource"] == "gold"
    assert info["bar_rows"][0]["score"] >= 0.80


def test_classify_gold_path_row_by_target_text() -> None:
    """Ouro "A caminho de coletar": miniatura é das tropas; recurso vem do alvo."""
    info = classify_troops_panel(
        _fixture(PANEL_GOLD_PATH),
        "guia de movimento de tropas irrestrito\n"
        "unidades 5.303\n"
        "a caminho de coletar 00:01:25 @ nv. 3 deposito de ouro",
    )
    assert info["bars"] == 0
    assert info["path_rows"] == 1
    assert info["by_resource"] == {"gold": 1}
    assert info["unknown"] == 0
    assert info["total"] == 1


def test_classify_mixed_dark_theme_panel_with_duplicated_target_ocr() -> None:
    """Painel real da leidian1 (Idade das Trevas): Pedra + Ouro coletando,
    Madeira a caminho. A miniatura da Pedra é a variante escura (tan), o OCR
    duplicou o nome do alvo "campo madeireiro" — não pode contar Madeira 2.
    """
    info = classify_troops_panel(
        _fixture(PANEL_MIXED),
        "guia de movimento de tropas irrestrito\n"
        "unidades 11.503\ncoleta 01:29:48\n"
        "a caminho de coletar 00:03:17 @ nv. 2 campo madeireiro\n"
        "nv. 2 campo madeireiro\n"
        "unidades 13.257\nunidades 5.303\ncoleta 01:42:48\n",
    )
    assert info["bars"] == 2
    assert info["path_rows"] == 1
    assert info["by_resource"] == {"wood": 1, "stone": 1, "gold": 1}
    assert info["unknown"] == 0
    assert info["total"] == 3
    rows = {row["y"]: row for row in info["bar_rows"]}
    assert rows[268]["resource"] == "stone"
    assert rows[556]["resource"] == "gold"
    assert rows[268]["score"] >= 0.80 and rows[556]["score"] >= 0.80


def test_classify_dark_theme_three_gathering_rows() -> None:
    """Painel real da leidian1 (Idade das Trevas) com Pedra, Madeira e Ouro
    coletando. Cada miniatura do tema escuro tem seu template `*_dark`.
    """
    info = classify_troops_panel(
        _fixture(PANEL_DARK3),
        "guia de movimento de tropas irrestrito\n"
        "unidades 11.503\ncoleta 01:26:01\n"
        "unidades 13.257\ncoleta 01:38:21\n"
        "unidades 5.303\ncoleta 01:39:01\n",
    )
    assert info["bars"] == 3
    assert info["by_resource"] == {"wood": 1, "stone": 1, "gold": 1}
    assert info["unknown"] == 0
    assert info["total"] == 3
    assert [row["resource"] for row in info["bar_rows"]] == [
        "stone",
        "wood",
        "gold",
    ]
    assert all(row["score"] >= 0.80 for row in info["bar_rows"])


def test_classify_dark_theme_food_stone_wood_rows() -> None:
    """Painel real da leidian1 com as 3 filas desejadas: Comida, Pedra e Madeira.

    A Comida do tema escuro (campo verde/dourado sobre terra tan) tem template
    próprio; as 3 miniaturas são reconhecidas sem incerteza — é o estado final
    do teste ao vivo (3/3 ativas).
    """
    info = classify_troops_panel(
        _fixture(PANEL_DARK3_FOOD),
        "guia de movimento de tropas irrestrito\n"
        "unidades 23.386\ncoleta 01:10:17\n"
        "unidades 11.503\ncoleta 01:16:55\n"
        "unidades 13.257\ncoleta 01:29:14\n",
    )
    assert info["bars"] == 3
    assert info["by_resource"] == {"food": 1, "wood": 1, "stone": 1}
    assert info["unknown"] == 0
    assert info["total"] == 3
    assert [row["resource"] for row in info["bar_rows"]] == [
        "food",
        "stone",
        "wood",
    ]
    assert all(row["score"] >= 0.80 for row in info["bar_rows"])


def test_two_gathering_rows_are_not_double_counted_by_green_specks() -> None:
    """Regressão ao vivo: 2 marchas viravam 5 linhas (Madeira 4).

    A barra cheia da linha 2 tem 415 px e o texto deixa 3 pontinhos verdes de
    3x6 px na mesma linha. Cada pontinho virava uma "linha" extra e era
    classificado como Madeira de novo. O detector agora exige altura/área de
    barra e agrupa blobs pelo mesmo y: 2 marchas = 2 linhas.
    """
    shot = _fixture(PANEL_2)
    boxes = troops_panel_gather_bar_boxes(shot)
    assert len(boxes) == 2
    info = classify_troops_panel(
        shot,
        "guia de movimento de tropas irrestrito\n"
        "unidades 23.592\ncoleta 01:04:32\n"
        "unidades 13.257\ncoleta 00:03:37\n",
    )
    assert info["bars"] == 2
    assert info["by_resource"] == {"food": 1, "wood": 1}
    assert info["unknown"] == 0
    assert info["total"] == 2


def test_second_dark_wood_variant_is_recognized() -> None:
    """Regressão ao vivo (leidian1, 19:02): Madeira nv.2 do tema Trevas com a
    segunda arte (levemente maior/deslocada) ficava com score 0.671 contra
    ``troops_wood_dark`` e a linha era tratada como "sem recurso reconhecido"
    — o bot então não enviava filas. A variante nova (``troops_wood_dark2``)
    foi extraída do próprio frame salvo em logs/gather_list_debug.png.

    Painel: Madeira (y=268, barra recém-iniciada) + Comida (y=412).
    """
    shot = _fixture(PANEL_2_DARK2)
    boxes = troops_panel_gather_bar_boxes(shot)
    assert len(boxes) == 2
    info = classify_troops_panel(
        shot,
        "guia de movimento de tropas irrestrito\n"
        "unidades 18.546\ncoleta 01:34:30\n"
        "unidades 23.592\ncoleta 00:47:19\n",
    )
    assert info["bars"] == 2
    assert info["by_resource"] == {"food": 1, "wood": 1}
    assert info["unknown"] == 0
    assert info["total"] == 2
    rows = {row["y"]: row for row in info["bar_rows"]}
    assert rows[268]["resource"] == "wood"
    assert rows[412]["resource"] == "food"
    assert rows[268]["score"] >= 0.80 and rows[412]["score"] >= 0.80


# ------------------------------------------------------ _inspect_active_gathers
class _Ctx:
    """Contexto mínimo para _inspect_active_gathers (widget → painel → back)."""

    def __init__(self, panel: np.ndarray, initial: np.ndarray | None = None) -> None:
        self.initial = initial if initial is not None else _widget_shot()
        self.panel = panel
        self.closed = np.zeros((720, 1280, 3), dtype=np.uint8)
        self.state = "idle"
        self.taps: list[tuple[int, int, str]] = []
        self.logs: list[str] = []
        self.back_calls = 0
        self.device = self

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


def _widget_shot() -> np.ndarray:
    shot = np.zeros((720, 1280, 3), dtype=np.uint8)
    shot[127:163, 1158:1194] = (70, 170, 230)
    return shot


class _HeaderFailCtx(_Ctx):
    """O detector de cabeçalho falha, mas o painel abriu (widget sumiu)."""

    def _map_hud(self, shot=None) -> bool:
        return self.state != "panel"


def _ocr(monkeypatch, text: str) -> None:
    import src.vision.ocr_buttons as ocr

    monkeypatch.setattr(ocr, "ocr_available", lambda: True)
    monkeypatch.setattr(ocr, "read_text", lambda *a, **k: text)


def test_inspect_returns_resources_and_logs(monkeypatch) -> None:
    _ocr(
        monkeypatch,
        "guia de movimento de tropas irrestrito\nunidades 22.581\n"
        "unidades 32.562\nunidades 13.597",
    )
    ctx = _Ctx(_fixture(PANEL_3))
    info = GatherTask()._inspect_active_gathers(ctx)  # type: ignore[arg-type]
    assert info.active is True
    assert info.by_resource == {"food": 1, "wood": 1, "stone": 1}
    assert info.unknown == 0 and info.total == 3
    assert any("3 coleta(s) ativa(s)" in m for m in ctx.logs)
    assert any("Comida 1, Madeira 1, Pedra 1" in m for m in ctx.logs)
    assert ctx.back_calls >= 1


def test_inspect_reads_panel_when_header_detector_fails(monkeypatch) -> None:
    """Caso real (18:32): header não confirmou, painel aberto, bot deixou aberto.

    Se o widget de marchas sumiu e o HUD do mapa está coberto, o painel está
    aberto: o bot lê a lista, classifica e FECHA o painel (back).
    """
    import src.tasks.gather as gather_mod

    _ocr(
        monkeypatch,
        "guia de movimento de tropas irrestrito\n"
        "unidades 23.592\ncoleta 01:04:32\n"
        "unidades 13.257\ncoleta 00:03:37",
    )
    monkeypatch.setattr(gather_mod, "troops_panel_open", lambda shot: False)
    ctx = _HeaderFailCtx(_fixture(PANEL_2))
    info = GatherTask()._inspect_active_gathers(ctx)  # type: ignore[arg-type]
    assert info.active is True
    assert info.by_resource == {"food": 1, "wood": 1}
    assert info.unknown == 0
    assert any("widget de marchas sumiu" in m for m in ctx.logs)
    assert ctx.back_calls >= 1
    assert ctx.state == "closed"


def test_inspect_unknown_saves_debug_and_returns_uncertain(monkeypatch) -> None:
    """Miniatura não reconhecida → active None (não envia às cegas)."""
    _ocr(
        monkeypatch,
        "guia de movimento de tropas irrestrito\nunidades 19.340\n"
        "a caminho de coletar 00:02:24\nunidades 33.053\nunidades 13.597",
    )
    ctx = _Ctx(_fixture(PANEL_PATH))
    task = GatherTask()
    saved = {"n": 0}
    monkeypatch.setattr(
        task, "_save_gather_list_debug", lambda panel: saved.__setitem__("n", saved["n"] + 1)
    )
    info = task._inspect_active_gathers(ctx)  # type: ignore[arg-type]
    assert info.active is None
    assert info.unknown == 1
    assert saved["n"] == 1
    assert any("sem recurso reconhecido" in m for m in ctx.logs)
    assert any("gather_list_debug.png" in m for m in ctx.logs)


# --------------------------------------------------------- run: filas restantes
class _RunCtx:
    """Contexto para o run(): só o necessário; o envio em si é mockado."""

    def __init__(self, queues: list[dict]) -> None:
        self.instance_cfg = {"gather_queues": queues}
        self.config = {"gather_queues": queues}
        self.logs: list[str] = []
        self.go_city_calls = 0
        self.last_screenshot = None

    def log(self, msg: str) -> None:
        self.logs.append(msg)

    def wait(self, _s: float) -> None:
        pass

    def aborted(self) -> bool:
        return False

    def shot(self, refresh: bool = False) -> np.ndarray:
        return np.zeros((720, 1280, 3), dtype=np.uint8)

    def has_blocking_overlay(self, shot) -> bool:
        return False

    def clear_ui(self, rounds: int = 1) -> None:
        pass

    def go_city(self) -> bool:
        self.go_city_calls += 1
        return True


def _queue(resource: str, level: int = 2, enabled: bool = True) -> dict:
    return {"resource": resource, "level": level, "enabled": enabled}


def _wire_send(task: GatherTask) -> tuple[list[str], list[tuple[int, str, int]]]:
    """Mocka o fluxo de busca/marcha; devolve recursos e filas 'enviadas'."""
    selected: list[str] = []
    sent: list[tuple[int, str, int]] = []
    task._ensure_on_map = lambda c: True  # type: ignore[method-assign]
    task._open_search = lambda c: True  # type: ignore[method-assign]
    task._select_resource = (  # type: ignore[method-assign]
        lambda c, resource: selected.append(resource) or True
    )
    task._set_level_from_one = lambda c, level: True  # type: ignore[method-assign]

    def fake_search(c, *, queue_no: int, label: str, level: int) -> str:
        sent.append((queue_no, label, level))
        return "sent"

    task._search_and_march = fake_search  # type: ignore[method-assign]
    task._cancel_march_ui = lambda c: None  # type: ignore[method-assign]
    return selected, sent


def _run(task: GatherTask, ctx: _RunCtx) -> bool:
    return task.run(np.zeros((720, 1280, 3), dtype=np.uint8), ctx)  # type: ignore[arg-type]


def test_run_sends_only_remaining_queues_when_one_is_active() -> None:
    """3 filas (Comida/Madeira/Pedra), Madeira já coletando → envia Comida e Pedra."""
    task = GatherTask()
    ctx = _RunCtx([_queue("food"), _queue("wood"), _queue("stone")])
    task._inspect_active_gathers = lambda c: ActiveGathersInfo(  # type: ignore[method-assign]
        active=True,
        by_resource={"wood": 1},
        total=1,
        bars=1,
    )
    selected, sent = _wire_send(task)
    assert _run(task, ctx) is True
    assert selected == ["food", "stone"]
    assert [(no, label) for no, label, _lvl in sent] == [(1, "Comida"), (3, "Pedra")]
    assert any("1 de 3 fila(s) já ativa(s)" in m for m in ctx.logs)
    assert any("enviando só as 2 restante(s)" in m for m in ctx.logs)
    assert any("2/2 fila(s) restante(s) enviada(s)" in m for m in ctx.logs)
    assert ctx.go_city_calls == 1
    assert task.skipped_reason is None


def test_run_counts_two_active_of_same_resource() -> None:
    """Comida 2 + Madeira 1 ativas (2 linhas de comida) → só Pedra falta."""
    task = GatherTask()
    ctx = _RunCtx([_queue("food"), _queue("wood"), _queue("stone")])
    task._inspect_active_gathers = lambda c: ActiveGathersInfo(  # type: ignore[method-assign]
        active=True,
        by_resource={"food": 2, "wood": 1},
        total=3,
        bars=2,
        path_rows=1,
    )
    selected, sent = _wire_send(task)
    assert _run(task, ctx) is True
    assert selected == ["stone"]
    assert [(no, label) for no, label, _lvl in sent] == [(3, "Pedra")]
    assert any("2 de 3 fila(s) já ativa(s)" in m for m in ctx.logs)


def test_run_ignores_active_resource_not_in_queues() -> None:
    """Ouro ativo (não marcado) não impede as filas marcadas de serem enviadas."""
    task = GatherTask()
    ctx = _RunCtx([_queue("food"), _queue("wood")])
    task._inspect_active_gathers = lambda c: ActiveGathersInfo(  # type: ignore[method-assign]
        active=True,
        by_resource={"gold": 1},
        total=1,
        bars=1,
    )
    selected, sent = _wire_send(task)
    assert _run(task, ctx) is True
    assert selected == ["food", "wood"]
    assert [(no, label) for no, label, _lvl in sent] == [(1, "Comida"), (2, "Madeira")]
    assert any("0 de 2 fila(s) já ativa(s)" in m for m in ctx.logs)


def test_run_waits_when_every_marked_queue_is_active() -> None:
    task = GatherTask()
    ctx = _RunCtx([_queue("food"), _queue("wood"), _queue("stone")])
    task._inspect_active_gathers = lambda c: ActiveGathersInfo(  # type: ignore[method-assign]
        active=True,
        by_resource={"food": 1, "wood": 1, "stone": 1},
        total=3,
        bars=3,
    )
    selected, sent = _wire_send(task)
    assert _run(task, ctx) is False
    assert selected == [] and sent == []
    assert task.skipped_reason == "active_gathers"
    assert any("todas as 3 fila(s) marcada(s) já estão coletando" in m for m in ctx.logs)


def test_run_uncertain_does_not_send() -> None:
    task = GatherTask()
    ctx = _RunCtx([_queue("food"), _queue("wood"), _queue("stone")])
    task._inspect_active_gathers = lambda c: ActiveGathersInfo(  # type: ignore[method-assign]
        active=None, total=2, unknown=1
    )
    selected, sent = _wire_send(task)
    assert _run(task, ctx) is False
    assert selected == [] and sent == []
    assert task.skipped_reason == "uncertain"
    assert any("não confirmei a lista de marchas" in m for m in ctx.logs)


def test_run_sends_all_queues_when_nothing_is_active() -> None:
    task = GatherTask()
    ctx = _RunCtx([_queue("food"), _queue("wood"), _queue("stone")])
    task._inspect_active_gathers = lambda c: ActiveGathersInfo(  # type: ignore[method-assign]
        active=False
    )
    selected, sent = _wire_send(task)
    assert _run(task, ctx) is True
    assert selected == ["food", "wood", "stone"]
    assert [label for _no, label, _lvl in sent] == ["Comida", "Madeira", "Pedra"]
    assert any("3/3 fila(s) enviada(s)" in m for m in ctx.logs)


def test_run_cancels_remaining_on_no_free_march() -> None:
    """Se o jogo recusar por falta de marcha livre, para e não insiste."""
    task = GatherTask()
    ctx = _RunCtx([_queue("food"), _queue("wood")])
    task._inspect_active_gathers = lambda c: ActiveGathersInfo(  # type: ignore[method-assign]
        active=True,
        by_resource={"stone": 1},
        total=1,
        bars=1,
    )
    task._ensure_on_map = lambda c: True  # type: ignore[method-assign]
    task._open_search = lambda c: True  # type: ignore[method-assign]
    task._select_resource = lambda c, r: True  # type: ignore[method-assign]
    task._set_level_from_one = lambda c, lvl: True  # type: ignore[method-assign]
    task._search_and_march = lambda c, **k: "no_troops"  # type: ignore[method-assign]
    cancelled = {"n": 0}
    task._cancel_march_ui = (  # type: ignore[method-assign]
        lambda c: cancelled.__setitem__("n", cancelled["n"] + 1)
    )
    assert _run(task, ctx) is False
    assert cancelled["n"] == 1
    assert any("sem tropas/marchas livres" in m for m in ctx.logs)
    assert any("nenhuma marcha enviada" in m for m in ctx.logs)


def test_run_rechecks_troops_when_march_panel_not_confirmed() -> None:
    """Madeira/Pedra saíram, mas o painel não fechou a tempo (falso negativo).

    Ao vivo o bot dizia "nenhuma marcha enviada" com as 2 marchas ativas. Agora
    ele relê a lista de Tropas: se o total de coletas ativas aumentou, confirma
    o envio e devolve True (para o worker hibernar/fechar a rodada).
    """
    task = GatherTask()
    ctx = _RunCtx([_queue("gold", 3), _queue("wood"), _queue("stone")])
    infos = [
        ActiveGathersInfo(active=True, by_resource={"gold": 1}, total=1, bars=1),
        ActiveGathersInfo(
            active=True,
            by_resource={"gold": 1, "wood": 1, "stone": 1},
            total=3,
            bars=3,
        ),
    ]
    task._inspect_active_gathers = lambda c: infos.pop(0)  # type: ignore[method-assign]
    task._ensure_on_map = lambda c: True  # type: ignore[method-assign]
    task._open_search = lambda c: True  # type: ignore[method-assign]
    task._select_resource = lambda c, r: True  # type: ignore[method-assign]
    task._set_level_from_one = lambda c, lvl: True  # type: ignore[method-assign]
    task._search_and_march = lambda c, **k: "fail"  # type: ignore[method-assign]
    task._cancel_march_ui = lambda c: None  # type: ignore[method-assign]

    assert _run(task, ctx) is True
    assert any(
        "lista de Tropas mostra 3 coleta(s) ativa(s)" in m for m in ctx.logs
    )
    assert any(
        "2 fila(s) restante(s) enviada(s) (confirmadas na lista)" in m
        for m in ctx.logs
    )
    assert not any("nenhuma marcha enviada" in m for m in ctx.logs)
    assert ctx.go_city_calls == 1
