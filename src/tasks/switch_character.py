"""Troca automática de personagens do RoK pelas telas reais.

Fluxo validado ao vivo na leidian0 (29/12):

    cidade → avatar → PERFIL DO GOVERNADOR → Configurações → Personagens
    → cartão com estrela dourada → "LOGIN DE PERSONAGEM" → SIM
    → carregamento / "Toque para Iniciar" → cidade (pop-up INFO → CONFIRMAR).

A descoberta lê a seção "PERSONAGENS ESTRELA", acompanha a rolagem e confere
a contagem exibida no cabeçalho. Só cartões com estrela dourada são alvos:
personagens normais nunca são clicados. A confirmação da troca relê a lista e
exige o ✓ verde no cartão do alvo.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

import numpy as np

from src.tasks.base import BaseTask, TaskContext
from src.tasks.popups import CaptchaError
from src.vision import character_ui as ui
from src.vision.screens import find_login_start


@dataclass
class StarDiscovery:
    """Resultado de uma leitura completa da lista de personagens."""

    stars: list[ui.CharacterCard] = field(default_factory=list)
    active: ui.CharacterCard | None = None
    expected: int | None = None
    complete: bool = False

    @property
    def names(self) -> list[str]:
        return [c.name for c in self.stars]


def _label(card: ui.CharacterCard | None, fallback: str = "?") -> str:
    if card is None:
        return fallback
    return card.name or fallback


class SwitchCharacterTask(BaseTask):
    name = "switch_character"
    title = "Troca de personagens estrela"
    templates = ["login_start"]
    use_layout_fallback = False
    max_pages = 12

    def can_run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        return bool(ctx.instance_cfg.get("switch_characters"))

    def run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        """Compatibilidade: troca para ``_switch_target`` (modo antigo/manual)."""
        target = ctx.instance_cfg.get("_switch_target") or {}
        if not target:
            return False
        card = ui.CharacterCard(
            x=0,
            y=0,
            w=0,
            h=0,
            name=str(target.get("label") or target.get("id") or ""),
        )
        return self.switch_to(ctx, card, verify=True)

    # ------------------------------------------------------------- navegação
    def _wait_screen(
        self,
        ctx: TaskContext,
        predicate,
        timeout: float = 8.0,
        interval: float = 0.5,
    ):
        deadline = time.monotonic() + max(0.5, timeout)
        shot = None
        while time.monotonic() < deadline and not ctx.aborted():
            shot = ctx.shot(refresh=True)
            if predicate(shot):
                return shot
            ctx.wait(interval)
        return None

    def _login_point(self, ctx: TaskContext, shot: np.ndarray):
        return find_login_start(
            shot, game_language=str(ctx.config.get("game_language", "pt"))
        )

    def _dismiss_overlay(self, ctx: TaskContext, shot: np.ndarray) -> bool:
        """Só fecha modal real com back; nunca heurísticas de convite/promo.

        Testes ao vivo mostraram falsos positivos em quadros da cidade:
        ``clear_ui`` clicou no topo-direito e abriu "Reabastecer Recursos"; o
        detector de convite de aliança clicou num prédio e abriu o "Centro de
        Alianças"; o de promo mandou back no meio da transição. Pop-ups de
        evento/aliança ficam para o módulo Pop-ups no ciclo; aqui só se fecha
        um modal reconhecido e sem tocar em HUD.
        """
        if ctx._looks_like_modal(shot):
            ctx.log("Troca: modal aberto — back do Android.")
            ctx.device.back()
            ctx.wait(0.6)
            return True
        return False

    def _open_list(self, ctx: TaskContext, *, attempts: int = 3) -> bool:
        """Abre Personagens a partir do jogo (cidade OU mapa), perfil ou config.

        O avatar do canto superior esquerdo existe na cidade e no mapa e abre o
        Perfil nas duas vistas (validado ao vivo). Por isso a troca NÃO depende
        de ``is_in_city``: numa conta real a cidade foi classificada como mapa
        (o template city_button casou com o botão de mapa da cidade) e o desvio
        "mapa → cidade" só alternava as duas vistas.
        """
        for _attempt in range(max(7, attempts + 4)):
            if ctx.aborted():
                return False
            shot = ctx.shot(refresh=True)
            login_pt = self._login_point(ctx, shot)
            if login_pt is not None:
                ctx.tap_xy(login_pt[0], login_pt[1], "Toque para Iniciar")
                ctx.wait(2.0)
                continue

            if ui.looks_like_character_list(shot):
                return True
            if ui.looks_like_profile(shot):
                point = ui.profile_settings_point(shot)
                if point is None:
                    w, h = ctx.size(shot)
                    point = (int(round(w * 0.848)), int(round(h * 0.820)))
                    ctx.log("Troca: OCR da engrenagem falhou — usando o ponto visual padrão.")
                ctx.tap_xy(point[0], point[1], "engrenagem Configurações")
                if self._wait_screen(ctx, ui.looks_like_settings, 8.0) is not None:
                    continue
                ctx.log("Troca: Configurações não abriu após a engrenagem.")
                continue
            if ui.looks_like_settings(shot):
                point = ui.settings_characters_point(shot)
                if point is None:
                    ctx.log(
                        "Troca: OCR de Personagens falhou nesta Configurações — "
                        "não clico em ponto fixo; tento de novo."
                    )
                    ctx.wait(0.6)
                    continue
                ctx.tap_xy(point[0], point[1], "bloco Personagens")
                if self._wait_screen(ctx, ui.looks_like_character_list, 8.0) is not None:
                    return True
                ctx.log("Troca: lista de Personagens não abriu após o bloco.")
                continue

            if ui.looks_like_login_confirm(shot):
                # Diálogo de troca perdido: back cancela (não clica NÃO/SIM).
                try:
                    ctx.device.back()
                except Exception:
                    return False
                ctx.wait(0.6)
                continue
            if ctx.is_loading_screen(shot):
                ctx.wait(1.5)
                continue
            confirm = ui.find_confirmar_button(shot)
            if confirm is not None:
                ctx.tap_xy(confirm[0], confirm[1], "CONFIRMAR (pop-up)")
                ctx.wait(0.8)
                continue
            if self._dismiss_overlay(ctx, shot):
                continue

            # Cidade ou mapa com HUD: o avatar está no mesmo ponto e abre o
            # Perfil nas duas vistas.
            w, h = ctx.size(shot)
            ctx.tap_xy(
                int(round(w * 0.052)),
                int(round(h * 0.055)),
                "avatar do jogador",
                # Avatar fica na faixa superior (mesma zona da barra de
                # recursos); é um ícone de perfil seguro, não gasta gemas.
                ignore_hud_guard=True,
            )
            if self._wait_screen(ctx, ui.looks_like_profile, 8.0) is not None:
                continue
            ctx.log("Troca: perfil do governador não abriu após o avatar.")
            ctx.wait(0.8)
        return False

    def _close_to_city(self, ctx: TaskContext) -> bool:
        """Sai da lista/perfil/configurações com back (a vista anterior volta)."""
        for _ in range(6):
            if ctx.aborted():
                return False
            shot = ctx.shot(refresh=True)
            if (
                ui.looks_like_character_list(shot)
                or ui.looks_like_settings(shot)
                or ui.looks_like_profile(shot)
            ):
                try:
                    ctx.device.back()
                except Exception:
                    return False
                ctx.wait(0.65)
                continue
            return True
        return True

    def _close_list(self, ctx: TaskContext) -> bool:
        """Lista aberta: 3 backs (lista → config → perfil → jogo) e confere.

        Evita 3 OCRs completos por nível; se algum back foi consumido por um
        pop-up, o ``_close_to_city`` continua de onde parou.
        """
        for _ in range(3):
            if ctx.aborted():
                return False
            try:
                ctx.device.back()
            except Exception:
                return False
            ctx.wait(0.55)
        shot = ctx.shot(refresh=True)
        if (
            ui.looks_like_character_list(shot)
            or ui.looks_like_settings(shot)
            or ui.looks_like_profile(shot)
        ):
            return self._close_to_city(ctx)
        return True

    # ------------------------------------------------------------- rolagem
    def _scroll_top(self, ctx: TaskContext, *, attempts: int = 5) -> bool:
        for _ in range(attempts):
            before = ctx.shot(refresh=True)
            w, h = ctx.size(before)
            ctx.device.swipe(
                int(w * 0.50), int(h * 0.38),
                int(w * 0.50), int(h * 0.82),
                350,
            )
            ctx.wait(0.55)
            after = ctx.shot(refresh=True)
            if float(np.mean(np.abs(after.astype(np.int16) - before.astype(np.int16)))) < 1.5:
                return True
        return True

    def _scroll_down(self, ctx: TaskContext) -> None:
        shot = ctx.shot(refresh=True)
        w, h = ctx.size(shot)
        ctx.device.swipe(
            int(w * 0.50), int(h * 0.82),
            int(w * 0.50), int(h * 0.28),
            500,
        )
        ctx.wait(0.8)

    def _changed(self, before: np.ndarray, after: np.ndarray) -> float:
        return float(np.mean(np.abs(after.astype(np.int16) - before.astype(np.int16))))

    # ------------------------------------------------------------- leitura
    def _scan_all_pages(self, ctx: TaskContext) -> StarDiscovery:
        """Lista aberta e no topo: lê todas as estrelas, inclusive com rolagem."""
        shot = ctx.shot(refresh=True)
        expected = ui.read_star_section_count(shot)
        found: list[ui.CharacterCard] = []
        active: ui.CharacterCard | None = None
        no_new = 0

        for page in range(self.max_pages):
            cards = ui.detect_character_cards(shot)
            new = 0
            for card in cards:
                if card.is_active and active is None:
                    active = card
                if not card.is_star:
                    continue
                # Na MESMA página os cartões são personagens distintos, mesmo
                # com nomes quase iguais (ex.: "... F1" e "... F2"). Deduplica
                # só contra páginas anteriores, quando a rolagem reexibe o
                # mesmo cartão.
                if page > 0 and any(card.same_as(existing) for existing in found):
                    continue
                found.append(card)
                new += 1
            if expected is not None and len(found) >= expected:
                break
            if page + 1 >= self.max_pages:
                break
            before = shot
            self._scroll_down(ctx)
            shot = ctx.shot(refresh=True)
            if self._changed(before, shot) < 1.0:
                # Chegou ao fim da lista.
                cards = ui.detect_character_cards(shot)
                for card in cards:
                    if card.is_active and active is None:
                        active = card
                    if card.is_star and not any(card.same_as(x) for x in found):
                        found.append(card)
                        new += 1
                break
            if new == 0:
                no_new += 1
                if no_new >= 2:
                    break
            else:
                no_new = 0

        self._scroll_top(ctx)
        complete = expected is None or len(found) == expected
        return StarDiscovery(stars=found, active=active, expected=expected, complete=complete)

    def discover_stars(self, ctx: TaskContext) -> StarDiscovery | None:
        """Abre a lista, descobre todas as estrelas e volta à cidade."""
        if not self._open_list(ctx):
            ctx.log("Personagens: não abri a lista (Perfil → Configurações → Personagens).")
            return None
        self._scroll_top(ctx)
        disc = self._scan_all_pages(ctx)
        shot = ctx.shot(refresh=True)
        names = ", ".join(c.name or "?" for c in disc.stars)
        ctx.log(
            "Personagens: seção ESTRELA tem "
            + (f"{disc.expected} cartão(ões)" if disc.expected is not None else "contagem ilegível")
            + f"; li {len(disc.stars)} estrela(s)"
            + (f": {names}" if names else "")
            + f"; ativo no jogo: {_label(disc.active)}."
        )
        if not disc.complete:
            ctx.log(
                "Personagens: a contagem da seção não confere com os cartões lidos "
                f"({len(disc.stars)} de {disc.expected}). Vou salvar o frame e não "
                "trocar nesta rodada."
            )
            try:
                ctx.save_debug_frame(shot, "personagens_estrela")
            except Exception:
                pass
        elif not disc.stars:
            ctx.log("Personagens: nenhum personagem estrela marcado na lista.")
        self._close_list(ctx)
        return disc

    # ------------------------------------------------------------- troca
    def _find_target_card(
        self, ctx: TaskContext, target: ui.CharacterCard
    ) -> ui.CharacterCard | None:
        """Lista aberta e no topo: procura o cartão do alvo, rolando se preciso."""
        for page in range(self.max_pages):
            shot = ctx.shot(refresh=True)
            cards = ui.detect_character_cards(shot)
            for card in cards:
                if card.is_star and card.same_as(target):
                    return card
            if page + 1 >= self.max_pages:
                break
            before = shot
            self._scroll_down(ctx)
            after = ctx.shot(refresh=True)
            if self._changed(before, after) < 1.0:
                for card in ui.detect_character_cards(after):
                    if card.is_star and card.same_as(target):
                        return card
                break
        return None

    def _click_card_and_confirm(
        self, ctx: TaskContext, card: ui.CharacterCard
    ) -> bool:
        """Clica no cartão e, no diálogo real, só no SIM ciano (nunca NÃO)."""
        name = card.name or "personagem"
        for attempt in range(2):
            ctx.tap_xy(card.center[0], card.center[1], f"cartão {name}")
            deadline = time.monotonic() + 9.0
            while time.monotonic() < deadline and not ctx.aborted():
                shot = ctx.shot(refresh=True)
                if ui.looks_like_login_confirm(shot):
                    point = ui.login_confirm_point(shot)
                    if point is not None:
                        ctx.tap_xy(point[0], point[1], "SIM (entrar com personagem)")
                        ctx.log(f"Personagens: diálogo 'Entrar com este personagem?' → SIM ({name}).")
                        ctx.wait(1.0)
                        return True
                    ctx.wait(0.4)
                    continue
                if ui.looks_like_character_list(shot):
                    # Ainda na lista: o diálogo pode estar para abrir.
                    ctx.wait(0.5)
                    continue
                # Sem diálogo, mas o jogo já saiu da lista (troca direta).
                return True
            if ctx.aborted():
                return False
            shot = ctx.shot(refresh=True)
            if not ui.looks_like_character_list(shot):
                return True
            if attempt == 0:
                ctx.log(f"Personagens: clique em {name} não abriu o diálogo — tento mais uma vez.")
        ctx.log(f"Personagens: diálogo de confirmação não apareceu para {name}.")
        return False

    def _settle_after_switch(self, ctx: TaskContext) -> bool:
        """Espera splash/login/cidade e confirma o pop-up INFO pós-troca."""
        try:
            wait_s = float(ctx.instance_cfg.get("switch_wait_s", 120) or 120)
        except (TypeError, ValueError):
            wait_s = 120.0
        # Carregar o reino depois do SIM levou ~85 s no teste real (splash +
        # login + cidade); 90 s era curto demais com config antiga (25 s).
        timeout = max(120.0, wait_s)
        deadline = time.monotonic() + timeout
        city_hits = 0
        confirm_clicks = 0
        while time.monotonic() < deadline and not ctx.aborted():
            shot = ctx.shot(refresh=True)
            try:
                hit, _detail = ctx.is_verification(shot)
            except Exception:
                hit = False
            if hit:
                try:
                    ctx.captcha_detected = True
                    ctx.save_debug_frame(shot, "verificacao")
                except Exception:
                    pass
                raise CaptchaError("captcha")
            login_pt = find_login_start(
                shot, game_language=str(ctx.config.get("game_language", "pt"))
            )
            if login_pt is not None:
                ctx.tap_xy(login_pt[0], login_pt[1], "Toque para Iniciar (pós-troca)")
                ctx.wait(2.0)
                city_hits = 0
                continue
            if ui.looks_like_login_confirm(shot):
                # Clique em SIM não registrou: confirma de novo (mesmo botão).
                point = ui.login_confirm_point(shot)
                if point is not None and confirm_clicks < 2:
                    ctx.tap_xy(point[0], point[1], "SIM (confirmar troca)")
                    confirm_clicks += 1
                    ctx.wait(1.0)
                    continue
                ctx.wait(0.6)
                continue
            if ui.looks_like_character_list(shot):
                # Clique cancelado/lento: a lista continua aberta.
                ctx.wait(0.7)
                if ui.looks_like_character_list(ctx.shot(refresh=True)):
                    return False
                continue
            if ctx.is_loading_screen(shot) or ctx.is_loading_or_splash(shot):
                ctx.wait(1.5)
                city_hits = 0
                continue
            # Pop-up INFO (ex.: muralha) tem botão CONFIRMAR e aparece sobre a
            # cidade; o is_in_city sozinho não o reconhece.
            confirm = ui.find_confirmar_button(shot)
            if confirm is not None:
                ctx.tap_xy(confirm[0], confirm[1], "CONFIRMAR (pós-troca)")
                ctx.log("Personagens: pop-up INFO pós-troca confirmado (CONFIRMAR).")
                ctx.wait(1.0)
                city_hits = 0
                continue
            # A cidade desta conta pode ser classificada como "mapa" por um
            # falso positivo do template city_button; para a troca basta a HUD
            # do jogo ter voltado (login/loading/pop-up já tratados acima).
            if ctx.is_in_city(shot) or ctx.is_on_map(shot):
                city_hits += 1
                if city_hits >= 2:
                    return True
                ctx.wait(1.2)
                continue
            # Vídeo/cutscene ou tela intermediária: espera.
            city_hits = 0
            ctx.wait(1.0)
        return False

    def _verify_active(self, ctx: TaskContext, target: ui.CharacterCard) -> bool:
        """Relê a lista e exige ✓ verde no cartão do alvo."""
        if not self._open_list(ctx):
            ctx.log("Personagens: não consegui reabrir a lista para confirmar a troca.")
            self._close_to_city(ctx)
            return False
        self._scroll_top(ctx)
        active: ui.CharacterCard | None = None
        for page in range(self.max_pages):
            shot = ctx.shot(refresh=True)
            cards = ui.detect_character_cards(shot)
            active = next((c for c in cards if c.is_active), None)
            if active is not None:
                break
            if page + 1 >= self.max_pages:
                break
            before = shot
            self._scroll_down(ctx)
            after = ctx.shot(refresh=True)
            if self._changed(before, after) < 1.0:
                active = next(
                    (c for c in ui.detect_character_cards(after) if c.is_active), None
                )
                break
        self._close_list(ctx)
        if active is None:
            ctx.log("Personagens: não achei o ✓ verde do personagem ativo após a troca.")
            return False
        ok = active.same_as(target)
        ctx.log(
            f"Personagens: ativo após a troca = {_label(active)} "
            f"({_label(target)} esperado) — {'confere' if ok else 'NÃO confere'}."
        )
        return ok

    def switch_to(
        self,
        ctx: TaskContext,
        target: ui.CharacterCard,
        *,
        verify: bool = True,
    ) -> bool:
        """Garante que ``target`` (estrela) está ativo, com verificação opcional."""
        name = target.name or "personagem"
        if not self._open_list(ctx):
            ctx.log(f"Personagens: não abri a lista para trocar para {name}.")
            return False
        self._scroll_top(ctx)
        card = self._find_target_card(ctx, target)
        if card is None:
            ctx.log(f"Personagens: cartão de {name} não encontrado na lista — não troco.")
            try:
                ctx.save_debug_frame(ctx.shot(refresh=True), "personagem_alvo")
            except Exception:
                pass
            self._close_list(ctx)
            return False
        if card.is_active:
            ctx.log(f"Personagens: {_label(card)} já está ativo (✓ verde) — sem troca.")
            self._close_list(ctx)
            return True
        if not self._click_card_and_confirm(ctx, card):
            self._close_list(ctx)
            return False
        if not self._settle_after_switch(ctx):
            ctx.log(f"Personagens: troca para {name} não chegou à cidade a tempo.")
            try:
                ctx.save_debug_frame(ctx.shot(refresh=True), "troca_timeout")
            except Exception:
                pass
            self._close_to_city(ctx)
            return False
        if not verify:
            return True
        verified = self._verify_active(ctx, target)
        if not verified:
            ctx.log(f"Personagens: a troca para {name} NÃO foi confirmada pelo ✓ verde.")
            return False
        return True


def summary_names(discovery: StarDiscovery) -> str:
    return ", ".join(c.name or "?" for c in discovery.stars) or "(nenhum)"
