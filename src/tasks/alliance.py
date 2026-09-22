from __future__ import annotations

import numpy as np

from src.tasks.base import BaseTask, TaskContext
from src.vision.auto import ActionKind


class AllianceTask(BaseTask):
    name = "alliance"
    title = "Alianca (ajuda)"
    templates = []
    use_layout_fallback = False

    def can_run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        if ctx._looks_like_modal(screenshot) or ctx.is_loading_screen(screenshot):
            return False
        return len(ctx.find_help_icons(screenshot)) > 0

    def run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        ctx.last_screenshot = screenshot
        before = len(ctx.find_help_icons(screenshot))
        helps = ctx.find_help_icons(screenshot)
        if not helps:
            ctx.log("Nenhuma ajuda de alianca pendente.")
            return False

        x, y = helps[0]
        ctx.tap_xy(x, y, "ajuda alianca")
        ctx.wait(0.5)
        shot = ctx.shot(refresh=True)
        ctx.click_auto(shot, ActionKind.CONFIRM, "confirmar ajuda", template_names=["confirm"])
        ctx.clear_ui(rounds=3)

        after = len(ctx.find_help_icons(ctx.shot(refresh=True)))
        if before > 0 and after < before:
            ctx.log("Ajuda de alianca enviada.")
            return True
        ctx.log("Ajuda enviada (sem confirmacao visual).")
        return True
