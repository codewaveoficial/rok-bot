from __future__ import annotations

import numpy as np

from src.tasks.base import BaseTask, TaskContext


class QuestsTask(BaseTask):
    name = "quests"
    title = "Quests e diárias"
    templates = ["quest", "chapter_quest", "daily_quest", "claim"]
    use_layout_fallback = True

    def can_run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        if ctx._looks_like_modal(screenshot) or ctx.is_loading_screen(screenshot):
            return False
        # claim fraco nao conta — so quest icon / badge vermelho
        if ctx.matcher.find_any(screenshot, ["quest", "chapter_quest", "daily_quest"]) is not None:
            return True
        return self._quest_badge(screenshot) is not None

    def _quest_badge(self, screenshot: np.ndarray) -> tuple[int, int] | None:
        h, w = screenshot.shape[:2]
        # Icone de quest fica na lateral esquerda (scroll)
        y0, x0 = int(h * 0.22), int(w * 0.01)
        y1, x1 = int(h * 0.55), int(w * 0.10)
        badge = screenshot[y0:y1, x0:x1]
        if badge.size == 0:
            return None
        r = badge[:, :, 0].astype(np.int16)
        g = badge[:, :, 1].astype(np.int16)
        b = badge[:, :, 2].astype(np.int16)
        mask = (r > 170) & (g < 95) & (b < 95)
        blobs = []
        # reuse finder via temporary context-less scan
        ys, xs = np.where(mask)
        if len(xs) < 8:
            return None
        cells: dict[tuple[int, int], list[tuple[int, int]]] = {}
        for x, y in zip(xs.tolist(), ys.tolist()):
            cells.setdefault((x // 14, y // 14), []).append((x, y))
        for pts in cells.values():
            if len(pts) < 8:
                continue
            cx = int(sum(p[0] for p in pts) / len(pts)) + x0
            cy = int(sum(p[1] for p in pts) / len(pts)) + y0
            blobs.append((len(pts), cx, cy))
        if not blobs:
            return None
        blobs.sort(reverse=True)
        return blobs[0][1], blobs[0][2]

    def run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        ctx.last_screenshot = screenshot
        if not ctx.prepare_city_view(zoom=False):
            return False
        shot = ctx.shot(refresh=True)
        opened = ctx.click_named(shot, ["quest", "chapter_quest", "daily_quest"], "quests", allow_layout=False)
        if not opened:
            badge = self._quest_badge(shot)
            if badge is None:
                ctx.log("Quest: sem template e sem badge vermelho.")
                return False
            ctx.tap_xy(badge[0], badge[1], "quest badge")
            ctx.wait(0.7)
        acted = False
        for _ in range(5):
            if ctx.aborted():
                break
            shot = ctx.shot(refresh=True)
            if ctx.click_named(shot, ["claim", "collect"], "recompensa quest", allow_layout=False):
                acted = True
                ctx.wait(0.35)
                continue
            # Fallback: botao azul de resgatar no painel
            confirm = ctx.find_confirm_button(shot)
            if confirm is not None:
                ctx.tap_xy(confirm[0], confirm[1], "quest confirmar")
                acted = True
                ctx.wait(0.35)
                continue
            break
        ctx.clear_ui(rounds=3)
        if not acted:
            ctx.log("Quest aberta mas sem recompensa clicavel (falta template claim).")
        return acted
