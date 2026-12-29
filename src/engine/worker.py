from __future__ import annotations

import threading
import time
from typing import Any, Callable

from src.adb.bluestacks import BlueStacksInstance, instance_serial
from src.adb.device import AdbDevice, AdbError
from src.config import save_config
from src.engine.characters import (
    active_character,
    apply_character,
    character_summary,
    enabled_characters,
    ensure_characters,
    sync_star_characters,
)
from src.engine.hibernation import (
    hibernate_enabled,
    hibernate_range,
    pick_hibernate_minutes,
)
from src.engine.modules import module_for_task, module_use_zoom
from src.engine.sequence import (
    ALWAYS_TASKS,
    CITY_TASKS,
    MAP_TASKS,
    group_tasks as group_cycle_tasks,
    plan_line,
)
from src.tasks import TASKS
from src.tasks.base import TaskContext
from src.tasks.popups import CaptchaError
from src.vision.captcha import VerificationDetector
from src.vision.inventory import CRITICAL_TEMPLATES, template_status
from src.tasks.switch_character import StarDiscovery, SwitchCharacterTask
from src.vision.matcher import TemplateMatcher
from src.vision.screen_state import is_black_frame
from src.vision.screens import find_login_start

LogFn = Callable[[str, str], None]

# Fases derivadas da ordem canônica (src/engine/sequence.py). Mantidas como
# constantes para compatibilidade; a ordem dentro de cada fase vem de
# ``sequence.group_tasks``.
ALWAYS = set(ALWAYS_TASKS)
CITY = set(CITY_TASKS)
MAP = set(MAP_TASKS)
# Map tasks sao caras; so apos cidade quieta por 1 ciclo completo.
#
# Cooldown por task cara: depois de rodar (com ou sem ação), espera N segundos
# antes de rodar de novo. Sem isso o Treino reabria os 4 campos LOGO no ciclo
# seguinte ao que já iniciou o treino (revalidação de ~2 min com "já treinando"),
# antes de ir para a coleta. Pode ser sobrescrito em config["task_cooldowns_s"].
DEFAULT_TASK_COOLDOWNS: dict[str, float] = {"train": 180.0, "upgrade": 300.0}


