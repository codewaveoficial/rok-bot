"""Ajuda automática da aliança (botão de aperto de mão no canto inferior direito).

Comportamento do jogo (validado ao vivo, leidian0, 1280x720 PT-BR):

- Quando há ajuda pendente, aparece no canto inferior direito uma bolha branca
  com o ícone verde (presentes) e o **aperto de mão** (Ajuda da Aliança), com um
  badge vermelho contando os pedidos (ex.: "2").
- Tocar no aperto de mão **ajuda todos os membros de uma vez**: o jogo mostra o
  toast "Você ajudou todos os membros." e o widget some. Não abre painel nem
  existe botão "Ajudar tudo".
- Sem ajuda pendente o widget some; sobra só o menu azul com outro badge
  vermelho ("..."/"51"), que NÃO é ajuda — o detector antigo (por cor) tocava
  nesse menu e ainda declarava sucesso sem verificar.

Detecção: ``src/vision/alliance_help.py`` (template embutido do aperto de mão).
Confirmação: o toast "Você ajudou todos os membros." por OCR e/ou o
desaparecimento do botão de ajuda. Se o toque for engolido, repete uma vez no
ponto redetectado; se não confirmar, NÃO declara sucesso.
"""
from __future__ import annotations

import numpy as np

from src.tasks.base import BaseTask, TaskContext
from src.vision.alliance_help import find_alliance_help
from src.vision.locator import Roi
from src.vision.ocr_buttons import read_text
from src.vision.screens import find_login_start

# Faixa do toast logo abaixo da barra de recursos: "Você ajudou todos os
# membros." (medido: psm 6 lê "voce ajudou todos os membros.").
TOAST_ROI = Roi(0.33, 0.14, 0.66, 0.20)


def help_toast_text(shot: np.ndarray) -> str:
    """OCR do toast de ajuda (string normalizada; "" se não houver)."""
    try:
        return read_text(shot, roi=TOAST_ROI, psm=6, max_width=900)
    except Exception:
        return ""


def help_toast_indicates(text: str) -> bool:
    """True se o texto for o toast de ajuda enviada."""
    low = (text or "").lower()
    if "ajudou todos" in low:
        return True
    if "ajudou" in low and "membros" in low:
        return True
    if "helped" in low and ("all" in low or "members" in low):
        return True
    return False


class AllianceTask(BaseTask):
    name = "alliance"
    title = "Aliança (ajuda)"
    templates = []  # template do aperto de mão já vem embutido
    use_layout_fallback = False

    # 1 toque + 1 retry (emulador lento pode engolir o primeiro).
    MAX_TAPS = 2

    def _lang(self, ctx: TaskContext) -> str:
        return str(ctx.config.get("game_language", "pt"))

    def _help_button(self, shot: np.ndarray, ctx: TaskContext):
        return find_alliance_help(shot, game_language=self._lang(ctx))

    def can_run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        if ctx.is_loading_screen(screenshot) or ctx._looks_like_modal(screenshot):
            return False
        if find_login_start(screenshot, game_language=self._lang(ctx)) is not None:
            return False
        return self._help_button(screenshot, ctx) is not None

    def run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        ctx.last_screenshot = screenshot
        lang = self._lang(ctx)
        if find_login_start(screenshot, game_language=lang) is not None:
            ctx.log("Aliança: tela de login — não toco no botão de ajuda.")
            return False

        shot = ctx.shot(refresh=True)
        button = self._help_button(shot, ctx)
        if button is None:
            ctx.log("Aliança: nenhuma ajuda pendente.")
            return False

        # Trava de segurança: só age na cidade (HUD do martelo/globo presente).
        # O widget de ajuda também só existe no HUD da cidade.
        if not (ctx._has_builder_hammer(shot) or ctx._has_map_city_toggle(shot)):
            ctx.log(
                "Aliança: HUD da cidade não confirmada — não toco no botão de ajuda."
            )
            return False

        ctx.log(
            f"Aliança: ajuda pendente (badge {button.badge_red}px vermelho) — "
            f"tocando no aperto de mão em ({button.x},{button.y})."
        )

        tap_x, tap_y = button.x, button.y
        for attempt in range(1, self.MAX_TAPS + 1):
            label = "ajuda aliança" if attempt == 1 else "ajuda aliança retry"
            if attempt > 1:
                ctx.log(
                    f"Aliança: botão de ajuda ainda presente — repetindo o toque "
                    f"em ({tap_x},{tap_y})."
                )
            ctx.tap_xy(tap_x, tap_y, label)
            ctx.wait(1.0 if attempt == 1 else 1.2)
            after_shot = ctx.shot(refresh=True)

            # Ajudar não abre painel (só aparece o toast). Se algo bloquear a
            # tela, fecha com cuidado e não confirma.
            if ctx.has_blocking_overlay():
                ctx.clear_ui(rounds=2)
                ctx.log(
                    "Aliança: abriu um painel inesperado ao tocar na ajuda — "
                    "fechei e não confirmo a ajuda."
                )
                return False

            toast = help_toast_indicates(help_toast_text(after_shot))
            after = self._help_button(after_shot, ctx)
            if after is None:
                extra = " (toast: ajudou todos os membros)" if toast else ""
                ctx.log(
                    f"Aliança: ajuda enviada — o botão de ajuda sumiu.{extra}"
                )
                return True
            if toast:
                ctx.log(
                    "Aliança: ajuda enviada — toast 'Você ajudou todos os "
                    "membros.' (o botão continua para novos pedidos)."
                )
                return True

            # Toque pode ter sido engolido ou chegaram novos pedidos antes da
            # captura: repete no ponto ATUAL do botão (redetectado).
            tap_x, tap_y = after.x, after.y

        ctx.log(
            "Aliança: não consegui confirmar a ajuda (botão ainda presente "
            "após 2 toques)."
        )
        return False
