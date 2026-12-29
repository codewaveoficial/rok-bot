"""Modo sequencial: processa UMA instância LDPlayer por vez.

Fluxo de cada rodada (uma visita por instância habilitada):

1. Abre a instância no LDPlayer (se ainda estiver fechada) e espera o ADB/boot.
2. Abre o Rise of Kingdoms e, se aparecer "Toque para Iniciar", toca para entrar.
3. Roda o worker da instância em modo ``--once``: um ciclo completo
   (ajuda → coleta cidade → treino → demais módulos → coleta). Ao fim do
   ciclo (ou da coleta), o worker encerra.
4. Fecha a instância (``ldconsole quit``) e passa para a próxima.
5. Depois de todas, sorteia um tempo entre ``gather_hibernate_minutes`` e
   ``gather_hibernate_max_minutes``, espera com os emuladores fechados e
   recomeça a rodada.

Assim só existe um emulador aberto por vez, reduzindo carga e conflitos.
"""

from __future__ import annotations

import subprocess
import threading
import time
from typing import Any, Callable

from src.adb.device import AdbDevice
from src.adb.game import find_rok_package
from src.adb.ldplayer import (
    EmulatorInstance,
    adb_path_from_config,
    instance_serial,
    launch_instance,
    quit_instance,
)
from src.proc import hidden_kwargs
from src.engine.hibernation import hibernate_range, pick_hibernate_minutes
from src.vision.screens import (
    find_login_start,
    is_login_screen,
    login_text_indicates,
    screen_says_loading,
)

LogFn = Callable[[str, str], None]
WorkerRunner = Callable[[EmulatorInstance, "str | None", float], None]


# --------------------------------------------------------------------- ADB
def _adb_run(adb_path: str, args: list[str], timeout: int = 15) -> str:
    try:
        cp = subprocess.run(
            [adb_path, *args],
            capture_output=True,
            timeout=timeout,
            check=False,
            **hidden_kwargs(),
        )
    except Exception as exc:
        return str(exc)
    out = cp.stdout.decode("utf-8", errors="ignore")
    err = cp.stderr.decode("utf-8", errors="ignore")
    return out.strip() or err.strip()


def _rok_in_foreground(adb_path: str, serial: str) -> bool:
    """True se o foco atual do Android é o Rise of Kingdoms (ou Lilith)."""
    out = _adb_run(adb_path, ["-s", serial, "shell", "dumpsys", "window"], timeout=20)
    low = out.lower()
    for line in low.splitlines():
        if ("mcurrentfocus" in line or "mfocusedapp" in line) and (
            "roc" in line or "lilith" in line or "harry.engine" in line
        ):
            return True
    return False


def _tap_adb(adb_path: str, serial: str, x: int, y: int) -> None:
    _adb_run(
        adb_path,
        ["-s", serial, "shell", "input", "tap", str(int(x)), str(int(y))],
        timeout=12,
    )


def _resolve_launch_component(adb_path: str, serial: str, pkg: str) -> str | None:
    """Retorna 'pacote/atividade' da launcher activity do RoK (ou None)."""
    out = _adb_run(
        adb_path,
        ["-s", serial, "shell", "cmd", "package", "resolve-activity", "--brief", pkg],
        timeout=15,
    )
    for line in reversed([ln.strip() for ln in out.splitlines() if ln.strip()]):
        if "/" in line and pkg in line and " " not in line:
            return line
    return None


def _launch_rok(adb_path: str, serial: str, pkg: str) -> bool:
    """Abre o RoK usando am start (resolve-activity → atividade conhecida →
    monkey como último recurso). O monkey falhou de forma intermitente em uma
    instância ("bash arg: -p"), por isso o am start é o caminho principal."""
    component = _resolve_launch_component(adb_path, serial, pkg)
    attempts: list[list[str]] = []
    if component:
        attempts.append(["shell", "am", "start", "-n", component])
    attempts.append(
        ["shell", "am", "start", "-n", f"{pkg}/com.harry.engine.MainActivity"]
    )
    attempts.append(
        ["shell", "monkey", "-p", pkg, "-c", "android.intent.category.LAUNCHER", "1"]
    )
    bad_keys = (
        "error",
        "exception",
        "no activities found",
        "does not exist",
        "bash arg",
        "unable to resolve",
        "activity class",
    )
    for args in attempts:
        out = _adb_run(adb_path, ["-s", serial, *args], timeout=25)
        low = out.lower()
        if any(key in low for key in bad_keys):
            continue
        return True
    return False


