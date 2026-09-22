from __future__ import annotations

import time

import numpy as np

from src.engine.characters import character_summary
from src.tasks.base import BaseTask, TaskContext


class SwitchCharacterTask(BaseTask):
    """Troca o personagem ativo pelo menu do RoK (avatar → gerenciar → slot → entrar)."""

    name = "switch_character"
    title = "Trocar personagem / reino"
    templates = [
        "governor_avatar",
        "character_manage",
        "character_list",
        "character_enter",
        "confirm",
    ]
    use_layout_fallback = True

    def can_run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        return bool(ctx.instance_cfg.get("_request_switch"))

    def run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        target = ctx.instance_cfg.get("_switch_target") or {}
        ctx.last_screenshot = screenshot
        ctx.log(f"Trocando para {character_summary(target)}")
        ctx.dismiss_popups(rounds=2)

        shot = ctx.shot(refresh=True)
        if not ctx.click_named(shot, ["governor_avatar"], "avatar", allow_layout=True):
            ctx.log("Não abriu o perfil do governador.")
            ctx.instance_cfg["_request_switch"] = False
            return False
        if ctx.aborted():
            return False

        shot = ctx.shot(refresh=True)
        if not ctx.click_named(
            shot,
            ["character_manage", "manage_characters", "character_management"],
            "gerenciar personagens",
            allow_layout=True,
        ):
            ctx.log("Template/layout character_manage falhou.")
            ctx.instance_cfg["_request_switch"] = False
            return False
        if ctx.aborted():
            return False

        wait_s = float(ctx.instance_cfg.get("switch_wait_s", 25))
        list_deadline = time.time() + min(12.0, wait_s)
        slot_clicked = False
        while time.time() < list_deadline and not ctx.aborted():
            shot = ctx.shot(refresh=True)
            if self._click_character_slot(shot, ctx, target):
                slot_clicked = True
                break
            w, h = ctx.size(shot)
            ctx.device.swipe(int(w * 0.5), int(h * 0.7), int(w * 0.5), int(h * 0.35), 350)
            ctx.delay()

        if not slot_clicked:
            ctx.log("Não achei o slot do personagem. Calibre tap_point no editor.")
            ctx.instance_cfg["_request_switch"] = False
            return False
        if ctx.aborted():
            return False

        shot = ctx.shot(refresh=True)
        # confirm/enter dinamicos — sem layout; character_enter pode usar HUD layout
        if not ctx.click_named(
            shot, ["character_enter", "confirm", "enter"], "entrar", allow_layout=True
        ):
            ctx.log("Botao entrar/confirm nao encontrado.")

        load_wait = max(8.0, wait_s)
        ctx.log(f"Aguardando load do reino (~{int(load_wait)}s)...")
        deadline = time.time() + load_wait
        while time.time() < deadline and not ctx.aborted():
            ctx.wait(1.5)
            shot = ctx.shot(refresh=True)
            if ctx.matcher.find_any(shot, ["captcha", "verify", "verification"]):
                ctx.log("Verificação durante a troca. Resolva manualmente.")
                break
            if ctx.matcher.find_any(shot, ["city_button", "map_button", "resource_food", "upgrade"]):
                ctx.log("Cidade carregada após troca.")
                break
            # sem templates: assume load após boa parte do tempo
            if time.time() > deadline - 2:
                ctx.log("Load concluído por timeout.")
                break

        ctx.instance_cfg["_request_switch"] = False
        ctx.instance_cfg["_switch_done"] = True
        return True

    def _click_character_slot(self, screenshot: np.ndarray, ctx: TaskContext, target: dict) -> bool:
        tap = target.get("tap_point")
        w, h = ctx.size(screenshot)
        if isinstance(tap, (list, tuple)) and len(tap) >= 2:
            x, y = int(float(tap[0]) * w), int(float(tap[1]) * h)
            return ctx.tap_xy(x, y, "slot calibrado")

        slot = int(target.get("slot_index", 0))
        y_ratio = min(0.85, 0.32 + slot * 0.14)
        return ctx.tap_xy(int(w * 0.50), int(h * y_ratio), f"slot índice {slot}")
