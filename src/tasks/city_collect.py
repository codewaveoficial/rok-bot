"""Coleta das bolhas de recurso da cidade (fazenda, madeireira, pedreira, mina).

Comportamento do jogo (medido ao vivo, 1280x720):

- Na cidade, cada prédio de recurso com produção acumulada mostra um cartão
  bege/branco (que pulsa) com o ícone do recurso: milho, tora, pedra ou moeda.
- Tocar em UMA bolha coleta TODAS as bolhas do mesmo recurso de uma vez:
  - 1 toque no milho -> as 3 bolhas de comida sumiram (+1.381 em cada);
  - 1 toque na pedra -> as 2 de pedra sumiram;
  - 1 toque na madeira -> as 2 de madeira sumiram;
  - 1 toque no ouro -> as 2 de ouro sumiram.
- Por isso a tarefa toca UMA bolha por tipo presente, redetecta ao fim da
  passada e só repete (uma vez) para os tipos que ainda estão na tela —
  nunca clica num ponto onde a bolha já desapareceu.

A detecção (``src/vision/city_bubbles.py``) usa templates dos ícones com
máscara e valida o cartão ao redor; funciona no cartão bege e no branco e não
confunde com setas de upgrade, treino ou balões de texto.
"""
from __future__ import annotations

import numpy as np

from src.tasks.base import BaseTask, TaskContext
from src.vision.city_bubbles import RESOURCE_LABELS
from src.vision.screens import find_login_start


class CityCollectTask(BaseTask):
    name = "city_collect"
    title = "Coletar recursos da cidade"
    templates = []  # ícones das bolhas são embutidos (assets/pt/city_bubble_*.png)
    use_layout_fallback = False

    # 4 tipos de recurso por passada; no máximo 2 passadas (4 + 2 toques) para
    # não insistir num toque que o emulador não está registrando.
    MAX_TAPS = 6
    MAX_PASSES = 2

    def _is_login(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        lang = str(ctx.config.get("game_language", "pt"))
        return find_login_start(screenshot, game_language=lang) is not None

    def can_run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        if ctx.is_loading_screen(screenshot) or ctx._looks_like_modal(screenshot):
            return False
        # Tela de login não é cidade (o cenário tem cores que parecem bolhas).
        if self._is_login(screenshot, ctx):
            return False
        return True

    def run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        ctx.last_screenshot = screenshot
        if self._is_login(screenshot, ctx):
            ctx.log("Coleta cidade: tela de login — não toco nas bolhas.")
            return False

        shot = ctx.shot(refresh=True)
        if not ctx.is_in_city(shot):
            # Só tenta voltar à cidade se realmente não estiver nela. Se já
            # estiver, evita o prepare_city_view (que faz varredura de prédios).
            if not ctx.prepare_city_view(zoom=False):
                ctx.log("Coleta cidade: cidade não disponível.")
                return False
            shot = ctx.shot(refresh=True)

        # Confirma HUD REAL de cidade: martelo (construir) ou globo (mapa).
        # Sem isso (login, loading, painel) não toca em nada.
        if not (ctx._has_builder_hammer(shot) or ctx._has_map_city_toggle(shot)):
            ctx.log(
                "Coleta cidade: HUD da cidade não confirmada — não toco nas bolhas."
            )
            return False

        before = ctx.find_city_bubbles(shot)
        if not before:
            ctx.log("Coleta cidade: nenhuma bolha de recurso visível.")
            return False

        counts: dict[str, int] = {}
        for b in before:
            counts[b.label] = counts.get(b.label, 0) + 1
        summary = ", ".join(f"{label} x{n}" for label, n in counts.items())
        before_n = len(before)
        ctx.log(f"Coleta cidade: {before_n} bolha(s) de recurso ({summary}).")

        collected: list[str] = []  # recursos (food/wood/stone/gold)
        failed: list[str] = []
        taps = 0
        current = before

        for pass_no in range(1, self.MAX_PASSES + 1):
            if not current or taps >= self.MAX_TAPS or ctx.aborted():
                break
            # Um alvo por tipo de recurso presente: o jogo coleta TODAS as
            # bolhas daquele tipo com um único toque.
            targets = []
            seen: set[str] = set()
            for b in current:
                if b.resource in seen:
                    continue
                seen.add(b.resource)
                targets.append(b)

            for target in targets:
                if ctx.aborted() or taps >= self.MAX_TAPS:
                    break
                same = sum(1 for b in current if b.resource == target.resource)
                label = target.label
                ctx.log(
                    f"Coleta cidade: tocando {label} em ({target.x},{target.y}) — "
                    f"um toque coleta as {same} bolha(s) de {label}."
                )
                tap_label = (
                    f"bolha {label}"
                    if pass_no == 1
                    else f"bolha {label} retry"
                )
                ctx.tap_xy(target.x, target.y, tap_label)
                taps += 1
                ctx.wait(0.9)

                # Coletar não abre painel (só a animação de +recurso). Se algo
                # bloquear a tela, fecha antes de continuar/abortar.
                if ctx.has_blocking_overlay():
                    ctx.clear_ui(rounds=3)
                    if not ctx.is_in_city():
                        ctx.go_city()
                    break

            # Redetecta ao fim da passada. As bolhas que sumiram confirmam a
            # coleta; as que ficaram só são repetidas na próxima passada.
            after = ctx.find_city_bubbles(ctx.shot(refresh=True))
            after_resources = {b.resource for b in after}
            for target in targets:
                if target.resource not in after_resources:
                    if target.resource not in collected:
                        collected.append(target.resource)
            current = after
            if not current:
                break
            if pass_no < self.MAX_PASSES and not ctx.aborted():
                remaining = ", ".join(
                    f"{RESOURCE_LABELS.get(r, r)} x"
                    f"{sum(1 for b in current if b.resource == r)}"
                    for r in {b.resource for b in current}
                )
                ctx.log(
                    f"Coleta cidade: ainda restam {len(current)} bolha(s) "
                    f"({remaining}) — tentando de novo."
                )

        for b in current:
            if b.resource not in collected and b.resource not in failed:
                failed.append(b.resource)

        collected_labels = [RESOURCE_LABELS.get(r, r) for r in collected]
        failed_labels = [RESOURCE_LABELS.get(r, r) for r in failed]

        if collected or len(current) < before_n:
            extra = (
                f"; não confirmou: {', '.join(failed_labels)}"
                if failed_labels
                else ""
            )
            ctx.log(
                f"Coleta cidade: coleta confirmada — {before_n} → {len(current)} "
                f"bolha(s) ({', '.join(collected_labels) or 'sem tipo'}).{extra}"
            )
            return True

        ctx.log(
            "Coleta cidade: nenhuma bolha sumiu — não confirmei a coleta."
        )
        return False
