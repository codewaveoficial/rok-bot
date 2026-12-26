from __future__ import annotations

import numpy as np

from src.tasks.base import BaseTask, TaskContext
from src.vision.upgrade_ui import (
    find_first_ir_button,
    find_panel_upgrade_button,
    find_radial_upgrade_button,
    looks_like_upgrade_panel,
)


class UpgradeTask(BaseTask):
    """Fluxo UI real:

    1) Clica Prefeitura
    2) Clica seta verde/amarela de nível (menu)
    3) Se houver botão Ir (pré-req) → clica o primeiro → menu do prédio → seta → painel
    4) Repete até poder construir ou já estar construindo
    """

    name = "upgrade"
    title = "Upar Prefeitura (cadeia Ir)"
    templates = []
    use_layout_fallback = False
    max_ir_depth = 10

    def can_run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        if ctx.is_loading_screen(screenshot):
            return False
        return True

    def run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        ctx.last_screenshot = screenshot
        # Import local: evita ciclo engine.worker -> tasks -> engine
        from src.engine.modules import module_use_zoom

        if not ctx.prepare_city_view(zoom=module_use_zoom(ctx.config, self.name)):
            return False

        points = ctx.instance_cfg.get("building_points") or {}
        if "city_hall" not in points:
            ctx.log("Prefeitura não marcada — marque na aba Construções.")
            return False

        ctx.log("Passo 1: abrir Prefeitura...")
        if not ctx.click_building("city_hall"):
            return False
        ctx.wait(0.85)

        near = self._building_xy(ctx, "city_hall")
        if not self._click_radial_upgrade(ctx, near=near, city_hall=True):
            ctx.log("Não achei a seta de nível na Prefeitura (inclui troca de idade).")
            self._close_menus(ctx)
            return False
        ctx.wait(1.2)

        started = self._resolve_panel_chain(ctx, depth=0)
        if started:
            self._after_build_reset(ctx)
            return True

        ctx.log("Cadeia da Prefeitura sem upgrade possível agora.")
        self._close_menus(ctx)
        return False

    def _resolve_panel_chain(self, ctx: TaskContext, depth: int) -> bool:
        if depth > self.max_ir_depth or ctx.aborted():
            return False

        # Após seta da Prefeitura o painel demora; NÃO clicar outra seta radial
        # nesse meio-tempo (isso fechava/estragava o modal).
        shot = None
        for attempt in range(1, 10):
            shot = ctx.shot(refresh=True)
            if looks_like_upgrade_panel(shot) or find_first_ir_button(shot) is not None:
                if attempt > 1:
                    ctx.log(f"Painel/Ir visível na tentativa {attempt}.")
                break
            # Só após um Ir: o próximo prédio pode ter só menu radial
            if depth > 0 and attempt == 1:
                if self._click_radial_upgrade(ctx, near=None, after_ir=True):
                    ctx.wait(0.9)
                    continue
            ctx.wait(0.45)
        assert shot is not None

        ir = find_first_ir_button(shot)
        if ir is not None:
            ctx.log(f"Pré-requisito: clicando Ir em {ir[0]},{ir[1]} (profundidade {depth})")
            if not ctx.tap_xy(ir[0], ir[1], "Ir (pré-requisito)"):
                return False
            ctx.wait(1.4)
            if not self._click_radial_upgrade(ctx, near=None, after_ir=True):
                ctx.log("Após Ir: seta de nível não encontrada — tentando painel direto.")
            else:
                ctx.wait(0.9)
            return self._resolve_panel_chain(ctx, depth + 1)

        if looks_like_upgrade_panel(shot):
            btn = find_panel_upgrade_button(shot)
            if btn is not None:
                ctx.log(f"Sem pré-req — aprimorar/construir em {btn[0]},{btn[1]}")
                if ctx.tap_xy(btn[0], btn[1], "Aprimorar/Construir"):
                    ctx.wait(0.8)
                    shot2 = ctx.shot(refresh=True)
                    btn2 = find_panel_upgrade_button(shot2)
                    if btn2 is not None and looks_like_upgrade_panel(shot2):
                        ctx.tap_xy(btn2[0], btn2[1], "Confirmar aprimorar")
                        ctx.wait(0.6)
                    ctx.log("Construção iniciada (ou confirmada).")
                    return True
            ctx.log("Painel aberto sem Ir e sem botão de construir (recursos ou já em obra).")
        else:
            ctx.log("Após abrir prédio: painel de upgrade não apareceu — não forço Aprimorar.")
        return False

    def _click_radial_upgrade(
        self,
        ctx: TaskContext,
        *,
        near: tuple[int, int] | None,
        after_ir: bool = False,
        city_hall: bool = False,
    ) -> bool:
        from src.vision.upgrade_ui import (
            _is_blue_button_color,
            _is_green_button_color,
            find_radial_upgrade_button,
        )

        shot = ctx.shot(refresh=True)
        if after_ir:
            ctx.wait(0.45)
            shot = ctx.shot(refresh=True)
            hit = find_radial_upgrade_button(
                shot, near=None, search_radius=280, wall_menu=True
            )
        elif city_hall:
            # Raio curto — raio grande caía no hospital à direita
            hit = find_radial_upgrade_button(
                shot, near=near, search_radius=140, city_hall=True
            )
            if hit is None and near is not None:
                hit = find_radial_upgrade_button(
                    shot, near=near, search_radius=180, city_hall=True
                )
            # Nunca buscar a tela inteira sem near (selecionava hospital)
        else:
            hit = find_radial_upgrade_button(shot, near=near, search_radius=200)
            if hit is None:
                hit = find_radial_upgrade_button(shot, near=None, search_radius=260)
        if hit is None:
            return False

        x, y = int(hit[0]), int(hit[1])

        # Segurança Prefeitura: não clicar longe à direita do ponto marcado (hospital)
        if city_hall and near is not None:
            if x > near[0] + 130 or y > near[1] + 140:
                ctx.log(
                    f"Abortado: candidato ({x},{y}) longe demais da Prefeitura "
                    f"({near[0]},{near[1]}) — evitava hospital."
                )
                return False

        def _ok_upgrade_color(r: float, g: float, b: float) -> bool:
            if _is_blue_button_color(r, g, b):
                return False
            if _is_green_button_color(r, g, b):
                return True
            # Seta amarela da idade — mas não o botão castelo (amarelo puro sem verde)
            if city_hall and r > 160 and g > 120 and b < 120 and r > b + 40:
                return True
            return False

        for step in range(10):
            r, g, b = self._sample_rgb(ctx, x, y)
            if _ok_upgrade_color(r, g, b):
                break
            if _is_blue_button_color(r, g, b) or b >= g:
                # Prefeitura: "i" à esquerda da seta → ir para a DIREITA
                # Muralha: guarnição à direita da seta → ir para a ESQUERDA
                if city_hall:
                    x += 16
                    ctx.log(f"Ajuste anti-i: ({x - 16},{y}) era azul → ({x},{y})")
                else:
                    x -= 16
                    ctx.log(f"Ajuste anti-guarnição: ({x + 16},{y}) era azul → ({x},{y})")
            else:
                break
        else:
            ctx.log("Abortado: não achei ponto verde/amarelo seguro.")
            return False

        r, g, b = self._sample_rgb(ctx, x, y)
        if not _ok_upgrade_color(r, g, b):
            ctx.log(f"Abortado: cor final RGB=({r:.0f},{g:.0f},{b:.0f}) inválida.")
            return False

        if city_hall and not self._has_green_ring(ctx, x, y):
            for dx in (12, 20, 28, 36, 44):
                nx = x + dx
                if self._has_green_ring(ctx, nx, y) and _ok_upgrade_color(
                    *self._sample_rgb(ctx, nx, y)
                ):
                    x = nx
                    r, g, b = self._sample_rgb(ctx, x, y)
                    ctx.log(f"Ajuste anel verde (longe do i): ({x},{y})")
                    break
            else:
                ctx.log("Abortado: sem anel verde (provável 'i' ou castelo).")
                return False

        kind = "idade" if city_hall else ("muralha" if after_ir else "seta")
        ctx.log(f"Botão de nível ({kind}) em {x},{y} RGB=({r:.0f},{g:.0f},{b:.0f})")
        # Só compensa à esquerda na muralha. Na Prefeitura isso caía no "i".
        tap_x = x - 20 if after_ir else x
        if tap_x != x:
            ctx.log(f"Compensação clique muralha: tap em {tap_x},{y} (detectado {x})")
        return ctx.tap_xy(tap_x, y, "seta nível (menu)")

    def _has_green_ring(self, ctx: TaskContext, x: int, y: int) -> bool:
        import math

        green_hits = 0
        for ang in range(0, 360, 30):
            sx = int(x + 18 * math.cos(math.radians(ang)))
            sy = int(y + 18 * math.sin(math.radians(ang)))
            r, g, b = self._sample_rgb(ctx, sx, sy)
            if g > r + 15 and g > b + 20 and g > 120:
                green_hits += 1
        return green_hits >= 4

    def _sample_rgb(self, ctx: TaskContext, x: int, y: int) -> tuple[float, float, float]:
        shot = ctx.shot()
        h, w = shot.shape[:2]
        rad = 12
        x0, y0 = max(0, x - rad), max(0, y - rad)
        x1, y1 = min(w, x + rad), min(h, y + rad)
        patch = shot[y0:y1, x0:x1]
        if patch.size == 0:
            return 0.0, 0.0, 0.0
        m = patch.mean(axis=(0, 1))
        return float(m[0]), float(m[1]), float(m[2])

    def _building_xy(self, ctx: TaskContext, name: str) -> tuple[int, int] | None:
        pt = ctx.building_point(name)
        if pt is None:
            return None
        w, h = ctx.size()
        return int(pt[0] * w), int(pt[1] * h)

    def _close_menus(self, ctx: TaskContext) -> None:
        """Fecha painel/menu sem clicar HUD/gemas nem Aprimorar."""
        shot = ctx.shot(refresh=True)
        if looks_like_upgrade_panel(shot) or find_first_ir_button(shot) is not None:
            red = ctx.find_red_close_button(shot)
            if red is not None:
                ctx.tap_xy(red[0], red[1], "fechar painel X")
                ctx.wait(0.4)
                return
            # Fallback: canto superior-direito do modal (não barra de gemas)
            ctx.tap_ratio(0.78, 0.18, "fechar painel (canto)")
            ctx.wait(0.4)
            return
        if ctx.has_blocking_overlay(shot):
            red = ctx.find_red_close_button(shot)
            if red is not None:
                ctx.tap_xy(red[0], red[1], "fechar overlay X")
                ctx.wait(0.4)
                return
        # Recolhe menu radial: toque longe do prédio, fora da HUD
        ctx.tap_ratio(0.18, 0.55, "recolher menu")
        ctx.wait(0.3)

    def _after_build_reset(self, ctx: TaskContext) -> None:
        ctx.log("Reset vista: fechar → mapa → cidade → zoom...")
        self._close_menus(ctx)
        if not ctx.go_map():
            ctx.log("Reset: falhou ao abrir o mapa — tentando só voltar à cidade.")
        else:
            ctx.wait(1.2)
        # go_city pode falhar no loading da transição mapa↔cidade; insiste.
        back = False
        for attempt in range(1, 5):
            if ctx.is_loading_screen():
                ctx.log(f"Reset: carregando (tentativa {attempt}/4)...")
                ctx.wait(2.0)
                continue
            if ctx.go_city():
                back = True
                break
            ctx.log(f"Reset: ainda fora da cidade (tentativa {attempt}/4).")
            ctx.wait(1.0)
        if not back:
            ctx.log("Reset: NÃO voltei para a cidade — próximo ciclo tenta de novo.")
            ctx.city_view_ready = False  # type: ignore[attr-defined]
            return
        ctx.wait(0.5)
        ctx.city_view_ready = False  # type: ignore[attr-defined]
        if not ctx._apply_city_zoom():
            ctx.log("Reset: zoom falhou após voltar à cidade.")
        ctx.wait(0.4)
