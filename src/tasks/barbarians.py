from __future__ import annotations

import numpy as np

from src.tasks.base import BaseTask, TaskContext
from src.vision.auto import ActionKind
from src.vision.gather_ui import (
    SEARCH_LEVEL_MINUS,
    SEARCH_LEVEL_PLUS,
    find_search_buscar,
    find_search_level_controls,
    level_controls_from_buscar,
    looks_like_search_panel,
)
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

    # ------------------------------------------------------------- nivel
    def _level_buttons(self, ctx: TaskContext) -> tuple[tuple[int, int], tuple[int, int], str] | None:
        """− / + do painel de busca por visão (template BUSCAR → cor → layout)."""
        shot = ctx.shot(refresh=True)
        w, h = ctx.size(shot)

        matcher = getattr(ctx, "matcher", None)
        if matcher is not None and matcher.has_template("search_buscar"):
            from src.vision.locator import Roi

            match = ctx.find_ui(shot, ["search_buscar"], roi=Roi(0.28, 0.48, 0.72, 0.86))
            if match is not None and float(match.score) >= 0.78:
                minus, plus = level_controls_from_buscar(match.center, w, h)
                return minus, plus, "buscar-template"

        found = find_search_level_controls(shot)
        if found is not None:
            return found[0], found[1], "cor"

        buscar = find_search_buscar(shot)
        if buscar is not None:
            minus, plus = level_controls_from_buscar(buscar, w, h)
            return minus, plus, "buscar-cor"

        return (
            (int(w * SEARCH_LEVEL_MINUS[0]), int(h * SEARCH_LEVEL_MINUS[1])),
            (int(w * SEARCH_LEVEL_PLUS[0]), int(h * SEARCH_LEVEL_PLUS[1])),
            "layout",
        )

    def _set_level(self, ctx: TaskContext, target: int) -> bool:
        """Zera com − e sobe com + até o nível mínimo configurado."""
        target = max(1, min(12, int(target)))
        found = self._level_buttons(ctx)
        if found is None:
            ctx.log("Barbaros: sem botões − / + no painel.")
            return False
        minus, plus, source = found
        ctx.log(
            f"Barbaros: −/+ via {source} "
            f"(−{minus[0]},{minus[1]}) (+{plus[0]},{plus[1]})."
        )
        for i in range(12):  # jogo vai até o nível 12
            if ctx.aborted():
                return False
            ctx.tap_xy(minus[0], minus[1], f"barbaros nível − ({i + 1})")
            ctx.wait(0.15)
        if target > 1:
            for i in range(target - 1):
                if ctx.aborted():
                    return False
                ctx.tap_xy(plus[0], plus[1], f"barbaros nível + ({i + 1}/{target - 1})")
                ctx.wait(0.15)
        ctx.log(f"Barbaros: nível ajustado para {target}.")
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

        # Painel realmente aberto? (evita clicar às cegas no mapa)
        shot = ctx.shot(refresh=True)
        if not looks_like_search_panel(shot):
            ctx.log("Barbaros: painel de busca nao abriu — abortando.")
            ctx.clear_ui(rounds=2)
            return False

        w, h = ctx.size(shot)
        # Icone barbaro: template se houver; senao posicao tipica a direita do painel
        if not ctx.click_named(shot, ["search_barbarian"], "barbaro", allow_layout=False):
            ctx.tap_xy(int(w * 0.78), int(h * 0.55), "barbaro painel")
        ctx.wait(0.35)

        self._set_level(ctx, min_lv)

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
