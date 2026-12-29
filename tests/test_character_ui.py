from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from src.vision import character_ui as ui
from src.vision.screens import find_login_start


FIX = Path(__file__).parent / "fixtures"


def _load(name: str) -> np.ndarray:
    image = cv2.imread(str(FIX / name), cv2.IMREAD_COLOR)
    assert image is not None, name
    return cv2.cvtColor(image, cv2.COLOR_BGR2RGB)


def test_character_list_real_frame_finds_only_gold_stars() -> None:
    scan = ui.scan_character_list(_load("character_list_top_l0.png"))

    assert ui.looks_like_character_list(_load("character_list_top_l0.png")) is True
    assert scan.star_count == 2
    assert [c.name for c in scan.stars] == ["rksA001", "RKS Murok 2"]
    assert all(c.is_star for c in scan.stars)
    # A seção normal (Drogon BR / Governador) não entra na rotação.
    normal = [c for c in scan.cards if not c.is_star]
    assert len(normal) == 2
    assert all(c.name == "" for c in normal)
    # ✓ verde no primeiro cartão, que estava ativo na captura.
    assert scan.active is not None
    assert scan.active.name == "rksA001"
    assert scan.active.is_active is True
    assert scan.stars[1].is_active is False


def test_scrolled_list_keeps_card_identity_and_active() -> None:
    top = ui.scan_character_list(_load("character_list_top_l0.png"))
    scrolled = ui.scan_character_list(_load("character_list_scrolled_l0.png"))

    # A rolagem desloca os cartões; a impressão digital do nome mantém a
    # identidade para não duplicar/errar a ordem.
    assert len(scrolled.stars) == 2
    assert scrolled.stars[0].same_as(top.stars[0])
    assert scrolled.stars[1].same_as(top.stars[1])
    assert not scrolled.stars[0].same_as(top.stars[1])
    assert scrolled.active is not None
    assert scrolled.active.name == "rksA001"
    # Os cartões mudaram de posição na tela (rolagem real).
    assert top.stars[0].y != scrolled.stars[0].y


def test_other_screens_are_not_character_list() -> None:
    for name in (
        "character_city_full_l1.png",
        "character_city_transition_l0.png",
        "character_profile_l0.png",
        "character_settings_l0.png",
        "character_login_dialog_l0.png",
        "character_login_start_l0.png",
        "character_after_switch_info_l0.png",
    ):
        shot = _load(name)
        assert not ui.looks_like_character_list(shot), name
    # Perfil e Configurações são telas distintas do fluxo: só a própria imagem
    # pode ser classificada como tal (o diálogo de login tem a lista atrás).
    for name in (
        "character_city_full_l1.png",
        "character_city_transition_l0.png",
        "character_login_dialog_l0.png",
        "character_login_start_l0.png",
        "character_after_switch_info_l0.png",
    ):
        shot = _load(name)
        assert not ui.looks_like_profile(shot), name
        assert not ui.looks_like_settings(shot), name
    assert ui.looks_like_profile(_load("character_profile_l0.png"))
    assert not ui.looks_like_settings(_load("character_profile_l0.png"))
    assert ui.looks_like_settings(_load("character_settings_l0.png"))
    assert not ui.looks_like_profile(_load("character_settings_l0.png"))


def test_profile_opens_settings_at_real_gear() -> None:
    shot = _load("character_profile_l0.png")
    assert ui.looks_like_profile(shot)
    point = ui.profile_settings_point(shot)
    assert point is not None
    # Engrenagem "Configurações" real em (1085, 590); o rótulo fica ~52 px abaixo.
    assert abs(point[0] - 1085) <= 12
    assert abs(point[1] - 590) <= 12


def test_settings_opens_personagens_block() -> None:
    shot = _load("character_settings_l0.png")
    assert ui.looks_like_settings(shot)
    point = ui.settings_characters_point(shot)
    assert point is not None
    # Bloco "Personagens" real em ~(336, 371); o rótulo fica ~66 px abaixo.
    assert abs(point[0] - 347) <= 15
    assert abs(point[1] - 372) <= 12


def test_settings_with_governor_banner_is_not_profile() -> None:
    """Regressão ao vivo: banner "Governador ..." no topo de Configurações.

    A leitura antiga (qualquer "governador" no título = Perfil) fazia o bot
    tentar a engrenagem na tela de Configurações e nunca abrir Personagens.
    """
    shot = _load("character_settings_banner_l0.png")
    assert ui.looks_like_settings(shot)
    assert not ui.looks_like_profile(shot)
    assert not ui.looks_like_character_list(shot)
    assert ui.settings_characters_point(shot) is not None


def test_city_of_second_character_is_not_a_character_screen() -> None:
    """A cidade do RKS Murok 2 (poder 757.885) não é lista/perfil/config."""
    shot = _load("character_city_murok_l0.png")
    assert not ui.looks_like_character_list(shot)
    assert not ui.looks_like_profile(shot)
    assert not ui.looks_like_settings(shot)


def test_login_dialog_uses_cyan_sim_not_red_nao() -> None:
    shot = _load("character_login_dialog_l0.png")
    # A lista fica escurecida atrás do diálogo: não pode ser confundida com
    # "Configurações" (o título da config aparece ao fundo).
    assert ui.looks_like_login_confirm(shot)
    assert not ui.looks_like_settings(shot)
    point = ui.login_confirm_point(shot)
    assert point is not None
    # SIM ciano real em (813, 510); NÃO vermelho fica em ~(477, 510).
    assert abs(point[0] - 813) <= 8
    assert abs(point[1] - 510) <= 8


def test_info_popup_after_switch_has_confirmar_only() -> None:
    shot = _load("character_after_switch_info_l0.png")
    assert not ui.looks_like_login_confirm(shot)
    point = ui.find_confirmar_button(shot)
    assert point is not None
    assert abs(point[0] - 646) <= 10
    assert abs(point[1] - 511) <= 10
    # No splash/INFO não há falso CONFIRMAR.
    assert ui.find_confirmar_button(_load("character_login_start_l0.png")) is None
    assert ui.find_confirmar_button(_load("character_city_full_l1.png")) is None


def test_login_start_template_still_detects_splash() -> None:
    shot = _load("character_login_start_l0.png")
    point = find_login_start(shot, game_language="pt")
    assert point is not None
    assert 550 <= point[0] <= 750 and 550 <= point[1] <= 660


def test_fold_and_name_cleanup_tolerate_orc_noise() -> None:
    assert ui.fold_text("Personagens Estrela") == "personagens estrela"
    assert ui.name_key("RKS Murok 2") == "rksmurok2"
    assert ui.clean_character_name("| rksA001 o") == "rksA001"
    assert ui.clean_character_name("\\ Drogon BR") == "Drogon BR"
    assert ui.clean_character_name("RKS Murok 2") == "RKS Murok 2"
    assert ui.similarity("rksA001", "*ksA001") >= 0.7
    assert ui.similarity("RKS Murok 2", "Governador23444040") < 0.4
