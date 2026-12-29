from __future__ import annotations

import numpy as np

from src.tasks.base import BaseTask, TaskContext
from src.vision.auto import ActionKind


class CaptchaError(RuntimeError):
    pass


class CaptchaWatchTask(BaseTask):
    name = "captcha"
    title = "Verificacao / captcha"
    templates = ["captcha", "verify", "verification"]
    use_layout_fallback = False

    def can_run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        # Templates primeiro; OCR como rede de segurança (sem templates o bot
        # antigo seguia clicando em cima do desafio).
        hit, _detail = ctx.is_verification(screenshot)
        return bool(hit)

    def run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        _hit, detail = ctx.is_verification(screenshot)
        ctx.log(
            "Verificacao detectada"
            + (f" ({detail})" if detail else "")
            + ". Bot pausado nesta instancia - resolva manualmente."
        )
        # Salva o frame real da verificação: serve para extrair um template
        # depois (captcha/verify) e para diagnosticar falso positivo do OCR.
        try:
            ctx.save_debug_frame(screenshot, "verificacao")
        except Exception:
            pass
        raise CaptchaError("captcha")


class PopupTask(BaseTask):
    name = "popups"
    title = "Fechar popups / limpar UI"
    templates = []
    use_layout_fallback = False

    def can_run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        if ctx.is_loading_screen(screenshot):
            return False
        # Tela de login não é popup: fechar com back/X ali poderia sair do
        # jogo. O worker já intercepta o login antes das tasks, mas a guarda
        # aqui cobre chamadas diretas/outros fluxos.
        try:
            from src.vision.screens import find_login_start

            if (
                find_login_start(
                    screenshot,
                    game_language=str(ctx.config.get("game_language", "pt")),
                )
                is not None
            ):
                return False
        except Exception:
            pass
        if ctx.is_exit_dialog(screenshot):
            return True
        if ctx._looks_like_overlay(screenshot):
            return True
        if ctx.is_in_city(screenshot) or ctx.is_on_map(screenshot):
            return False
        return False

    def _close_promo_with_back(self, ctx: TaskContext, first: np.ndarray) -> bool:
        """Popups de evento/loja: fecha com o back do Android, SEM clicar em X.

        O detector de X por cor/forma errava o alvo nesses painéis e tocava em
        botões de compra (gemas). O back do Android fecha a pilha com segurança
        (validado no LDPlayer: "ESPECIAIS DA FORJA" -> "Oferta Especial" -> jogo).
        """
        acted = False
        after = first
        for _ in range(5):
            if not ctx._looks_like_modal(after):
                break
            try:
                ctx.device.back()
            except Exception:
                break
            acted = True
            ctx.log("Popup de evento/loja — back do Android")
            ctx.wait(0.5)
            after = ctx.shot(refresh=True)
        if ctx._looks_like_modal(after):
            ctx.log("Popup continua aberto após back — frame salvo em logs/.")
            ctx.save_debug_frame(after, "popup_persistiu")
            return False
        return acted

    def run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        ctx.last_screenshot = screenshot
        if ctx.is_train_panel(screenshot):
            ctx.log("Painel de treino aberto — popups não mexe.")
            return False
        # Se o painel de upgrade/Ir está aberto, não "limpar" — isso clicava Aprimorar
        try:
            from src.vision.upgrade_ui import find_first_ir_button, looks_like_upgrade_panel

            if looks_like_upgrade_panel(screenshot) or find_first_ir_button(screenshot):
                ctx.log("Painel de upgrade/Ir aberto — popups não mexe.")
                return False
        except Exception:
            pass
        # Convite de aliança ([Tag] + JUNTE-SE À ALIANÇA / Exibir) atrapalha o
        # fluxo do mapa: fecha pelo X próprio antes de qualquer outra coisa.
        try:
            from src.vision.alliance_invite import find_invite_close, looks_like_alliance_invite

            if looks_like_alliance_invite(screenshot):
                invite_x = find_invite_close(screenshot)
                if invite_x is None:
                    # Sem X confiável NÃO clica em posição estimada: um falso
                    # positivo já abriu o Centro de Alianças ao tocar num prédio.
                    ctx.log(
                        "Convite de aliança detectado sem X confiável — não clico; "
                        "deixo para o próximo ciclo."
                    )
                    return False
                ctx.log(
                    f"Convite de aliança aberto — fechando em "
                    f"({invite_x[0]},{invite_x[1]})."
                )
                ctx.tap_xy(
                    invite_x[0],
                    invite_x[1],
                    "fechar convite de aliança",
                    ignore_hud_guard=True,
                )
                ctx.wait(0.5)
                shot = ctx.shot(refresh=True)
                if not looks_like_alliance_invite(shot):
                    ctx.log("Convite de aliança fechado.")
                    return True
                # X não fechou: back é mais seguro que caçar X no topo da HUD.
                try:
                    ctx.device.back()
                    ctx.wait(0.6)
                    if not looks_like_alliance_invite(ctx.shot(refresh=True)):
                        ctx.log("Convite de aliança fechado (back).")
                        return True
                except Exception:
                    pass
                ctx.log(
                    "Convite de aliança persistiu — não insisto em cliques no topo."
                )
                return False
        except Exception:
            pass
        # Popups de evento/loja (forja, oferta, loja): SOMENTE back do Android.
        # Não usar X/cor aqui — tocava em botões de compra de gemas no popup.
        try:
            from src.vision.close_button import looks_like_promo_panel

            if looks_like_promo_panel(screenshot):
                ctx.log("Popup de evento/loja detectado — usando back do Android.")
                return self._close_promo_with_back(ctx, screenshot)
        except Exception:
            pass
        before = screenshot.copy()
        acted = False
        # Só fecha com X / template close — nunca confirm por cor (vira Aprimorar)
        if ctx.click_auto(screenshot, ActionKind.CLOSE, "fechar", template_names=["close"]):
            acted = True
            ctx.wait(0.3)
        elif ctx._looks_like_reward_modal(screenshot) and ctx.click_auto(
            screenshot, ActionKind.CONFIRM, "confirmar popup", template_names=["confirm", "claim"]
        ):
            acted = True
            ctx.wait(0.3)
        if ctx.clear_ui(rounds=4):
            acted = True
        after = ctx.shot(refresh=True)
        # Outros overlays teimosos: back do Android como último recurso.
        for _ in range(4):
            if not ctx._looks_like_modal(after):
                break
            try:
                ctx.device.back()
            except Exception:
                break
            acted = True
            ctx.log("Popup ainda aberto — back do Android")
            ctx.wait(0.5)
            after = ctx.shot(refresh=True)
        if ctx._looks_like_modal(after):
            ctx.log("Popup continua aberto após tentar fechar — frame salvo em logs/.")
            ctx.save_debug_frame(after, "popup_persistiu")
            return False
        if acted:
            return True
        diff = float(np.mean(np.abs(after.astype(np.int16) - before.astype(np.int16))))
        return diff > 5.0
