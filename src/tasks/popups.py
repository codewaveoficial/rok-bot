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
        raise CaptchaError("captcha")


class PopupTask(BaseTask):
    name = "popups"
    title = "Fechar popups / limpar UI"
    templates = []
    use_layout_fallback = False

    def can_run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        if ctx.is_loading_screen(screenshot):
            return False
        if ctx.is_exit_dialog(screenshot):
            return True
        if ctx._looks_like_overlay(screenshot):
            return True
        if ctx.is_in_city(screenshot) or ctx.is_on_map(screenshot):
            return False
        return False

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
        before = screenshot.copy()
        shot = screenshot
        # Só fecha com X / template close — nunca confirm por cor (vira Aprimorar)
        if ctx.click_auto(shot, ActionKind.CLOSE, "fechar", template_names=["close"]):
            ctx.wait(0.3)
        elif ctx._looks_like_reward_modal(shot) and ctx.click_auto(
            shot, ActionKind.CONFIRM, "confirmar popup", template_names=["confirm", "claim"]
        ):
            ctx.wait(0.3)
        cleared = ctx.clear_ui(rounds=4)
        if not cleared:
            return False
        after = ctx.shot(refresh=True)
        if ctx._looks_like_modal(after):
            ctx.log("Popup continua aberto após tentar fechar — frame salvo em logs/.")
            ctx.save_debug_frame(after, "popup_persistiu")
            return True
        diff = float(np.mean(np.abs(after.astype(np.int16) - before.astype(np.int16))))
        return diff > 5.0
