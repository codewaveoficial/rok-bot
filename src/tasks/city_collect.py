from __future__ import annotations

import numpy as np

from src.tasks.base import BaseTask, TaskContext
from src.vision.auto import ActionKind


class CityCollectTask(BaseTask):
    name = "city_collect"
    title = "Coletar recursos da cidade"
    templates = []  # visao automatica — sem template obrigatorio
    use_layout_fallback = False

    def can_run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        if ctx.is_loading_screen(screenshot) or ctx._looks_like_modal(screenshot):
            return False
        return True

    def run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        ctx.last_screenshot = screenshot
        if not ctx.prepare_city_view():
            ctx.log("Coleta abortada: cidade nao disponivel.")
            return False

        clicked = False
        bubbles = ctx.find_resource_bubbles(ctx.shot(refresh=True))
        if bubbles:
            before_n = len(bubbles)
            ctx.log(f"Encontrei {before_n} bolha(s) de recurso (visao).")
            for x, y in bubbles[:8]:
                if ctx.aborted():
                    break
                ctx.tap_xy(x, y, "bolha recurso")
                clicked = True
                ctx.wait(0.25)
                if ctx.has_blocking_overlay():
                    ctx.clear_ui(rounds=4)
                    if not ctx.is_in_city():
                        ctx.go_city()
            after_n = len(ctx.find_resource_bubbles(ctx.shot(refresh=True)))
            if after_n >= before_n:
                ctx.log("Bolhas nao sumiram (falso positivo) - ignorando.")
                clicked = False
            else:
                ctx.log(f"Coleta OK ({before_n} -> {after_n}).")

        helps = ctx.find_help_icons(ctx.shot(refresh=True))
        if helps:
            ctx.tap_xy(helps[0][0], helps[0][1], "ajuda alianca")
            clicked = True
            ctx.wait(0.35)

        if not clicked:
            ctx.log("Nada para coletar na cidade.")
        return clicked
