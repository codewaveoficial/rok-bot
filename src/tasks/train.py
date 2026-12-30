from __future__ import annotations

import time

import numpy as np

from src.tasks.base import BaseTask, TaskContext
from src.vision.train_ui import (
    TRAIN_BUILDINGS,
    TRAIN_BUILDING_LABELS,
    find_go_button,
    find_radial_speedup_button,
    find_radial_train_button,
    looks_like_train_panel,
    panel_primary_action,
    resolve_treinar_click,
    validate_train_button,
    validate_train_tier_layout,
)


class TrainTask(BaseTask):
    """Treino contínuo nos campos marcados (quartel / arqueiros / estábulo / cerco).

    Fluxo por prédio:
      1. Menu com >> → já treinando (pula)
      2. Abre painel pelo hex/template
      3. Seleciona o tier configurado na GUI (train_tiers) e clica TREINAR
    """

    name = "train"
    title = "Treinar tropas"
    templates = []
    use_layout_fallback = True
    use_city_zoom = True

    def _wants_zoom(self, ctx: TaskContext) -> bool:
        """Zoom da cidade conforme modules.train.use_zoom (padrão: ligado)."""
        from src.engine.modules import module_use_zoom

        return module_use_zoom(getattr(ctx, "config", None) or {}, self.name)

    def _ensure_city_for_training(self, ctx: TaskContext) -> bool:
        """Garante cidade na vista certa (com ou sem zoom do módulo)."""
        screenshot = ctx.shot(refresh=True)
        if not ctx.is_in_city(screenshot):
            ctx.log("Treino: não estou na cidade — voltando para a cidade...")
            if not ctx.go_city():
                ctx.log("Treino: não consegui voltar para a cidade — pulando o treino.")
                return False
            ctx.wait(0.6)
            screenshot = ctx.shot(refresh=True)
            if not ctx.is_in_city(screenshot):
                ctx.log("Treino: ainda fora da cidade — pulando o treino.")
                return False
            ctx.log("Treino: cidade confirmada.")
        return bool(ctx.prepare_city_view(zoom=self._wants_zoom(ctx)))

    def can_run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        if ctx.is_loading_screen(screenshot):
            return False
        if ctx.is_train_panel(screenshot):
            return True
        if ctx._looks_like_modal(screenshot):
            return False
        points = ctx.instance_cfg.get("building_points") or {}
        if any(b in points for b in TRAIN_BUILDINGS):
            return True
        # Sem campos marcados não há como abrir o treino: o ícone do campo
        # (train_menu_*) só aparece depois de tocar o prédio. Antes o can_run
        # ficava True só por os templates existirem e o run tentava uma busca
        # global inútil — o treino parecia travado.
        return False

    def run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        ctx.last_screenshot = screenshot
        ctx.log("Treino: preparando cidade...")
        if ctx.is_train_panel(screenshot):
            ctx.log("Fechando painel de treino residual...")
            ctx.close_train_panel()
            screenshot = ctx.shot(refresh=True)

        # Garantia explícita: treino SÓ roda na cidade e na vista do módulo
        # (com zoom por padrão, para achar os campos em qualquer lugar).
        if not self._ensure_city_for_training(ctx):
            ctx.log("Treino: cidade não disponível.")
            return False

        points = ctx.instance_cfg.get("building_points") or {}
        matcher = getattr(ctx, "matcher", None)
        from src.vision.train_ui import TRAIN_MENU_TEMPLATES

        buildings: list[str] = []
        for b in TRAIN_BUILDINGS:
            if b in points:
                buildings.append(b)
                continue
            tpl = TRAIN_MENU_TEMPLATES.get(b)
            if matcher is not None and tpl and matcher.has_template(tpl):
                buildings.append(b)
        if not buildings:
            ctx.log(
                "Nenhum campo de treino — marque com Marcar treino "
                "ou capture train_menu_* do prédio."
            )
            return False

        ctx.log(f"Treino: verificando {len(buildings)} campo(s) marcado(s)...")
        acted = False
        # Campos que a conferência de zoom/localização não confirmou pela
        # imagem: pular o campo em vez de clicar no ponto antigo/incerto.
        skip_fields = set(getattr(ctx, "train_skip_fields", set()) or ())
        if skip_fields:
            skipped_labels = ", ".join(
                TRAIN_BUILDING_LABELS.get(name, name)
                for name in TRAIN_BUILDINGS
                if name in skip_fields
            )
            ctx.log(
                "Treino: pulando campo(s) sem confirmação de localização neste "
                f"ciclo: {skipped_labels}."
            )
        # Fecha UI de campo que tenha sobrado de uma execução/rodada anterior
        # (menu radial de outro campo, painel, popup de coleta) antes de começar.
        self._clear_field_ui(ctx, near=None)
        city_shot = ctx.shot(refresh=True)

        for building in buildings:
            if ctx.aborted():
                ctx.log("Treino: interrompido.")
                break
            label = TRAIN_BUILDING_LABELS.get(building, building)
            ctx.log(f"Treino → {label}")
            if building in skip_fields:
                ctx.log(
                    f"{label}: sem confirmação de localização — pulando o campo "
                    "(não clico no ponto incerto)."
                )
                continue

            near = self._building_xy(ctx, building)
            matcher = getattr(ctx, "matcher", None)

            # Sequência: campo → vazio → campo. O 1º toque pode abrir a coleta
            # de tropas prontas (ou um menu que fica na frente do próximo
            # campo); o clique no vazio fecha essa UI e o 2º toque abre o
            # campo para o treino.
            near, shot = self._prime_field(ctx, building, label, near, city_shot)
            if near is None:
                ctx.log(f"{label}: não achei o campo (template nem ponto) — pulei.")
                continue
            # Já treinando = menu radial com ícone >> (acelerar) no meio
            sp = find_radial_speedup_button(
                shot, near=near, search_radius=180, matcher=matcher
            )
            if sp is not None:
                ctx.log(
                    f"{label}: ícone >> em ({sp[0]},{sp[1]}) — já treinando, desmarcando."
                )
                self._clear_field_ui(ctx, near=near)
                city_shot = ctx.shot(refresh=True)
                continue
            ctx.log(f"{label}: sem ícone >> — tentando abrir treino.")

            opened = self._open_train_panel(ctx, shot, near=near, building=building)
            if not opened:
                ctx.log(f"{label}: menu fraco — reclicando prédio...")
                # Fecha qualquer UI parcial/errada antes de reclicar — um menu
                # radial de outro campo aberto faria o clique cair nos botões
                # dele (ex.: o "i" de informações do Estábulo).
                self._clear_field_ui(ctx, near=near)
                again = self._click_train_field(
                    ctx, ctx.shot(refresh=True), building, near, label
                )
                if again is not None:
                    near = again
                ctx.wait(1.00)
                shot = ctx.shot(refresh=True)
                sp = find_radial_speedup_button(
                    shot, near=near, search_radius=180, matcher=matcher
                )
                if sp is not None:
                    ctx.log(f"{label}: ícone >> após reclique — pulando.")
                    self._clear_field_ui(ctx, near=near)
                    city_shot = ctx.shot(refresh=True)
                    continue
                opened = self._open_train_panel(
                    ctx, shot, near=near, building=building
                )
            if not opened:
                ctx.log(f"{label}: não abri o painel de treino — pulei.")
                self._clear_field_ui(ctx, near=near)
                city_shot = ctx.shot(refresh=True)
                continue

            shot = ctx.shot(refresh=True)
            if not looks_like_train_panel(shot):
                ctx.log(f"{label}: painel não confirmado após abrir — pulei.")
                self._clear_field_ui(ctx, near=near)
                city_shot = ctx.shot(refresh=True)
                continue

            action = panel_primary_action(shot)
            # Só corrige ACELERAR→TREINAR se houver slider verde (painel ocioso de verdade)
            matcher = getattr(ctx, "matcher", None)
            if action == "acelerar" and matcher is not None:
                from src.vision.train_ui import (
                    TRAIN_CONFIRM_TEMPLATE,
                    _has_quantity_green_slider,
                )

                if _has_quantity_green_slider(shot):
                    conf = matcher.find(
                        shot, TRAIN_CONFIRM_TEMPLATE, threshold=0.72, allow_small=True
                    )
                    if conf is not None:
                        ctx.log(
                            f"{label}: train_confirm+slider — corrigindo ACELERAR→TREINAR"
                        )
                        action = "treinar"
            ctx.log(f"{label}: botão do painel = {action.upper()}")

            if action == "acelerar":
                ctx.log(f"{label}: já treinando (ACELERAR) — pulando.")
                ctx.close_train_panel()
                self._clear_field_ui(ctx, near=near)
                city_shot = ctx.shot(refresh=True)
                continue

            if action in {"treinar", "ir", "unknown"}:
                if self._pick_tier_and_train(ctx, label, building=building):
                    acted = True
                    ctx.log(f"{label}: treino iniciado.")
                else:
                    ctx.log(f"{label}: não consegui iniciar treino.")

            ctx.close_train_panel()
            self._clear_field_ui(ctx, near=near)
            ctx.wait(0.25)
            city_shot = ctx.shot(refresh=True)

        if not acted:
            ctx.log("Treino: nada a fazer (todos ocupados ou sem botão).")
        else:
            ctx.log("Treino: ciclo concluído com ação.")
        return acted

    def _wait_for_radial_menu(
        self,
        ctx: TaskContext,
        near: tuple[int, int],
        matcher,
        *,
        timeout: float = 3.0,
    ) -> np.ndarray:
        """Espera o menu radial do prédio aparecer, recapturando a tela.

        O menu tem animação e leva ~1–2s para surgir; uma única captura logo
        após o clique às vezes não o enxerga (foi o que quebrava o arqueiro e
        o estábulo). Retorna o último frame capturado.
        """
        deadline = time.time() + max(0.5, float(timeout))
        from src.vision.train_ui import (
            find_floating_train_menu_button,
            find_radial_train_button,
        )

        shot = ctx.shot(refresh=True)
        while True:
            if find_radial_speedup_button(
                shot, near=near, search_radius=180, matcher=matcher
            ) is not None:
                return shot
            if find_floating_train_menu_button(shot, near=near, search_radius=280) is not None:
                return shot
            if find_radial_train_button(shot, near=near, search_radius=300) is not None:
                return shot
            if time.time() >= deadline:
                return shot
            ctx.wait(0.25)
            shot = ctx.shot(refresh=True)

    def _building_xy(self, ctx: TaskContext, name: str) -> tuple[int, int] | None:
        points = ctx.instance_cfg.get("building_points") or {}
        pt = points.get(name)
        if not isinstance(pt, (list, tuple)) or len(pt) < 2:
            return None
        w, h = ctx.size()
        return (int(float(pt[0]) * w), int(float(pt[1]) * h))

    def _click_train_field(
        self,
        ctx: TaskContext,
        shot: np.ndarray,
        building: str,
        near: tuple[int, int] | None,
        label: str,
    ) -> tuple[int, int] | None:
        """Clica no campo: ponto marcado (prioridade) → template só perto do ponto.

        Nunca busca template global (falso positivo em missões/HUD).
        Retorna (x,y) do clique ou None.
        """
        from src.vision.train_ui import TRAIN_MENU_TEMPLATES, is_missions_hud_zone

        w, h = ctx.size()
        matcher = getattr(ctx, "matcher", None)
        tpl = TRAIN_MENU_TEMPLATES.get(building)

        # 1) Ponto calibrado (Marcar treino) — evita falso positivo em missões
        if near is not None:
            if is_missions_hud_zone(near[0], near[1], w, h):
                ctx.log(f"{label}: ponto marcado na zona de missões — remarque o campo")
            elif ctx.click_building(building, f"abrir {label}"):
                ctx.log(f"{label}: campo via ponto marcado @ ({near[0]},{near[1]})")
                return near

        # 2) Template do ícone flutuante — SOMENTE perto do ponto marcado
        if matcher is not None and tpl and matcher.has_template(tpl) and near is not None:
            match = matcher.find(
                shot,
                tpl,
                threshold=0.74,
                allow_small=True,
                near=near,
                search_radius=200,
            )
            if match is not None:
                cx, cy = match.center
                if is_missions_hud_zone(cx, cy, w, h):
                    ctx.log(f"{label}: template {tpl} rejeitado (zona missões)")
                else:
                    ctx.log(
                        f"{label}: ícone via template {tpl} ({match.score:.2f}) @ ({cx},{cy})"
                    )
                    if ctx.tap_xy(cx, cy, f"abrir {label} [tpl]"):
                        return (cx, cy)

        # 3) Sem ponto: template global, mas fora da zona de missões
        if matcher is not None and tpl and matcher.has_template(tpl) and near is None:
            match = matcher.find(shot, tpl, threshold=0.78, allow_small=True)
            if match is not None:
                cx, cy = match.center
                if not is_missions_hud_zone(cx, cy, w, h) and cy < int(h * 0.78):
                    ctx.log(
                        f"{label}: campo via template global {tpl} ({match.score:.2f})"
                    )
                    if ctx.tap_xy(cx, cy, f"abrir {label} [tpl]"):
                        return (cx, cy)
        return None

    @staticmethod
    def _template_looks_like_building(matcher, tpl: str) -> bool:
        """Recorte grande (= prédio) não serve como botão flutuante do menu.

        Hex de menu ~80–130px; o cerco novo tem 121x119 — limiar 120 rejeitava.
        """
        img = matcher.load(tpl, allow_small=True)
        if img is None:
            return True
        h, w = img.shape[:2]
        return max(w, h) > 160 or (w * h) > 22_000

    @staticmethod
    def _patch_looks_empty(shot: np.ndarray, x: int, y: int, radius: int = 22) -> bool:
        """True se ao redor de (x,y) parece terreno vazio (não prédio/botão/painel).

        Medido nas capturas reais: grama/terra ~0% azul e ~0% branco; prédios
        ~18–25% azul; botões azuis do menu radial 74%+ azul e 10–40% branco.
        Evita o "ponto vazio" marcado cair num prédio/UI e abrir o painel de
        outro campo.
        """
        import cv2

        h, w = shot.shape[:2]
        x0, x1 = max(0, x - radius), min(w, x + radius)
        y0, y1 = max(0, y - radius), min(h, y + radius)
        if x1 - x0 < 20 or y1 - y0 < 20:
            return False
        patch = shot[y0:y1, x0:x1]
        hsv = cv2.cvtColor(patch, cv2.COLOR_RGB2HSV)
        rgb = patch.astype(np.int16)
        r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
        blue = ((b > r + 18) & (b > g + 2)).mean()
        white = ((hsv[:, :, 2] > 205) & (hsv[:, :, 1] < 50)).mean()
        colorful = ((hsv[:, :, 2] > 190) & (hsv[:, :, 1] > 70)).mean()
        return (
            float(blue) < 0.06
            and float(white) < 0.06
            and float(colorful) < 0.12
        )

    def _clear_field_ui(
        self, ctx: TaskContext, near: tuple[int, int] | None = None
    ) -> None:
        """Fecha UI de campo que tenha ficado aberta (painel, popup ou menu radial).

        O menu radial de um campo (info / >> / treinar) pode ficar aberto na
        cidade e cobrir o campo seguinte — o clique seguinte cairia num botão
        dele (ex.: o "i" do Estábulo quando o alvo era o campo de arqueiros).
        Aqui: painel de treino fecha com back/X; popup/recompensa com clear_ui;
        menu radial/menu aberto com o clique no vazio (validado).
        """
        shot = ctx.shot(refresh=True)
        try:
            if ctx.is_train_panel(shot) or looks_like_train_panel(shot):
                ctx.close_train_panel()
                ctx.wait(0.35)
                shot = ctx.shot(refresh=True)
        except Exception:
            pass
        try:
            if ctx.has_blocking_overlay(shot) or ctx._looks_like_modal(shot):
                ctx.clear_ui(rounds=2)
                ctx.wait(0.30)
        except Exception:
            pass
        self._deselect_field(ctx, near=near)
        ctx.wait(0.25)

    def _prime_field(
        self,
        ctx: TaskContext,
        building: str,
        label: str,
        near: tuple[int, int] | None,
        city_shot: np.ndarray | None,
    ) -> tuple[tuple[int, int] | None, np.ndarray | None]:
        """Sequência campo → vazio → campo antes de abrir o treino.

        1) Fecha UI que tenha sobrado do campo anterior (menu radial/painel).
        2) 1º toque no campo: se houver tropa pronta para coletar, o jogo abre
           a coleta/entrega ou o menu radial.
        3) Clique no vazio: fecha essa UI (de coleta/info/menu).
        4) 2º toque no campo: abre o campo para o treino; espera o menu radial.

        Retorna (ponto_do_campo, frame_do_menu_radial) ou (None, None).
        """
        self._clear_field_ui(ctx, near=near)
        city_shot = ctx.shot(refresh=True)
        first = self._click_train_field(
            ctx, city_shot, building, near, f"{label} (1º toque)"
        )
        if first is None:
            return None, None
        near = first
        ctx.wait(0.65)
        # Clique no vazio: fecha coleta/painel/menu antes de abrir o treino.
        self._clear_field_ui(ctx, near=near)
        ctx.wait(0.25)
        clicked_at = self._click_train_field(
            ctx, ctx.shot(refresh=True), building, near, label
        )
        if clicked_at is None:
            return None, None
        near = clicked_at
        shot = self._wait_for_radial_menu(ctx, near, getattr(ctx, "matcher", None))
        return near, shot

    def _deselect_field(
        self, ctx: TaskContext, near: tuple[int, int] | None = None
    ) -> None:
        """Clique único em área vazia para fechar o menu radial do campo.

        Antes checava "ainda selecionado" e repetia o clique; a checagem dava
        falso positivo nas bolhas de treino da cidade (gastava ~30 s antes do
        1º campo) e não é necessária: painel/popup são fechados pelo
        ``_clear_field_ui`` e a sequência campo → vazio → campo repete o
        clique no vazio na etapa seguinte. ``near`` fica por compatibilidade.
        """
        from src.vision.train_ui import marked_empty_click_point

        # 0) Validação: só clica onde o patch parece terreno vazio. Se o ponto
        # marcado caiu num prédio/botão/painel, NÃO clica (abriria a UI de outro
        # campo — foi o caso do "vazio" que acertou o Estábulo).
        w, h = ctx.size()
        base = ctx.shot(refresh=True)
        bp_px: list[tuple[float, float]] = []
        for v in (ctx.instance_cfg.get("building_points") or {}).values():
            try:
                bp_px.append((float(v[0]) * w, float(v[1]) * h))
            except (TypeError, ValueError, IndexError):
                continue

        def _safe(pt: tuple[int, int] | None) -> bool:
            if pt is None:
                return False
            if any((pt[0] - bx) ** 2 + (pt[1] - by) ** 2 < 70**2 for bx, by in bp_px):
                return False
            return self._patch_looks_empty(base, int(pt[0]), int(pt[1]))

        # 1) Ponto marcado na GUI (grama vazia — evita taberna/missões)
        marked = marked_empty_click_point(ctx.instance_cfg, width=w, height=h)
        if marked is not None and _safe(marked):
            ctx.tap_xy(
                marked[0],
                marked[1],
                "desmarcar (ponto vazio)",
                ignore_hud_guard=True,
            )
            ctx.wait(0.35)
            return
        if marked is not None:
            ctx.log(
                "desmarcar: ponto vazio marcado caiu em prédio/UI — não clico nele."
            )

        # 2) Fallback genérico (só clica se o patch parecer vazio)
        for nx, ny in ((0.82, 0.55), (0.78, 0.48), (0.85, 0.62)):
            pt = (int(w * nx), int(h * ny))
            if not _safe(pt):
                continue
            ctx.tap_xy(pt[0], pt[1], "desmarcar campo", ignore_hud_guard=True)
            ctx.wait(0.28)
            return
        ctx.wait(0.15)

    def _open_train_panel(
        self,
        ctx: TaskContext,
        shot: np.ndarray,
        *,
        near: tuple[int, int] | None,
        building: str | None = None,
    ) -> bool:
        """Abre o painel — fluxo inspirado no Rise-of-Kingdoms-Bot (templates).

        1) Template do botão flutuante do prédio (barracks/archery/…)
        2) Detecção de hex flutuante perto do prédio
        3) Offset perto do prédio (nunca Aliança)
        """
        from src.vision.train_ui import (
            TRAIN_MENU_TEMPLATES,
            find_floating_train_menu_button,
        )

        # Só confia em "já aberto" se NÃO houver menu radial do prédio à mostra
        radial = (
            find_floating_train_menu_button(shot, near=near, search_radius=200)
            if near is not None
            else None
        )
        if looks_like_train_panel(shot) and radial is None:
            ctx.log("Painel de treino já aberto.")
            return True
        if looks_like_train_panel(shot) and radial is not None:
            ctx.log("Banner/prédio selecionado — abrindo pelo menu de treino...")

        h = shot.shape[0]
        matcher = getattr(ctx, "matcher", None)

        # Se o menu mostra >>, este campo já treina — não clicar em treino/espadas
        if near is not None and find_radial_speedup_button(
            shot, near=near, search_radius=180, matcher=matcher
        ):
            ctx.log("Menu com >> — não abro painel (já treinando).")
            return False

        # 1) Template do botão flutuante (só perto do prédio; nunca busca global)
        if matcher is not None and building and near is not None:
            tpl = TRAIN_MENU_TEMPLATES.get(building)
            if tpl and matcher.has_template(tpl) and not self._template_looks_like_building(
                matcher, tpl
            ):
                match = matcher.find(
                    shot,
                    tpl,
                    threshold=0.72,
                    allow_small=True,
                    near=near,
                    search_radius=280,
                )
                if match is not None:
                    cx, cy = match.center
                    from src.vision.train_ui import is_missions_hud_zone

                    ww = shot.shape[1]
                    # Prédios baixos (cerco) abrem o hex abaixo de 0.78·h — ainda
                    # acima da barra Aliança. Aceita se perto do prédio.
                    near_dist2 = (cx - near[0]) ** 2 + (cy - near[1]) ** 2
                    near_ok = near_dist2 <= 280**2
                    alliance_floor = int(h * 0.88)
                    if is_missions_hud_zone(cx, cy, ww, h):
                        ctx.log(f"Template {tpl} rejeitado (missões) @ ({cx},{cy})")
                    elif cy >= alliance_floor:
                        ctx.log(
                            f"Template {tpl} rejeitado (barra Aliança) @ ({cx},{cy})"
                        )
                    elif cy < int(h * 0.78) or near_ok:
                        ctx.log(
                            f"Template {tpl} ({match.score:.2f}) em ({cx}, {cy})"
                        )
                        ctx.tap_xy(cx, cy, "abrir painel [tpl]")
                        ctx.wait(0.95)
                        if looks_like_train_panel(ctx.shot(refresh=True)):
                            return True
                    else:
                        ctx.log(
                            f"Template {tpl} ({match.score:.2f}) @ ({cx},{cy}) "
                            "rejeitado (baixo demais sem near)."
                        )
                else:
                    # Diagnóstico: melhor score local (mesmo abaixo do limiar)
                    probe = matcher.find(
                        shot,
                        tpl,
                        threshold=0.35,
                        allow_small=True,
                        near=near,
                        search_radius=280,
                    )
                    if probe is not None:
                        ctx.log(
                            f"{tpl}: sem match perto do prédio "
                            f"(melhor {probe.score:.2f} @ {probe.center}) — "
                            "hex/offset."
                        )
                    else:
                        ctx.log(
                            f"{tpl}: sem match perto do prédio — hex/offset."
                        )
            elif tpl and matcher.has_template(tpl) and self._template_looks_like_building(
                matcher, tpl
            ):
                ctx.log(
                    f"{tpl}: recorte grande (prédio) — uso só para achar o campo, "
                    "não como botão do menu."
                )

        # 2) Hex flutuante perto do prédio (raio amplo: treino fica à direita do trio)
        pt = find_floating_train_menu_button(shot, near=near, search_radius=280)
        if pt is None and near is not None:
            pt = find_floating_train_menu_button(shot, near=near, search_radius=420)
        if pt is None:
            pt = find_radial_train_button(shot, near=near, search_radius=300)

        if pt is not None and pt[1] >= int(h * 0.88):
            ctx.log(f"Ignorando candidato baixo ({pt[0]}, {pt[1]}) — zona Aliança")
            pt = None

        if pt is not None:
            ctx.log(f"Clicando botão treino (flutuante) em ({pt[0]}, {pt[1]})")
            ctx.tap_xy(pt[0], pt[1], "abrir painel treino")
            ctx.wait(0.95)
            if looks_like_train_panel(ctx.shot(refresh=True)):
                return True
            ctx.wait(0.45)
            if looks_like_train_panel(ctx.shot(refresh=True)):
                return True

        # 3) Offset a partir do prédio (inclui abaixo-direita — menu do cerco)
        if near is not None:
            for dx, dy, tag in (
                (130, 120, "offset treino D"),  # cerco: hex fica abaixo-direita
                (100, 140, "offset treino E"),
                (75, -40, "offset treino A"),
                (95, -25, "offset treino B"),
                (55, -55, "offset treino C"),
            ):
                x, y = near[0] + dx, near[1] + dy
                if y >= int(h * 0.88):
                    continue
                ctx.log(f"Fallback {tag} em ({x}, {y})")
                ctx.tap_xy(x, y, tag)
                ctx.wait(0.85)
                if looks_like_train_panel(ctx.shot(refresh=True)):
                    return True

        return False

    def _tier_point(
        self,
        shot: np.ndarray,
        tier: int,
        ctx: TaskContext,
    ) -> tuple[tuple[int, int], str]:
        from src.vision.train_ui import resolve_tier_slots

        slots, src = resolve_tier_slots(
            shot,
            matcher=getattr(ctx, "matcher", None),
            cfg=ctx.instance_cfg,
        )
        return slots[max(0, min(4, tier - 1))], src

    def _pick_tier_and_train(
        self,
        ctx: TaskContext,
        label: str,
        *,
        building: str | None = None,
    ) -> bool:
        """Seleciona o tier configurado na GUI e clica TREINAR."""
        from src.vision.train_ui import preferred_train_tiers

        shot = ctx.shot(refresh=True)
        if not looks_like_train_panel(shot):
            ctx.log(f"{label}: painel de treino não confirmado — não clico.")
            return False
        action = panel_primary_action(shot)
        if action == "acelerar":
            ctx.log(f"{label}: painel mostra ACELERAR — não treina.")
            return False
        ok_layout, layout_why = validate_train_tier_layout(
            shot,
            matcher=getattr(ctx, "matcher", None),
            cfg=ctx.instance_cfg,
        )
        if not ok_layout:
            ctx.log(
                f"{label}: painel de treino com layout inesperado ({layout_why}) — "
                "abortando sem clicar."
            )
            try:
                ctx.save_debug_frame(shot, "treino_painel_layout")
            except Exception:
                pass
            return False
        ctx.log(f"{label}: painel de treino no layout esperado ({layout_why}).")

        tiers = preferred_train_tiers(ctx.instance_cfg)
        want = tiers.get(building or "", 1) if building else 1
        (tx, ty), src = self._tier_point(shot, want, ctx)
        ctx.log(f"{label}: selecionando T{want} ({src}) em ({tx},{ty})")
        ctx.tap_xy(tx, ty, f"tier T{want}")
        ctx.wait(0.60)
        shot = ctx.shot(refresh=True)
        if panel_primary_action(shot) == "acelerar":
            ctx.log(f"{label}: após T{want} virou ACELERAR — pulando.")
            return False
        if self._click_treinar(ctx, shot, label, tier=want):
            return True

        # Tier bloqueado (IR): tenta T1 como fallback
        shot = ctx.shot(refresh=True)
        if (
            want > 1
            and (
                find_go_button(shot) is not None
                or panel_primary_action(shot) == "ir"
            )
        ):
            (t1x, t1y), src1 = self._tier_point(shot, 1, ctx)
            ctx.log(f"{label}: T{want} bloqueado — tentando T1 ({src1}) em ({t1x},{t1y})")
            ctx.tap_xy(t1x, t1y, "tier T1")
            ctx.wait(0.55)
            shot = ctx.shot(refresh=True)
            if panel_primary_action(shot) == "acelerar":
                return False
            if self._click_treinar(ctx, shot, label, tier=1):
                return True

        ctx.log(f"{label}: TREINAR não disponível após selecionar T{want}.")
        return False

    def _click_treinar(
        self,
        ctx: TaskContext,
        shot: np.ndarray,
        label: str,
        *,
        tier: int | None = None,
    ) -> bool:
        from src.vision.train_ui import TRAIN_CONFIRM_TEMPLATE, _match_template_multiscale

        if not looks_like_train_panel(shot):
            ctx.log(f"{label}: painel de treino não confirmado antes do clique — não clico.")
            return False
        btn = None
        template_score: float | None = None
        matcher = getattr(ctx, "matcher", None)
        if matcher is not None:
            multi = _match_template_multiscale(
                shot,
                matcher,
                TRAIN_CONFIRM_TEMPLATE,
                near=None,
                search_radius=10**9,
                threshold=0.70,
                scales=(0.85, 0.95, 1.00, 1.10, 1.20),
            )
            if multi is not None:
                btn = (multi[0], multi[1])
                template_score = float(multi[2])
                ctx.log(f"{label}: train_confirm tpl ({multi[2]:.2f})")
            if btn is None:
                match = matcher.find(
                    shot,
                    TRAIN_CONFIRM_TEMPLATE,
                    threshold=0.70,
                    allow_small=True,
                )
                if match is not None:
                    btn = match.center
                    template_score = float(match.score)
                    ctx.log(f"{label}: train_confirm ({match.score:.2f})")
        if btn is None:
            btn = resolve_treinar_click(shot, ctx.instance_cfg)
        if btn is None:
            ctx.log(f"{label}: não localizei o botão TREINAR.")
            return False
        ok_btn, why_btn = validate_train_button(
            shot, btn, template_score=template_score
        )
        if not ok_btn:
            ctx.log(
                f"{label}: {why_btn} — não clico no TREINAR (painel inesperado)."
            )
            try:
                ctx.save_debug_frame(shot, "treino_painel_layout")
            except Exception:
                pass
            return False
        ctx.log(f"{label}: botão TREINAR validado ({why_btn}).")
        suffix = f" T{tier}" if tier is not None else ""
        ctx.log(f"{label}: TREINAR{suffix} — clicando em ({btn[0]}, {btn[1]})")
        ctx.tap_xy(btn[0], btn[1], "TREINAR")
        ctx.wait(0.70)
        after = ctx.shot(refresh=True)
        if panel_primary_action(after) == "acelerar":
            return True
        if not looks_like_train_panel(after):
            return True
        ctx.tap_xy(btn[0], btn[1], "TREINAR retry")
        ctx.wait(0.60)
        after = ctx.shot(refresh=True)
        ok = panel_primary_action(after) == "acelerar" or not looks_like_train_panel(after)
        if not ok:
            ctx.log(f"{label}: clique em TREINAR não confirmou (painel ainda aberto).")
        return ok
