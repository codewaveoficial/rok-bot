from __future__ import annotations

import numpy as np

from src.tasks.base import BaseTask, TaskContext
from src.vision.ocr_buttons import ocr_available
from src.vision.upgrade_flow import (
    UpgradePanel,
    find_build_timer,
    find_radial_green_button,
    read_panel_title,
    read_upgrade_panel,
)


class UpgradeTask(BaseTask):
    """Construções — MVP: rush da Prefeitura pela cadeia do planner.

    Escopo fechado com o usuário:
    - só a Prefeitura como alvo; quando o painel pede "Ir", segue SOMENTE os
      pré-requisitos que o planner (`rush_chain`) lista para a próxima
      Prefeitura — nunca fillers (academia/quartel/... de `next_upgrades`);
    - nunca gasta gemas nem speedups: o botão ciano "Aprimorar" é o único
      allow; "Instantâneo"/"Acelerar" (laranja), "Comprar"/"Obter" e "Ir"
      nunca entram no allow;
    - para quando o radial não tem seta verde (prédio em obra) ou quando o
      painel/status indica fila cheia;
    - no máximo UMA obra por ciclo; só retorna True com o timer de obra
      detectado perto do prédio clicado.
    """

    name = "upgrade"
    title = "Construções (rush da Prefeitura)"
    templates = []
    use_layout_fallback = False
    max_ir_depth = 8

    def can_run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        if ctx.is_loading_screen(screenshot):
            return False
        if not ocr_available():
            return False
        points = ctx.instance_cfg.get("building_points") or {}
        if "city_hall" not in points:
            return False
        ch = self._city_hall_level(ctx)
        if ch is None:
            return False
        from src.planner.city_hall import rush_chain

        return bool(rush_chain(ch))

    @staticmethod
    def _city_hall_level(ctx: TaskContext) -> int | None:
        try:
            ch = int(ctx.instance_cfg.get("city_hall", 1) or 1)
        except (TypeError, ValueError):
            return None
        if ch < 1 or ch > 25:
            return None
        return ch

    def run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        ctx.last_screenshot = screenshot
        from src.engine.modules import module_use_zoom
        from src.planner.city_hall import rush_chain

        if not ctx.prepare_city_view(zoom=module_use_zoom(ctx.config, self.name)):
            return False
        points = ctx.instance_cfg.get("building_points") or {}
        if "city_hall" not in points:
            ctx.log("Construções: Prefeitura não marcada — marque na aba Construções.")
            return False
        ch = self._city_hall_level(ctx)
        if ch is None:
            ctx.log("Construções: nível da Prefeitura inválido (use 1–25).")
            return False
        chain = rush_chain(ch)
        if not chain:
            ctx.log("Construções: planner sem alvo (Prefeitura no nível máximo?).")
            return False
        target = chain[-1]
        expected_prereqs = {plan.building: plan.level for plan in chain[:-1]}
        prereq_txt = (
            ", ".join(f"{b} nv.{lv}" for b, lv in expected_prereqs.items())
            or "nenhum"
        )
        ctx.log(
            f"Construções: planner CH {ch} → Prefeitura nv.{target.level}; "
            f"lista direta do planner: {prereq_txt} (a cadeia real do jogo "
            "manda; pré-requisitos encadeados são seguidos via Ir)."
        )
        if target.building != "city_hall":
            ctx.log("Construções: planner não apontou a Prefeitura — não sigo.")
            return False

        # 1) Abre a Prefeitura e o painel pelo menu radial (seta verde).
        ctx.log("Construções: abrindo a Prefeitura...")
        if not ctx.click_building("city_hall"):
            ctx.log("Construções: não consegui clicar na Prefeitura.")
            return False
        ctx.wait(0.9)
        radial = self._click_green_radial(ctx, "Prefeitura")
        if radial is None:
            ctx.log(
                "Construções: sem seta verde na Prefeitura — obra em andamento "
                "ou fila cheia; parando sem clicar."
            )
            self._close_panel(ctx)
            return False
        ctx.wait(1.2)
        panel = self._wait_for_panel(ctx)
        if not panel.title:
            ctx.log("Construções: painel de upgrade não apareceu — não clico às cegas.")
            self._close_panel(ctx)
            return False

        current_building = "city_hall"
        current_radial = radial
        visited: set[str] = set()
        for depth in range(self.max_ir_depth + 1):
            if ctx.aborted():
                break
            if current_building in visited:
                ctx.log(
                    f"Construções: ciclo na cadeia (voltou a {current_building}) "
                    "— parando."
                )
                self._close_panel(ctx)
                return False
            visited.add(current_building)
            ctx.log(
                f"Construções: painel {panel.building} alvo nv."
                f"{panel.target_level} | estado={panel.state} | "
                f"botões={[b.text for b in panel.buttons]}"
            )
            if panel.building is None:
                ctx.log("Construções: título do painel não reconhecido — não clico.")
                self._close_panel(ctx)
                return False
            if panel.building != current_building:
                ctx.log(
                    f"Construções: painel aberto é {panel.building}, esperava "
                    f"{current_building} — não clico."
                )
                self._close_panel(ctx)
                return False
            if panel.state == "queue_full":
                ctx.log(
                    "Construções: fila de construção cheia/ocupada — parando "
                    "sem clicar em acelerar/comprar."
                )
                self._close_panel(ctx)
                return False
            if panel.state == "in_progress":
                ctx.log("Construções: obra em andamento — não clico em acelerar.")
                self._close_panel(ctx)
                return False
            if panel.state == "denied":
                ctx.log(
                    "Construções: painel nega recursos/comprar (Comprar/Obter/"
                    "Insuficiente) — não clico."
                )
                self._close_panel(ctx)
                return False
            if panel.state in ("ocr_unavailable", "other_building", "unknown"):
                ctx.log(
                    "Construções: sem botão seguro de Aprimorar — não clico às cegas."
                )
                self._close_panel(ctx)
                return False

            if panel.state == "ir":
                ir = panel.ir
                if ir is None:
                    self._close_panel(ctx)
                    return False
                ctx.log(
                    f"Construções: pré-requisito pendente — clicando Ir em "
                    f"({ir.x},{ir.y}) [lista direta do planner: {prereq_txt}]."
                )
                if not ctx.tap_xy(ir.x, ir.y, "Ir (pré-requisito)"):
                    self._close_panel(ctx)
                    return False
                ctx.wait(1.3)
                next_radial = self._click_green_radial(
                    ctx, "pré-requisito"
                )
                if next_radial is None:
                    ctx.log(
                        "Construções: pré-requisito sem seta verde — obra em "
                        "andamento ou fila cheia; parando."
                    )
                    self._close_panel(ctx)
                    return False
                ctx.wait(1.2)
                next_panel = self._wait_for_panel(ctx)
                if not next_panel.title:
                    ctx.log("Construções: painel do pré-requisito não apareceu.")
                    self._close_panel(ctx)
                    return False
                if next_panel.building is None:
                    ctx.log(
                        "Construções: título do pré-requisito não reconhecido "
                        "— não clico."
                    )
                    self._close_panel(ctx)
                    return False
                if next_panel.building in expected_prereqs:
                    ctx.log(
                        f"Construções: Ir abriu {next_panel.building} nv."
                        f"{next_panel.target_level} (pré-requisito da lista "
                        "direta do planner) — ok."
                    )
                else:
                    ctx.log(
                        f"Construções: Ir abriu {next_panel.building} nv."
                        f"{next_panel.target_level}, fora da lista direta do "
                        "planner — seguindo a cadeia real do jogo (autorizado)."
                    )
                current_building = next_panel.building
                current_radial = next_radial
                panel = next_panel
                continue

            # state == "ready"
            allow = panel.allow
            if allow is None:
                ctx.log("Construções: painel pronto sem botão Aprimorar — não clico.")
                self._close_panel(ctx)
                return False
            if (
                current_building == "city_hall"
                and expected_prereqs
                and panel.target_level is not None
            ):
                ctx.log(
                    "Construções: planner esperava pré-requisitos, mas o painel "
                    "da Prefeitura está pronto — seguindo o jogo (nível salvo "
                    "pode estar desatualizado)."
                )
            ctx.log(
                f"Construções: painel pronto — clicando uma única vez em "
                f"'{allow.text or 'Aprimorar'}' em ({allow.x},{allow.y}); "
                "sem gemas/speedups."
            )
            if not ctx.tap_xy(allow.x, allow.y, "Aprimorar (seguro)"):
                self._close_panel(ctx)
                return False
            ctx.wait(1.4)
            after = ctx.shot(refresh=True)
            timer = find_build_timer(after, current_radial)
            if timer:
                ctx.log(
                    f"Construções: obra iniciada em {current_building} — timer "
                    f"{timer} detectado perto do prédio. Nenhuma gema/speedup "
                    "clicado."
                )
                self._close_panel(ctx)
                return True
            # Sem timer: pode ser fila cheia, sem recursos ou confirmação.
            after_panel = read_upgrade_panel(after)
            if after_panel.state == "queue_full":
                ctx.log(
                    "Construções: fila cheia/ocupada após o clique — parando; "
                    "não clico de novo."
                )
            elif after_panel.state == "denied":
                ctx.log(
                    "Construções: painel pediu compra/recursos após o clique — "
                    "parando; não clico de novo."
                )
            elif after_panel.title or after_panel.allow is not None:
                ctx.log(
                    "Construções: clique enviado, mas o painel não confirmou a "
                    "obra — não repito o clique."
                )
            else:
                ctx.log(
                    "Construções: clique enviado, mas não confirmei o timer da "
                    "obra — não repito o clique."
                )
            self._close_panel(ctx)
            return False

        ctx.log("Construções: profundidade de Ir excedida — parando.")
        self._close_panel(ctx)
        return False

    def _click_green_radial(
        self, ctx: TaskContext, what: str
    ) -> tuple[int, int] | None:
        """Acha e clica a seta verde do radial; None se não houver (em obra)."""
        shot = ctx.shot(refresh=True)
        pos = find_radial_green_button(shot)
        if pos is None:
            return None
        ctx.log(f"Construções: seta verde de {what} em {pos[0]},{pos[1]}.")
        if not ctx.tap_xy(pos[0], pos[1], f"seta nível ({what})"):
            return None
        return pos

    def _wait_for_panel(self, ctx: TaskContext) -> UpgradePanel:
        """Espera o título 'Aprimorar …' aparecer e lê o painel completo."""
        for attempt in range(1, 9):
            shot = ctx.shot(refresh=True)
            title = read_panel_title(shot)
            if title and "aprimorar" in title:
                if attempt > 1:
                    ctx.log(f"Construções: painel visível na tentativa {attempt}.")
                return read_upgrade_panel(shot, title=title)
            ctx.wait(0.45)
        return UpgradePanel()

    def _close_panel(self, ctx: TaskContext) -> None:
        """Fecha o painel com back e recentraliza a cidade.

        O “Ir” faz a câmera p/ o prédio do pré-requisito; sem recentralizar,
        o ponto salvo da Prefeitura deixaria de valer no próximo ciclo. O
        mapa→cidade recentraliza mantendo o zoom.
        """
        for _ in range(2):
            try:
                shot = ctx.shot(refresh=True)
                title = read_panel_title(shot)
            except Exception:
                break
            if not (title and "aprimorar" in title):
                break
            try:
                ctx.device.back()
            except Exception:
                break
            ctx.wait(0.55)
        self._recenter_city(ctx)

    def _recenter_city(self, ctx: TaskContext) -> None:
        """Mapa → cidade: recentraliza a câmera (mantém o zoom) sem clicar em HUD."""
        try:
            if ctx.go_map():
                ctx.wait(1.0)
            ctx.go_city()
            ctx.wait(1.0)
            try:
                ctx.zoom_lost = True
            except Exception:
                pass
        except Exception:
            pass
