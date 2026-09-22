from __future__ import annotations

import numpy as np

from src.tasks.base import BaseTask, TaskContext


class HealTask(BaseTask):
    name = "heal"
    title = "Curar tropas"
    templates = ["heal", "hospital_wounded"]
    use_layout_fallback = True

    def can_run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        if ctx._looks_like_modal(screenshot) or ctx.is_loading_screen(screenshot):
            return False
        if ctx.matcher.find_any(screenshot, self.templates) is not None:
            return True
        return len(ctx.find_heal_icons(screenshot)) > 0

    def run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        ctx.last_screenshot = screenshot
        if ctx.has_blocking_overlay(screenshot):
            return False
        before = ctx.find_heal_icons(screenshot)
        if ctx.click_named(screenshot, ["hospital_wounded", "heal"], "feridos", allow_layout=False):
            shot = ctx.shot(refresh=True)
            if ctx.click_named(shot, ["heal", "confirm"], "curar", allow_layout=False):
                ctx.clear_ui(rounds=2)
                return True

        if not before:
            return False
        if not ctx.prepare_city_view(zoom=False):
            return False
        icons = ctx.find_heal_icons(ctx.shot(refresh=True))
        if not icons:
            return False
        x, y = icons[0]
        ctx.tap_xy(x, y, "hospital feridos")
        ctx.wait(0.55)
        shot = ctx.shot(refresh=True)
        if ctx.click_named(shot, ["heal", "confirm"], "curar", allow_layout=False):
            ctx.log("Cura iniciada.")
            ctx.clear_ui(rounds=2)
            return True
        # so clica layout se o painel parece aberto (overlay/modal)
        if ctx.has_blocking_overlay(shot) or ctx.find_confirm_button(shot):
            w, h = ctx.size(shot)
            ctx.tap_xy(int(w * 0.70), int(h * 0.78), "curar layout")
            ctx.wait(0.5)
            after = ctx.find_heal_icons(ctx.shot(refresh=True))
            ctx.clear_ui(rounds=2)
            if len(after) < len(icons):
                ctx.log("Cura iniciada.")
                return True
        ctx.clear_ui(rounds=2)
        ctx.log("Cura nao confirmada.")
        return False
