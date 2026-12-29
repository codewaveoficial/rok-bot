"""Regressões do REUNIR na leidian1 (gather lento / nó deslocado).

Ao vivo na leidian1: depois do BUSCAR, o card com o REUNIR levava ~2 s para
animar/abrir e o nó ficava em ~(600,335) (0.47w, 0.465h), não no centro
(640,345). O bot olhava uma única vez com 0,55 s, não via o card, clicava no
nó (errando o ponto) e acabava fechando o card que estava abrindo. Além disso,
o teste de "painel de busca aberto" rodava antes do template e podia adiar o
card já visível.

Correções cobertas aqui:
1. `_locate_reunir` tenta o template ANTES do bloqueio de painel aberto.
2. `_search_and_march` espera o card (polling) antes de clicar no nó.
3. `_open_node_and_find_reunir` cobre o nó deslocado (0.47, 0.465) e repete a
   checagem em emulador lento.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

import src.tasks.gather as gather_mod
from src.tasks.gather import GatherTask
from src.vision.matcher import MatchResult

SHOT = np.zeros((720, 1280, 3), dtype=np.uint8)
CARD = (931, 478)


class _Ctx:
    def __init__(self, matcher=None, config=None):
        self.matcher = matcher
        self.config = config or {}
        self.taps: list[tuple[int, int, str]] = []
        self.logs: list[str] = []

    def shot(self, refresh: bool = False):
        return SHOT

    def size(self, screenshot=None) -> tuple[int, int]:
        return 1280, 720

    def tap_xy(self, x: int, y: int, label: str = "") -> bool:
        self.taps.append((int(x), int(y), label))
        return True

    def wait(self, _s: float) -> None:
        pass

    def log(self, msg: str) -> None:
        self.logs.append(msg)

    def aborted(self) -> bool:
        return False


class _FakeMatcher:
    def __init__(self, match=None):
        self.match = match
        self.calls: list[tuple[str, dict]] = []

    def template_path(self, name: str) -> Path:
        return (
            Path(gather_mod.__file__).resolve().parent.parent
            / "assets"
            / "pt"
            / f"{name}.png"
        )

    def is_usable(self, name: str, *, allow_small: bool = False) -> bool:
        return name == "reunir"

    def has_template(self, name: str) -> bool:
        return False

    def find(self, shot, name: str, **kwargs):
        self.calls.append((name, kwargs))
        return self.match


def _reunir_card() -> MatchResult:
    return MatchResult("reunir", 826, 433, 0.81, 210, 90)  # centro (931, 478)


def test_locate_reunir_uses_template_even_if_panel_detector_says_open(monkeypatch) -> None:
    """O card pode coexistir com elementos que parecem 'painel aberto'."""
    task = GatherTask()
    ctx = _Ctx(matcher=_FakeMatcher(_reunir_card()))
    monkeypatch.setattr(gather_mod, "is_search_panel_really_open", lambda *a, **k: True)
    monkeypatch.setattr(
        gather_mod,
        "find_reunir_button_debug",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("não deveria usar cor")),
    )
    pt, src = task._locate_reunir(ctx, node=(640, 345), w=1280, h=720)  # type: ignore[arg-type]
    assert pt == CARD
    assert src.startswith("template/")
    assert any("match reunir" in m for m in ctx.logs)
    assert not any("adiado" in m for m in ctx.logs)


def test_locate_reunir_skips_color_when_search_panel_is_really_open(monkeypatch) -> None:
    """Sem template e com painel aberto, a cor não pode confundir BUSCAR."""
    task = GatherTask()
    ctx = _Ctx(matcher=_FakeMatcher(None))
    monkeypatch.setattr(gather_mod, "is_search_panel_really_open", lambda *a, **k: True)
    monkeypatch.setattr(
        gather_mod,
        "find_reunir_button_debug",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("não deveria usar cor")),
    )
    pt, src = task._locate_reunir(ctx, node=(640, 345), w=1280, h=720)  # type: ignore[arg-type]
    assert pt is None and src == ""
    assert any("painel de busca ainda aberto" in m for m in ctx.logs)


def test_search_and_march_waits_for_card_before_clicking_node(monkeypatch) -> None:
    """Card demora ~2 s: a 1ª olhada falha, a 2ª acha — sem clicar no nó."""
    task = GatherTask()
    ctx = _Ctx()
    calls = {"locate": 0}

    monkeypatch.setattr(task, "_level_buttons", lambda c: None)
    monkeypatch.setattr(task, "_find_buscar_button", lambda c, shot: ((641, 487), "teste"))
    monkeypatch.setattr(task, "_click_buscar_and_wait", lambda c, b, m: True)

    def fake_locate(c, *, node, w, h):
        calls["locate"] += 1
        if calls["locate"] == 1:
            return None, ""
        return CARD, "template/0.81"

    monkeypatch.setattr(task, "_locate_reunir", fake_locate)
    monkeypatch.setattr(
        task,
        "_open_node_and_find_reunir",
        lambda c, *, w, h: (_ for _ in ()).throw(
            AssertionError("não deveria clicar no nó: o card abriu sozinho")
        ),
    )
    monkeypatch.setattr(task, "_find_novas_tropas", lambda c, *, w, h: (None, ""))
    monkeypatch.setattr(task, "_save_reunir_debug", lambda *a, **k: None)
    monkeypatch.setattr(task, "_looks_like_resource_card", lambda c: True)

    result = task._search_and_march(ctx, queue_no=1, label="Madeira", level=2)  # type: ignore[arg-type]
    assert result == "fail"  # parou em "Novas tropas" (não testado aqui)
    assert calls["locate"] == 2
    assert any("REUNIR via template/0.81" in m for m in ctx.logs)
    assert ctx.taps == [(931, 478, "REUNIR")]


def test_open_node_fallback_tries_left_shifted_node(monkeypatch) -> None:
    """O nó da leidian1 fica em ~(600,335); o fallback precisa clicar lá."""
    task = GatherTask()
    ctx = _Ctx()
    monkeypatch.setattr(task, "_locate_reunir", lambda c, *, node, w, h: (None, ""))
    monkeypatch.setattr(task, "_save_reunir_debug", lambda *a, **k: None)
    pt, src = task._open_node_and_find_reunir(ctx, w=1280, h=720)  # type: ignore[arg-type]
    assert pt is None and src == ""
    coords = [(x, y) for x, y, _ in ctx.taps]
    assert coords[0] == (640, 345)  # nó centro (mantém o caminho antigo)
    assert (601, 334) in coords  # nó centro-esq = (0.47w, 0.465h) da leidian1
    labels = [lab for _x, _y, lab in ctx.taps]
    assert "nó centro-esq" in labels


def test_open_node_finds_card_on_left_node(monkeypatch) -> None:
    task = GatherTask()
    ctx = _Ctx()
    calls = {"n": 0}

    def fake_locate(c, *, node, w, h):
        calls["n"] += 1
        # candidato 1 (centro): 2 olhadas sem card; candidato 2 (centro-esq): acha
        if calls["n"] >= 3:
            return CARD, "template/0.81"
        return None, ""

    monkeypatch.setattr(task, "_locate_reunir", fake_locate)
    monkeypatch.setattr(task, "_save_reunir_debug", lambda *a, **k: None)
    pt, src = task._open_node_and_find_reunir(ctx, w=1280, h=720)  # type: ignore[arg-type]
    assert pt == CARD
    assert src == "template/0.81"
    assert ctx.taps == [(640, 345, "nó centro"), (601, 334, "nó centro-esq")]


def test_search_and_march_rejects_empty_tile_card(monkeypatch) -> None:
    """Card "Desocupado" (mapa vazio) não é nó de recurso: não manda marcha.

    Regressão ao vivo (leidian1, ouro nv.1): o BUSCAR não achou nó, o fallback
    clicou o mapa, abriu o card de terreno e o template REUNIR casou no botão
    "Marcha" — enviando uma marcha comum para X:1051 Y:1065.
    """
    task = GatherTask()
    ctx = _Ctx()
    monkeypatch.setattr(task, "_level_buttons", lambda c: None)
    monkeypatch.setattr(task, "_find_buscar_button", lambda c, shot: ((641, 487), "teste"))
    monkeypatch.setattr(task, "_click_buscar_and_wait", lambda c, b, m: True)
    monkeypatch.setattr(task, "_locate_reunir", lambda c, *, node, w, h: (CARD, "template/0.82"))
    monkeypatch.setattr(task, "_looks_like_resource_card", lambda c: False)
    monkeypatch.setattr(task, "_save_reunir_debug", lambda *a, **k: None)
    cancelled = {"n": 0}
    monkeypatch.setattr(
        task, "_cancel_march_ui", lambda c: cancelled.__setitem__("n", cancelled["n"] + 1)
    )
    monkeypatch.setattr(
        task,
        "_find_novas_tropas",
        lambda c, *, w, h: (_ for _ in ()).throw(
            AssertionError("não deveria seguir para Novas tropas num card de terreno")
        ),
    )

    result = task._search_and_march(ctx, queue_no=1, label="Ouro", level=1)  # type: ignore[arg-type]
    assert result == "not_found"
    assert "REUNIR" not in [lab for _x, _y, lab in ctx.taps]
    assert cancelled["n"] == 1
    assert any("não é de recurso" in m for m in ctx.logs)


def test_search_and_march_rejects_unconfirmed_card(monkeypatch) -> None:
    """OCR não confirmou o card → não clica em REUNIR (conservador)."""
    task = GatherTask()
    ctx = _Ctx()
    monkeypatch.setattr(task, "_level_buttons", lambda c: None)
    monkeypatch.setattr(task, "_find_buscar_button", lambda c, shot: ((641, 487), "teste"))
    monkeypatch.setattr(task, "_click_buscar_and_wait", lambda c, b, m: True)
    monkeypatch.setattr(task, "_locate_reunir", lambda c, *, node, w, h: (CARD, "template/0.82"))
    monkeypatch.setattr(task, "_looks_like_resource_card", lambda c: None)
    monkeypatch.setattr(task, "_save_reunir_debug", lambda *a, **k: None)
    monkeypatch.setattr(task, "_cancel_march_ui", lambda c: None)

    result = task._search_and_march(ctx, queue_no=1, label="Ouro", level=1)  # type: ignore[arg-type]
    assert result == "not_found"
    assert "REUNIR" not in [lab for _x, _y, lab in ctx.taps]
    assert any("não confirmei que o card é de recurso" in m for m in ctx.logs)


def test_looks_like_resource_card_distinguishes_real_ocr_texts(monkeypatch) -> None:
    """Textos reais de OCR: card de recurso x card de terreno vazio."""
    import src.vision.ocr_buttons as ocr

    monkeypatch.setattr(ocr, "ocr_available", lambda: True)
    task = GatherTask()

    resource_text = (
        "e ponto de recurso x:1055 y:1054\n"
        "nivel 2 campo madeireiro\n"
        "reservas 315.000\n"
        "coletor nenhum\n"
        "proprietario nenhum"
    )
    monkeypatch.setattr(ocr, "read_text", lambda *a, **k: resource_text)
    assert task._looks_like_resource_card(_Ctx()) is True  # type: ignore[arg-type]

    tile_text = (
        "mapa x:1055 y:1051\n"
        "desocupado\n"
        "proprietario [szd]"
    )
    monkeypatch.setattr(ocr, "read_text", lambda *a, **k: tile_text)
    assert task._looks_like_resource_card(_Ctx()) is False  # type: ignore[arg-type]

    monkeypatch.setattr(ocr, "read_text", lambda *a, **k: "")
    assert task._looks_like_resource_card(_Ctx()) is None  # type: ignore[arg-type]


def test_search_and_march_does_not_click_map_when_no_card(monkeypatch) -> None:
    """BUSCAR sem nó: não clica no mapa às cegas — devolve "não encontrado"."""
    task = GatherTask()
    ctx = _Ctx()
    clock = {"t": 1000.0}

    def fake_monotonic() -> float:
        clock["t"] += 1.0
        return clock["t"]

    monkeypatch.setattr(gather_mod.time, "monotonic", fake_monotonic)
    monkeypatch.setattr(task, "_level_buttons", lambda c: None)
    monkeypatch.setattr(task, "_find_buscar_button", lambda c, shot: ((641, 487), "teste"))
    monkeypatch.setattr(task, "_click_buscar_and_wait", lambda c, b, m: True)
    monkeypatch.setattr(task, "_locate_reunir", lambda c, *, node, w, h: (None, ""))
    monkeypatch.setattr(task, "_save_reunir_debug", lambda *a, **k: None)
    monkeypatch.setattr(
        task,
        "_open_node_and_find_reunir",
        lambda c, *, w, h: (_ for _ in ()).throw(
            AssertionError("não deve clicar no mapa quando o card não apareceu")
        ),
    )
    monkeypatch.setattr(
        task,
        "_looks_like_resource_card",
        lambda c: (_ for _ in ()).throw(
            AssertionError("sem card, nem chega na validação do card")
        ),
    )

    result = task._search_and_march(ctx, queue_no=1, label="Ouro", level=1)  # type: ignore[arg-type]
    assert result == "not_found"
    # O clique no BUSCAR está mockado; o importante é que NENHUM clique no
    # mapa/nó aconteceu depois.
    assert [lab for _x, _y, lab in ctx.taps if lab != "BUSCAR"] == []
    assert any("nenhum campo de Ouro nv.1 no mapa" in m for m in ctx.logs)
