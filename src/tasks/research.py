from __future__ import annotations

import numpy as np

from src.tasks.base import BaseTask, TaskContext


class ResearchTask(BaseTask):
    name = "research"
    title = "Pesquisa (Academia)"
    templates = ["research"]
    use_layout_fallback = True

    def can_run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        if ctx._looks_like_modal(screenshot) or ctx.is_loading_screen(screenshot):
            return False
        # Só com template real de research na tela — seta de upgrade nao e pesquisa
        return ctx.matcher.find_any(screenshot, self.templates) is not None

    def run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        ctx.last_screenshot = screenshot
        # Import local: evita ciclo engine.worker -> tasks -> engine
        from src.engine.modules import module_use_zoom

        if not ctx.prepare_city_view(zoom=module_use_zoom(ctx.config, self.name)):
            return False
        if not ctx.click_building("academy", "academia"):
            ctx.log("Academia não calibrada / não encontrada.")
            return False
        shot = ctx.shot(refresh=True)
        w, h = ctx.size(shot)
        if not ctx.click_named(shot, ["research"], "pesquisar", allow_layout=False):
            ctx.tap_xy(int(w * 0.70), int(h * 0.78), "pesquisa layout")
        ctx.wait(0.7)
        for nx, ny in ((0.45, 0.45), (0.55, 0.50), (0.40, 0.55), (0.60, 0.55)):
            if ctx.aborted():
                break
            ctx.tap_xy(int(w * nx), int(h * ny), "tech slot")
            shot = ctx.shot(refresh=True)
            if ctx.click_named(shot, ["research", "confirm"], "iniciar pesquisa", allow_layout=False):
                ctx.log("Pesquisa iniciada.")
                ctx.clear_ui(rounds=2)
                return True
            # botão tipicamente azul à direita
            before = shot.copy()
            ctx.tap_xy(int(w * 0.70), int(h * 0.78), "iniciar tech")
            ctx.wait(0.5)
            after = ctx.shot(refresh=True)
            # se painel fechou / mudou e não há overlay bloqueando, assume sucesso
            if ctx.matcher.find_any(after, ["research", "confirm"]) is None and not ctx.has_blocking_overlay(after):
                # só conta se algo mudou de verdade
                if float(np.mean(np.abs(after.astype(np.int16) - before.astype(np.int16)))) > 8:
                    ctx.log("Pesquisa provavelmente iniciada.")
                    ctx.clear_ui(rounds=2)
                    return True
        ctx.clear_ui(rounds=2)
        ctx.log("Nenhuma pesquisa disponível agora.")
        return False