# --------------------------------------------------------------- preparação
def prepare_instance(
    inst: EmulatorInstance,
    config: dict[str, Any],
    log: LogFn,
    stop_event: threading.Event,
) -> bool:
    """Garante a instância aberta, o jogo em primeiro plano e logado."""
    adb = adb_path_from_config(config)
    serial = instance_serial(inst, config)
    device = AdbDevice(
        adb,
        serial,
        timeout=12,
        input_backend=str(config.get("input_backend", "win32")),
        window_title=inst.display_name,
    )
    log(inst.name, f"Verificando instância {inst.display_name} ({serial})...")

    online = False
    try:
        device.connect()
        online = device.is_online()
    except Exception:
        online = False

    was_closed = not online
    if not online:
        log(inst.name, f"Instância fechada — abrindo {inst.display_name} no LDPlayer...")
        out = launch_instance(inst, config)
        if out:
            log(inst.name, f"ldconsole: {out}")
        timeout = max(90.0, float(config.get("adb_boot_timeout_s", 90) or 90))
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline and not stop_event.is_set():
            time.sleep(3.0)
            try:
                device.connect()
                if device.is_online():
                    online = True
                    break
            except Exception:
                pass
        if not online:
            log(inst.name, f"Não ficou online em {timeout:.0f}s — pulando esta instância.")
            return False
        log(inst.name, "Instância online.")
    else:
        log(inst.name, "Instância já estava aberta — usando-a.")

    if stop_event.is_set():
        return False

    # Espera o boot do Android terminar (o ADB pode ficar online antes).
    boot_deadline = time.monotonic() + 45.0
    while time.monotonic() < boot_deadline and not stop_event.is_set():
        try:
            if device.boot_completed():
                break
        except Exception:
            pass
        time.sleep(2.0)

    pkg, detail = find_rok_package(adb, serial)
    if not pkg:
        log(inst.name, f"Rise of Kingdoms não encontrado nesta instância ({detail}).")
        return False

    if not _rok_in_foreground(adb, serial):
        log(inst.name, "Abrindo Rise of Kingdoms...")
        if not _launch_rok(adb, serial, pkg):
            log(inst.name, "Falha ao abrir o jogo (am start e monkey falharam).")
            return False
        # Boot a frio: o jogo pode demorar até ~1 min para vir para frente.
        fg_deadline = time.monotonic() + 60.0
        while time.monotonic() < fg_deadline and not stop_event.is_set():
            if _rok_in_foreground(adb, serial):
                break
            time.sleep(2.0)
        if not _rok_in_foreground(adb, serial):
            log(inst.name, "Jogo não veio para frente — tentando abrir de novo...")
            _launch_rok(adb, serial, pkg)
            fg_deadline = time.monotonic() + 30.0
            while time.monotonic() < fg_deadline and not stop_event.is_set():
                if _rok_in_foreground(adb, serial):
                    break
                time.sleep(2.0)
        if not _rok_in_foreground(adb, serial):
            log(inst.name, "Rise of Kingdoms não abriu — pulando esta instância.")
            return False
    else:
        log(inst.name, "Rise of Kingdoms já está em primeiro plano.")

    if stop_event.is_set():
        return False

    # Prepara detecção de carregamento/cidade (o worker usa a mesma visão).
    try:
        from src.tasks.base import TaskContext
        from src.vision.matcher import TemplateMatcher

        matcher = TemplateMatcher(
            str(config.get("game_language", "pt")),
            float(config.get("match_threshold", 0.82)),
        )
        instance_cfg = (config.get("instances") or {}).get(inst.name) or {}
        ctx = TaskContext(
            device=device,
            matcher=matcher,
            config=config,
            instance_cfg=dict(instance_cfg),
            log=lambda _m: None,
        )
        ctx.stop_event = stop_event
    except Exception as exc:
        log(inst.name, f"Visão indisponível para checar o jogo ({exc}); seguindo para o worker.")
        return True

    # Aguarda login/cidade. Se aparecer "Toque para Iniciar", toca para entrar.
    login_taps = 0
    loading_logged = False
    lang = str(config.get("game_language", "pt"))
    ready_timeout = max(45.0, float(config.get("sequential_game_ready_timeout_s", 120) or 120))
    ready_deadline = time.monotonic() + ready_timeout
    while time.monotonic() < ready_deadline and not stop_event.is_set():
        try:
            shot = device.screenshot()
        except Exception:
            time.sleep(2.0)
            continue
        try:
            # Login detectado pelo template visual do texto "Toque para Iniciar"
            # (o OCR não lê essa tela). Toca no ponto do próprio texto.
            login_pt = find_login_start(shot, game_language=lang)
            if login_pt is None and is_login_screen(shot, game_language=lang):
                h, w = shot.shape[:2]
                login_pt = (int(w * 0.5), int(h * 0.84))
            if login_pt is not None:
                if login_taps >= 4:
                    log(inst.name, "Tela 'Toque para Iniciar' persistiu — desisto desta instância.")
                    return False
                _tap_adb(adb, serial, login_pt[0], login_pt[1])
                login_taps += 1
                log(
                    inst.name,
                    f"Tela de login — toquei em 'Toque para Iniciar' ({login_pt[0]},{login_pt[1]}).",
                )
                time.sleep(3.0)
                continue
            try:
                # "Carregando X%" mesmo com a barra quase vazia (splash) — espera
                # antes de confundir com overlay e iniciar o worker cedo demais.
                if ctx.is_loading_screen(shot) or screen_says_loading(shot):
                    if not loading_logged:
                        log(inst.name, "Jogo carregando — aguardando terminar...")
                        loading_logged = True
                    time.sleep(2.0)
                    continue
                # Pronto = HUD real de cidade (martelo) ou mapa (lupa/castelo).
                # Não usar is_in_city/is_on_map sozinhos: na tela de login o
                # cenário tem "bolhas" que a visão classifica como cidade, e
                # _looks_like_overlay também dá positivo — a preparação então
                # iniciava o worker no login (e o bot clicava no diagnóstico
                # de rede achando que era o widget de marchas).
                if ctx._has_builder_hammer(shot) or ctx._map_hud(shot):
                    # Confirma em 2 leituras: durante o boot a tela pode piscar
                    # a cidade e voltar para login/loading. Um único quadro
                    # fazia a preparação sair cedo e o worker começava no login.
                    stable = True
                    for _ in range(2):
                        if stop_event.wait(1.5):
                            return False
                        probe = device.screenshot()
                        if (
                            find_login_start(probe, game_language=lang) is not None
                            or ctx.is_loading_screen(probe)
                            or screen_says_loading(probe)
                            or not (
                                ctx._has_builder_hammer(probe) or ctx._map_hud(probe)
                            )
                        ):
                            stable = False
                            shot = probe
                            break
                    if stable:
                        if login_taps:
                            log(inst.name, "Entrou no jogo.")
                        break
                    continue
            except Exception:
                break
        except Exception:
            pass
        time.sleep(2.0)
    else:
        if stop_event.is_set():
            return False
        log(
            inst.name,
            "Jogo não mostrou cidade/login a tempo — seguindo para o worker "
            "(ele aguarda o carregamento).",
        )

    if was_closed:
        # Boot a frio: o jogo ainda costuma estar carregando texturas/HUD logo
        # após mostrar a cidade. Uma pausa curta evita o 1º mapa/lupa falhar.
        log(inst.name, "Aguardando o jogo estabilizar após o boot...")
        if stop_event.wait(7.0):
            return False
    return True


