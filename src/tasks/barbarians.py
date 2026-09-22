from __future__ import annotations

import numpy as np

from src.tasks.base import BaseTask, TaskContext
from src.vision.auto import ActionKind
from src.vision.screen_state import ScreenState


class BarbariansTask(BaseTask):
    name = "barbarians"
    title = "Barbaros"
    templates = []
    use_layout_fallback = False

    def can_run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        if ctx.is_loading_screen(screenshot) or ctx._looks_like_modal(screenshot):
            return False
        return True

    def run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        ctx.last_screenshot = screenshot
        cfg = ctx.config.get("barbarians") or {}
        min_lv = int(cfg.get("min_level", 1))
        ctx.log(f"Barbaros Nv.{min_lv}+ (visao automatica)")

        if not ctx.go_map():
            return False
        state = ctx.screen_state(ctx.shot(refresh=True))
        if state not in {ScreenState.MAP, ScreenState.SEARCH_PANEL, ScreenState.UNKNOWN}:
            ctx.log(f"Estado inesperado para barbaros: {state.value}")
            ctx.clear_ui(rounds=2)
            return False

        shot = ctx.shot(refresh=True)
        if not ctx.click_auto(shot, ActionKind.SEARCH_HUD, "search", template_names=["search"]):
            ctx.log("Search nao encontrado na tela.")
            return False
        ctx.wait(0.55)
        ctx.wait_for_state(ScreenState.SEARCH_PANEL, timeout=3.0)

        shot = ctx.shot(refresh=True)
        w, h = ctx.size(shot)
        # Icone barbaro: template se houver; senao posicao tipica a direita do painel
        if not ctx.click_named(shot, ["search_barbarian"], "barbaro", allow_layout=False):
            ctx.tap_xy(int(w * 0.78), int(h * 0.55), "barbaro painel")
        ctx.wait(0.35)

        for _ in range(max(0, min_lv - 1)):
            ctx.tap_xy(int(w * 0.62), int(h * 0.55), "nivel + painel")
            ctx.wait(0.12)

        shot = ctx.shot(refresh=True)
        if not ctx.click_auto(shot, ActionKind.CONFIRM, "buscar barbaro", template_names=["confirm"]):
            ctx.tap_xy(int(w * 0.55), int(h * 0.78), "buscar barbaro painel")
        ctx.wait(1.2)

        shot = ctx.shot(refresh=True)
        near = (w // 2, int(h * 0.48))
        if not ctx.click_auto(
            shot, ActionKind.ATTACK, "attack", near=near, template_names=["attack"]
        ):
            ctx.log("Botao Atacar nao encontrado (OCR/azul).")
            ctx.clear_ui(rounds=2)
            ctx.go_city()
            return False
        ctx.wait(0.65)

        shot = ctx.shot(refresh=True)
        if not ctx.click_auto(
            shot,
            ActionKind.MARCH,
            "march barbaro",
            near=(int(w * 0.72), int(h * 0.82)),
            template_names=["march", "confirm"],
        ):
            ctx.log("Painel de marcha/confirm nao encontrado.")
            ctx.clear_ui(rounds=2)
            return False
        ctx.log("Marcha contra barbaro enviada.")
        ctx.wait(1.0)
        return True
