"""Coleta no mapa — fluxo reescrito do zero.

Por fila ativa na GUI:
  1. Cidade → clicar mapa (se necessário)
  2. Mapa → clicar lupa
  3. Selecionar tipo de recurso
  4. Clicar − até nível 1
  5. Clicar + até o nível configurado na GUI
  6. BUSCAR → coletar → marcha (próximos passos do fluxo)
"""
from __future__ import annotations

from dataclasses import dataclass, field
import time

import numpy as np

from src.tasks.base import BaseTask, TaskContext
from src.vision.gather_ui import (
    ADVISOR_CONTINUE,
    levels_to_try,
    GATHER_BUTTON,
    GATHER_RESOURCE_LABELS,
    GATHER_RESOURCES,
    MARCH_BUTTON,
    NEW_TROOP_SLOT,
    NOVAS_TROPAS_CLOSE,
    SEARCH_BUSCAR,
    SEARCH_LEVEL_MINUS,
    SEARCH_LEVEL_PLUS,
    SEARCH_NODE_CLICK,
    SEARCH_RESOURCE_ICONS,
    SEARCH_RESOURCE_TEMPLATES,
    classify_troops_panel,
    enabled_gather_queues,
    find_march_button_color,
    find_march_queue_toggle,
    find_novas_tropas_button,
    find_novas_tropas_close,
    find_reunir_button_debug,
    find_search_buscar,
    find_search_level_controls,
    is_novas_tropas_panel,
    troops_panel_open,
    has_selectable_troops,
    is_advisor_tutorial,
    no_troops_to_send,
    resource_icon_colorfulness,
    resource_icon_locked,
    troop_panel_visible,
    is_search_panel_really_open,
    level_controls_from_buscar,
    march_button_present,
    march_panel_confirmed,
    march_panel_open,
    looks_like_search_panel,
    march_button_is_ready,
)

# Centro da lupa no mapa em 1280x720 — fallback quando o template e a cor
# falham logo depois de abrir o mapa. Medido ao vivo: (60, 541). O fallback
# antigo (0.045, 0.72) = (57, 518) errava o botão por ~23 px e a 1ª fila
# falhava ("painel de busca não abriu após 2 tentativas") na transição do mapa.
LUPA_LAYOUT = (0.046875, 0.7514)


@dataclass
class ActiveGathersInfo:
    """O que a lista "Tropas" mostrou sobre as coletas em andamento.

    ``active``: True = há coleta e TODAS as linhas foram identificadas por
    recurso; False = nenhuma coleta; None = incerto (não dá para afirmar o que
    está ativo). ``by_resource`` conta marchas ativas por recurso, incluindo
    as "a caminho de coletar".
    """

    active: bool | None
    by_resource: dict[str, int] = field(default_factory=dict)
    total: int = 0
    unknown: int = 0
    bars: int = 0
    path_rows: int = 0
    text: str = ""