class InstanceWorker(threading.Thread):
    def __init__(
        self,
        instance: BlueStacksInstance,
        config: dict[str, Any],
        stop_event: threading.Event,
        log: LogFn,
        task_flags: dict[str, bool] | None = None,
        exit_when_idle: bool = False,
    ) -> None:
        super().__init__(daemon=True)
        self.instance = instance
        self.config = config
        self.stop_event = stop_event
        self.log_fn = log
        # Flags por instância (multi-instance). None = usa config["tasks"].
        self.task_flags = dict(task_flags) if task_flags is not None else None
        # Modo sequencial (--once): encerra o worker quando a rodada terminar
        # (IDLE ou coleta concluída/hibernação) para o orquestrador fechar o
        # emulador e abrir a próxima instância.
        self.exit_when_idle = bool(exit_when_idle)
        self.paused_captcha = False
        self.loops_on_character = 0
        self.idle_streak = 0
        self.city_view_ready = False
        # None = desconhecido; True = zoom aplicado; False = vista sem zoom
        self.city_zoom_on: bool | None = None
        self.switch_task = SwitchCharacterTask()
        self._idle_announced = False
        self._blocked_logged: dict[str, str] = {}
        self._task_next_run: dict[str, float] = {}
        # Hibernação pós-coleta: instante (monotonic) em que o bot acorda.
        self._hibernate_until = 0.0
        self._hibernate_requested = False
        # "gather" (coleta enviada) ou "active_gathers" (já havia coleta ativa)
        self._hibernate_cause = "gather"
        # Rotação automática pelos personagens ESTRELA (switch_characters).
        self._auto_characters = False
        self._rotation_ready = False
        self._rotation_targets: list[tuple[Any, dict[str, Any]]] = []
        self._rotation_index = 0
        self._rotation_abort = False
        self._rotation_fallback = False
        self._rotation_discovery: StarDiscovery | None = None
        self._rotation_canonical: list[tuple[Any, dict[str, Any]]] = []
        self._rotation_first_pair: tuple[Any, dict[str, Any]] | None = None
        self._cycle_incomplete_retries = 0

    def _task_cooldown(self, task_name: str) -> float:
        """Segundos de espera antes de repetir uma task cara (configurável)."""
        raw = self.config.get("task_cooldowns_s") or {}
        default = DEFAULT_TASK_COOLDOWNS.get(task_name, 0.0)
        try:
            value = raw.get(task_name, default) if isinstance(raw, dict) else default
            return max(0.0, float(value))
        except (TypeError, ValueError):
            return float(default)

    def _in_cooldown(self, task_name: str) -> bool:
        return time.monotonic() < self._task_next_run.get(task_name, 0.0)

    def _hibernate_minutes(self) -> float:
        """Minutos de hibernação sorteados na faixa configurada (0 = desligado)."""
        return pick_hibernate_minutes(self.config)

    def _hibernate_enabled(self) -> bool:
        """True se a faixa configurada permite hibernar (máximo > 0)."""
        return hibernate_enabled(self.config)

    def _hibernate_remaining(self) -> float:
        """Segundos restantes de hibernação (0 = acordado)."""
        if not self._hibernate_until:
            return 0.0
        return max(0.0, self._hibernate_until - time.monotonic())

    def _hibernate_wait_step(self) -> bool:
        """Um passo da hibernação. True = continua dormindo; False = acordou.

        Espera em fatias de até 1s para o botão Parar interromper na hora.
        """
        if not self._hibernate_until:
            return False
        remaining = self._hibernate_until - time.monotonic()
        if remaining > 0:
            self.stop_event.wait(min(remaining, 1.0))
            return True
        self._hibernate_until = 0.0
        self.idle_streak = 0
        self._idle_announced = False
        self.log("Hibernação concluída — retomando a automação.")
        return False

    def _start_hibernation(
        self, ctx: Any, minutes: float, *, cause: str = "gather"
    ) -> str:
        """Coloca o worker em hibernação; retorna o horário previsto de retomada."""
        # Garante que a hibernação começa com a cidade na tela.
        try:
            shot = ctx.shot(refresh=True)
            if not ctx.is_in_city(shot):
                ctx.go_city()
        except Exception as exc:
            self.log(f"Hibernação: não confirmei a cidade ({exc}).")
        self._hibernate_until = time.monotonic() + minutes * 60.0
        self.idle_streak = 0
        self._idle_announced = False
        resume = time.strftime("%H:%M", time.localtime(time.time() + minutes * 60.0))
        lo, hi = hibernate_range(self.config)
        span = f" (faixa {lo:g}–{hi:g} min)" if hi > lo else ""
        if cause == "active_gathers":
            self.log(
                "Coleta em andamento — nada novo a enviar agora. "
                f"Hibernando por {minutes:g} min{span} "
                f"(verifico de novo às {resume})."
            )
        else:
            self.log(
                "Coleta finalizada — de volta à cidade. "
                f"Hibernando por {minutes:g} min{span} (retomo às {resume})."
            )
        return resume

    def log(self, message: str) -> None:
        self.log_fn(self.instance.name, message)

    def _enabled(self, task_name: str, character_cfg: dict[str, Any] | None = None) -> bool:
        if task_name in {"captcha", "switch_character", "popups"}:
            # Segurança é sempre ativa: captcha/verificação e pop-ups não podem
            # ser desligados (a GUI desabilita o checkbox e o --only força true).
            return True
        char_tasks = (character_cfg or {}).get("tasks") or {}
        if task_name in char_tasks:
            return bool(char_tasks[task_name])
        if self.task_flags is not None:
            # Flags explícitas por instância: só roda o que foi habilitado.
            return bool(self.task_flags.get(task_name, False))
        return bool((self.config.get("tasks") or {}).get(task_name, True))

    def _group_tasks(self, character_cfg: dict[str, Any]):
        enabled = [
            task for task in TASKS if self._enabled(task.name, character_cfg)
        ]
        # Ordem canônica (sequence.py) — não depende da ordem de TASKS.
        return group_cycle_tasks(enabled)

    def _task_wants_zoom(self, task) -> bool:
        """A config do módulo é a única fonte de verdade do zoom."""
        return module_use_zoom(self.config, task.name)

    def _reset_city_no_zoom(self, ctx: TaskContext) -> bool:
        """Sai ao mapa e volta — revitaliza a vista padrão (sem zoom out)."""
        self.log("Resetando vista da cidade (sem zoom)...")
        try:
            ctx.go_map()
            ctx.wait(0.8)
        except Exception:
            pass
        if not ctx.go_city():
            return ctx.prepare_city_view(zoom=False)
        ctx.wait(0.5)
        ok = ctx.prepare_city_view(zoom=False)
        self.city_zoom_on = False
        return ok

    def _ensure_view_for_task(self, task, ctx: TaskContext) -> bool:
        """Aplica ou remove zoom conforme o módulo da task."""
        if task.name in ALWAYS or task.name in MAP:
            return True
        want = self._task_wants_zoom(task)
        mod = module_for_task(task.name)
        label = mod.title if mod else task.title

        if want:
            if self.city_zoom_on is True:
                return True
            self.log(f"Módulo {label}: aplicando zoom da cidade...")
            ok = ctx.prepare_city_view(zoom=True)
            if ok:
                self.city_zoom_on = True
                self.city_view_ready = True
                ctx.city_view_ready = True
            return ok

        # Sem zoom
        if self.city_zoom_on is True:
            return self._reset_city_no_zoom(ctx)
        if self.city_zoom_on is False and ctx.is_in_city():
            return True
        self.log(f"Módulo {label}: cidade sem zoom...")
        ok = ctx.prepare_city_view(zoom=False)
        if ok:
            self.city_zoom_on = False
            self.city_view_ready = True
            ctx.city_view_ready = True
        return ok

    def _log_task_blocked(self, task, ctx: TaskContext) -> None:
        """Diz POR QUE o módulo não rodou (uma vez por motivo, sem spam)."""
        reason = "condição ainda não pronta"
        try:
            from src.engine.module_requirements import blocking, module_requirements

            matcher = getattr(ctx, "matcher", None)
            reqs = module_requirements(
                task.name,
                config=self.config,
                instance_cfg=ctx.instance_cfg,
                has_template=matcher.has_template if matcher is not None else (lambda _n: False),
            )
            blockers = blocking(reqs)
            if blockers:
                reason = f"{blockers[0].label}: {blockers[0].detail}"
        except Exception:
            pass
        if self._blocked_logged.get(task.name) == reason:
            return
        self._blocked_logged[task.name] = reason
        self.log(f"… {task.title}: {reason}")

    def _raise_if_verification(self, ctx: TaskContext) -> None:
        """Pausa se a verificação aparecer antes de qualquer tarefa.

        O captcha é checado no início do ciclo pela ``CaptchaWatchTask``, mas
        pode surgir no meio (ex.: depois da coleta cidade, ao abrir o mapa ou
        antes de um módulo). Esta checagem evita que o próximo passo clique em
        cima do desafio; vale para captcha/pop-ups e para cada módulo.
        """
        checker = getattr(ctx, "is_verification", None)
        if not callable(checker):
            return
        try:
            shot = ctx.shot(refresh=True)
            if shot is None:
                return
            hit, detail = checker(shot)
            # Compartilha o instante com a guarda do tap_xy: evita repetir OCR
            # no primeiro toque logo depois desta checagem.
            try:
                ctx._captcha_guard_at = time.monotonic()
            except Exception:
                pass
        except Exception:
            return
        if hit:
            try:
                ctx.captcha_detected = True
            except Exception:
                pass
            ctx.log(
                "Verificacao detectada"
                + (f" ({detail})" if detail else "")
                + " entre módulos — bot pausado nesta instância."
            )
            try:
                ctx.save_debug_frame(shot, "verificacao")
            except Exception:
                pass
            raise CaptchaError("captcha")

    def _mark_cycle_block(self, ctx: TaskContext, reason: str) -> None:
        """Registra uma tarefa que não pôde ser avaliada neste ciclo."""
        try:
            blocks = getattr(ctx, "cycle_blocks", None)
            if blocks is None:
                blocks = []
                try:
                    setattr(ctx, "cycle_blocks", blocks)
                except Exception:
                    return
            blocks.append(str(reason))
        except Exception:
            pass

    def _run_tasks(self, tasks, ctx: TaskContext) -> tuple[bool, bool]:
        """Retorna (acted_any, city_acted) — city_acted ignora captcha/popups."""
        tasks = list(tasks)
        acted = False
        city_acted = False
        for task in tasks:
            if self.stop_event.is_set():
                break
            if self._in_cooldown(task.name):
                continue
            try:
                # Segurança antes de CADA passo (menos o próprio captcha, que
                # faz a detecção na sua can_run). Se a verificação apareceu no
                # meio do ciclo, pausa em vez de clicar no desafio.
                if task.name != "captcha":
                    self._raise_if_verification(ctx)
                if task.name in CITY and not self._ensure_view_for_task(task, ctx):
                    self.log(f"… {task.title}: vista da cidade indisponível")
                    self._mark_cycle_block(
                        ctx, f"{task.title}: vista da cidade indisponível"
                    )
                    continue
                shot = ctx.shot(refresh=True)
                if not task.can_run(shot, ctx):
                    self._log_task_blocked(task, ctx)
                    continue
                self.log(f"→ {task.title}")
                did = bool(task.run(shot, ctx))
                self._consume_zoom_lost(ctx)
                if getattr(ctx, "captcha_detected", False):
                    # A tarefa pode ter capturado a exceção do tap_xy; ainda
                    # assim nenhum toque foi enviado sobre o desafio e o
                    # worker precisa pausar.
                    raise CaptchaError("captcha")
                if did:
                    self.log(f"✓ {task.title}: ação feita")
                else:
                    self.log(f"· {task.title}: sem ação neste ciclo")
                if (
                    task.name == "gather"
                    and not did
                    and not getattr(task, "skipped_reason", None)
                ):
                    # Coleta habilitada (havia filas) e falhou sem ser "já
                    # coletando/incerta": ex.: mapa não abriu. Não é um ciclo
                    # completo para trocar de personagem.
                    self._mark_cycle_block(ctx, f"{task.title}: falhou sem confirmar")
                acted = did or acted
                if task.name in CITY and did:
                    city_acted = True
                cd = self._task_cooldown(task.name)
                if cd > 0:
                    self._task_next_run[task.name] = time.monotonic() + cd
                if task.name == "gather" and self._hibernate_enabled():
                    if did:
                        # Coleta concluiu (marcha enviada; GatherTask já voltou
                        # à cidade): sinaliza a hibernação e não roda outras
                        # tasks de mapa neste ciclo.
                        self._hibernate_cause = "gather"
                        self._hibernate_requested = True
                        break
                    if getattr(task, "skipped_reason", None) == "active_gathers":
                        # Já existe coleta em andamento: hiberna de novo e só
                        # verifica depois (não reenvia as filas).
                        self._hibernate_cause = "active_gathers"
                        self._hibernate_requested = True
                        break
                if task.name == "captcha":
                    break
            except CaptchaError:
                raise
            except Exception as exc:
                self.log(f"Falha em {task.name}: {exc}")
                self._mark_cycle_block(ctx, f"{task.name}: erro ({exc})")
                self._consume_zoom_lost(ctx)
                if getattr(ctx, "captcha_detected", False):
                    raise CaptchaError("captcha")
        return acted, city_acted

    def _consume_zoom_lost(self, ctx: TaskContext) -> None:
        """Uma task recentralizou a cidade; o próximo módulo com zoom reaplica."""
        if not getattr(ctx, "zoom_lost", False):
            return
        try:
            ctx.zoom_lost = False
        except Exception:
            pass
        self.city_zoom_on = None
        self.city_view_ready = False
        try:
            ctx.city_view_ready = False
        except Exception:
            pass
        self.log("Vista da cidade recentralizada — zoom será reaplicado se preciso.")

    # ------------------------------------------------- rotação de personagens
    def _reset_after_switch(self) -> None:
        """Zera caches por personagem após uma troca confirmada."""
        # Cooldowns são por personagem: o 2º personagem também deve tentar
        # Treino/Construções no mesmo ciclo, não herdar o cooldown do 1º.
        self._task_next_run.clear()
        self._blocked_logged.clear()
        self.loops_on_character = 0
        self.idle_streak = 0
        self._idle_announced = False
        self.city_view_ready = False
        self.city_zoom_on = None
        self._cycle_incomplete_retries = 0

    def _auto_cycle_end_ok(self, ctx: TaskContext) -> bool:
        """A tela final do ciclo precisa ser cidade ou mapa jogável.

        Carregando, painel/pop-up aberto, lista de personagens ou tela
        desconhecida = ciclo incompleto; a rotação espera e repete.
        """
        try:
            shot = ctx.shot(refresh=True)
        except Exception:
            return False
        if shot is None:
            return False
        try:
            if ctx.is_loading_screen(shot) or ctx.is_loading_or_splash(shot):
                return False
            if ctx.is_verification(shot)[0]:
                return False
            if ctx._looks_like_overlay(shot):
                return False
            return bool(ctx.is_in_city(shot) or ctx.is_on_map(shot))
        except Exception:
            return False

    def _auto_cycle_incomplete_reasons(self, ctx: TaskContext) -> list[str]:
        """Motivos para NÃO trocar de personagem ao fim deste ciclo."""
        reasons = [str(x) for x in (getattr(ctx, "cycle_blocks", None) or [])]
        if reasons:
            return reasons
        if not self._auto_cycle_end_ok(ctx):
            return ["tela final não voltou à cidade/mapa (carregando ou painel aberto)"]
        return []

    def _init_character_rotation(
        self, ctx: TaskContext, instance_cfg: dict[str, Any]
    ) -> None:
        """Lê as estrelas do jogo e garante o primeiro personagem ativo.

        Sem estrelas/lista ilegível: cai para o personagem atual (uma rodada),
        sem trocar. Falha ao confirmar uma troca: aborta a rodada (fail-closed)
        para não rodar tarefas com config do personagem errado.
        """
        old_active_id = instance_cfg.get("active_character_id")
        self._rotation_ready = True
        try:
            disc = self.switch_task.discover_stars(ctx)
            if disc is None:
                self._rotation_fallback = True
                self.log(
                    "Personagens: não consegui ler a lista — sigo só com o "
                    "personagem atual nesta rodada (sem trocar)."
                )
                try:
                    self.switch_task._close_to_city(ctx)
                except Exception:
                    pass
                return
            self._rotation_discovery = disc
            if not disc.complete or not disc.stars:
                self._rotation_fallback = True
                if not disc.complete:
                    self.log(
                        "Personagens: a lista de estrelas não fechou com a "
                        "contagem exibida — não vou trocar; sigo só com o "
                        "personagem atual nesta rodada."
                    )
                else:
                    self.log(
                        "Personagens: nenhum personagem ESTRELA marcado — sigo "
                        "só com o personagem atual nesta rodada (sem trocar)."
                    )
                return

            active_star = (
                disc.active
                if disc.active is not None and disc.active.is_star
                else None
            )
            names = [
                card.name or f"Estrela {idx + 1}"
                for idx, card in enumerate(disc.stars)
            ]
            entries = sync_star_characters(
                instance_cfg,
                names,
                active_name=active_star.name if active_star is not None else None,
            )
            canonical = list(zip(disc.stars, entries))
            self._rotation_canonical = list(canonical)
            self._rotation_first_pair = canonical[0]
            first_card, first_entry = canonical[0]
            first_label = first_entry.get("label")

            active_index: int | None = None
            if active_star is not None:
                for idx, (card, _entry) in enumerate(canonical):
                    if active_star.same_as(card):
                        active_index = idx
                        break

            if active_index is not None:
                # A estrela ativa é processada ANTES de qualquer troca. A ordem
                # segue a partir dela e, no fim, o bot volta para a primeira
                # estrela da lista (a "primeira" do pedido).
                rotated = canonical[active_index:] + canonical[:active_index]
                self._rotation_targets = rotated
                self._rotation_index = 0
                active_entry = rotated[0][1]
                instance_cfg["active_character_id"] = active_entry.get("id")
                self._reset_after_switch()
                order = " → ".join(
                    str(entry.get("label") or entry.get("id"))
                    for _card, entry in rotated
                )
                self.log(
                    f"Personagens: rotação ESTRELA ({len(rotated)}): {order} "
                    f"→ volta a {first_label}."
                )
                extra = (
                    ""
                    if active_index == 0
                    else " (não é o primeiro da lista; começo por ele)"
                )
                self.log(
                    f"Personagens: {active_entry.get('label')} já está ativo "
                    f"(✓ verde) e é ESTRELA{extra} — rodo as tarefas dele "
                    "antes de trocar."
                )
                return

            # Ativo normal/desconhecido: aí sim é preciso trocar para a
            # primeira estrela antes de qualquer tarefa.
            self._rotation_targets = list(canonical)
            self._rotation_index = 0
            order = " → ".join(
                str(entry.get("label") or entry.get("id"))
                for _card, entry in canonical
            )
            self.log(
                f"Personagens: rotação ESTRELA ({len(canonical)}): {order} "
                f"→ volta a {first_label}."
            )
            who = (
                active_star.name if active_star is not None else "desconhecido/não-estrela"
            )
            self.log(
                f"Personagens: ativo atual = {who}; não está entre as ESTRELAS "
                f"lidas — trocando para a primeira "
                f"ESTRELA ({first_card.name or first_label}) antes das tarefas..."
            )
            if self.switch_task.switch_to(ctx, first_card, verify=True):
                instance_cfg["active_character_id"] = first_entry.get("id")
                self._reset_after_switch()
                self.log(
                    f"Personagens: primeiro ESTRELA ativo: {first_entry.get('label')}. "
                    "Iniciando o ciclo."
                )
                return

            self._rotation_targets = []
            self._rotation_canonical = []
            self._rotation_first_pair = None
            self._rotation_abort = True
            if active_star is None and old_active_id:
                instance_cfg["active_character_id"] = old_active_id
            self.log(
                "Personagens: não confirmei a troca para o primeiro ESTRELA — "
                "encerro a rodada sem rodar tarefas no personagem incerto."
            )
        except CaptchaError:
            instance_cfg["active_character_id"] = old_active_id
            self._rotation_targets = []
            self._rotation_canonical = []
            self._rotation_first_pair = None
            self._rotation_ready = False
            raise
        except Exception:
            instance_cfg["active_character_id"] = old_active_id
            self._rotation_targets = []
            self._rotation_canonical = []
            self._rotation_first_pair = None
            self._rotation_ready = False
            raise

    def _advance_character_rotation(
        self,
        ctx: TaskContext,
        instance_cfg: dict[str, Any],
        current_label: str,
    ) -> str:
        """Depois de um ciclo: troca para a próxima estrela ou volta à primeira.

        Retorna ``"switched"`` (próximo ativo), ``"finished"`` (primeiro
        reativado; todos passaram) ou ``"abort"`` (troca não confirmada).
        """
        targets = self._rotation_targets
        if not targets:
            return "finished"
        total = len(targets)
        if self._rotation_index + 1 < total:
            next_index = self._rotation_index + 1
            card, entry = targets[next_index]
            self.log(
                f"Personagens: ciclo de {current_label} concluído. Próximo "
                f"ESTRELA: {entry.get('label')} ({next_index + 1}/{total})."
            )
            if not self.switch_task.switch_to(ctx, card, verify=True):
                self._rotation_abort = True
                self.log(
                    f"Personagens: falha ao trocar para {entry.get('label')} — "
                    "encerro a rodada sem rodar tarefas no personagem incerto."
                )
                return "abort"
            self._rotation_index = next_index
            instance_cfg["active_character_id"] = entry.get("id")
            self._reset_after_switch()
            self.log(
                f"Personagens: ativo agora {entry.get('label')} "
                f"({next_index + 1}/{total}) — troca confirmada pelo ✓ verde."
            )
            return "switched"

        # "Primeira" = primeira da lista do jogo (não necessariamente o alvo
        # atual, quando a rotação começou pela estrela que já estava ativa).
        first_pair = getattr(self, "_rotation_first_pair", None) or targets[0]
        first_card, first_entry = first_pair
        self.log(
            f"Personagens: ciclo de {current_label} concluído. Voltando ao "
            f"primeiro ESTRELA ({first_entry.get('label')})..."
        )
        if not self.switch_task.switch_to(ctx, first_card, verify=True):
            self._rotation_abort = True
            self.log(
                "Personagens: não confirmei a volta ao primeiro ESTRELA — "
                "encerro a rodada sem seguir no personagem incerto."
            )
            return "abort"
        canonical = getattr(self, "_rotation_canonical", None) or []
        if canonical:
            # Próxima rodada (modo paralelo/sem --once) recomeça pela primeira.
            self._rotation_targets = list(canonical)
        self._rotation_index = 0
        instance_cfg["active_character_id"] = first_entry.get("id")
        self._reset_after_switch()
        self.log(
            f"Personagens: todos os {total} personagem(ns) ESTRELA passaram; "
            f"primeiro reativado: {first_entry.get('label')}."
        )
        return "finished"

    def run(self) -> None:
        from src.adb.ldplayer import adb_path_from_config

        instance_cfg = (self.config.get("instances") or {}).get(self.instance.name) or {}
        ensure_characters(instance_cfg)
        serial = instance_serial(self.instance, self.config)
        device = AdbDevice(
            adb_path_from_config(self.config),
            serial,
            timeout=20,
            input_backend=str(self.config.get("input_backend", "win32")),
            window_title=self.instance.display_name,
        )
        matcher = TemplateMatcher(
            self.config.get("game_language", "pt"),
            float(self.config.get("match_threshold", 0.82)),
        )
        self.log(f"Conectando {serial} ({self.instance.resolution_label})")
        if not self.instance.is_landscape:
            self.log("Resolução em retrato. Recomendado: 1280x720 paisagem, DPI 240.")
        else:
            self.log("Resolucao landscape OK - usando layout 1280x720 + templates.")
        try:
            from src.adb.ldplayer import ensure_display_matches_adb

            rec_w = int(self.config.get("recommended_width", 1280))
            rec_h = int(self.config.get("recommended_height", 720))
            rec_dpi = int(self.config.get("recommended_dpi", 240))
            self.log("Alinhando janela ao ADB (sem reiniciar a instância)...")
            messages = ensure_display_matches_adb(
                self.instance,
                self.config,
                width=rec_w,
                height=rec_h,
                dpi=rec_dpi,
                reboot_if_needed=False,
                apply_android_resolution=False,
                log=None,
            )
            for msg in messages:
                self.log(msg)
        except Exception as exc:
            self.log(f"Aviso ao alinhar display: {exc}")
        # O emulador pode levar dezenas de segundos para subir. Espera o ADB
        # e o boot do Android em vez de falhar na primeira tentativa.
        boot_timeout = float(self.config.get("adb_boot_timeout_s", 90))
        deadline = time.time() + max(5.0, boot_timeout)
        online_at: float | None = None
        ready = False
        while time.time() < deadline and not self.stop_event.is_set():
            try:
                device.connect()
            except AdbError as exc:
                self.log(f"Aguardando ADB: {exc}")
            if device.ensure_online():
                if online_at is None:
                    online_at = time.time()
                    self.log("ADB online. Aguardando boot do Android...")
                if device.boot_completed():
                    ready = True
                    break
                if time.time() - online_at > 30:
                    self.log("ADB online, mas boot_completed não confirmado — seguindo mesmo assim.")
                    ready = True
                    break
            self.stop_event.wait(3)
        if not ready:
            self.log(
                "Instância não ficou online a tempo. Verifique se o ADB debug do "
                "LDPlayer está ativado (conexão local) e se a porta está correta."
            )
            return

        # Confirma screenshot = resolução alvo
        try:
            shot = device.screenshot()
            if is_black_frame(shot):
                self.log(
                    "Tela preta — possível bloqueio de tela do LDPlayer. "
                    "Tentando acordar/desbloquear..."
                )
                for _ in range(3):
                    self.log(device.wake_up())
                    self.stop_event.wait(2.0)
                    shot = device.screenshot()
                    if not is_black_frame(shot):
                        self.log("Tela voltou.")
                        break
                if is_black_frame(shot):
                    self.log(
                        "Ainda preta após acordar. Verifique o LDPlayer: pode estar "
                        "com tela bloqueada ou minimizada."
                    )
            sh, sw = shot.shape[:2]
            self.log(f"Screenshot ADB: {sw}x{sh}")
            if sw != int(self.config.get("recommended_width", 1280)) or sh != int(
                self.config.get("recommended_height", 720)
            ):
                self.log(
                    f"Aviso: ADB {sw}x{sh} ≠ "
                    f"{self.config.get('recommended_width', 1280)}x"
                    f"{self.config.get('recommended_height', 720)} — "
                    "marque pontos de novo após o resize."
                )
        except Exception as exc:
            self.log(f"Screenshot inicial falhou: {exc}")

        # Inventário de templates — sem PNG o mapa e boa parte do HUD ficam cegos
        status = template_status(matcher, CRITICAL_TEMPLATES)
        self.log(f"Templates criticos: {status.ratio} presentes.")
        if status.missing:
            self.log(
                "FALTAM templates: "
                + ", ".join(status.missing)
                + ". Use a GUI (Capturar/Recortar) em src/assets/"
                + str(self.config.get("game_language", "pt"))
                + "/. Sem search/gather/march o mapa fica desligado."
            )
        works = []
        if (instance_cfg.get("building_points") or {}):
            works.append("prédios calibrados")
        works.append("coleta na cidade (ícones das bolhas embutidos)")
        works.append("upgrade por seta verde")
        works.append("ajuda da aliança (aperto de mão)")
        works.append("zoom/cliques Win32")
        self.log("Sem templates ainda funciona: " + ", ".join(works))

        self._auto_characters = bool(instance_cfg.get("switch_characters"))
        chars = enabled_characters(instance_cfg)
        self.log(
            f"{len(chars)} personagem(ns) na config. Troca automática: "
            + (
                "ON — só personagens ESTRELA (Perfil → Configurações → "
                "Personagens); volta ao primeiro ao final da rodada."
                if self._auto_characters
                else "OFF — processa apenas o personagem ativo."
            )
        )
        current = active_character(instance_cfg)
        self.log(f"Ativo: {character_summary(current)}")
        # Mostra a ordem que será seguida nesta instância (segurança → cidade →
        # mapa → coleta). Ajuda a conferir a sequência no log e nos testes.
        enabled_order = {
            task.name: self._enabled(task.name, current) for task in TASKS
        }
        self.log(f"Ordem do ciclo: {plan_line(enabled_order)}")

        idle_after = max(1, int(self.config.get("idle_after_cycles", 2)))
        if self.exit_when_idle:
            # Rodada sequencial: exige 3 ciclos ociosos para encerrar. Dá mais
            # uma chance quando um boot a frio causa timeout de ADB/tela.
            idle_after = max(idle_after, 3)
        idle_sleep = float(self.config.get("idle_sleep_s", 45))
        loop_sleep = float(self.config.get("loop_sleep_s", 2.5))

        while not self.stop_event.is_set():
            sleep_s = loop_sleep
            # Hibernação pós-coleta: dorme sem tocar no emulador e acorda a
            # cada 1s para que o botão Parar tenha efeito imediato.
            if self._hibernate_until and self._hibernate_wait_step():
                continue
            try:
                if not device.is_online():
                    self.log("Instância offline. Tentando reconectar...")
                    device.connect()
                    self.stop_event.wait(3)
                    continue

                current = active_character(instance_cfg)
                effective = apply_character(instance_cfg, current)
                effective["switch_wait_s"] = instance_cfg.get("switch_wait_s", 120)

                ctx = TaskContext(
                    device=device,
                    matcher=matcher,
                    config=self.config,
                    instance_cfg=effective,
                    log=self.log,
                )
                ctx.stop_event = self.stop_event
                ctx.city_view_ready = self.city_view_ready

                screenshot = device.screenshot()
                ctx.last_screenshot = screenshot
                acted = False
                city_acted = False

                # Tela de login: o OCR não lê "Toque para Iniciar" (texto
                # estilizado sobre cenas animadas), então usamos template.
                # Sem isso o worker rodava as tarefas no login e tocava no
                # ícone de diagnóstico de rede (topo-direita), confundido com
                # o widget de marchas.
                login_pt = find_login_start(
                    screenshot,
                    game_language=str(self.config.get("game_language", "pt")),
                )
                if login_pt is not None:
                    self.log(
                        f"Tela de login — toquei em 'Toque para Iniciar' "
                        f"({login_pt[0]},{login_pt[1]})."
                    )
                    try:
                        device.tap(login_pt[0], login_pt[1])
                    except Exception as exc:
                        self.log(f"Falha ao tocar no login: {exc}")
                    self.city_view_ready = False
                    self.stop_event.wait(max(3.0, loop_sleep))
                    continue

                if ctx.is_loading_or_splash(screenshot):
                    self.log("Jogo carregando — aguardando entrar na cidade...")
                    self.city_view_ready = False
                    self.stop_event.wait(max(3.0, loop_sleep))
                    continue

                # Troca automática: descobre as ESTRELAS uma vez por visita e
                # garante o primeiro personagem ativo antes de rodar o ciclo.
                # O `continue` reconstrói `ctx` com a config do personagem certo.
                if self._auto_characters and not self._rotation_ready:
                    self._init_character_rotation(ctx, instance_cfg)
                    if self._rotation_abort:
                        break
                    self.stop_event.wait(loop_sleep)
                    continue

                always, city_tasks, map_tasks = self._group_tasks(current)
                cycle_complete = False
                try:
                    a1, _ = self._run_tasks(always, ctx)
                    acted = a1 or acted
                    # Ciclo definido: ajuda → coleta cidade → treino → demais
                    # módulos (cidade) → mapa (escoteiros/bárbaros) → coleta.
                    # Cada módulo aplica/remove zoom sob demanda.
                    a2, city_acted = self._run_tasks(city_tasks, ctx)
                    acted = a2 or acted
                    if map_tasks:
                        # Segurança/limpeza leve entre fases: antes de ir ao
                        # mapa, confere captcha e fecha pop-ups que tenham
                        # aparecido durante a cidade.
                        a_sec, _ = self._run_tasks(always, ctx)
                        acted = a_sec or acted
                    a3, _ = self._run_tasks(map_tasks, ctx)
                    acted = a3 or acted
                    cycle_complete = True
                except CaptchaError:
                    self._wait_captcha(device, matcher)
                    self.stop_event.wait(loop_sleep)
                    continue

                if getattr(ctx, "city_view_ready", False):
                    self.city_view_ready = True

                # ---- ciclo completo DE VERDADE antes de trocar de personagem ----
                # Tarefa bloqueada por vista/pop-up/carregamento ou exceção conta
                # como ciclo incompleto: repete no MESMO personagem e só troca
                # depois que todas as tarefas do ciclo foram avaliadas e a tela
                # voltou para cidade/mapa.
                if (
                    self._auto_characters
                    and self._rotation_targets
                    and cycle_complete
                ):
                    reasons = self._auto_cycle_incomplete_reasons(ctx)
                    if reasons:
                        self._cycle_incomplete_retries += 1
                        try:
                            max_retries = max(
                                1, int(self.config.get("character_cycle_max_retries", 3) or 3)
                            )
                        except (TypeError, ValueError):
                            max_retries = 3
                        lbl = str(
                            current.get("label") or current.get("id") or "personagem"
                        )
                        detail = "; ".join(reasons)
                        if self._cycle_incomplete_retries >= max_retries:
                            self.log(
                                f"Personagens: ciclo em {lbl} incompleto após "
                                f"{self._cycle_incomplete_retries} tentativa(s) — "
                                f"{detail}. Encerro a rodada SEM trocar de personagem."
                            )
                            self._rotation_abort = True
                            break
                        self.log(
                            f"Personagens: ciclo em {lbl} incompleto — {detail}. "
                            "NÃO troco; repito as tarefas neste personagem "
                            f"({self._cycle_incomplete_retries}/{max_retries})."
                        )
                        self.idle_streak = 0
                        self._idle_announced = False
                        try:
                            wait_s = float(
                                self.config.get("character_retry_wait_s", 4) or 4
                            )
                        except (TypeError, ValueError):
                            wait_s = 4.0
                        self.stop_event.wait(max(1.0, wait_s))
                        continue
                    self._cycle_incomplete_retries = 0

                # ---- rotação automática pelos personagens ESTRELA ----
                # Só avança depois de um ciclo completo. `switched` continua no
                # próximo personagem; `finished` reativou o primeiro e segue
                # para o encerramento normal da rodada.
                rotation_result = ""
                if (
                    self._auto_characters
                    and self._rotation_targets
                    and cycle_complete
                ):
                    rotation_result = self._advance_character_rotation(
                        ctx,
                        instance_cfg,
                        str(current.get("label") or current.get("id") or "personagem"),
                    )
                    if rotation_result == "switched":
                        self.stop_event.wait(loop_sleep)
                        continue
                    if rotation_result == "abort":
                        break

                if self._hibernate_requested:
                    self._hibernate_requested = False
                    minutes = self._hibernate_minutes()
                    if self.exit_when_idle and self._hibernate_enabled():
                        # Modo sequencial: não dorme com o emulador aberto.
                        # Garante a cidade (se possível) e encerra a rodada;
                        # o orquestrador fecha a instância e faz a pausa.
                        try:
                            shot = ctx.shot(refresh=True)
                            if not ctx.is_in_city(shot):
                                ctx.go_city()
                        except Exception:
                            pass
                        cause = self._hibernate_cause
                        self._hibernate_cause = "gather"
                        extra = (
                            " (coleta já em andamento)"
                            if cause == "active_gathers"
                            else ""
                        )
                        self.log(
                            f"Rodada concluída{extra} — encerrando worker para "
                            "fechar o emulador."
                        )
                        break
                    if minutes > 0:
                        self._start_hibernation(
                            ctx, minutes, cause=self._hibernate_cause
                        )
                        self._hibernate_cause = "gather"
                        self.stop_event.wait(loop_sleep)
                        continue

                # Modo sequencial: o ciclo inteiro (incluindo a coleta, que é o
                # último módulo) terminou. Finaliza a instância para o
                # orquestrador fechar o emulador e ir para a próxima — mesmo
                # quando a coleta não agiu (sem filas, incerta ou falhou).
                # Com personagens ESTRELA, isso só acontece depois de todos
                # passarem e o primeiro estar reativado e confirmado.
                if self.exit_when_idle and cycle_complete:
                    if not self._auto_characters:
                        self.log(
                            "Ciclo completo — encerrando worker para fechar o "
                            "emulador."
                        )
                        break
                    if not self._rotation_targets:
                        self.log(
                            "Personagem atual concluído (sem rotação ESTRELA) — "
                            "encerrando worker para fechar o emulador."
                        )
                        break
                    if rotation_result == "finished":
                        self.log(
                            "Roleta ESTRELA completa: todos passaram, primeiro "
                            "reativado — encerrando worker para fechar o emulador."
                        )
                        break

                if acted:
                    self.idle_streak = 0
                    self._idle_announced = False
                    self.loops_on_character += 1
                    self.log(
                        f"Ciclo OK ({character_summary(current)}, "
                        f"loop {self.loops_on_character})"
                    )
                else:
                    self.idle_streak += 1
                    if self.exit_when_idle and self.idle_streak >= idle_after:
                        self.log(
                            f"Tarefas concluídas em {character_summary(current)} — "
                            "encerrando worker para fechar o emulador."
                        )
                        break
                    if self.idle_streak >= idle_after:
                        if not self._idle_announced:
                            self.log(
                                f"IDLE - sem trabalho pendente "
                                f"({character_summary(current)}). "
                                f"Dormindo {idle_sleep:.0f}s."
                            )
                            self._idle_announced = True
                        else:
                            self.log(
                                f"Ainda IDLE ({character_summary(current)}, "
                                f"streak {self.idle_streak})."
                            )
                        sleep_s = idle_sleep
                    else:
                        self.log(
                            f"Ciclo sem ação ({character_summary(current)}, "
                            f"idle {self.idle_streak}/{idle_after})"
                        )

            except AdbError as exc:
                self.log(f"Erro ADB: {exc}")
            except CaptchaError:
                if self._auto_characters:
                    # Captcha no meio de uma troca: esquece a rotação e, ao
                    # retomar, relê o personagem realmente ativo antes de
                    # qualquer tarefa.
                    self._rotation_ready = False
                    self._rotation_targets = []
                    self.log(
                        "Verificação detectada durante a troca de personagens — "
                        "rotação será relida após a pausa."
                    )
                self._wait_captcha(device, matcher)
                self.stop_event.wait(loop_sleep)
            except Exception as exc:
                self.log(f"Erro: {exc}")
            self.stop_event.wait(sleep_s)

        self.log("Worker parado.")

    def _persist_building_points(
        self,
        instance_cfg: dict[str, Any],
        ctx: TaskContext,
        character: dict[str, Any],
    ) -> None:
        pts = ctx.instance_cfg.get("building_points")
        if not isinstance(pts, dict) or not pts:
            return
        instance_cfg["building_points"] = dict(pts)
        # personagem ativo tambem, se existir lista
        chars = instance_cfg.get("characters") or []
        cid = character.get("id") or instance_cfg.get("active_character_id")
        for ch in chars:
            if ch.get("id") == cid:
                ch["building_points"] = dict(pts)
                break
        try:
            save_config(self.config)
            self.log("Pontos de predios auto-scan salvos no config.")
        except Exception as exc:
            self.log(f"Falha ao salvar building_points: {exc}")

    def _wait_captcha(self, device: AdbDevice, matcher: TemplateMatcher) -> None:
        self.paused_captcha = True
        detector = VerificationDetector(matcher)
        self.log("PAUSADO: verificação/captcha na tela. Resolva manualmente no emulador.")
        misses = 0
        while not self.stop_event.is_set():
            self.stop_event.wait(5)
            try:
                shot = device.screenshot()
            except AdbError:
                continue
            hit, _detail = detector.check(shot)
            if not hit:
                misses += 1
                if misses >= 2:
                    self.log("Verificação sumiu. Retomando.")
                    self.paused_captcha = False
                    break
                # OCR pode falhar numa leitura; confirma na próxima antes de
                # voltar a clicar (direção segura: fica mais tempo pausado).
                self.log(
                    "Verificação não detectada — confirmando na próxima leitura..."
                )
                continue
            misses = 0
            self.log("Ainda em verificação. Aguardando você resolver...")