# --------------------------------------------------------------- fechamento
def close_instance(
    inst: EmulatorInstance, config: dict[str, Any], log: LogFn
) -> None:
    """Fecha a instância no LDPlayer e espera o ADB sumir (liberar recursos)."""
    adb = adb_path_from_config(config)
    serial = instance_serial(inst, config)
    device = AdbDevice(adb, serial, timeout=8)
    out = quit_instance(inst, config)
    log(
        inst.name,
        f"Fechando {inst.display_name} no LDPlayer..." + (f" ({out})" if out else ""),
    )
    deadline = time.monotonic() + 35.0
    while time.monotonic() < deadline:
        time.sleep(1.5)
        try:
            if not device.is_online():
                log(inst.name, f"Instância {inst.display_name} fechada.")
                return
        except Exception:
            pass
    log(
        inst.name,
        "Aviso: a instância ainda aparece online após fechar (pode fechar manualmente).",
    )


def wait_pause(
    seconds: float,
    stop_event: threading.Event,
    log: LogFn,
    *,
    minutes: float | None = None,
    range_text: str = "",
) -> None:
    """Pausa entre rodadas (emuladores já fechados), interrompível."""
    if seconds <= 0 or stop_event.is_set():
        return
    resume = time.strftime("%H:%M", time.localtime(time.time() + seconds))
    label = f"{minutes:g} min" if minutes is not None else f"{seconds:.0f} s"
    log(
        "app",
        "Todas as instâncias concluídas. Hibernando por "
        f"{label}{range_text} com os emuladores fechados (retomo às {resume}).",
    )
    end = time.monotonic() + seconds
    while not stop_event.is_set() and time.monotonic() < end:
        stop_event.wait(min(1.0, max(0.0, end - time.monotonic())))