class GatherTask(BaseTask):
    name = "gather"
    title = "Coleta no mapa"
    templates = []
    use_layout_fallback = False

    # Cliques de − para garantir o nível mínimo (o jogo vai até o nível 12)
    _MINUS_SAFETY = 12
    # Passos do tutorial "Conselheiro" que podem cobrir o card do nó.
    _ADVISOR_MAX_TAPS = 8

    def can_run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        if ctx.is_loading_screen(screenshot):
            return False
        queues = enabled_gather_queues(ctx.instance_cfg) or enabled_gather_queues(
            ctx.config
        )
        return bool(queues)

    def run(self, screenshot: np.ndarray, ctx: TaskContext) -> bool:
        ctx.last_screenshot = screenshot
        # Motivo de ter pulado o envio (o worker usa "active_gathers" para
        # hibernar de novo e checar depois, em vez de reenviar as filas).
        self.skipped_reason: str | None = None
        self._no_troops_hit = False
        self._blocked_resources: list[str] = []
        self._clean_skips = 0
        self._hard_failures = 0
        queues = enabled_gather_queues(ctx.instance_cfg)
        if not queues:
            queues = enabled_gather_queues(ctx.config)
        if not queues:
            ctx.log("Coleta: nenhuma fila ativa na GUI.")
            return False

        # PRIMEIRO garante o mapa (HUD real de lupa/castelo). O widget de
        # marchas do topo-direita também aparece na cidade e em outras telas
        # (no login, o céu azul/ícone de diagnóstico de rede era confundido
        # com ele) — sem estar no mapa, tocar ali clicava no lugar errado.
        if not self._ensure_on_map(ctx):
            ctx.log("Coleta: não consegui abrir o mapa.")
            return False

        # Identifica o que já está coletando, POR RECURSO. Assim uma coleta
        # ativa não bloqueia as outras filas: o bot envia só as que faltam,
        # até as vagas de marcha da conta. Só quando TODAS as filas marcadas
        # já estão ativas é que ele aguarda o retorno.
        info = self._inspect_active_gathers(ctx)
        if info.active is None:
            self.skipped_reason = "uncertain"
            ctx.log(
                "Coleta: não confirmei a lista de marchas — não envio novas filas "
                "neste ciclo."
            )
            return False
        queues_to_send: list[tuple[int, dict]] = [
            (idx, queue) for idx, queue in enumerate(queues, start=1)
        ]
        if info.active:
            active_counts = dict(info.by_resource)
            used: dict[str, int] = {}
            remaining: list[tuple[int, dict]] = []
            already: list[tuple[int, dict]] = []
            for idx, queue in enumerate(queues, start=1):
                resource = str(queue.get("resource", "food")).lower()
                if resource not in GATHER_RESOURCES:
                    resource = "food"
                if used.get(resource, 0) < active_counts.get(resource, 0):
                    used[resource] = used.get(resource, 0) + 1
                    already.append((idx, queue))
                else:
                    remaining.append((idx, queue))
            if not remaining:
                self.skipped_reason = "active_gathers"
                ctx.log(
                    f"Coleta: todas as {len(queues)} fila(s) marcada(s) já estão "
                    "coletando — aguardando o retorno antes de enviar novas filas."
                )
                return False
            ctx.log(
                f"Coleta: {len(already)} de {len(queues)} fila(s) já ativa(s) — "
                f"enviando só as {len(remaining)} restante(s)."
            )
            queues_to_send = remaining

        sent = 0
        tried = 0
        for pos, (idx, queue) in enumerate(queues_to_send, start=1):
            if ctx.aborted():
                break
            tried += 1
            resource = str(queue.get("resource", "food")).lower()
            if resource not in GATHER_RESOURCES:
                resource = "food"
            target = max(1, min(12, int(queue.get("level", 1))))
            label = GATHER_RESOURCE_LABELS.get(resource, resource)
            ctx.log(f"Fila {idx}/{len(queues)}: {label} nível {target}")

            if pos > 1:
                # Depois de enviar uma marcha o jogo pode animar, fechar o
                # modal devagar ou abrir popup. Garante a HUD REAL do mapa
                # antes da próxima fila; se não aparecer, espera e tenta mais
                # uma vez (29/12 20:44: a 2ª fila abortou com o mapa sem HUD).
                ctx.wait(1.0)
                if ctx.has_blocking_overlay(ctx.shot(refresh=True)):
                    ctx.clear_ui(rounds=2)
                if not self._ensure_on_map(ctx):
                    ctx.wait(1.2)
                    if ctx.has_blocking_overlay(ctx.shot(refresh=True)):
                        ctx.clear_ui(rounds=2)
                    if not self._ensure_on_map(ctx):
                        ctx.log(
                            f"Fila {idx}: não consegui garantir o mapa — "
                            "cancelando as filas restantes."
                        )
                        try:
                            self._save_reunir_debug(
                                ctx, None, note="mapa_perdido_entre_filas"
                            )
                        except Exception:
                            pass
                        self._hard_failures += 1
                        break

            # Se não achar campo no nível pedido, tenta os níveis abaixo até o 1.
            cancel_rest = False
            for level in levels_to_try(target):
                if ctx.aborted():
                    break
                if not self._open_search(ctx):
                    if getattr(self, "_open_search_hud_blocked", False):
                        # Pode ser o mapa ainda redesenhando depois da marcha
                        # anterior (HUD ausente). Recupera a vista e tenta a
                        # lupa uma vez antes de desistir da fila.
                        ctx.log(
                            f"Fila {idx}: HUD do mapa ainda ausente — recuperando "
                            "a vista e tentando a lupa de novo."
                        )
                        ctx.wait(0.8)
                        if self._ensure_on_map(ctx) and self._open_search(ctx):
                            ctx.log(f"Fila {idx}: lupa aberta após recuperar o mapa.")
                        else:
                            ctx.log(f"Fila {idx}: falha ao abrir a lupa.")
                            try:
                                self._save_reunir_debug(
                                    ctx, None, note="search_nao_abriu"
                                )
                            except Exception:
                                pass
                            self._hard_failures += 1
                            break
                    else:
                        ctx.log(f"Fila {idx}: falha ao abrir a lupa.")
                        self._hard_failures += 1
                        break
                if not self._select_resource(ctx, resource):
                    if getattr(self, "_last_resource_blocked", None):
                        ctx.log(
                            f"Fila {idx}: {label} ainda não está liberado para coleta "
                            "nesta conta (ícone cinza/bloqueado) — pulando a fila."
                        )
                        self._save_reunir_debug(
                            ctx, None, note=f"recurso_bloqueado_{resource}"
                        )
                        self._close_search_panel(ctx)
                        self._blocked_resources.append(label)
                        self._clean_skips += 1
                    else:
                        ctx.log(f"Fila {idx}: não selecionei o recurso {label}.")
                        self._hard_failures += 1
                    break
                if not self._set_level_from_one(ctx, level):
                    ctx.log(f"Fila {idx}: falha ao ajustar nível para {level}.")
                    self._hard_failures += 1
                    break
                result = self._search_and_march(
                    ctx, queue_no=idx, label=label, level=level
                )
                if result == "sent":
                    sent += 1
                    break
                if result == "no_troops":
                    ctx.log(
                        f"Fila {idx}: sem tropas/marchas livres — cancelando filas restantes."
                    )
                    self._cancel_march_ui(ctx)
                    self._no_troops_hit = True
                    self._clean_skips += 1
                    cancel_rest = True
                    break
                if result == "not_found" and level > 1:
                    ctx.log(
                        f"Fila {idx}: nenhum campo de {label} nv.{level} — "
                        f"tentando nv.{level - 1}."
                    )
                    continue
                if result == "fail":
                    # Painel pode ter ficado aberto: fecha sem clicar no topo.
                    self._cancel_march_ui(ctx)
                    self._hard_failures += 1
                break
            if cancel_rest:
                break
            ctx.wait(0.5)

        if sent == 0:
            if tried > 0 and not ctx.aborted():
                # O painel de marcha pode não fechar a tempo em emulador lento
                # (ao vivo: Madeira e Pedra saíram, mas o bot não confirmou).
                # Antes de concluir "nenhuma marcha", confere a lista de Tropas:
                # se há mais coletas ativas do que no início, o envio saiu.
                ctx.wait(0.8)
                if self._ensure_on_map(ctx):
                    check = self._inspect_active_gathers(ctx)
                    before_total = sum(info.by_resource.values())
                    after_total = sum(check.by_resource.values())
                    if check.active is True and after_total > before_total:
                        ctx.log(
                            "Coleta: o painel de marcha não fechou a tempo, mas a "
                            f"lista de Tropas mostra {after_total} coleta(s) "
                            "ativa(s) — "
                            f"{self._format_resource_counts(check.by_resource)}."
                        )
                        if info.active:
                            ctx.log(
                                f"Coleta: {len(queues_to_send)} fila(s) restante(s) "
                                "enviada(s) (confirmadas na lista)."
                            )
                        else:
                            ctx.log(
                                f"Coleta: {len(queues)} fila(s) enviada(s) "
                                "(confirmadas na lista)."
                            )
                        self._return_to_city(ctx)
                        return True
            if self._clean_skips and not self._hard_failures:
                # Todas as filas tentadas foram puladas por motivo conhecido
                # (recurso bloqueado ou sem tropas). Não é falha de ciclo:
                # o worker pode seguir sem repetir a coleta à toa.
                self.skipped_reason = (
                    "no_troops" if self._no_troops_hit else "resource_blocked"
                )
                if self._no_troops_hit:
                    ctx.log("Coleta: sem tropas disponíveis para novas marchas.")
                elif self._blocked_resources:
                    ctx.log(
                        "Coleta: nenhum recurso liberado entre as filas restantes "
                        f"({', '.join(self._blocked_resources)})."
                    )
            ctx.log("Coleta: nenhuma marcha enviada.")
            self._return_to_city(ctx)
            return False
        if info.active:
            ctx.log(
                f"Coleta: {sent}/{len(queues_to_send)} fila(s) restante(s) enviada(s)."
            )
        else:
            ctx.log(f"Coleta: {sent}/{len(queues)} fila(s) enviada(s).")
        self._return_to_city(ctx)
        return True

    # ------------------------------------------------- marchas já em coleta
    def _active_gathers(self, ctx: TaskContext) -> bool | None:
        """Compat: True/False/None a partir de ``_inspect_active_gathers``."""
        return self._inspect_active_gathers(ctx).active

    @staticmethod
    def _save_gather_list_debug(panel: np.ndarray) -> None:
        """Salva o painel "Tropas" para diagnosticar recurso não reconhecido."""
        try:
            import cv2

            from src.paths import LOGS

            LOGS.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(
                str(LOGS / "gather_list_debug.png"),
                cv2.cvtColor(panel, cv2.COLOR_RGB2BGR),
            )
        except Exception:
            pass

    @staticmethod
    def _save_troops_panel_debug(frame: np.ndarray) -> None:
        """Salva o frame quando o painel de Tropas não é confirmado."""
        try:
            import cv2

            from src.paths import LOGS

            LOGS.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(
                str(LOGS / "troops_panel_debug.png"),
                cv2.cvtColor(frame, cv2.COLOR_RGB2BGR),
            )
        except Exception:
            pass

    @staticmethod
    def _troops_panel_visible(ctx: TaskContext, frame: np.ndarray) -> bool:
        """Painel de Tropas visível — mesmo se o detector de cabeçalho falhar.

        Ao abrir, o painel cobre o HUD do mapa e o widget de marchas (canto
        superior direito) some atrás dele. Se o HUD do mapa não aparece e o
        widget sumiu, é o painel (ou outro overlay), não um mapa limpo. Foi o
        que faltou ao vivo: o cabeçalho não passou no detector, o bot desistiu
        e deixou o painel aberto; as tarefas de cidade então viram "vista
        unknown" e não rodaram.
        """
        if troops_panel_open(frame):
            return True
        if find_march_queue_toggle(frame) is not None:
            return False
        map_hud = getattr(ctx, "_map_hud", None)
        if callable(map_hud):
            return not map_hud(frame)
        return False

    @staticmethod
    def _format_resource_counts(counts: dict[str, int]) -> str:
        if not counts:
            return "nenhum recurso identificado"
        order = {resource: i for i, resource in enumerate(GATHER_RESOURCES)}
        items = sorted(counts.items(), key=lambda kv: order.get(kv[0], 99))
        return ", ".join(
            f"{GATHER_RESOURCE_LABELS.get(resource, resource)} {count}"
            for resource, count in items
        )

    def _inspect_active_gathers(self, ctx: TaskContext) -> ActiveGathersInfo:
        """Lê a lista "Tropas" e diz o que já está coletando, por recurso.

        Abre o widget de marchas (mapa), lê o texto (OCR) e classifica cada
        linha: as barras verdes dão as linhas "Coleta" e a miniatura de cada
        linha dá o recurso; as linhas "A caminho de coletar" trazem o recurso
        no texto do alvo ("Nv. 2 Terra de Cultivo").

        Retorna ``ActiveGathersInfo`` com ``active`` True (coleta ativa e todas
        as linhas identificadas), False (nenhuma coleta) ou None (incerto —
        não dá para afirmar o que está ativo; o chamador não envia filas).
        """
        try:
            from src.vision.locator import Roi
            from src.vision.ocr_buttons import ocr_available, read_text
        except Exception:
            return ActiveGathersInfo(active=False)
        shot = ctx.shot(refresh=True)
        map_hud = getattr(ctx, "_map_hud", None)
        # Usa o sinal ESTRITO de HUD do mapa (não is_on_map, que também nega
        # quando algum detector de overlay dá falso positivo no mapa).
        if callable(map_hud) and not map_hud(shot):
            # Defesa extra: nunca tocar no widget de marchas fora do mapa.
            ctx.log(
                "Coleta: fora do mapa — não toco no widget de marchas "
                "(não confirmei se há coleta ativa)."
            )
            return ActiveGathersInfo(active=None)
        toggle = find_march_queue_toggle(shot)
        if toggle is None:
            return ActiveGathersInfo(active=False)
        ctx.log(
            f"Coleta: marchas ativas detectadas (widget em {toggle}) — "
            "conferindo a lista."
        )
        # Botão detectado por cor numa ROI fixa (canto superior direito): é o
        # expandir da lista de marchas, não os ícones de eventos/gemas. Sem
        # ignore_hud_guard o tap era bloqueado pela guarda da área direita.
        ctx.tap_xy(
            toggle[0], toggle[1], "lista de marchas", ignore_hud_guard=True
        )
        ctx.wait(1.0)
        panel = ctx.shot(refresh=True)
        opened = troops_panel_open(panel)
        if not opened and self._troops_panel_visible(ctx, panel):
            opened = True
            ctx.log(
                "Coleta: painel de marchas aberto (widget de marchas sumiu) — "
                "lendo a lista."
            )
        if not opened:
            ctx.wait(0.5)
            panel = ctx.shot(refresh=True)
            opened = troops_panel_open(panel)
            if not opened and self._troops_panel_visible(ctx, panel):
                opened = True
                ctx.log(
                    "Coleta: painel de marchas aberto (widget de marchas sumiu) — "
                    "lendo a lista."
                )
        if not opened and find_march_queue_toggle(panel) is not None:
            # Às vezes o 1º toque não registra logo depois de abrir o mapa
            # (emulador recém-aberto/lento): tenta o mesmo botão mais uma vez.
            # Só reclicla se o widget AINDA estiver visível: com o painel aberto
            # (widget sumiu), tocar em (1179,147) podia acertar um ícone de
            # evento e não adiantava nada.
            ctx.log("Coleta: painel de marchas não abriu — tocando de novo.")
            ctx.tap_xy(
                toggle[0],
                toggle[1],
                "lista de marchas (retry)",
                ignore_hud_guard=True,
            )
            ctx.wait(1.0)
            panel = ctx.shot(refresh=True)
            opened = troops_panel_open(panel)
            if not opened and self._troops_panel_visible(ctx, panel):
                opened = True
                ctx.log(
                    "Coleta: painel de marchas aberto (widget de marchas sumiu) — "
                    "lendo a lista."
                )
        if not opened:
            self._save_troops_panel_debug(panel)
            ctx.log("Coleta: painel de marchas não abriu — não confirmei a coleta ativa.")
            return ActiveGathersInfo(active=None)
        text = read_text(
            panel, roi=Roi(0.10, 0.17, 0.92, 0.94), psm=6, max_width=1100
        )
        classified = classify_troops_panel(panel, text)
        # Fecha o painel com o back do Android (não clica na área de eventos).
        try:
            ctx.device.back()
        except Exception:
            pass
        ctx.wait(0.6)
        if self._troops_panel_visible(ctx, ctx.shot(refresh=True)):
            ctx.wait(0.5)
            try:
                ctx.device.back()
            except Exception:
                pass
            ctx.wait(0.5)
        if self._troops_panel_visible(ctx, ctx.shot(refresh=True)):
            # Último recurso: X do painel (fora da barra de eventos/gemas).
            try:
                from src.vision.close_button import find_close_button

                hit = find_close_button(ctx.shot(refresh=True))
                if hit is not None:
                    ctx.tap_xy(hit.x, hit.y, "X painel de marchas", ignore_hud_guard=True)
                    ctx.wait(0.5)
            except Exception:
                pass
        if self._troops_panel_visible(ctx, ctx.shot(refresh=True)):
            self._save_troops_panel_debug(ctx.shot(refresh=True))
            ctx.log(
                "Coleta: painel de marchas continuou aberto após o back/X — "
                "vou tentar fechar na próxima tarefa."
            )

        result = ActiveGathersInfo(
            active=None,
            by_resource=dict(classified.get("by_resource") or {}),
            total=int(classified.get("total") or 0),
            unknown=int(classified.get("unknown") or 0),
            bars=int(classified.get("bars") or 0),
            path_rows=int(classified.get("path_rows") or 0),
            text=text,
        )
        recognized = any(
            key in text for key in ("unidade", "tropa", "colet", "guia")
        )
        if not recognized:
            self._save_gather_list_debug(panel)
            if not ocr_available():
                ctx.log(
                    "Coleta: OCR indisponível — não consigo ler a lista de "
                    "marchas; não envio filas neste ciclo."
                )
            else:
                ctx.log(
                    "Coleta: não reconheci o texto da lista de marchas — não envio "
                    "filas neste ciclo."
                )
            return result
        if result.unknown > 0:
            self._save_gather_list_debug(panel)
            ctx.log(
                f"Coleta: lista de marchas: {result.total} coleta(s) ativa(s), mas "
                f"{result.unknown} linha(s) sem recurso reconhecido — não envio "
                "filas neste ciclo."
            )
            bad = [
                row
                for row in classified.get("bar_rows", [])
                if row.get("resource") is None
            ]
            if bad:
                ctx.log(
                    "Coleta: miniatura não reconhecida em "
                    + ", ".join(
                        f"y={row['y']} (melhor score {row['score']})" for row in bad
                    )
                    + "."
                )
            if result.by_resource:
                ctx.log(
                    "Coleta: recursos identificados até agora: "
                    f"{self._format_resource_counts(result.by_resource)}."
                )
            ctx.log("Coleta: frame salvo em logs/gather_list_debug.png.")
            return result
        if result.total == 0:
            ctx.log("Coleta: lista de marchas: nenhuma coleta ativa.")
            result.active = False
            return result
        result.active = True
        ctx.log(
            f"Coleta: lista de marchas: {result.total} coleta(s) ativa(s) "
            f"({result.bars} coletando, {result.path_rows} a caminho) — "
            f"{self._format_resource_counts(result.by_resource)}."
        )
        return result

    # ------------------------------------------------------------------ mapa
    def _map_hud_ready(self, ctx: TaskContext, *, timeout_s: float = 0.0) -> bool:
        """HUD REAL do mapa (lupa/castelo) — espera até ``timeout_s``.

        Sem ``_map_hud`` no contexto (testes/stubs), cai em ``is_on_map``.
        """
        map_hud = getattr(ctx, "_map_hud", None)
        if not callable(map_hud):
            try:
                return bool(ctx.is_on_map())
            except Exception:
                return False
        timeout = max(0.0, float(timeout_s))
        attempts = 1 if timeout <= 0 else max(1, int(timeout / 0.40) + 1)
        deadline = time.monotonic() + timeout
        for attempt in range(attempts):
            shot = ctx.shot(refresh=True)
            try:
                if map_hud(shot):
                    return True
            except Exception:
                return False
            if attempt + 1 >= attempts or time.monotonic() >= deadline:
                return False
            ctx.wait(0.40)
        return False

    def _ensure_on_map(self, ctx: TaskContext) -> bool:
        """Garante o mapa com HUD REAL (lupa/castelo), não só o hint.

        Depois de uma marcha, o modal fecha e o mapa pode demorar a redesenhar:
        às 20:44 (29/12) ``is_on_map`` dizia mapa (hint) mas a HUD não aparecia,
        o bot recusava a lupa e abortava a 2ª fila. Agora espera a HUD, tenta
        limpar overlay e só então (re)abre o mapa; se falhar, salva o frame.
        """
        shot = ctx.shot(refresh=True)
        map_hud = getattr(ctx, "_map_hud", None)
        if callable(map_hud):
            try:
                hud = bool(map_hud(shot))
            except Exception:
                hud = False
            if hud:
                ctx.log("Coleta: já está no mapa (HUD confirmada).")
                return True
            if ctx.is_on_map(shot):
                ctx.log("Coleta: no mapa, mas a HUD ainda não apareceu — aguardando...")
                if self._map_hud_ready(ctx, timeout_s=3.0):
                    ctx.log("Coleta: HUD do mapa confirmada.")
                    return True
                shot = ctx.shot(refresh=True)
                try:
                    if ctx.has_blocking_overlay(shot):
                        ctx.clear_ui(rounds=1)
                        ctx.wait(0.6)
                        if self._map_hud_ready(ctx, timeout_s=2.0):
                            ctx.log("Coleta: HUD do mapa confirmada após limpar overlay.")
                            return True
                except Exception:
                    pass
        elif ctx.is_on_map(shot):
            ctx.log("Coleta: já está no mapa.")
            return True
        if ctx.is_in_city(shot):
            ctx.log("Coleta: na cidade — abrindo o mapa.")
        else:
            ctx.log("Coleta: vista indefinida — tentando abrir o mapa.")
        opened = bool(ctx.go_map())
        if not opened:
            try:
                self._save_reunir_debug(ctx, None, note="mapa_nao_confirmado")
            except Exception:
                pass
        return opened

    # ------------------------------------------------------------------ lupa
    def _open_search(self, ctx: TaskContext) -> bool:
        """Abre o painel de busca (lupa); reclica uma vez se não abrir.

        Retorna False quando o painel não abre. Antes retornava True mesmo sem
        painel, e a fila seguinte (2ª/3ª) clicava às cegas no mapa (nível, BUSCAR,
        REUNIR em coordenadas de layout) e acabava voltando para a cidade.

        A detecção por cor de BUSCAR dá falso positivo no mapa — não usar para pular.
        """
        self._open_search_hud_blocked = False
        # 3 tentativas: em boot a frio o emulador pode ficar lentíssimo e
        # engolir os primeiros toques; uma tentativa extra costuma salvar a fila.
        first_shot = ctx.shot(refresh=True)
        if self._buscar_template_hit(ctx, first_shot) is not None:
            # Painel já aberto (pode cobrir a HUD do mapa) — nada a clicar.
            ctx.log("Coleta: painel de busca já aberto (template BUSCAR).")
            return True
        map_hud = getattr(ctx, "_map_hud", None)
        if callable(map_hud) and not map_hud(first_shot):
            # Pode ser o mapa ainda redesenhando (ex.: logo após a marcha
            # anterior). Espera a HUD aparecer antes de recusar a lupa.
            if not self._map_hud_ready(ctx, timeout_s=2.0):
                # Trava: o layout da lupa (60,541) na CIDADE cai sobre o botão
                # do martelo e abre o menu Construir. Sem HUD real de mapa,
                # não clica.
                self._open_search_hud_blocked = True
                ctx.log("Coleta: mapa não confirmado — não clico na lupa.")
                return False
            first_shot = ctx.shot(refresh=True)
        for attempt in range(3):
            shot = first_shot if attempt == 0 else ctx.shot(refresh=True)

            if self._buscar_template_hit(ctx, shot) is not None:
                if attempt == 0:
                    ctx.log("Coleta: painel de busca já aberto (template BUSCAR).")
                return True

            lupa = self._find_lupa_point(ctx, shot)
            if lupa is None:
                # Mapa recém-aberto (ex.: boot a frio): a HUD/lupa pode demorar
                # bastante. Espera antes de cair no layout.
                for _ in range(12):
                    ctx.wait(0.5)
                    shot = ctx.shot(refresh=True)
                    lupa = self._find_lupa_point(ctx, shot)
                    if lupa is not None:
                        break
            if lupa is not None:
                if attempt == 0:
                    ctx.log(f"Coleta: clicando lupa em ({lupa[0]},{lupa[1]}).")
                ctx.tap_xy(
                    lupa[0], lupa[1], "lupa" if attempt == 0 else "lupa (retry)"
                )
            else:
                w, h = ctx.size(shot)
                lx, ly = int(w * LUPA_LAYOUT[0]), int(h * LUPA_LAYOUT[1])
                if attempt == 0:
                    ctx.log(f"Coleta: lupa [layout] em ({lx},{ly}).")
                ctx.tap_xy(
                    lx,
                    ly,
                    "lupa [layout]" if attempt == 0 else "lupa (retry) [layout]",
                )
            ctx.wait(1.05)

            for _ in range(7):
                shot = ctx.shot(refresh=True)
                if self._buscar_template_hit(ctx, shot) is not None:
                    ctx.log("Coleta: painel de busca aberto (template BUSCAR).")
                    return True
                # Depois de clicar a lupa, aceita visão forte (barra+slider / buscar cor)
                if looks_like_search_panel(shot) and self._resource_bar_visible(ctx, shot):
                    ctx.log("Coleta: painel de busca aberto (visão).")
                    return True
                # Botão − do nível visível = painel aberto mesmo sem a barra de recursos
                if (
                    self._find_level_template(
                        ctx, shot, "search_minus", prefer_left=True
                    )
                    is not None
                ):
                    ctx.log("Coleta: painel de busca aberto (−/+).")
                    return True
                ctx.wait(0.30)

            if attempt < 2:
                ctx.log("Coleta: painel de busca não confirmou — tentando a lupa de novo.")

        ctx.log("Coleta: painel de busca não abriu após 3 tentativas.")
        self._save_reunir_debug(ctx, None, note="search_nao_abriu")
        return False

    def _buscar_template_hit(
        self, ctx: TaskContext, shot: np.ndarray
    ) -> tuple[int, int] | None:
        matcher = getattr(ctx, "matcher", None)
        if matcher is None or not matcher.has_template("search_buscar"):
            return None
        from src.vision.locator import Roi

        # Painel pode estar em qualquer posição horizontal (segue o recurso
        # selecionado). O template é específico: >=0,99 no painel real e
        # <=0,56 em cards/mapa, então a busca ampla é segura.
        match = ctx.find_ui(
            shot, ["search_buscar"], roi=Roi(0.06, 0.45, 0.94, 0.92)
        )
        if match is not None and float(match.score) >= 0.78:
            return (int(match.center[0]), int(match.center[1]))
        m2 = matcher.find(
            shot,
            "search_buscar",
            threshold=0.78,
            allow_small=True,
        )
        if m2 is not None:
            return m2.center
        return None

    def _find_lupa_point(
        self, ctx: TaskContext, shot: np.ndarray
    ) -> tuple[int, int] | None:
        lupa = ctx._find_search_lupa(shot)
        if lupa is not None:
            return lupa
        matcher = getattr(ctx, "matcher", None)
        if matcher is None or not matcher.has_template("search_lupa"):
            return None
        from src.vision.locator import Roi

        match = ctx.find_ui(shot, ["search_lupa"], roi=Roi(0.0, 0.68, 0.22, 0.92))
        if match is not None and float(match.score) >= 0.68:
            return (int(match.center[0]), int(match.center[1]))
        # NÃO usar match "near" com limiar folgado aqui: medido na cidade, o
        # botão do martelo (mesmo formato redondo/azul) dá 0.71–0.76 para
        # search_lupa e era confundido com a lupa, abrindo o menu Construir.
        # Sem template confiável, fica o fallback de layout (60,541), que é o
        # botão correto quando o mapa está aberto (confirmado por _map_hud).
        return None

    def _resource_bar_visible(self, ctx: TaskContext, shot: np.ndarray) -> bool:
        from src.vision.locator import Roi

        bar = Roi(0.06, 0.74, 0.94, 0.99)
        for names in SEARCH_RESOURCE_TEMPLATES.values():
            if ctx.find_ui(shot, list(names), roi=bar) is not None:
                return True
        return False

    # -------------------------------------------------------------- recurso
    # O template do ícone inclui o rótulo abaixo; o desenho do ícone fica
    # ~20 px acima do centro do hit (medido nos frames de 29/12).
    _RESOURCE_ICON_Y_OFFSET = 20

    def _find_resource_icon(
        self, ctx: TaskContext, shot: np.ndarray, resource: str
    ) -> tuple[int, int] | None:
        """Centro do ícone do recurso na barra do Search (template) ou None."""
        names = list(SEARCH_RESOURCE_TEMPLATES.get(resource, ()))
        if not names:
            return None
        from src.vision.locator import Roi

        h, w = shot.shape[:2]
        hit = ctx.find_ui(shot, names, roi=Roi(0.06, 0.74, 0.94, 0.99))
        if hit is None:
            matcher = getattr(ctx, "matcher", None)
            if matcher is not None:
                best = None
                for name in names:
                    try:
                        m = matcher.find(shot, name, threshold=0.60)
                    except Exception:
                        continue
                    if m is None:
                        continue
                    cx, cy = int(m.center[0]), int(m.center[1])
                    if not (
                        0.06 * w <= cx <= 0.94 * w
                        and 0.72 * h <= cy <= 0.99 * h
                    ):
                        continue
                    if best is None or float(m.score) > float(best.score):
                        best = m
                hit = best
        if hit is None:
            return None
        return int(hit.center[0]), int(hit.center[1])

    def _confirm_resource_tab(
        self, ctx: TaskContext, resource: str, icon_x: int
    ) -> bool:
        """Confere que o painel de busca foi para o recurso tocado.

        O painel inteiro (nível/BUSCAR) acompanha o ícone selecionado: Comida
        ~0,35w, Madeira ~0,50w, Pedra ~0,65w, Ouro ~0,80w. Se o toque não
        trocou a aba (ex.: ícone ainda bloqueado), o BUSCAR continua na
        posição do recurso anterior. Sem ``search_buscar`` no matcher não há
        como confirmar; mantém o fluxo antigo.
        """
        matcher = getattr(ctx, "matcher", None)
        if matcher is None or not matcher.has_template("search_buscar"):
            return True
        try:
            w, h = ctx.size(ctx.shot(refresh=True))
        except Exception:
            return True
        best = None
        for attempt in range(3):
            shot = ctx.shot(refresh=True)
            m = matcher.find(shot, "search_buscar", threshold=0.72, allow_small=True)
            if (
                m is not None
                and 0.06 * w <= m.center[0] <= 0.94 * w
                and 0.45 * h <= m.center[1] <= 0.90 * h
            ):
                best = m
                break
            if attempt < 2:
                ctx.wait(0.30)
        if best is None:
            ctx.log("Coleta: não localizei o BUSCAR para conferir a aba do recurso.")
            return False
        bx = int(best.center[0])
        tolerance = max(60, int(round(w * 0.06)))
        if abs(bx - int(icon_x)) > tolerance:
            ctx.log(
                f"Coleta: BUSCAR em x={bx} não acompanhou o ícone em x={icon_x} "
                f"(fora de ±{tolerance}px) — a aba não trocou."
            )
            return False
        ctx.log(
            f"Coleta: aba do recurso confirmada (BUSCAR em x={bx}, "
            f"ícone em x={icon_x})."
        )
        return True

    def _select_resource(self, ctx: TaskContext, resource: str) -> bool:
        label = GATHER_RESOURCE_LABELS.get(resource, resource)
        shot = ctx.shot(refresh=True)
        width = shot.shape[1]
        self._last_resource_blocked = None

        # Localiza o ícone ANTES de medir a cor: o layout fixo fica ~21 px à
        # direita do ícone real e já deu falso bloqueio da Madeira na leidian1
        # (29/12 22:03: 91% de saturação/55% no layout; 106%/66% no ícone).
        hit_pt = self._find_resource_icon(ctx, shot, resource)
        icon_center = None
        if hit_pt is not None:
            icon_center = (
                hit_pt[0],
                max(0, hit_pt[1] - self._RESOURCE_ICON_Y_OFFSET),
            )

        # Recurso ainda não liberado aparece cinza na barra do Search. Clicar
        # nele não troca a aba (o painel fica em "Bárbaros") e o bot acabava
        # ajustando nível/BUSCAR no recurso errado. Verifica antes de tocar,
        # no centro real do ícone (ou no layout, se o template não casar).
        if resource_icon_locked(shot, resource, center=icon_center):
            self._last_resource_blocked = resource
            info = resource_icon_colorfulness(shot, resource, center=icon_center)
            detail = (
                f"saturação {info[0]:.0f}, pixels coloridos {info[1] * 100:.0f}%"
                if info is not None
                else "ícone sem cor"
            )
            where = (
                f" em ({icon_center[0]},{icon_center[1]})"
                if icon_center is not None
                else " (layout)"
            )
            ctx.log(
                f"Coleta: recurso {label} ainda não está liberado "
                f"(ícone cinza{where}: {detail}) — não clico."
            )
            return False

        # 1) Template do ícone
        if hit_pt is not None:
            px, py = hit_pt
            ctx.tap_xy(px, py, f"recurso {label}")
            ctx.wait(0.45)
            # O painel de nível/BUSCAR aparece centralizado acima do ícone
            # do recurso selecionado (Comida ~0,35w; Ouro ~0,80w). Guarda
            # a posição para os detectores de −/+ e BUSCAR.
            self._current_resource = resource
            self._current_resource_x = px
            if not self._confirm_resource_tab(ctx, resource, px):
                ctx.log(
                    f"Coleta: recurso {label} tocado em ({px},{py}), mas não "
                    "confirmei a troca da aba — não sigo no painel errado."
                )
                return False
            return True

        # 2) Layout fixo da barra
        pt = SEARCH_RESOURCE_ICONS.get(resource)
        if pt is None:
            return False
        ctx.tap_ratio(pt[0], pt[1], f"recurso {label} [layout]")
        ctx.wait(0.45)
        self._current_resource = resource
        self._current_resource_x = int(width * pt[0])
        if not self._confirm_resource_tab(ctx, resource, self._current_resource_x):
            ctx.log(
                f"Coleta: recurso {label} tocado no layout, mas não confirmei "
                "a troca da aba — não sigo no painel errado."
            )
            return False
        return True

    # --------------------------------------------------------------- nível
    def _find_level_template(
        self,
        ctx: TaskContext,
        shot: np.ndarray,
        name: str,
        *,
        prefer_left: bool,
    ) -> tuple[int, int] | None:
        matcher = getattr(ctx, "matcher", None)
        if matcher is None or not matcher.has_template(name):
            return None
        h, w = shot.shape[:2]
        # O painel de busca acompanha o ícone do recurso selecionado: no Ouro
        # ele fica à direita (− em ~881, + em ~1162), fora da janela central
        # antiga. Se soubermos o recurso, procura em volta da posição dele.
        resource_x = getattr(self, "_current_resource_x", None)
        if isinstance(resource_x, (int, float)) and 0 < float(resource_x) < w:
            cx0 = float(resource_x)
            near_x = int(cx0 - 145) if prefer_left else int(cx0 + 145)
            near_y = int(h * 0.58)
            m2 = matcher.find(
                shot,
                name,
                threshold=0.62,
                allow_small=True,
                near=(near_x, near_y),
                search_radius=150,
            )
            if m2 is not None:
                cx, cy = m2.center
                if prefer_left and cx > cx0 + 15:
                    return None
                if not prefer_left and cx < cx0 - 15:
                    return None
                return (int(cx), int(cy))

            from src.vision.locator import Roi

            if prefer_left:
                roi = Roi(
                    max(0.0, (cx0 - 230.0) / w), 0.48, max(0.01, cx0 / w), 0.66
                )
            else:
                roi = Roi(
                    min(0.99, cx0 / w), 0.48, min(1.0, (cx0 + 240.0) / w), 0.66
                )
            match = ctx.find_ui(shot, [name], roi=roi)
            if match is not None and float(match.score) >= 0.68:
                cx, cy = int(match.center[0]), int(match.center[1])
                if prefer_left and cx > cx0 + 15:
                    return None
                if not prefer_left and cx < cx0 - 15:
                    return None
                return (cx, cy)
            return None

        near_x = int(w * (0.37 if prefer_left else 0.63))
        near_y = int(h * 0.52)
        # Matcher direto com allow_small (botões ~30px)
        m2 = matcher.find(
            shot,
            name,
            threshold=0.62,
            allow_small=True,
            near=(near_x, near_y),
            search_radius=200,
        )
        if m2 is not None:
            cx, cy = m2.center
            # − deve ficar à esquerda do centro; + à direita
            if prefer_left and cx > w * 0.52:
                return None
            if not prefer_left and cx < w * 0.48:
                return None
            return (int(cx), int(cy))

        from src.vision.locator import Roi

        roi = Roi(0.28, 0.40, 0.72, 0.62)
        match = ctx.find_ui(shot, [name], roi=roi)
        if match is not None and float(match.score) >= 0.68:
            cx, cy = int(match.center[0]), int(match.center[1])
            if prefer_left and cx > w * 0.52:
                return None
            if not prefer_left and cx < w * 0.48:
                return None
            return (cx, cy)
        return None

    def _pair_from_one_side(
        self,
        known: tuple[int, int],
        *,
        known_is_minus: bool,
        w: int,
        h: int,
    ) -> tuple[tuple[int, int], tuple[int, int]]:
        """Completa o par −/+ com gap fixo (não espelha em BUSCAR falso)."""
        # Gap típico no painel 1280x720: ~280px (ex.: 307↔587)
        gap = int(w * 0.22)
        gap = max(180, min(340, gap))
        if known_is_minus:
            minus = known
            plus = (min(w - 24, known[0] + gap), known[1])
        else:
            plus = known
            minus = (max(24, known[0] - gap), known[1])
        # Garante ordem e dentro da tela
        if minus[0] > plus[0]:
            minus, plus = plus, minus
        cy = max(int(h * 0.40), min(int(h * 0.62), minus[1]))
        return (minus[0], cy), (plus[0], cy)

    def _level_buttons(
        self, ctx: TaskContext
    ) -> tuple[tuple[int, int], tuple[int, int], str] | None:
        """Retorna (minus, plus, fonte) — fonte: template|cor|buscar|layout."""
        shot = ctx.shot(refresh=True)
        w, h = ctx.size(shot)

        minus_t = self._find_level_template(
            ctx, shot, "search_minus", prefer_left=True
        )
        plus_t = self._find_level_template(
            ctx, shot, "search_plus", prefer_left=False
        )
        if minus_t is not None and plus_t is not None:
            if minus_t[0] > plus_t[0]:
                minus_t, plus_t = plus_t, minus_t
            # Descarta se o gap for absurdo (espelho quebrado / FP)
            gap = plus_t[0] - minus_t[0]
            if int(w * 0.12) <= gap <= int(w * 0.40):
                return minus_t, plus_t, "template"
            ctx.log(
                f"Coleta: par template com gap inválido ({gap}px) — recalculando."
            )

        if minus_t is not None and plus_t is None:
            minus, plus = self._pair_from_one_side(
                minus_t, known_is_minus=True, w=w, h=h
            )
            return minus, plus, "template−+gap"
        if plus_t is not None and minus_t is None:
            minus, plus = self._pair_from_one_side(
                plus_t, known_is_minus=False, w=w, h=h
            )
            return minus, plus, "template++gap"

        buscar = find_search_buscar(shot)
        pair = find_search_level_controls(shot, buscar=buscar)
        if pair is not None:
            gap = pair[1][0] - pair[0][0]
            if int(w * 0.12) <= gap <= int(w * 0.40):
                return pair[0], pair[1], "cor"

        if buscar is not None and 0.40 * w <= buscar[0] <= 0.60 * w:
            minus, plus = level_controls_from_buscar(buscar, w, h)
            return minus, plus, "buscar"

        minus = (int(w * SEARCH_LEVEL_MINUS[0]), int(h * SEARCH_LEVEL_MINUS[1]))
        plus = (int(w * SEARCH_LEVEL_PLUS[0]), int(h * SEARCH_LEVEL_PLUS[1]))
        return minus, plus, "layout"

    def _set_level_from_one(self, ctx: TaskContext, target: int) -> bool:
        """Clica − até o mínimo (nível 1), depois + até o nível da GUI."""
        target = max(1, min(12, int(target)))
        found = self._level_buttons(ctx)
        if found is None:
            ctx.log("Coleta: não achei botões − / +.")
            return False
        minus, plus, source = found
        ctx.log(
            f"Coleta: −/+ via {source} em (−{minus[0]},{minus[1]}) "
            f"(+{plus[0]},{plus[1]})."
        )
        if plus[0] >= ctx.size(ctx.shot(refresh=False))[0] - 10:
            ctx.log("Coleta: coordenada do + fora da tela — abortando nível.")
            return False
        # Trava se veio de template (com ou sem gap)
        lock = source.startswith("template")

        ctx.log(f"Coleta: zerando nível (− × {self._MINUS_SAFETY})…")
        for i in range(self._MINUS_SAFETY):
            if ctx.aborted():
                return False
            ctx.tap_xy(minus[0], minus[1], f"nível − ({i + 1})")
            ctx.wait(0.20)
            if not lock:
                refreshed = self._level_buttons(ctx)
                if refreshed is not None:
                    minus, plus, _src = refreshed

        if target <= 1:
            ctx.log("Coleta: nível alvo = 1 (já no mínimo).")
            self._last_level_minus = minus
            self._last_level_plus = plus
            return True

        plus_clicks = target - 1
        ctx.log(f"Coleta: subindo para nível {target} (+ × {plus_clicks})…")
        for i in range(plus_clicks):
            if ctx.aborted():
                return False
            ctx.tap_xy(plus[0], plus[1], f"nível + ({i + 1}/{plus_clicks})")
            ctx.wait(0.20)
            if not lock:
                refreshed = self._level_buttons(ctx)
                if refreshed is not None:
                    minus, plus, _src = refreshed

        ctx.log(f"Coleta: nível ajustado para {target}.")
        self._last_level_minus = minus
        self._last_level_plus = plus
        return True

    def _buscar_from_level_buttons(
        self, w: int, h: int
    ) -> tuple[int, int] | None:
        """BUSCAR fica abaixo e no meio do par − / +."""
        minus = getattr(self, "_last_level_minus", None)
        plus = getattr(self, "_last_level_plus", None)
        if minus is None or plus is None:
            return None
        bx = (int(minus[0]) + int(plus[0])) // 2
        # No log real: −/+ y=418 → BUSCAR y≈489 (~0.10·h abaixo)
        by = int(minus[1]) + int(h * 0.10)
        by = max(int(h * 0.52), min(int(h * 0.78), by))
        # O BUSCAR fica no meio do painel, que pode estar à direita (Ouro:
        # ~0,80w). Limita só às bordas da tela.
        bx = max(int(w * 0.24), min(int(w * 0.90), bx))
        return bx, by

    def _find_buscar_button(
        self,
        ctx: TaskContext,
        shot: np.ndarray,
    ) -> tuple[tuple[int, int], str] | None:
        """BUSCAR: template → cor → âncora −/+ → layout centro."""
        w, h = ctx.size(shot)
        anchor = self._buscar_from_level_buttons(w, h)
        matcher = getattr(ctx, "matcher", None)

        if matcher is not None and matcher.has_template("search_buscar"):
            near_pts: list[tuple[tuple[int, int], int, str]] = []
            if anchor is not None:
                near_pts.append((anchor, 160, "âncora−/+"))
            near_pts.append(
                (
                    (int(w * 0.50), int(h * 0.68)),
                    200,
                    "centro-painel",
                )
            )
            best = None
            best_score = -1.0
            best_tag = ""
            for near, rad, tag in near_pts:
                m = matcher.find(
                    shot,
                    "search_buscar",
                    threshold=0.55,
                    allow_small=True,
                    near=near,
                    search_radius=rad,
                )
                if m is not None and float(m.score) > best_score:
                    best = m
                    best_score = float(m.score)
                    best_tag = tag
            # Global fallback
            m_g = matcher.find(
                shot, "search_buscar", threshold=0.55, allow_small=True
            )
            if m_g is not None and float(m_g.score) > best_score:
                best = m_g
                best_score = float(m_g.score)
                best_tag = "global"

            if best is not None:
                cx, cy = best.center
                # Painel pode estar em qualquer posição (acompanha o recurso).
                # Exige score alto: em cards/mapa o search_buscar dá <=0,56;
                # no painel real dá 0,99+ (Ouro ~0,80w).
                if (
                    0.20 * w <= cx <= 0.92 * w
                    and 0.48 * h <= cy <= 0.86 * h
                    and best_score >= 0.72
                ):
                    ctx.log(
                        f"Coleta: search_buscar match [{best_tag}] "
                        f"score={best_score:.3f} centro=({cx},{cy})."
                    )
                    return (int(cx), int(cy)), f"template/{best_score:.2f}"
                ctx.log(
                    f"Coleta: search_buscar match rejeitado (posição/score) "
                    f"({cx},{cy}) score={best_score:.3f}."
                )
            else:
                ctx.log("Coleta: search_buscar.png sem match (>=0.55).")

        # Cor: preferir abaixo dos −/+ se soubermos a âncora
        color = find_search_buscar(shot, prefer_near=anchor)
        if color is not None:
            return color, "cor"

        if anchor is not None:
            ctx.log(
                f"Coleta: BUSCAR via âncora −/+ em ({anchor[0]},{anchor[1]})."
            )
            return anchor, "âncora−/+"

        lx, ly = int(w * 0.50), int(h * 0.68)
        ctx.log(f"Coleta: BUSCAR layout {w}x{h} → ({lx},{ly}).")
        return (lx, ly), "layout"

    # ----------------------------------------------- buscar / marcha
    def _search_and_march(
        self, ctx: TaskContext, *, queue_no: int, label: str, level: int
    ) -> str:
        """Após nível OK: BUSCAR → nó → Reunir → Novas tropas → Marchar.

        Retorna: "sent" | "no_troops" | "not_found" | "fail"
        """
        # Re-lê −/+ frescos para ancorar o BUSCAR (mais estável que layout 0.50/0.66)
        pair = self._level_buttons(ctx)
        if pair is not None:
            self._last_level_minus, self._last_level_plus, src = pair
            ctx.log(
                f"Coleta: âncora BUSCAR −/+ ({src}) "
                f"(−{self._last_level_minus[0]},{self._last_level_minus[1]}) "
                f"(+{self._last_level_plus[0]},{self._last_level_plus[1]})."
            )

        shot = ctx.shot(refresh=True)
        found_buscar = self._find_buscar_button(ctx, shot)
        if found_buscar is None:
            ctx.log(f"Fila {queue_no}: BUSCAR não encontrado.")
            return "fail"
        buscar, bsrc = found_buscar
        ctx.log(f"Coleta: BUSCAR via {bsrc} em ({buscar[0]},{buscar[1]}).")
        matcher = getattr(ctx, "matcher", None)
        closed = self._click_buscar_and_wait(ctx, buscar, matcher)
        if not closed:
            # Painel de busca continuou aberto depois do BUSCAR: normalmente o
            # jogo não achou campo nesse nível. Não clica em nós às cegas —
            # devolve "not_found" para o fluxo tentar o nível abaixo.
            ctx.log(
                f"Fila {queue_no}: painel de busca não fechou após BUSCAR — "
                f"sem campo de {label} nv.{level}."
            )
            # Fecha o painel (sem clicar no topo/eventos): senão ele cobre a
            # HUD do mapa e a tentativa do nível abaixo falha em "mapa não
            # confirmado" (visto no ouro nv.2 → nv.1 da leidian1).
            try:
                ctx.device.back()
            except Exception:
                try:
                    self._cancel_march_ui(ctx)
                except Exception:
                    pass
            ctx.wait(0.5)
            return "not_found"

        w, h = ctx.size(ctx.shot(refresh=True))
        # Após BUSCAR o card com REUNIR costuma aparecer sozinho, mas em
        # instâncias lentas (leidian1) ele leva ~2 s para animar/abrir. Antes o
        # bot olhava uma única vez com 0,55 s, não via o card e já clicava no
        # nó — fechando o card que estava abrindo. Agora espera o card por até
        # ~5 s e, se o tutorial "Conselheiro" estiver na frente, avança a seta
        # (visto ao vivo na leidian1 em 30/12: o card só aparece após 4 passos).
        node_guess = (int(w * 0.50), int(h * 0.48))
        reunir, source = self._wait_card_or_dismiss_advisor(
            ctx, node=node_guess, w=w, h=h
        )
        if reunir is None:
            # Diagnóstico: guarda o frame logo após o BUSCAR (é aqui que o
            # card com REUNIR deveria aparecer).
            self._save_reunir_debug(ctx, None, note="apos_buscar")
            # Sem card depois de esperar: o BUSCAR não achou campo neste nível.
            # NÃO clicar no mapa às cegas: um clique fora de nó abre o card de
            # terreno ("Desocupado") e o template REUNIR podia casar no botão
            # "Marcha" — enviando uma marcha comum para o vazio (visto ao vivo
            # no ouro nv.1/nv.4 da leidian1, 28/12). Quando o BUSCAR acha, o
            # card do nó abre sozinho (~2 s; esperamos até 5 s).
            ctx.log(
                f"Fila {queue_no}: nenhum campo de {label} nv.{level} no mapa "
                "(o card do nó não apareceu após o BUSCAR)."
            )
            return "not_found"

        if reunir is None:
            if ctx.config.get("gather_layout_fallback"):
                reunir = (int(w * GATHER_BUTTON[0]), int(h * GATHER_BUTTON[1]))
                source = "layout"
                ctx.log(
                    f"Coleta: REUNIR fallback layout ({reunir[0]},{reunir[1]}) "
                    f"— template/cor falharam (ver logs/reunir_debug_*.png)."
                )
                self._save_reunir_debug(ctx, None, note="fallback_layout")
            else:
                # Sem nó na tela = não havia campo desse recurso neste nível.
                ctx.log(
                    f"Fila {queue_no}: nenhum campo de {label} nível {level} no mapa."
                )
                self._save_reunir_debug(ctx, None, note="nao_encontrado")
                return "not_found"
        else:
            ctx.log(
                f"Coleta: REUNIR via {source} em ({reunir[0]},{reunir[1]})."
            )

        # O botão REUNIR é um retângulo azul parecido com o "Marcha" do card
        # de terreno vazio ("Desocupado"). Sem esta checagem, quando o BUSCAR
        # não achava nó o fallback clicava o mapa, abria o card de terreno e o
        # template REUNIR casava no "Marcha" — enviando uma marcha comum para
        # o vazio (visto ao vivo no ouro nv.1 da leidian1, 28/12 19:33).
        card_ok = self._looks_like_resource_card(ctx)
        if card_ok is not True:
            if card_ok is False:
                ctx.log(
                    f"Fila {queue_no}: o card aberto não é de recurso (terreno/"
                    "cidade) — não clico em REUNIR; sem campo de "
                    f"{label} nv.{level}."
                )
            else:
                ctx.log(
                    f"Fila {queue_no}: não confirmei que o card é de recurso "
                    "(OCR) — não clico em REUNIR."
                )
            self._save_reunir_debug(ctx, None, note="card_nao_recurso")
            self._cancel_march_ui(ctx)
            return "not_found"

        ctx.tap_xy(reunir[0], reunir[1], "REUNIR")
        ctx.wait(1.15)

        # 2) Popup "Novas tropas" (alto à direita) — NÃO exige painel de marcha cheio
        troop_pt, troop_src = self._find_novas_tropas(ctx, w=w, h=h)
        if troop_pt is None:
            ctx.log(f"Fila {queue_no}: Novas tropas não encontrado após REUNIR.")
            self._save_reunir_debug(ctx, reunir, note="no_novas_tropas")
            return "fail"
        ctx.log(
            f"Coleta: Novas tropas via {troop_src} em ({troop_pt[0]},{troop_pt[1]})."
        )
        ctx.tap_xy(troop_pt[0], troop_pt[1], "Novas tropas")
        ctx.wait(0.85)

        shot = ctx.shot(refresh=True)
        matcher = getattr(ctx, "matcher", None)
        # O botão MARCHAR fica laranja mesmo com "Sem unidades". O modal avisa
        # "Nenhuma tropa para enviar em marcha" / "Unidades: 0/..."; nesse caso
        # não clica nem insiste: fecha e cancela as filas restantes.
        if no_troops_to_send(shot):
            ctx.log(
                f"Fila {queue_no}: painel 'Novas tropas' sem tropas disponíveis "
                "(Nenhuma tropa para enviar / 0 unidades) — fechando e cancelando "
                "as filas restantes."
            )
            self._save_reunir_debug(ctx, None, note="sem_tropas")
            return "no_troops"
        if not has_selectable_troops(shot) or not march_button_is_ready(shot):
            ctx.log(f"Fila {queue_no}: painel sem tropas ou Marchar desabilitado.")
            return "no_troops"

        # 3) MARCHAR (amarelo) — template ou cor
        march_pt = None
        if matcher is not None and matcher.has_template("march"):
            m = matcher.find(shot, "march", threshold=0.70, allow_small=True)
            if m is not None:
                march_pt = m.center
                ctx.log(f"Coleta: Marchar via template ({m.score:.2f}).")
        if march_pt is None:
            march_pt = find_march_button_color(shot)
        if march_pt is None:
            march_pt = (int(w * MARCH_BUTTON[0]), int(h * MARCH_BUTTON[1]))
            ctx.log(f"Coleta: Marchar [layout] em ({march_pt[0]},{march_pt[1]}).")
        ctx.tap_xy(march_pt[0], march_pt[1], "Marchar")
        return self._await_march_sent(
            ctx, queue_no=queue_no, label=label, level=level, march_pt=march_pt
        )

    def _wait_search_panel_closed(self, ctx: TaskContext, matcher, *, timeout_s: float) -> bool:
        """True quando o painel de busca fechou (o BUSCAR abriu o nó).

        Exige 2 frames seguidos fechados: um único frame com leitura falsa
        negativa já fez o bot seguir enquanto o painel estava aberto (leidian1).
        """
        deadline = time.monotonic() + max(0.5, float(timeout_s))
        closed_streak = 0
        while time.monotonic() < deadline:
            ctx.wait(0.35)
            shot = ctx.shot(refresh=True)
            if not is_search_panel_really_open(shot, matcher):
                closed_streak += 1
                if closed_streak >= 2:
                    return True
            else:
                closed_streak = 0
        return False

    def _click_buscar_and_wait(
        self, ctx: TaskContext, buscar: tuple[int, int], matcher
    ) -> bool:
        """Clica BUSCAR e espera o painel fechar; se não fechar, reclicla no
        MESMO ponto validado.

        Emulador lento (ou 2ª instância rodando junto) pode levar mais de 1,5 s
        para fechar. O retry antigo re-detectava o botão por cor e clicava num
        blob azul errado (ex.: 520,561), atrapalhando o REUNIR.
        """
        ctx.tap_xy(buscar[0], buscar[1], "BUSCAR")
        closed = self._wait_search_panel_closed(ctx, matcher, timeout_s=4.0)
        if closed:
            ctx.log("Coleta: painel de busca fechou após BUSCAR — OK.")
            return True
        ctx.log("Coleta: painel de busca confirmado aberto — BUSCAR retry.")
        ctx.tap_xy(buscar[0], buscar[1], "BUSCAR retry")
        closed = self._wait_search_panel_closed(ctx, matcher, timeout_s=3.0)
        if closed:
            ctx.log("Coleta: painel de busca fechou após BUSCAR — OK.")
        else:
            ctx.log("Coleta: painel de busca continua aberto após BUSCAR.")
        return closed

    def _march_panel_still_open(
        self, ctx: TaskContext, shot: np.ndarray
    ) -> bool:
        """Painel de marcha aberto de verdade — não confunde com o mapa.

        ``march_panel_confirmed`` é o sinal forte (estrutura/título). O
        detector antigo (``march_panel_open``) aceita cinza/amarelo na âncora
        do MARCHAR; na captura ao vivo do mapa de 30/12 ele deu verdadeiro
        com a HUD do mapa visível (lupa/castelo) e faria o bot repetir o
        clique de MARCHAR no mapa. Então o fallback antigo só vale quando a
        HUD do mapa NÃO está visível (o modal cobre a HUD). Em stubs/testes
        sem ``_map_hud``, mantém o comportamento antigo.
        """
        if march_panel_confirmed(shot):
            return True
        if not march_panel_open(shot):
            return False
        map_hud = getattr(ctx, "_map_hud", None)
        if callable(map_hud):
            try:
                if map_hud(shot):
                    return False
            except Exception:
                pass
        return True

    def _await_march_sent(
        self,
        ctx: TaskContext,
        *,
        queue_no: int,
        label: str,
        level: int,
        march_pt: tuple[int, int],
        timeout_s: float = 6.5,
        retry_after_s: float = 1.6,
    ) -> str:
        """Confirma o envio pelo **fechamento do painel**, não por um frame só.

        Antes: 1 screenshot logo após o clique. Se o painel ainda estivesse
        animando (ou um amarelo do mapa parecesse o botão), o bot concluía
        "marcha não enviou" — cancelava as outras filas e ainda clicava no topo
        da tela (área de eventos). Agora: espera o painel fechar, repete o clique
        uma única vez se o MARCHAR continuar disponível e nunca chuta clique.
        """
        started = time.monotonic()
        retapped = False
        last_ready = False

        while True:
            if ctx.aborted():
                return "fail"
            shot = ctx.shot(refresh=True)
            if not self._march_panel_still_open(ctx, shot):
                # Confirma em dois frames: o painel pode estar só animando o
                # fechamento e o go_city() seguinte ainda o veria como overlay.
                ctx.wait(0.35)
                if not self._march_panel_still_open(ctx, ctx.shot(refresh=True)):
                    ctx.log(f"Fila {queue_no}: marcha enviada ({label} nv.{level}).")
                    return "sent"

            last_ready = march_button_is_ready(shot)
            elapsed = time.monotonic() - started
            # Painel aberto + tropas na lista + botão pronto depois de 1.2s =
            # clique não pegou. (Sem tropas visíveis pode ser o mapa/bolha de
            # marcha: nesse caso não repetimos o clique.)
            if (
                last_ready
                and not retapped
                and elapsed > retry_after_s
                and troop_panel_visible(shot)
            ):
                if no_troops_to_send(shot):
                    ctx.log(
                        f"Fila {queue_no}: painel sem tropas disponíveis — "
                        "não repito o clique; cancelando as filas restantes."
                    )
                    return "no_troops"
                ctx.log(f"Fila {queue_no}: MARCHAR ainda disponível — repetindo o clique.")
                ctx.tap_xy(march_pt[0], march_pt[1], "Marchar (repetir)")
                retapped = True
                ctx.wait(0.7)
                continue
            if elapsed > timeout_s:
                break
            ctx.wait(0.35)

        if last_ready:
            ctx.log(
                f"Fila {queue_no}: painel de marcha continua aberto — "
                "não confirmei o envio (as demais seguem)."
            )
            self._save_reunir_debug(ctx, march_pt, note="march_nao_confirmado")
            return "fail"
        # Botão cinza depois do clique NÃO prova "sem tropa/vaga": ao vivo a
        # marcha saiu e o painel só demorou a fechar (a Madeira/Pedra da
        # leidian1 apareceram na lista com 3/3). Antes isto devolvia
        # "no_troops" e cancelava as filas restantes à toa. Agora é "fail"
        # (não confirmei): o fluxo segue para a próxima fila e, se nada foi
        # confirmado, o run reconfere a lista de Tropas.
        ctx.log(
            f"Fila {queue_no}: MARCHAR desabilitado após o clique — "
            "não confirmei o envio (as demais seguem)."
        )
        return "fail"

    def _find_novas_tropas(
        self, ctx: TaskContext, *, w: int, h: int
    ) -> tuple[tuple[int, int] | None, str]:
        """Localiza o botão Novas tropas (popup alto-direita após REUNIR)."""
        shot = ctx.shot(refresh=True)
        matcher = getattr(ctx, "matcher", None)
        near = (int(w * NEW_TROOP_SLOT[0]), int(h * NEW_TROOP_SLOT[1]))

        if matcher is not None and matcher.has_template("gather"):
            best = None
            best_score = -1.0
            best_tag = ""
            for near_pt, rad, tag in (
                (near, 220, "alto-dir"),
                ((int(w * 0.70), int(h * 0.25)), 260, "centro-dir"),
            ):
                m = matcher.find(
                    shot,
                    "gather",
                    threshold=0.55,
                    allow_small=True,
                    near=near_pt,
                    search_radius=rad,
                )
                if m is not None and float(m.score) > best_score:
                    best = m
                    best_score = float(m.score)
                    best_tag = tag
            m_g = matcher.find(
                shot, "gather", threshold=0.55, allow_small=True
            )
            if m_g is not None and float(m_g.score) > best_score:
                best = m_g
                best_score = float(m_g.score)
                best_tag = "global"
            if best is not None:
                cx, cy = best.center
                # Deve ficar na metade direita / terço superior
                if cx >= w * 0.45 and cy <= h * 0.55:
                    ctx.log(
                        f"Coleta: gather/Novas tropas [{best_tag}] "
                        f"score={best_score:.3f} centro=({cx},{cy})."
                    )
                    return (int(cx), int(cy)), f"template/{best_score:.2f}"
                ctx.log(
                    f"Coleta: gather match descartado pos=({cx},{cy}) "
                    f"score={best_score:.3f}."
                )
            else:
                ctx.log("Coleta: gather.png (Novas tropas) sem match.")

        color = find_novas_tropas_button(shot)
        if color is not None:
            return color, "cor"

        # Retry curto: popup pode demorar
        ctx.wait(0.45)
        shot = ctx.shot(refresh=True)
        if matcher is not None and matcher.has_template("gather"):
            m = matcher.find(
                shot,
                "gather",
                threshold=0.50,
                allow_small=True,
                near=near,
                search_radius=260,
            )
            if m is not None and m.center[0] >= w * 0.45:
                return m.center, f"template-retry/{m.score:.2f}"
        color = find_novas_tropas_button(shot)
        if color is not None:
            return color, "cor-retry"

        layout = (int(w * NEW_TROOP_SLOT[0]), int(h * NEW_TROOP_SLOT[1]))
        return layout, "layout"

    # Indicadores do card de um NÓ DE RECURSO (vs. card de terreno vazio).
    # OCR real: recurso → "ponto de recurso / nivel 2 campo madeireiro /
    # reservas 315.000 / coletor nenhum"; terreno → "mapa / desocupado /
    # proprietario [SZD]" (sem reservas/coletor).
    _RESOURCE_CARD_HINTS = (
        "ponto de recurso",
        "reservas",
        "coletor",
        "resource point",
        "reserves",
        "gatherer",
    )
    _NON_RESOURCE_CARD_HINTS = (
        "desocupado",
        "unoccupied",
        "teleporte",
        "teleport",
    )

    def _looks_like_resource_card(
        self, ctx: TaskContext, *, attempts: int = 2
    ) -> bool | None:
        """True/False/None: o card aberto é de um nó de recurso?

        Usa OCR da metade direita (onde o card aparece). ``None`` = incerto
        (OCR vazio/indisponível) — o chamador NÃO deve clicar em REUNIR.
        """
        try:
            from src.vision.locator import Roi
            from src.vision.ocr_buttons import ocr_available, read_text
        except Exception:
            return None
        if not ocr_available():
            return None
        roi = Roi(0.54, 0.14, 0.96, 0.82)
        for attempt in range(max(1, attempts)):
            text = read_text(ctx.shot(refresh=True), roi=roi, psm=6, max_width=900)
            if any(hint in text for hint in self._RESOURCE_CARD_HINTS):
                return True
            if any(hint in text for hint in self._NON_RESOURCE_CARD_HINTS):
                return False
            if attempt + 1 < attempts:
                ctx.wait(0.45)
        return None

    def _open_node_and_find_reunir(
        self, ctx: TaskContext, *, w: int, h: int
    ) -> tuple[tuple[int, int] | None, str]:
        """Clica o nó (com offsets) até o card REUNIR aparecer."""
        # O nó pode aparecer ligeiramente deslocado do centro (medido na
        # leidian1: camp em ~600,335 = 0.47w,0.465h; na leidian0 fica ~centro).
        # Cobre o centro e a região à esquerda/baixo antes de desistir.
        candidates = [
            (SEARCH_NODE_CLICK[0], SEARCH_NODE_CLICK[1], "nó centro"),
            (0.47, 0.465, "nó centro-esq"),
            (0.47, 0.48, "nó esq-meio"),
            (0.46, 0.49, "nó esq-baixo"),
            (0.50, 0.50, "nó meio"),
            (0.50, 0.46, "nó alto"),
            (0.52, 0.48, "nó dir"),
            (0.48, 0.48, "nó esq"),
        ]
        last_node = (int(w * 0.50), int(h * 0.48))
        for nx, ny, label in candidates:
            if ctx.aborted():
                break
            pt = (int(w * nx), int(h * ny))
            last_node = pt
            clicked_at = time.monotonic()
            ctx.tap_xy(pt[0], pt[1], label)
            ctx.wait(1.1)
            reunir, source = self._locate_reunir(ctx, node=pt, w=w, h=h)
            if (
                reunir is None
                and not ctx.aborted()
                and (time.monotonic() - clicked_at) < 5.0
            ):
                # Emulador lento: o card pode abrir depois da 1ª olhada.
                ctx.wait(0.7)
                reunir, source = self._locate_reunir(ctx, node=pt, w=w, h=h)
            if reunir is not None:
                return reunir, source
            ctx.log(f"Coleta: REUNIR ainda não apareceu após {label}.")
        self._save_reunir_debug(ctx, last_node, note="miss")
        return None, ""

    def _locate_reunir(
        self,
        ctx: TaskContext,
        *,
        node: tuple[int, int],
        w: int,
        h: int,
    ) -> tuple[tuple[int, int] | None, str]:
        """Procura REUNIR: template (allow_small) → cor. Logs candidatos."""
        from pathlib import Path

        shot = ctx.shot(refresh=True)
        matcher = getattr(ctx, "matcher", None)

        # Status do arquivo
        tpl_path = None
        if matcher is not None:
            tpl_path = matcher.template_path("reunir")
        if tpl_path is None or not Path(tpl_path).exists():
            ctx.log("Coleta: template reunir.png AUSENTE em assets/pt/.")
        else:
            usable = matcher.is_usable("reunir", allow_small=True) if matcher else False
            ctx.log(
                f"Coleta: reunir.png presente "
                f"({Path(tpl_path).stat().st_size} bytes, "
                f"usable_small={usable})."
            )
            if matcher is not None and usable:
                m = matcher.find(
                    shot,
                    "reunir",
                    threshold=0.62,
                    allow_small=True,
                )
                if m is not None:
                    cx, cy = m.center
                    # Card do nó: REUNIR costuma ficar centro-direita / meio-baixo
                    if 0.30 * w <= cx <= 0.90 * w and 0.35 * h <= cy <= 0.82 * h:
                        ctx.log(
                            f"Coleta: match reunir score={m.score:.3f} "
                            f"box=({m.x},{m.y},{m.width}x{m.height}) "
                            f"centro={m.center}."
                        )
                        return m.center, f"template/{m.score:.2f}"
                    ctx.log(
                        f"Coleta: match reunir descartado (pos suspeita {m.center})."
                    )
                for near, rad, tag in (
                    (node, 340, "near-nó"),
                    ((int(w * 0.62), int(h * 0.64)), 300, "near-layout"),
                    ((int(w * 0.55), int(h * 0.58)), 320, "near-card"),
                    ((int(w * 0.70), int(h * 0.62)), 280, "near-direita"),
                ):
                    m2 = matcher.find(
                        shot,
                        "reunir",
                        threshold=0.55,
                        allow_small=True,
                        near=near,
                        search_radius=rad,
                    )
                    if m2 is not None:
                        ctx.log(
                            f"Coleta: match reunir [{tag}] "
                            f"score={m2.score:.3f} centro={m2.center}."
                        )
                        return m2.center, f"template/{tag}/{m2.score:.2f}"
                ctx.log("Coleta: reunir.png sem match acima do limiar.")

        # Template não achou. Só agora bloqueia pelo painel de busca: se ele
        # estiver REALMENTE aberto, a cor poderia confundir o BUSCAR azul com
        # REUNIR. O template é tentado ANTES deste bloqueio porque o card do nó
        # (com REUNIR) pode coexistir com elementos que o detector de painel
        # confunde — antes o card era adiado mesmo estando visível.
        if is_search_panel_really_open(shot, matcher):
            ctx.log("Coleta: painel de busca ainda aberto — REUNIR adiado.")
            return None, ""

        color, dbg = find_reunir_button_debug(shot, node=node)
        for line in dbg[:6]:
            ctx.log(f"Coleta: cor REUNIR — {line}")
        if color is not None:
            return color, "cor"
        return None, ""

    def _wait_card_or_dismiss_advisor(
        self,
        ctx: TaskContext,
        *,
        node: tuple[int, int],
        w: int,
        h: int,
        timeout_s: float = 5.0,
    ) -> tuple[tuple[int, int] | None, str]:
        """Espera o card (REUNIR); se o tutorial "Conselheiro" cobrir, avança.

        Algumas contas (leidian1, 30/12) mostram um tutorial de 4 passos com a
        seta ">" no canto inferior direito do diálogo antes de liberar o card
        do primeiro ponto de recurso. Sem avançar, o bot veria "sem card" e
        pularia a fila mesmo com o nó encontrado.
        """
        deadline = time.monotonic() + max(1.0, float(timeout_s))
        advisor_taps = 0
        ctx.wait(0.55)
        while not ctx.aborted():
            shot = ctx.shot(refresh=True)
            if is_advisor_tutorial(shot):
                if advisor_taps >= self._ADVISOR_MAX_TAPS:
                    ctx.log(
                        "Coleta: tutorial 'Conselheiro' ainda aberto após "
                        f"{advisor_taps} toques — não insisto."
                    )
                    break
                if advisor_taps == 0:
                    ctx.log(
                        "Coleta: tutorial 'Conselheiro' cobrindo o card — "
                        "avançando para o REUNIR aparecer."
                    )
                ctx.tap_xy(
                    int(w * ADVISOR_CONTINUE[0]),
                    int(h * ADVISOR_CONTINUE[1]),
                    "Conselheiro (continuar)",
                )
                advisor_taps += 1
                deadline += 1.2
                ctx.wait(1.0)
                continue
            reunir, source = self._locate_reunir(ctx, node=node, w=w, h=h)
            if reunir is not None:
                return reunir, source
            if time.monotonic() >= deadline:
                break
            ctx.wait(0.65)
        return None, ""

    def _save_reunir_debug(
        self,
        ctx: TaskContext,
        pt: tuple[int, int] | None,
        *,
        note: str,
    ) -> None:
        """Salva screenshot anotado em logs/ para inspeção."""
        try:
            import cv2
            from src.paths import LOGS

            shot = ctx.shot(refresh=True)
            bgr = cv2.cvtColor(shot, cv2.COLOR_RGB2BGR)
            if pt is not None:
                cv2.circle(bgr, pt, 18, (0, 0, 255), 3)
                cv2.drawMarker(bgr, pt, (0, 255, 255), cv2.MARKER_CROSS, 28, 2)
            out = LOGS / f"reunir_debug_{note}.png"
            out.parent.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(str(out), bgr)
            ctx.log(f"Coleta: debug salvo em {out.name}.")
        except Exception as exc:
            ctx.log(f"Coleta: falha ao salvar debug REUNIR: {exc}")

    def _return_to_city(self, ctx: TaskContext) -> bool:
        """Volta à cidade; se falhar, salva um frame para diagnóstico.

        Em 29/12 20:44 o ``go_city`` falhou após a marcha e não havia captura
        do estado da tela. Agora a falha deixa ``reunir_debug_go_city_falhou.png``.
        """
        try:
            ok = bool(ctx.go_city())
        except Exception as exc:
            ctx.log(f"Coleta: go_city falhou ({exc}).")
            ok = False
        if not ok:
            ctx.log(
                "Coleta: não consegui voltar para a cidade — salvando captura "
                "para diagnóstico."
            )
            try:
                self._save_reunir_debug(ctx, None, note="go_city_falhou")
            except Exception:
                pass
        return ok

    def _close_search_panel(self, ctx: TaskContext) -> bool:
        """Fecha o painel de busca com back (sem clicar na barra de eventos)."""
        matcher = getattr(ctx, "matcher", None)
        for _ in range(2):
            shot = ctx.shot(refresh=True)
            if not is_search_panel_really_open(shot, matcher):
                return True
            try:
                ctx.device.back()
            except Exception:
                break
            ctx.wait(0.5)
        closed = not is_search_panel_really_open(ctx.shot(refresh=True), matcher)
        if not closed:
            ctx.log("Coleta: painel de busca não fechou com back — sigo com o mapa.")
        return closed

    def _modal_open(self, ctx: TaskContext, shot: np.ndarray) -> bool:
        """Painel de marcha/busca aberto por sinal FORTE (não pelo cinza da âncora)."""
        matcher = getattr(ctx, "matcher", None)
        return bool(
            self._march_panel_still_open(ctx, shot)
            or is_search_panel_really_open(shot, matcher)
        )

    def _wait_modal_closed(
        self, ctx: TaskContext, *, timeout_s: float = 2.0
    ) -> tuple[bool, np.ndarray]:
        """Poll até o painel sumir; não confia em um frame só (animação lenta)."""
        timeout = max(0.2, float(timeout_s))
        deadline = time.monotonic() + timeout
        attempts = max(2, int(timeout / 0.35) + 1)
        shot = ctx.shot(refresh=True)
        for attempt in range(attempts):
            if not self._modal_open(ctx, shot):
                return True, shot
            if attempt + 1 >= attempts or time.monotonic() >= deadline:
                break
            ctx.wait(0.35)
            shot = ctx.shot(refresh=True)
        return False, shot

    def _cancel_march_ui(self, ctx: TaskContext) -> None:
        """Fecha painel de marcha/busca **sem clicar às cegas no topo da tela**.

        O topo direito do jogo é a barra de eventos/loja; por isso o fechamento
        começa pelo **back do Android** (não clica em nada) e só usa o X do
        cabeçalho quando o próprio modal "Novas tropas" foi confirmado por OCR.

        O fechamento é confirmado por sinal FORTE (estrutura/título do modal) e
        com polling: ``march_panel_open`` aceita
        um cinza na âncora do MARCHAR como painel aberto e, no mapa, isso dá
        falso positivo — às 21:51 (29/12) o back fechou o modal, mas o bot
        achou que continuava aberto, procurou um X genérico e não confirmou.
        """
        shot = ctx.shot(refresh=True)
        if not self._modal_open(ctx, shot):
            ctx.clear_ui(rounds=1)
            return

        # X do cabeçalho do modal confirmado ANTES do back: se o título sumir
        # no frame pós-back (animação/OCR), ainda temos o ponto certo guardado.
        was_novas = bool(is_novas_tropas_panel(shot) or no_troops_to_send(shot))
        close_pt: tuple[int, int] | None = None
        if was_novas:
            try:
                close_pt = find_novas_tropas_close(shot)
            except Exception:
                close_pt = None

        # 1) Back do Android: fecha modais de tropa/busca com segurança.
        device = getattr(ctx, "device", None)
        if device is not None and hasattr(device, "back"):
            try:
                device.back()
                ctx.wait(0.65)
                closed, after = self._wait_modal_closed(ctx, timeout_s=2.0)
                if closed:
                    ctx.log("Coleta: painel fechado com back do Android.")
                    return
                shot = after
                ctx.log(
                    "Coleta: back não fechou o painel — tentando o X do próprio modal."
                )
            except Exception as exc:
                ctx.log(f"Coleta: back para fechar painel falhou ({exc}).")

        # 2) X do cabeçalho do "Novas tropas" — só com o modal confirmado
        #    (título agora ou antes do back). Nunca clica em X genérico do topo.
        if was_novas or is_novas_tropas_panel(shot):
            if close_pt is None:
                try:
                    close_pt = find_novas_tropas_close(shot)
                except Exception:
                    close_pt = None
            if close_pt is None:
                h, w = shot.shape[:2]
                close_pt = (
                    int(round(w * NOVAS_TROPAS_CLOSE[0])),
                    int(round(h * NOVAS_TROPAS_CLOSE[1])),
                )
            try:
                ctx.tap_xy(close_pt[0], close_pt[1], "X Novas tropas")
                ctx.wait(0.55)
                closed, after = self._wait_modal_closed(ctx, timeout_s=1.5)
                if closed:
                    ctx.log(
                        "Coleta: painel 'Novas tropas' fechado pelo X do cabeçalho."
                    )
                    return
                shot = after
            except Exception as exc:
                ctx.log(f"Coleta: X do painel 'Novas tropas' falhou ({exc}).")

        # 3) Último recurso: clear_ui já tem guardas de topo/painel. Não usa
        #    find_close_button genérico (achava um X na barra de eventos).
        close_error: Exception | None = None
        try:
            ctx.clear_ui(rounds=2)
        except Exception as exc:
            close_error = exc
        if self._modal_open(ctx, ctx.shot(refresh=True)):
            try:
                self._save_reunir_debug(ctx, close_pt, note="painel_nao_fechou")
            except Exception:
                pass
            ctx.log(
                "Coleta: painel de marcha continua aberto — não cliquei no topo "
                "(área de eventos). O próximo ciclo tenta de novo."
            )
        if close_error is not None:
            ctx.log(f"Coleta: clear_ui falhou ao fechar painel ({close_error}).")
