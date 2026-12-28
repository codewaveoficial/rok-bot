"""Detecção da tela de login do RoK ("Toque para Iniciar").

Regressão ao vivo: o OCR não lê esse texto (telas reais em tests/fixtures);
sem detectar o login, a preparação achava que era cidade e o worker rodava as
tarefas no login — tocando no ícone de diagnóstico de rede (topo-direita),
confundido com o widget de marchas.

A detecção principal é o template visual ``assets/pt/login_start.png``,
validado nas capturas reais: login 0.59–1.0; cidade/loading <= 0.43.
"""
from __future__ import annotations

from pathlib import Path

import cv2
import src.vision.screens as screens

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _load(name: str):
    image = cv2.imread(str(FIXTURES / name), cv2.IMREAD_COLOR)
    assert image is not None, f"fixture ausente: {name}"
    return cv2.cvtColor(image, cv2.COLOR_BGR2RGB)


def test_template_asset_present() -> None:
    path = screens.ASSETS / "pt" / "login_start.png"
    assert path.exists() and path.stat().st_size > 800


def test_find_login_start_on_real_login_frame() -> None:
    shot = _load("login_pt.jpg")
    pt = screens.find_login_start(shot)
    assert pt is not None
    # Texto "Toque para Iniciar" em ~(640, 605) no 1280x720.
    assert abs(pt[0] - 640) <= 6 and abs(pt[1] - 605) <= 6
    assert screens.is_login_screen(shot) is True


def test_find_login_start_on_second_login_scene() -> None:
    """Outra cena animada do login (fundo diferente) também é reconhecida."""
    shot = _load("login_pt_cena2.jpg")
    pt = screens.find_login_start(shot)
    assert pt is not None
    assert abs(pt[0] - 640) <= 10 and abs(pt[1] - 605) <= 10


def test_login_template_does_not_match_city(monkeypatch) -> None:
    shot = _load("city_pt.jpg")
    assert screens.find_login_start(shot) is None
    # Sem template, o fallback OCR também precisa dizer "não é login".
    monkeypatch.setattr(screens, "read_text", lambda *a, **k: "")
    assert screens.is_login_screen(shot) is False


def test_login_ocr_fallback_for_other_languages(monkeypatch) -> None:
    shot = _load("city_pt.jpg")
    # Idioma sem template -> usa o OCR textual.
    assert screens.find_login_start(shot, game_language="xx") is None
    monkeypatch.setattr(screens, "read_text", lambda *a, **k: "toque para iniciar")
    assert screens.is_login_screen(shot, game_language="xx") is True
    monkeypatch.setattr(screens, "read_text", lambda *a, **k: "unidades 19.340")
    assert screens.is_login_screen(shot, game_language="xx") is False


def test_login_text_indicates() -> None:
    assert screens.login_text_indicates("toque para iniciar")
    assert screens.login_text_indicates("i toque para iniciar 2")
    assert screens.login_text_indicates("TAP TO START")
    assert not screens.login_text_indicates("unidades 19.340")
    assert not screens.login_text_indicates("")
