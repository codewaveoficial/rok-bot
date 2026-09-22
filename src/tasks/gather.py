from __future__ import annotations

import numpy as np

from src.tasks.base import BaseTask, TaskContext
from src.vision.auto import ActionKind
from src.vision.gather_ui import (
    GATHER_BUTTON,
    GATHER_RESOURCE_LABELS,
    GATHER_TEMPLATES,
    MARCH_BUTTON,
    MARCH_CLOSE,
    MARCH_TEMPLATES,
    NEW_TROOP_SLOT,
    SEARCH_BUSCAR,
    SEARCH_BUSCAR_TEMPLATES,
    SEARCH_LEVEL_MINUS,
    SEARCH_LEVEL_PLUS,
    SEARCH_NODE_CLICK,
    SEARCH_RESOURCE_ICONS,
    SEARCH_RESOURCE_TEMPLATES,
    enabled_gather_queues,
    find_search_buscar,
    find_search_level_controls,
    has_selectable_troops,
    level_controls_from_buscar,
    looks_like_march_panel,
    looks_like_search_panel,
    march_button_is_ready,
    search_panel_debug,
)

# Resultados de tentar coletar um nó
_SENT = "sent"
_NO_NODE = "no_node"
_NO_TROOPS = "no_troops"


class GatherTask(BaseTask):
    """Coleta por filas (estilo OSROKBOT + visão/cor).

    mapa → B → recurso → nível → BUSCAR → centro → Coletar → Marcha
    """

    name = "gather"
    title = "Coleta no mapa (filas)"
    templates = []
    use_layout_fallback = False

    def can_run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        if ctx.is_loading_screen(screenshot):
            return False
        queues = enabled_gather_queues(ctx.instance_cfg) or enabled_gather_queues(ctx.config)
        return bool(queues)

    def run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        ctx.last_screenshot = screenshot
        self._search_soft_open = False
        queues = enabled_gather_queues(ctx.instance_cfg)
        if not queues:
            queues = enabled_gather_queues(ctx.config)
        if not queues:
            ctx.log("Nenhuma fila de coleta ativa.")
            return False

        if ctx.is_on_map():
            ctx.log("Coleta: já está no mapa.")
        elif ctx.is_in_city():
            ctx.log("Coleta: já está na cidade.")
        else:
            ctx.log(f"Coleta: vista={ctx._view_kind(ctx.shot())} — seguindo para o mapa.")

        if not ctx.is_on_map():
            if not ctx.go_map():
                ctx.log("Coleta: falha ao abrir o mapa.")
                return False
        else:
            ctx.fix_view("map")
        ctx.wait(0.8)

        sent = 0
        for idx, queue in enumerate(queues, start=1):
            if ctx.aborted():
                break
            resource = str(queue.get("resource", "food"))
            max_level = int(queue.get("level", 1))
            label = GATHER_RESOURCE_LABELS.get(resource, resource)
            ctx.log(f"Fila {idx}/{len(queues)}: {label} nível ≤ {max_level}")
            result = self._fill_one_queue(
                ctx, resource=resource, max_level=max_level, queue_no=idx
            )
            if result == _SENT:
                sent += 1
            elif result == _NO_TROOPS:
                ctx.log(
                    f"Fila {idx}: sem tropas/marchas livres — cancelando coleta restante."
                )
                self._cancel_march_ui(ctx)
                break
            else:
                ctx.log(f"Fila {idx}: não encontrou nó de {label} (níveis {max_level}→1).")
            ctx.wait(0.6)

        if sent == 0:
            ctx.log("Coleta: nenhuma marcha enviada.")
            ctx.clear_ui(rounds=2)
            ctx.go_city()
            return False

        ctx.log(f"Coleta: {sent}/{len(queues)} fila(s) em marcha.")
        ctx.go_city()
        return True

    def _fill_one_queue(
        self,
        ctx: TaskContext,
        *,
        resource: str,
        max_level: int,
        queue_no: int,
    ) -> str:
        """Abre a busca 1x e tenta níveis decrescentes sem fechar o painel (OSROKBOT)."""
        max_level = max(1, min(int(max_level), 8))
        if not self._open_search(ctx):
            return _NO_NODE
        if not self._select_resource(ctx, resource, require_panel=False):
            ctx.log(f"Fila {queue_no}: ícone de recurso não encontrado.")
            return _NO_NODE

        for level in range(max_level, 0, -1):
            if ctx.aborted():
                return _NO_NODE
            ctx.log(
                f"Fila {queue_no}: buscando "
                f"{GATHER_RESOURCE_LABELS.get(resource, resource)} nv.{level}..."
            )
            # Se o painel fechou (ex.: após nó falho), reabre
            panel_ok = self._search_panel_open(ctx) or self._search_soft_open
            if not panel_ok:
                ctx.log(f"Fila {queue_no}: painel fechou — reabrindo busca.")
                self._search_soft_open = False
                if not self._open_search(ctx):
                    return _NO_NODE
                if not self._select_resource(ctx, resource, require_panel=False):
                    return _NO_NODE

            self._set_search_level(ctx, level)
            if not self._click_buscar(ctx):
                continue
            ctx.wait(1.2)
            result = self._try_gather_and_march(ctx)
            if result == _SENT:
                ctx.log(
                    f"Fila {queue_no}: marcha enviada "
                    f"({GATHER_RESOURCE_LABELS.get(resource, resource)} nv.{level})."
                )
                return _SENT
            if result == _NO_TROOPS:
                return _NO_TROOPS
            ctx.log(f"Fila {queue_no}: nv.{level} não achou — tentando menor.")
            self._search_soft_open = False
            ctx.clear_ui(rounds=1)
            ctx.wait(0.3)
        return _NO_NODE

    def _ensure_map(self, ctx: TaskContext) -> bool:
        shot = ctx.shot(refresh=True)
        on_map = (
            ctx._find_search_lupa(shot) is not None
            or ctx._has_castle_button(shot)
            or (
                getattr(ctx, "_view_hint", None) == "map"
                and not ctx._has_builder_hammer(shot)
            )
        )
        if ctx._has_builder_hammer(shot):
            on_map = False
            ctx.fix_view("city")
        if not on_map:
            return ctx.go_map()
        ctx.fix_view("map")
        return True

    def _open_search(self, ctx: TaskContext) -> bool:
        """Abre lupa com B (preferência) ou clique na lupa; estilo OSROKBOT (segue após tecla)."""
        if not self._ensure_map(ctx):
            return False
        ctx.log("Busca: já no mapa — tecla B.")

        self._close_chat_if_open(ctx)
        ctx.wait(0.2)

        # Já aberto?
        if self._search_panel_open(ctx):
            self._search_soft_open = False
            ctx.log("Painel de busca já estava aberto.")
            return True

        # Tentativa 1: B + várias checagens (não re-apertar B cedo — fecha o painel)
        ctx.press_key("b", label="busca (tecla B)")
        for i in range(6):
            ctx.wait(0.35)
            shot = ctx.shot(refresh=True)
            dbg = search_panel_debug(shot)
            if looks_like_search_panel(shot) or self._search_panel_templates(ctx, shot):
                self._search_soft_open = False
                ctx.fix_view("map")
                ctx.log(f"Painel de busca aberto ({dbg}).")
                return True
            if i == 2:
                ctx.log(f"Aguardando painel após B… {dbg}")

        # Fallback: clique na lupa (se visível)
        shot = ctx.shot(refresh=True)
        lupa = ctx._find_search_lupa(shot)
        if lupa is not None:
            ctx.tap_xy(lupa[0], lupa[1], "lupa (fallback)")
            ctx.wait(0.9)
            if self._search_panel_open(ctx):
                self._search_soft_open = False
                ctx.fix_view("map")
                ctx.log("Painel de busca aberto (lupa).")
                return True

        # Soft-open: OSROKBOT segue após tecla mesmo sem match de imagem
        if getattr(ctx, "_view_hint", None) == "map":
            self._search_soft_open = True
            ctx.log(
                "Painel não confirmado por visão — assumindo aberto após B "
                f"({search_panel_debug(ctx.shot(refresh=True))})."
            )
            try:
                from pathlib import Path

                from PIL import Image

                Path("logs").mkdir(exist_ok=True)
                Image.fromarray(ctx.shot(refresh=True)).save("logs/search_panel_soft.png")
            except Exception:
                pass
            return True

        ctx.log("Tecla B não abriu o painel de busca.")
        return False

    def _close_chat_if_open(self, ctx: TaskContext) -> None:
        shot = ctx.shot(refresh=True)
        if not ctx._looks_like_alliance_chat(shot):
            return
        ctx.log("Chat aberto — fechando antes da busca.")
        ctx.tap_ratio(0.72, 0.42, "fechar chat")
        ctx.wait(0.4)
        shot = ctx.shot(refresh=True)
        if ctx._looks_like_alliance_chat(shot):
            red = ctx.find_red_close_button(shot)
            if red is not None and red[1] > shot.shape[0] * 0.12:
                ctx.tap_xy(red[0], red[1], "X chat")
                ctx.wait(0.35)

    def _search_panel_templates(self, ctx: TaskContext, shot: np.ndarray) -> bool:
        from src.vision.locator import Roi

        # Ícones na barra inferior (não no centro do painel)
        bar = Roi(0.10, 0.84, 0.90, 0.99)
        found = 0
        for name in (
            "search_food",
            "search_wood",
            "search_stone",
            "search_gold",
            "search_barbarian",
            "search_buscar",
        ):
            if ctx.find_ui(shot, [name], roi=bar) is not None:
                found += 1
        if found >= 1:
            return True
        # BUSCAR no centro
        mid = Roi(0.28, 0.48, 0.72, 0.84)
        return ctx.find_ui(shot, list(SEARCH_BUSCAR_TEMPLATES), roi=mid) is not None

    def _search_panel_open(self, ctx: TaskContext) -> bool:
        shot = ctx.shot(refresh=True)
        if looks_like_search_panel(shot):
            return True
        return self._search_panel_templates(ctx, shot)

    def _select_resource(
        self, ctx: TaskContext, resource: str, *, require_panel: bool = True
    ) -> bool:
        if require_panel and not self._search_panel_open(ctx):
            ctx.log("Painel de busca não está aberto — não clico no recurso (evita chat).")
            return False

        shot = ctx.shot(refresh=True)
        names = list(SEARCH_RESOURCE_TEMPLATES.get(resource, ()))
        from src.vision.locator import Roi

        bar = Roi(0.10, 0.84, 0.90, 0.99)
        match = ctx.find_ui(shot, names, roi=bar) if names else None
        if match is not None:
            ctx.click_match(match, f"recurso {resource} [tpl]")
            ctx.wait(0.45)
            return True

        pt = SEARCH_RESOURCE_ICONS.get(resource)
        if pt is None:
            return False
        w, h = ctx.size(shot)
        # Tenta Y principal e vizinhos (resoluções / letterbox)
        for dy in (0.0, -0.02, 0.02, -0.035):
            y = min(0.98, max(0.82, pt[1] + dy))
            ctx.tap_xy(int(w * pt[0]), int(h * y), f"recurso {resource}")
            ctx.wait(0.35)
            if find_search_buscar(ctx.shot(refresh=True)) is not None or self._search_panel_open(
                ctx
            ):
                return True
        ctx.tap_xy(int(w * pt[0]), int(h * pt[1]), f"recurso {resource} [layout]")
        ctx.wait(0.45)
        return True

    def _set_search_level(self, ctx: TaskContext, level: int) -> None:
        """Ajusta nível pelos botões azuis −/+ (visão) ou âncora no BUSCAR."""
        level = max(1, min(int(level), 8))
        shot = ctx.shot(refresh=True)
        buscar = find_search_buscar(shot)
        ends = find_search_level_controls(shot, buscar=buscar)
        w, h = ctx.size(shot)
        if ends is not None:
            (mx, my), (px, py) = ends
            ctx.log(f"Botões nível: -=({mx},{my}) +=({px},{py}) → nível {level}")
        elif buscar is not None:
            (mx, my), (px, py) = level_controls_from_buscar(buscar, w, h)
            ctx.log(
                f"Nível via BUSCAR: -=({mx},{my}) +=({px},{py}) "
                f"(buscar={buscar[0]},{buscar[1]}) → nível {level}"
            )
        else:
            mx, my = int(w * SEARCH_LEVEL_MINUS[0]), int(h * SEARCH_LEVEL_MINUS[1])
            px, py = int(w * SEARCH_LEVEL_PLUS[0]), int(h * SEARCH_LEVEL_PLUS[1])
            ctx.log(f"Nível por layout: -=({mx},{my}) +=({px},{py}) → nível {level}")

        ctx.log(f"Ajustando nível da busca para {level}...")
        for _ in range(7):
            if ctx.aborted():
                return
            ctx.tap_xy(mx, my, "nível -", quick=True)
        for _ in range(max(0, level - 1)):
            if ctx.aborted():
                return
            ctx.tap_xy(px, py, "nível +", quick=True)
        ctx.wait(0.3)

    def _click_buscar(self, ctx: TaskContext) -> bool:
        """Clica BUSCAR: template → cor → layout (OSROKBOT searchaction.png)."""
        shot = ctx.shot(refresh=True)
        from src.vision.locator import Roi

        mid = Roi(0.28, 0.50, 0.72, 0.84)
        match = ctx.find_ui(shot, list(SEARCH_BUSCAR_TEMPLATES), roi=mid)
        if match is not None:
            ctx.click_match(match, "BUSCAR [tpl]")
            ctx.wait(1.15)
            return True

        pt = find_search_buscar(shot)
        if pt is not None:
            ctx.tap_xy(pt[0], pt[1], "BUSCAR")
            ctx.wait(1.15)
            return True

        w, h = ctx.size(shot)
        ctx.tap_xy(int(w * SEARCH_BUSCAR[0]), int(h * SEARCH_BUSCAR[1]), "BUSCAR [layout]")
        ctx.wait(1.15)
        return True

    def _try_gather_and_march(self, ctx: TaskContext) -> str:
        """Após BUSCAR: espera painel sumir → clique centro → Coletar → Marcha."""
        # Espera o painel de busca sumir / câmera ir ao nó
        for _ in range(5):
            ctx.wait(0.35)
            if not self._search_panel_open(ctx):
                break

        shot = ctx.shot(refresh=True)
        w, h = ctx.size(shot)

        if self._search_panel_open(ctx):
            # Soft-open: painel pode ainda “parecer” aberto por falso positivo —
            # tenta clique no BUSCAR já feito; se barra ainda lá, sem nó.
            if looks_like_search_panel(shot) and find_search_buscar(shot) is not None:
                ctx.log("Painel de busca ainda aberto após BUSCAR — sem nó.")
                return _NO_NODE

        # OSROKBOT: ManualClickAction(50, 50) — seleciona o nó no centro
        nx, ny = int(w * SEARCH_NODE_CLICK[0]), int(h * SEARCH_NODE_CLICK[1])
        ctx.tap_xy(nx, ny, "nó no mapa (centro)")
        ctx.wait(0.85)

        shot = ctx.shot(refresh=True)
        if self._search_panel_open(ctx) and find_search_buscar(shot) is not None:
            return _NO_NODE

        near = (nx, ny)
        if not ctx.click_auto(
            shot, ActionKind.GATHER, "Coletar", near=near, template_names=list(GATHER_TEMPLATES)
        ):
            match = ctx.find_ui(shot, list(GATHER_TEMPLATES), near=near)
            if match is not None:
                ctx.click_match(match, "Coletar [tpl]")
            else:
                gx, gy = int(w * GATHER_BUTTON[0]), int(h * GATHER_BUTTON[1])
                if gy > int(h * 0.82):
                    return _NO_NODE
                if self._looks_blue(ctx, gx, gy):
                    ctx.tap_xy(gx, gy, "Coletar [layout]")
                else:
                    # Menu radial perto do centro
                    if not self._looks_blue(ctx, near[0] + int(w * 0.08), near[1] + int(h * 0.06)):
                        ctx.log("Botão Coletar não encontrado.")
                        return _NO_NODE
                    ctx.tap_xy(
                        near[0] + int(w * 0.08),
                        near[1] + int(h * 0.06),
                        "Coletar [perto do nó]",
                    )
            ctx.wait(0.65)
        else:
            ctx.wait(0.65)

        shot = ctx.shot(refresh=True)
        if self._looks_no_troops_or_march(shot, ctx):
            ctx.log("Sem tropas ou sem marcha livre — cancelando.")
            self._cancel_march_ui(ctx)
            return _NO_TROOPS

        if not looks_like_march_panel(shot) and not march_button_is_ready(shot):
            ctx.tap_xy(int(w * NEW_TROOP_SLOT[0]), int(h * NEW_TROOP_SLOT[1]), "novo destacamento")
            ctx.wait(0.55)
            shot = ctx.shot(refresh=True)
            if self._looks_no_troops_or_march(shot, ctx):
                ctx.log("Sem tropas no novo destacamento — cancelando.")
                self._cancel_march_ui(ctx)
                return _NO_TROOPS

        if looks_like_march_panel(shot) or march_button_is_ready(shot):
            if not has_selectable_troops(shot) or not march_button_is_ready(shot):
                ctx.log("Painel de marcha aberto, mas sem tropas para enviar — cancelando.")
                self._cancel_march_ui(ctx)
                return _NO_TROOPS

        if ctx.click_auto(
            shot,
            ActionKind.MARCH,
            "Marcha",
            near=(int(w * 0.72), int(h * 0.82)),
            template_names=list(MARCH_TEMPLATES),
        ):
            ctx.wait(0.9)
            return _SENT

        mx, my = int(w * MARCH_BUTTON[0]), int(h * MARCH_BUTTON[1])
        if self._looks_blue(ctx, mx, my):
            ctx.tap_xy(mx, my, "Marcha [layout]")
            ctx.wait(0.9)
            return _SENT

        if looks_like_march_panel(ctx.shot(refresh=True)):
            ctx.log("Não consegui enviar a marcha — cancelando painel.")
            self._cancel_march_ui(ctx)
            return _NO_TROOPS
        return _NO_NODE

    def _looks_no_troops_or_march(self, shot: np.ndarray, ctx: TaskContext) -> bool:
        try:
            from src.vision.locator import Roi
            from src.vision.ocr_buttons import find_button_by_text

            hit = find_button_by_text(
                shot,
                (
                    "tropa",
                    "tropas",
                    "insuficiente",
                    "nenhuma",
                    "marcha",
                    "marchas",
                    "em uso",
                    "ocupada",
                ),
                roi=Roi(0.20, 0.30, 0.80, 0.75),
            )
            if hit is not None and not march_button_is_ready(shot):
                return True
        except Exception:
            pass

        if looks_like_march_panel(shot):
            if not has_selectable_troops(shot):
                return True
            if not march_button_is_ready(shot):
                return True
        return False

    def _cancel_march_ui(self, ctx: TaskContext) -> None:
        shot = ctx.shot(refresh=True)
        red = ctx.find_red_close_button(shot)
        if red is not None:
            ctx.tap_xy(red[0], red[1], "cancelar marcha X")
            ctx.wait(0.4)
            return
        w, h = ctx.size(shot)
        ctx.tap_xy(int(w * MARCH_CLOSE[0]), int(h * MARCH_CLOSE[1]), "cancelar marcha")
        ctx.wait(0.35)
        if looks_like_march_panel(ctx.shot(refresh=True)):
            ctx.tap_ratio(0.50, 0.08, "fechar marcha (fora)")
            ctx.wait(0.3)

    def _looks_blue(self, ctx: TaskContext, x: int, y: int) -> bool:
        shot = ctx.shot()
        h, w = shot.shape[:2]
        rad = 14
        x0, y0 = max(0, x - rad), max(0, y - rad)
        x1, y1 = min(w, x + rad), min(h, y + rad)
        patch = shot[y0:y1, x0:x1]
        if patch.size == 0:
            return False
        m = patch.mean(axis=(0, 1))
        r, g, b = float(m[0]), float(m[1]), float(m[2])
        # Azul clássico ou ciano (G ≈ B)
        return (b > 130 and b > r + 25 and b >= g - 20) or (
            b > 140 and b > r + 30 and b > g + 10
        )
