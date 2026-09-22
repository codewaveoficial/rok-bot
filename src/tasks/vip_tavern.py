from __future__ import annotations

import numpy as np

from src.tasks.base import BaseTask, TaskContext


class VipTavernTask(BaseTask):
    name = "vip_tavern"
    title = "VIP e Tavern"
    templates = ["vip_chest", "tavern_chest", "tavern_open"]
    use_layout_fallback = True

    def can_run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        if ctx.matcher.find_any(screenshot, self.templates) is not None:
            return True
        # badge vermelho perto do VIP (topo-esquerda sob avatar)
        h, w = screenshot.shape[:2]
        vip = screenshot[int(h * 0.10) : int(h * 0.18), int(w * 0.08) : int(w * 0.18)]
        if vip.size == 0:
            return False
        r = vip[:, :, 0].astype(np.int16)
        g = vip[:, :, 1].astype(np.int16)
        b = vip[:, :, 2].astype(np.int16)
        return float(((r > 170) & (g < 90) & (b < 90)).mean()) > 0.01

    def run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        ctx.last_screenshot = screenshot
        if not ctx.prepare_city_view(zoom=False):
            return False
        acted = False
        shot = ctx.shot(refresh=True)
        if ctx.click_named(shot, ["vip_chest"], "VIP", allow_layout=False):
            shot = ctx.shot(refresh=True)
            if ctx.click_named(shot, ["claim", "collect", "confirm"], "baú VIP", allow_layout=False):
                acted = True
            ctx.clear_ui(rounds=2)

        points = ctx.instance_cfg.get("building_points") or {}
        if "tavern" in points and ctx.click_building("tavern", "tavern"):
            shot = ctx.shot(refresh=True)
            if ctx.click_named(shot, ["tavern_chest", "tavern_open", "claim", "collect"], "tavern", allow_layout=False):
                acted = True
                ctx.wait(0.6)
            ctx.clear_ui(rounds=2)

        if not acted:
            ctx.log("VIP/Tavern sem recompensa agora.")
        return acted
