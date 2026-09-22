from __future__ import annotations

import threading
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
    next_character,
)
from src.engine.modules import module_for_task, module_use_zoom
from src.tasks import TASKS
from src.tasks.base import TaskContext
from src.tasks.popups import CaptchaError
from src.tasks.switch_character import SwitchCharacterTask
from src.vision.matcher import TemplateMatcher

LogFn = Callable[[str, str], None]

ALWAYS = {"captcha", "popups"}
CITY = {
    "heal",
    "city_collect",
    "upgrade",
    "research",
    "train",
    "quests",
    "vip_tavern",
    "alliance",
}
MAP = {"scout", "gather", "barbarians"}
# Map tasks sao caras; so apos cidade quieta por 1 ciclo completo.


class InstanceWorker(threading.Thread):
    def __init__(
        self,
        instance: BlueStacksInstance,
        config: dict[str, Any],
        stop_event: threading.Event,
        log: LogFn,
    ) -> None:
        super().__init__(daemon=True)
        self.instance = instance
        self.config = config
        self.stop_event = stop_event
        self.log_fn = log
        self.paused_captcha = False
        self.loops_on_character = 0
        self.idle_streak = 0
        self.city_view_ready = False
        # None = desconhecido; True = zoom aplicado; False = vista sem zoom
        self.city_zoom_on: bool | None = None
        self.switch_task = SwitchCharacterTask()
        self._idle_announced = False

    def log(self, message: str) -> None:
        self.log_fn(self.instance.name, message)

    def _enabled(self, task_name: str, character_cfg: dict[str, Any] | None = None) -> bool:
        if task_name in {"captcha", "switch_character"}:
            return True
        char_tasks = (character_cfg or {}).get("tasks") or {}
        if task_name in char_tasks:
            return bool(char_tasks[task_name])
        return bool((self.config.get("tasks") or {}).get(task_name, True))

    def _group_tasks(self, character_cfg: dict[str, Any]):
        always, city, map_tasks = [], [], []
        for task in TASKS:
            if not self._enabled(task.name, character_cfg):
                continue
            if task.name in ALWAYS:
                always.append(task)
            elif task.name in CITY:
                city.append(task)
            elif task.name in MAP:
                map_tasks.append(task)
        return always, city, map_tasks

    def _task_wants_zoom(self, task) -> bool:
        if getattr(task, "use_city_zoom", None) is not None:
            # Config do módulo sobrescreve o default da classe
            return module_use_zoom(self.config, task.name)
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
                ctx.city_view_ready = True  # type: ignore[attr-defined]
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
            ctx.city_view_ready = True  # type: ignore[attr-defined]
        return ok

    def _run_tasks(self, tasks, ctx: TaskContext) -> tuple[bool, bool]:
        """Retorna (acted_any, city_acted) — city_acted ignora captcha/popups."""
        acted = False
        city_acted = False
        for task in tasks:
            if self.stop_event.is_set():
                break
            try:
                if task.name in CITY and not self._ensure_view_for_task(task, ctx):
                    self.log(f"… {task.title}: vista da cidade indisponível")
                    continue
                shot = ctx.shot(refresh=True)
                if not task.can_run(shot, ctx):
                    if task.name in {"train", "gather", "upgrade"}:
                        self.log(f"… {task.title}: condição ainda não pronta")
                    continue
                self.log(f"→ {task.title}")
                did = bool(task.run(shot, ctx))
                if did:
                    self.log(f"✓ {task.title}: ação feita")
                else:
                    self.log(f"· {task.title}: sem ação neste ciclo")
                acted = did or acted
                if task.name in CITY and did:
                    city_acted = True
                if task.name == "captcha":
                    break
            except CaptchaError:
                raise
            except Exception as exc:
                self.log(f"Falha em {task.name}: {exc}")
        return acted, city_acted

    def run(self) -> None:
        from src.adb.ldplayer import adb_path_from_config

        instance_cfg = (self.config.get("instances") or {}).get(self.instance.name) or {}
        ensure_characters(instance_cfg)
        serial = instance_serial(self.instance, self.config)
        device = AdbDevice(
            adb_path_from_config(self.config),
            serial,
            timeout=12,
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
            for msg in ensure_display_matches_adb(
                self.instance,
                self.config,
                width=rec_w,
                height=rec_h,
                dpi=rec_dpi,
                reboot_if_needed=False,
                apply_android_resolution=False,
                log=self.log,
            ):
                pass
        except Exception as exc:
            self.log(f"Aviso ao alinhar display: {exc}")
        try:
            device.connect()
        except AdbError as exc:
            self.log(f"Falha ao conectar ADB: {exc}")
            return
        if not device.ensure_online():
            self.log("ADB conectou mas device nao ficou online.")
            return

        # Confirma screenshot = resolução alvo
        try:
            shot = device.screenshot()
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

        # Inventario de templates — sem PNG o mapa e boa parte do HUD ficam cegos
        critical = [
            "close",
            "confirm",
            "claim",
            "upgrade",
            "search",
            "gather",
            "march",
            "alliance_help",
            "quest",
            "heal",
            "map_button",
        ]
        present = [n for n in critical if matcher.has_template(n)]
        missing = [n for n in critical if n not in present]
        self.log(f"Templates criticos: {len(present)}/{len(critical)} presentes.")
        if missing:
            self.log(
                "FALTAM templates: "
                + ", ".join(missing)
                + ". Use a GUI (Capturar/Recortar) em src/assets/pt/. "
                "Sem search/gather/march o mapa fica desligado."
            )
        works = []
        if (instance_cfg.get("building_points") or {}):
            works.append("prédios calibrados")
        works.append("coleta por bolhas/cor")
        works.append("upgrade por seta verde")
        works.append("ajuda por badge")
        works.append("zoom/cliques Win32")
        self.log("Sem templates ainda funciona: " + ", ".join(works))

        chars = enabled_characters(instance_cfg)
        self.log(
            f"{len(chars)} personagem(ns). "
            f"Troca automática: {'ON' if instance_cfg.get('switch_characters') else 'OFF'}"
        )
        current = active_character(instance_cfg)
        self.log(f"Ativo: {character_summary(current)}")

        idle_after = max(1, int(self.config.get("idle_after_cycles", 2)))
        idle_sleep = float(self.config.get("idle_sleep_s", 45))
        loop_sleep = float(self.config.get("loop_sleep_s", 2.5))

        while not self.stop_event.is_set():
            sleep_s = loop_sleep
            try:
                if not device.is_online():
                    self.log("Instância offline. Tentando reconectar...")
                    device.connect()
                    self.stop_event.wait(3)
                    continue

                current = active_character(instance_cfg)
                effective = apply_character(instance_cfg, current)
                effective["_request_switch"] = bool(instance_cfg.get("_request_switch"))
                effective["_switch_target"] = instance_cfg.get("_switch_target")
                effective["switch_wait_s"] = instance_cfg.get("switch_wait_s", 25)

                ctx = TaskContext(
                    device=device,
                    matcher=matcher,
                    config=self.config,
                    instance_cfg=effective,
                    log=self.log,
                )
                ctx.stop_event = self.stop_event  # type: ignore[attr-defined]
                ctx.city_view_ready = self.city_view_ready  # type: ignore[attr-defined]

                screenshot = device.screenshot()
                ctx.last_screenshot = screenshot
                acted = False
                city_acted = False

                if ctx.is_loading_screen(screenshot):
                    self.log("Jogo carregando — aguardando entrar na cidade...")
                    self.city_view_ready = False
                    self.stop_event.wait(max(3.0, loop_sleep))
                    continue

                if effective.get("_request_switch"):
                    try:
                        acted = self.switch_task.run(screenshot, ctx) or acted
                        if ctx.instance_cfg.get("_switch_done"):
                            target = instance_cfg.get("_switch_target") or {}
                            instance_cfg["active_character_id"] = target.get("id")
                            instance_cfg["_request_switch"] = False
                            instance_cfg["_switch_target"] = None
                            instance_cfg["_switch_done"] = False
                            self.loops_on_character = 0
                            self.idle_streak = 0
                            self._idle_announced = False
                            self.city_view_ready = False
                            self.city_zoom_on = None
                            self.log(f"Personagem ativo agora: {character_summary(target)}")
                    except CaptchaError:
                        self._wait_captcha(device, matcher)
                    self.stop_event.wait(loop_sleep)
                    continue

                always, city_tasks, map_tasks = self._group_tasks(current)
                try:
                    a1, _ = self._run_tasks(always, ctx)
                    acted = a1 or acted
                    # Cada módulo de cidade aplica/remove zoom sob demanda
                    a2, city_acted = self._run_tasks(city_tasks, ctx)
                    acted = a2 or acted

                    # Mapa so quando a cidade nao fez trabalho neste ciclo.
                    if not city_acted:
                        a3, _ = self._run_tasks(map_tasks, ctx)
                        acted = a3 or acted
                except CaptchaError:
                    self._wait_captcha(device, matcher)
                    self.stop_event.wait(loop_sleep)
                    continue

                if getattr(ctx, "city_view_ready", False):
                    self.city_view_ready = True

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

                if self._should_switch(instance_cfg):
                    nxt = next_character(instance_cfg)
                    if nxt is not None:
                        self.log(
                            f"Ciclo completo em {character_summary(current)}. "
                            f"Próximo: {character_summary(nxt)}"
                        )
                        instance_cfg["_request_switch"] = True
                        instance_cfg["_switch_target"] = nxt
                        instance_cfg["_switch_done"] = False
                        self._idle_announced = False

            except AdbError as exc:
                self.log(f"Erro ADB: {exc}")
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

    def _should_switch(self, instance_cfg: dict[str, Any]) -> bool:
        if not instance_cfg.get("switch_characters"):
            return False
        if len(enabled_characters(instance_cfg)) < 2:
            return False
        limit = max(1, int(instance_cfg.get("loops_per_character", 8)))
        if self.loops_on_character >= limit:
            return True
        idle_limit = max(2, int(self.config.get("idle_after_cycles", 2)))
        return self.idle_streak >= idle_limit

    def _wait_captcha(self, device: AdbDevice, matcher: TemplateMatcher) -> None:
        self.paused_captcha = True
        while not self.stop_event.is_set():
            self.stop_event.wait(5)
            try:
                shot = device.screenshot()
            except AdbError:
                continue
            if matcher.find_any(shot, ["captcha", "verify", "verification"]) is None:
                self.log("Verificação sumiu. Retomando.")
                self.paused_captcha = False
                break
            self.log("Ainda em verificação. Aguardando você resolver...")
