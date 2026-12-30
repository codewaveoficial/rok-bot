from __future__ import annotations

import time

import numpy as np

from src.planner.city_hall import BuildingPlan, full_requirements, rush_chain
from src.tasks.base import BaseTask, TaskContext
from src.vision.ocr_buttons import ocr_available
from src.vision.upgrade_flow import (
    UpgradePanel,
    find_build_timer,
    find_radial_green_button,
    parse_title,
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

    @staticmethod
    def _planner_for(
        ch: int,
    ) -> tuple[
        list[BuildingPlan],
        BuildingPlan | None,
        dict[str, int],
        str,
        dict[str, int],
        str,
    ]:
        """Listas do planner para o CH atual: direta, completa e textos."""
        chain = rush_chain(ch)
        if not chain:
            return [], None, {}, "nenhum", {}, "nenhum"
        target = chain[-1]
        expected = {plan.building: plan.level for plan in chain[:-1]}
        prereq_txt = (
            ", ".join(f"{b} nv.{lv}" for b, lv in expected.items()) or "nenhum"
        )
        full_map = {
            plan.building: plan.level for plan in full_requirements(target.level)
        }
        full_txt = (
            ", ".join(f"{b} nv.{lv}" for b, lv in full_map.items()) or "nenhum"
        )
        return chain, target, expected, prereq_txt, full_map, full_txt

    def run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        ctx.last_screenshot = screenshot
        from src.engine.modules import module_use_zoom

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
        chain, target, expected_prereqs, prereq_txt, full_map, full_txt = (
            self._planner_for(ch)
        )
        if not chain or target is None:
            ctx.log("Construções: planner sem alvo (Prefeitura no nível máximo?).")
            return False
        ctx.log(
            f"Construções: planner CH {ch} → Prefeitura nv.{target.level}; "
            f"lista direta do planner: {prereq_txt} (a cadeia real do jogo "
            "manda; pré-requisitos encadeados são seguidos via Ir)."
        )
        ctx.log(
            f"Construções: requisitos completos p/ Prefeitura nv.{target.level} "
            f"(direto+transitivo): {full_txt}."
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

        # O painel da Prefeitura é a fonte de verdade do nível atual: se o
        # config estiver defasado, o alvo e as listas do planner ficam errados.
        # Ex.: leidian1 configurada como CH16, mas o jogo mostra Prefeitura
        # nv.6 → 7 (30/12). Corrige em memória para este ciclo.
        if panel.building == "city_hall" and panel.target_level:
            try:
                actual = int(panel.target_level) - 1
            except (TypeError, ValueError):
                actual = ch
            if 1 <= actual <= 24 and actual != ch:
                ctx.log(
                    f"Construções: config diz CH {ch}, mas o painel mostra "
                    f"Prefeitura nv.{actual} → {panel.target_level}; usando o "
                    "nível real do jogo."
                )
                ch = actual
                try:
                    ctx.instance_cfg["city_hall"] = ch
                    character = ctx.instance_cfg.get("character")
                    if isinstance(character, dict):
                        character["city_hall"] = ch
                except Exception:
                    pass
                chain, target, expected_prereqs, prereq_txt, full_map, full_txt = (
                    self._planner_for(ch)
                )
                if target is not None:
                    ctx.log(
                        f"Construções: requisitos completos p/ Prefeitura nv."
                        f"{target.level} (direto+transitivo): {full_txt}."
                    )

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
                ctx.log(
                    "Construções: título do painel não reconhecido "
                    f"(OCR: {panel.title!r}) — não clico."
                )
                try:
                    ctx.save_debug_frame(
                        ctx.shot(refresh=True), "upgrade_titulo_nao_reconhecido"
                    )
                except Exception:
                    pass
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
                # O "Ir" pode (a) abrir o painel do pré-requisito direto —
                # visto ao vivo na Taberna → Pedreira (30/12) — ou (b) levar a
                # câmera até o prédio, que precisa da seta verde. Também pode
                # haver transição lenta/banner: espera até ~5 s e ignora o
                # painel antigo (mesmo prédio) para não confundir com ciclo.
                next_radial: tuple[int, int] | None = None
                next_panel = UpgradePanel()
                # 12 s: um banner de evento pode cobrir o título do painel por
                # vários segundos (visto ao vivo em 30/12); o painel pode estar
                # aberto por baixo. Vale esperar em vez de pular a cadeia.
                deadline = time.monotonic() + 12.0
                while True:
                    shot_now = ctx.shot(refresh=True)
                    title_now = read_panel_title(shot_now)
                    building_now = parse_title(title_now)[0] if title_now else None
                    if (
                        title_now
                        and "aprimorar" in title_now
                        and building_now is not None
                        and building_now != current_building
                    ):
                        next_panel = read_upgrade_panel(shot_now, title=title_now)
                        next_radial = (
                            shot_now.shape[1] // 2,
                            shot_now.shape[0] // 2,
                        )
                        ctx.log(
                            "Construções: Ir abriu o painel do pré-requisito "
                            "direto (sem seta verde)."
                        )
                        break
                    if find_radial_green_button(shot_now) is not None:
                        next_radial = self._click_green_radial(
                            ctx, "pré-requisito"
                        )
                        if next_radial is not None:
                            ctx.wait(1.2)
                            next_panel = self._wait_for_panel(ctx)
                        break
                    if time.monotonic() >= deadline:
                        break
                    ctx.wait(0.45)
                if next_radial is None:
                    ctx.log(
                        "Construções: pré-requisito sem seta verde nem painel — "
                        "obra em andamento ou fila cheia; parando."
                    )
                    self._close_panel(ctx)
                    return False
                if not next_panel.title:
                    ctx.log("Construções: painel do pré-requisito não apareceu.")
                    try:
                        ctx.save_debug_frame(
                            ctx.shot(refresh=True),
                            "upgrade_painel_pre_requisito_nao_apareceu",
                        )
                    except Exception:
                        pass
                    self._close_panel(ctx)
                    return False
                if next_panel.building is None:
                    ctx.log(
                        "Construções: título do pré-requisito não reconhecido "
                        f"(OCR: {next_panel.title!r}) — não clico."
                    )
                    try:
                        ctx.save_debug_frame(
                            ctx.shot(refresh=True),
                            "upgrade_titulo_nao_reconhecido",
                        )
                    except Exception:
                        pass
                    self._close_panel(ctx)
                    return False
                if full_map and next_panel.building not in full_map:
                    ctx.log(
                        f"Construções: Ir abriu {next_panel.building} nv."
                        f"{next_panel.target_level}, que NÃO está nos requisitos "
                        f"completos da Prefeitura nv.{target.level} ({full_txt}) — "
                        "não sigo (fail-closed)."
                    )
                    try:
                        ctx.save_debug_frame(
                            ctx.shot(refresh=True), "upgrade_fora_dos_requisitos"
                        )
                    except Exception:
                        pass
                    self._close_panel(ctx)
                    return False
                if next_panel.building in expected_prereqs:
                    ctx.log(
                        f"Construções: Ir abriu {next_panel.building} nv."
                        f"{next_panel.target_level} (pré-requisito da lista "
                        "direta do planner) — ok."
                    )
                else:
                    extra = (
                        f" (está nos requisitos completos da Prefeitura nv."
                        f"{target.level})"
                        if next_panel.building in full_map
                        else ""
                    )
                    ctx.log(
                        f"Construções: Ir abriu {next_panel.building} nv."
                        f"{next_panel.target_level}, fora da lista direta do "
                        f"planner — seguindo a cadeia real do jogo (autorizado)"
                        f"{extra}."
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
        """Espera o título 'Aprimorar …' aparecer e lê o painel completo.

        Tenta por ~10 s: em 30/12 um banner de evento ("[H42E] destruiu
        Bandeira") cobriu o título da Taberna por vários segundos e o OCR não
        leu nada; a leitura precisa esperar o banner sair.
        """
        for attempt in range(1, 21):
            shot = ctx.shot(refresh=True)
            title = read_panel_title(shot)
            if title and "aprimorar" in title:
                if attempt > 1:
                    ctx.log(f"Construções: painel visível na tentativa {attempt}.")
                return read_upgrade_panel(shot, title=title)
            ctx.wait(0.5)
        try:
            ctx.save_debug_frame(ctx.shot(refresh=True), "upgrade_painel_sem_titulo")
        except Exception:
            pass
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
