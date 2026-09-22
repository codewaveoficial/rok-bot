from __future__ import annotations

import numpy as np

from src.tasks.base import BaseTask, TaskContext


class ScoutTask(BaseTask):
    name = "scout"
    title = "Scouts / nevoa"
    templates = ["scout", "explore", "village", "cave"]
    use_layout_fallback = True

    def can_run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        # Sem templates de explore/scout nao fica clicando o camp todo ciclo
        return any(ctx.matcher.has_template(n) for n in ["scout", "explore"])

    def run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        ctx.last_screenshot = screenshot
        points = ctx.instance_cfg.get("building_points") or {}
        opened = False
        if "scout_camp" in points:
            if not ctx.prepare_city_view(zoom=False):
                return False
            opened = ctx.click_building("scout_camp", "scout camp")
        if not opened:
            if not any(ctx.matcher.has_template(n) for n in ["scout", "explore"]):
                ctx.log("Scout sem template/calibracao — pulando.")
                return False
            if not ctx.go_map():
                return False
            shot = ctx.shot(refresh=True)
            if not ctx.click_named(shot, ["scout"], "scout", allow_layout=False):
                ctx.log("Scout camp/botao nao disponivel.")
                return False

        shot = ctx.shot(refresh=True)
        acted = False
        if ctx.click_named(shot, ["explore", "scout", "village", "cave"], "enviar scout", allow_layout=False):
            acted = True
            ctx.wait(0.6)
            shot = ctx.shot(refresh=True)
            ctx.click_named(shot, ["confirm", "march", "explore"], "confirmar scout", allow_layout=False)
            ctx.clear_ui(rounds=2)
        else:
            ctx.clear_ui(rounds=2)
            ctx.log("Nenhum scout pendente.")
        return acted