# --------------------------------------------------------------- orquestração
def run_sequential_rounds(
    targets: list[tuple[EmulatorInstance, str | None]],
    config: dict[str, Any],
    *,
    log: LogFn,
    stop_event: threading.Event,
    run_worker: WorkerRunner,
    deadline: float | None = None,
    pause_minutes: float | None = None,
) -> int:
    """Executa rodadas sequenciais (uma instância aberta por vez) até parar.

    ``targets``: lista de (instância, only_csv). ``only_csv`` vai para o worker
    (``--only``); None usa as tasks do config.
    ``run_worker(inst, only, timeout_s)`` roda UMA visita e retorna quando o
    worker daquela instância terminou (ou foi encerrado por timeout/stop).
    ``deadline``: instante time.time() para encerrar (None = sem limite).
    Retorna o número de rodadas iniciadas.
    """
    pause_override: float | None
    try:
        pause_override = (
            max(0.0, min(720.0, float(pause_minutes)))
            if pause_minutes is not None
            else None
        )
    except (TypeError, ValueError):
        pause_override = None
    if pause_override is not None:
        lo = hi = pause_override
    else:
        lo, hi = hibernate_range(config)
    range_text = f" (sorteio {lo:g}–{hi:g} min)" if hi > lo else ""
    try:
        visit_timeout = float(config.get("sequential_visit_timeout_s", 600) or 600)
    except (TypeError, ValueError):
        visit_timeout = 600.0
    visit_timeout = max(30.0, min(3600.0, visit_timeout))
    try:
        switch_visit_timeout = float(
            config.get("sequential_visit_timeout_switch_s", 1800) or 1800
        )
    except (TypeError, ValueError):
        switch_visit_timeout = 1800.0
    switch_visit_timeout = max(60.0, min(7200.0, switch_visit_timeout))

    rounds = 0
    while not stop_event.is_set():
        if deadline is not None and time.time() >= deadline:
            break
        rounds += 1
        log(
            "app",
            f"Rodada {rounds}: {len(targets)} instância(s), uma por vez "
            "(abre → roda → fecha).",
        )
        for inst, only in targets:
            if stop_event.is_set() or (deadline is not None and time.time() >= deadline):
                break
            log("app", f"--- {inst.display_name} ({inst.name}) ---")
            ok = prepare_instance(inst, config, log, stop_event)
            if stop_event.is_set():
                close_instance(inst, config, log)
                break
            if not ok:
                log(
                    inst.name,
                    "Não consegui preparar a instância — fechando e indo para a próxima.",
                )
                close_instance(inst, config, log)
                continue
            timeout_s = visit_timeout
            inst_cfg = (config.get("instances") or {}).get(inst.name) or {}
            if bool(inst_cfg.get("switch_characters")):
                # A visita percorre todos os personagens ESTRELA e volta ao
                # primeiro; o limite de uma rodada simples (600 s) não basta.
                boosted = max(visit_timeout, switch_visit_timeout)
                if boosted > timeout_s:
                    timeout_s = boosted
                    log(
                        inst.name,
                        "Troca automática de personagens ESTRELA: tempo máximo "
                        f"da visita ampliado para {timeout_s:.0f}s.",
                    )
            if deadline is not None:
                timeout_s = min(timeout_s, max(5.0, deadline - time.time()))
            run_worker(inst, only, timeout_s)
            if stop_event.is_set():
                log(inst.name, "Parada solicitada — fechando a instância.")
                close_instance(inst, config, log)
            else:
                log(inst.name, "Rodada concluída — fechando o emulador.")
                close_instance(inst, config, log)
        if stop_event.is_set():
            break
        if deadline is not None and time.time() >= deadline:
            break
        pause = (
            pause_override
            if pause_override is not None
            else pick_hibernate_minutes(config)
        )
        if pause > 0:
            wait_s = pause * 60.0
            if deadline is not None:
                wait_s = min(wait_s, max(0.0, deadline - time.time()))
            if wait_s > 0:
                wait_pause(
                    wait_s,
                    stop_event,
                    log,
                    minutes=pause,
                    range_text=range_text,
                )
    return rounds
