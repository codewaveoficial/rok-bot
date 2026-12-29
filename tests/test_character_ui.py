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


def test_new_account_settings_layout_finds_personagens_top_right() -> None:
    """Conta nova (29/12): "Personagens" fica na 1ª linha à direita da grade.

    A conta antiga tinha o bloco na 2ª linha à esquerda; uma coordenada fixa
    (ou ROI só na esquerda) fazia o bot tocar no lugar errado e não abrir a
    lista. O ponto deve ser achado pelo rótulo em toda a grade.
    """
    shot = _load("character_settings_new_l0.png")
    assert ui.looks_like_settings(shot)
    assert not ui.looks_like_profile(shot)
    point = ui.settings_characters_point(shot)
    assert point is not None
    assert abs(point[0] - 925) <= 15
    assert abs(point[1] - 190) <= 15


def test_new_account_similar_star_names_f1_f2_are_two_distinct_cards() -> None:
    """Conta nova (29/12): os 2 ESTRELA são "... F1" e "... F2".

    O OCR lê os dois nomes com alta semelhança e a impressão digital difere
    em poucos bits; antes o segundo cartão era colapsado no primeiro na
    deduplicação e a troca ficava incompleta (1 de 2). Os dois precisam ser
    lidos como cartões distintos, com o ✓ verde no F1.
    """
    shot = _load("character_list_f1_f2_l0.png")
    scan = ui.scan_character_list(shot)

    assert scan.star_count == 2
    assert len(scan.stars) == 2
    assert scan.stars[0].name.endswith("F1")
    assert scan.stars[1].name.endswith("F2")
    assert scan.stars[0].is_star and scan.stars[1].is_star
    assert scan.stars[0].is_active is True
    assert scan.stars[1].is_active is False
    # O problema real: nomes/hashes muito parecidos, mas personagens diferentes.
    assert ui.similarity(scan.stars[0].name, scan.stars[1].name) > 0.8
    assert scan.stars[0].name_hash != scan.stars[1].name_hash
    assert not scan.stars[0].same_as(scan.stars[1])


def test_same_as_respects_short_suffix_but_tolerates_long_id_ocr() -> None:
    def card(name: str) -> ui.CharacterCard:
        return ui.CharacterCard(x=0, y=0, w=1, h=1, name=name, is_star=True)

    assert not card("[-FD-]fDKing F1").same_as(card("[-FD-]fDKing F2"))
    assert not card("RKS Murok 2").same_as(card("RKS Murok 3"))
    assert card("RKS Murok 2").same_as(card("RKS Murok 2"))
    # IDs longos continuam tolerando OCR (um dígito perdido no fim).
    assert card("Governador23444040").same_as(card("Governador2344405"))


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
