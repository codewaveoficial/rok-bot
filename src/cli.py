"""CLI do RoK Bot — LDPlayer 9.

Uso rápido:
  python -m src.cli --doctor          # checklist completo do primeiro uso
  python -m src.cli --list            # instâncias + status online
  python -m src.cli --screenshot      # captura a primeira instância online
  python -m src.cli --run Farm_1      # roda o worker até IDLE
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.adb.device import AdbDevice, AdbError
from src.adb.ldplayer import (
    EmulatorInstance,
    adb_path_from_config,
    console_path,
    instance_serial,
    parse_emulator_instances,
)
from src.config import load_config
from src.engine.worker import InstanceWorker
from src.proc import hidden_kwargs
from src.paths import CAPTURES, ROOT as APP_ROOT


def _instances(config: dict) -> list[EmulatorInstance]:
    return parse_emulator_instances(config)


def _probe(inst: EmulatorInstance, config: dict) -> tuple[bool, str]:
    device = AdbDevice(adb_path_from_config(config), instance_serial(inst, config))
    try:
        device.connect()
        if device.is_online():
            return True, "online"
        return False, "offline"
    except AdbError as exc:
        return False, str(exc)


def _print(line: str = "") -> None:
    try:
        print(line, flush=True)
    except UnicodeEncodeError:
        print(line.encode("ascii", "replace").decode("ascii"), flush=True)


def _ok(ok: bool) -> str:
    return "[ OK ]" if ok else "[FALHA]"


def cmd_list(config: dict) -> int:
    instances = _instances(config)
    if not instances:
        _print("Nenhuma instância LDPlayer encontrada.")
        _print(f"  ldconsole: {console_path(config)}")
        _print("  Abra o LDPlayer 9 e crie uma instância (ex.: Farm_1).")
        return 1
    _print(f"{'instância':14} {'serial':18} {'resolução':22} status")
    for inst in instances:
        online, detail = _probe(inst, config)
        status = "online" if online else f"offline ({detail})"
        _print(f"{inst.name:14} {inst.serial:18} {inst.resolution_label:22} {status}")
    return 0


def cmd_screenshot(config: dict, name: str | None) -> int:
    instances = _instances(config)
    if name:
        instances = [i for i in instances if i.name == name or i.display_name == name]
    if not instances:
        _print("Nenhuma instância LDPlayer encontrada.")
        return 1
    for inst in instances:
        device = AdbDevice(adb_path_from_config(config), instance_serial(inst, config))
        try:
            device.connect()
            if not device.is_online():
                _print(f"{inst.name}: offline")
                continue
            dest = CAPTURES / f"{inst.name}.png"
            device.save_screenshot(dest)
            _print(f"{inst.name}: screenshot -> {dest}")
            return 0
        except AdbError as exc:
            _print(f"{inst.name}: {exc}")
    return 1


def cmd_start(config: dict, name: str, timeout: float) -> int:
    """Inicia a instância pelo ldconsole e espera o ADB ficar online."""
    from src.adb.ldplayer import launch_instance

    target = next((i for i in _instances(config) if i.name == name or i.display_name == name), None)
    if target is None:
        _print(f"Instância '{name}' não encontrada.")
        return 1
    _print(f"Iniciando {target.name} ({target.display_name})...")
    out = launch_instance(target, config)
    if out:
        _print(out)
    deadline = time.time() + float(timeout)
    while time.time() < deadline:
        online, detail = _probe(target, config)
        if online:
            _print(f"{target.name}: ADB online ({target.serial}).")
            return 0
        _print(f"  aguardando ADB... ({detail})")
        time.sleep(3)
    _print(f"{target.name}: não ficou online em {timeout:.0f}s.")
    return 1


def cmd_run(config: dict, name: str, max_seconds: float) -> int:
    target = next((i for i in _instances(config) if i.name == name or i.display_name == name), None)
    if target is None:
        _print(f"Instância '{name}' não encontrada. Instâncias:")
        for inst in _instances(config):
            _print(f"  {inst.name} ({inst.display_name})")
        return 1

    config = dict(config)
    config["idle_after_cycles"] = int(config.get("idle_after_cycles", 2))
    config["idle_sleep_s"] = min(float(config.get("idle_sleep_s", 45)), 20.0)
    config["loop_sleep_s"] = min(float(config.get("loop_sleep_s", 2.5)), 2.0)
    for inst_name, bucket in list((config.get("instances") or {}).items()):
        bucket["enabled"] = inst_name == target.name

    stop = threading.Event()
    idle_hit = threading.Event()
    lines: list[str] = []

    def log(inst: str, msg: str) -> None:
        line = f"[{inst}] {msg}"
        try:
            print(line, flush=True)
        except UnicodeEncodeError:
            print(line.encode("ascii", "replace").decode("ascii"), flush=True)
        lines.append(line)
        if "IDLE - sem trabalho" in msg:
            idle_hit.set()

    worker = InstanceWorker(target, config, stop, log)
    worker.start()
    deadline = time.time() + float(max_seconds)
    while time.time() < deadline and worker.is_alive():
        if idle_hit.wait(1.0):
            _print("OK: bot entrou em IDLE.")
            stop.set()
            worker.join(timeout=8)
            return 0
    stop.set()
    worker.join(timeout=8)
    if idle_hit.is_set():
        _print("OK: bot entrou em IDLE.")
        return 0
    _print("TIMEOUT: não chegou a IDLE a tempo. Últimas linhas:")
    for line in lines[-15:]:
        _print(line)
    return 2


def worker_command(
    instance_name: str, only: str | None = None, once: bool = False
) -> list[str]:
    """Comando para rodar UM worker de instância em processo separado.

    Processo por instância = isolamento total (OpenCV, OCR/tesseract, caches,
    GIL). Funciona tanto em modo código-fonte quanto no executável PyInstaller.
    ``once=True`` (modo sequencial) encerra o worker quando a rodada termina.
    """
    if getattr(sys, "frozen", False):
        cmd = [sys.executable, "--serve", instance_name]
    else:
        cmd = [sys.executable, str(ROOT / "main.py"), "--serve", instance_name]
    if only is not None:
        cmd += ["--only", only]
    if once:
        cmd += ["--once"]
    return cmd


def cmd_serve(
    config: dict, name: str, only: str | None = None, once: bool = False
) -> int:
    """Roda o worker de UMA instância neste processo (até ser encerrado).

    Com ``once=True`` o worker sai ao terminar a rodada (IDLE ou coleta
    concluída/hibernação) — usado pelo orquestrador sequencial.
    """
    target = next(
        (i for i in _instances(config) if i.name == name or i.display_name == name), None
    )
    if target is None:
        _print(f"Instância '{name}' não encontrada.")
        return 1

    config = dict(config)
    if only is not None:
        wanted = {t.strip() for t in only.split(",") if t.strip()}
        tasks = config.setdefault("tasks", {})
        for k in list(tasks.keys()):
            tasks[k] = k in wanted
        tasks["popups"] = True

    stop = threading.Event()

    def log(inst: str, msg: str) -> None:
        line = f"[{inst}] {msg}"
        try:
            print(line, flush=True)
        except UnicodeEncodeError:
            print(line.encode("ascii", "replace").decode("ascii"), flush=True)

    def _request_stop(*_args) -> None:
        stop.set()

    try:
        import signal

        signal.signal(signal.SIGINT, _request_stop)
        signal.signal(signal.SIGTERM, _request_stop)
    except Exception:
        pass

    worker = InstanceWorker(target, config, stop, log, exit_when_idle=once)
    worker.start()
    try:
        while worker.is_alive() and not stop.is_set():
            worker.join(timeout=0.5)
    except KeyboardInterrupt:
        pass
    stop.set()
    worker.join(timeout=8)
    return 0


def _run_all_sequential(config: dict, targets: list, max_seconds: float) -> int:
    """Multi-instância sequencial: uma instância por vez (abre → roda → fecha)."""
    from src.engine.sequential import run_sequential_rounds

    stop = threading.Event()

    def _request_stop(*_args) -> None:
        stop.set()

    try:
        import signal

        signal.signal(signal.SIGINT, _request_stop)
        signal.signal(signal.SIGTERM, _request_stop)
    except Exception:
        pass

    def log(inst: str, msg: str) -> None:
        prefix = "[run-all]" if inst == "app" else f"[{inst}]"
        _print(f"{prefix} {msg}")

    def run_worker(inst, only, timeout_s: float) -> None:
        cmd = worker_command(inst.name, only, once=True)
        _print(f"[run-all] {inst.name}: rodando worker (uma rodada)...")
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUNBUFFERED"] = "1"
        try:
            proc = subprocess.Popen(
                cmd,
                cwd=str(APP_ROOT),
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                **hidden_kwargs(),
            )
        except Exception as exc:
            _print(f"[run-all] falha ao iniciar worker de {inst.name}: {exc}")
            return

        def _pump() -> None:
            try:
                if proc.stdout is None:
                    return
                for line in proc.stdout:
                    _print(line.rstrip("\r\n"))
            except Exception:
                pass

        reader = threading.Thread(target=_pump, daemon=True)
        reader.start()
        limit = time.monotonic() + max(10.0, float(timeout_s))
        while proc.poll() is None:
            if stop.is_set():
                break
            if time.monotonic() > limit:
                _print(
                    f"[run-all] {inst.name}: tempo limite da visita atingido — "
                    "encerrando worker."
                )
                break
            time.sleep(0.4)
        if proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass
            try:
                proc.wait(timeout=10)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        reader.join(timeout=2.0)

    deadline = (
        time.time() + float(max_seconds) if max_seconds and max_seconds > 0 else None
    )
    rounds = run_sequential_rounds(
        [(inst, None) for inst in targets],
        config,
        log=log,
        stop_event=stop,
        run_worker=run_worker,
        deadline=deadline,
    )
    _print(f"[run-all] fim. {rounds} rodada(s) iniciada(s).")
    return 0


def cmd_run_all(config: dict, max_seconds: float) -> int:
    """Multi-instância: uma instância por vez (padrão) ou em paralelo.

    Isolar cada instância em seu próprio interpretador evita o conflito de
    estado global (OpenCV, OCR/tesseract, caches, GIL) que acontecia com os
    workers em threads no mesmo processo.
    """
    instances = _instances(config)
    enabled = {
        name
        for name, bucket in (config.get("instances") or {}).items()
        if bool((bucket or {}).get("enabled", True))
    }
    targets = [i for i in instances if not enabled or i.name in enabled]
    if not targets:
        _print("Nenhuma instância LDPlayer encontrada/habilitada.")
        for inst in instances:
            _print(f"  {inst.name} ({inst.display_name})")
        return 1

    if bool(config.get("sequential_instances", False)):
        # Modo sequencial (padrão no config atual): abre, roda e fecha uma
        # instância por vez; depois espera a hibernação e recomeça.
        return _run_all_sequential(config, targets, max_seconds)

    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"

    procs: list[tuple[object, subprocess.Popen]] = []
    for inst in targets:
        cmd = worker_command(inst.name)
        _print(f"[run-all] iniciando processo: {inst.name} ({inst.display_name})")
        try:
            proc = subprocess.Popen(
                cmd,
                cwd=str(APP_ROOT),
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                **hidden_kwargs(),
            )
            procs.append((inst, proc))
        except Exception as exc:
            _print(f"[run-all] falha ao iniciar {inst.name}: {exc}")

    def _pump(proc: subprocess.Popen) -> None:
        try:
            if proc.stdout is None:
                return
            for line in proc.stdout:
                _print(line.rstrip("\r\n"))
        except Exception:
            pass

    readers = [threading.Thread(target=_pump, args=(p,), daemon=True) for _i, p in procs]
    for r in readers:
        r.start()

    deadline = time.time() + float(max_seconds) if max_seconds and max_seconds > 0 else None
    try:
        while any(p.poll() is None for _i, p in procs):
            if deadline is not None and time.time() >= deadline:
                break
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        for _i, p in procs:
            if p.poll() is None:
                try:
                    p.terminate()
                except Exception:
                    pass
        for _i, p in procs:
            try:
                p.wait(timeout=10)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass
        for r in readers:
            r.join(timeout=2)
    _print("[run-all] fim.")
    return 0


def cmd_probe(config: dict, name: str | None) -> int:
    """Teste seco: captura a tela e descreve o que a visão enxerga."""
    from datetime import datetime

    from src.vision.diagnose import diagnose_screenshot
    from src.vision.matcher import TemplateMatcher

    instances = _instances(config)
    if name:
        instances = [i for i in instances if i.name == name or i.display_name == name]
    if not instances:
        _print("Nenhuma instância LDPlayer encontrada.")
        return 1
    inst = instances[0]
    device = AdbDevice(adb_path_from_config(config), instance_serial(inst, config))
    try:
        device.connect()
        if not device.is_online():
            _print(f"{inst.name}: offline")
            return 1
        shot = device.screenshot()
    except AdbError as exc:
        _print(f"{inst.name}: {exc}")
        return 1

    from src.vision.screen_state import is_black_frame

    if is_black_frame(shot):
        _print("Tela preta — possível bloqueio de tela do LDPlayer. Tentando acordar...")
        _print("  " + device.wake_up())
        time.sleep(2.0)
        shot = device.screenshot()
        if is_black_frame(shot):
            _print("Ainda preta — verifique o bloqueio de tela do LDPlayer.")

    matcher = TemplateMatcher(
        str(config.get("game_language", "pt")), float(config.get("match_threshold", 0.82))
    )
    instance_cfg = (config.get("instances") or {}).get(inst.name) or {}
    _print(f"Teste seco em {inst.name} ({inst.display_name}) — nenhum clique será feito.")
    for line in diagnose_screenshot(shot, matcher, config, instance_cfg):
        _print(line)

    dest = CAPTURES / f"probe_{inst.name}_{datetime.now():%Y%m%d_%H%M%S}.png"
    try:
        from PIL import Image

        Image.fromarray(shot).save(dest)
        _print(f"Screenshot salvo em {dest}")
    except Exception as exc:
        _print(f"[ AVISO] não foi possível salvar o screenshot: {exc}")
    return 0


def cmd_doctor(config: dict, *, deep: bool = True) -> int:
    """Checklist do primeiro uso. `deep=False` pula ADB/instâncias (rápido)."""
    from src.doctor import format_report, run_doctor

    lines, problems = run_doctor(config, deep=deep)
    for line in format_report(lines, problems):
        _print(line)
    return 1 if problems else 0


def cmd_plan(config: dict, name: str | None = None) -> int:
    """Ordem do ciclo + pré-requisitos de cada módulo (sem abrir emulador).

    Útil para ver, antes de iniciar, como cada módulo entra na sequência da
    instância e o que ainda falta (marcações, templates, filas).
    """
    from src.engine.characters import (
        active_character,
        apply_character,
        ensure_characters,
    )
    from src.engine.module_requirements import format_requirements, module_requirements
    from src.engine.modules import MODULES_BY_TASK
    from src.engine.sequence import CYCLE_STEPS, active_plan, plan_line
    from src.vision.gather_ui import enabled_gather_queues
    from src.vision.matcher import TemplateMatcher

    instances = config.get("instances") or {}
    if not instances:
        _print("Nenhuma instância em config.json — abra a GUI uma vez para criar.")
        return 1

    target = name
    if not target:
        target = next(
            (n for n, b in instances.items() if (b or {}).get("enabled", True)),
            next(iter(instances)),
        )
    elif target not in instances:
        for n, bucket in instances.items():
            if str((bucket or {}).get("label") or "") == target:
                target = n
                break
    if target not in instances:
        _print(f"Instância '{name}' não encontrada em config.json.")
        return 1

    bucket = instances[target] or {}
    ensure_characters(bucket)
    current = active_character(bucket)
    effective = apply_character(bucket, current)
    tasks = dict(config.get("tasks") or {})
    tasks.update({k: bool(v) for k, v in (current.get("tasks") or {}).items()})
    matcher = TemplateMatcher(
        str(config.get("game_language", "pt")),
        float(config.get("match_threshold", 0.82)),
    )
    queues = (
        enabled_gather_queues(effective)
        or enabled_gather_queues(bucket)
        or enabled_gather_queues(config)
    )
    queues_enabled = len(queues)
    plan = active_plan(tasks)
    label = str(bucket.get("label") or target)
    phase_names = {"security": "segurança", "city": "cidade", "map": "mapa"}

    _print(f"== Ordem do ciclo — {label} ({target}) ==")
    _print(f"Ordem ativa: {plan_line(tasks)}")
    pending = 0
    for i, step in enumerate(plan, start=1):
        _print("")
        _print(f"{i}. {step.label} [{phase_names.get(step.phase, step.phase)}]")
        if step.task == "captcha":
            _print(
                "  ✔ sempre ativo — templates captcha/verify/verification ou OCR "
                "(detecção; o bot pausa para você resolver)."
            )
            continue
        reqs = module_requirements(
            step.task,
            config=config,
            instance_cfg=effective,
            has_template=matcher.has_template,
            queues_enabled=queues_enabled,
        )
        for line in format_requirements(reqs):
            _print(line)
        pending += sum(1 for req in reqs if req.blocking)
        mod = MODULES_BY_TASK.get(step.task)
        if mod is not None and mod.status != "pronto":
            _print(
                f"  {'⚠' if mod.status == 'parcial' else '✖'} módulo "
                f"{'parcial' if mod.status == 'parcial' else 'incompleto'} — "
                "veja docs/PLANO_MODULOS.md e valide ao vivo antes de usar."
            )

    active_names = {step.task for step in plan}
    off = [s.label for s in CYCLE_STEPS if s.task not in active_names]
    if off:
        _print("")
        _print("Desligados: " + ", ".join(off))
    _print("")
    if pending:
        _print(
            f"{pending} pendência(s) bloqueante(s) nos módulos ativos — "
            "corrija antes de ligar esses módulos."
        )
    else:
        _print("Nenhuma pendência bloqueante nos módulos ativos.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="RoK Bot — CLI LDPlayer")
    parser.add_argument("--list", action="store_true", help="Listar instâncias LDPlayer")
    parser.add_argument(
        "--screenshot",
        nargs="?",
        const="",
        default=None,
        metavar="NAME",
        help="Capturar tela (de uma instância específica, se informada)",
    )
    parser.add_argument("--run", metavar="NAME", help="Rodar worker até IDLE (ex.: Farm_1)")
    parser.add_argument(
        "--run-all",
        action="store_true",
        help="Rodar as instâncias habilitadas (modo sequencial por padrão: "
        "abre, roda e fecha uma por vez; sequential_instances=false = paralelo)",
    )
    parser.add_argument(
        "--serve",
        metavar="NAME",
        help="Rodar o worker de UMA instância neste processo (uso do multi-instância)",
    )
    parser.add_argument(
        "--only",
        default=None,
        help="Lista de tasks habilitadas para o --serve (separadas por vírgula)",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Com --serve: encerrar o worker quando a rodada terminar (modo sequencial)",
    )
    parser.add_argument(
        "--start",
        metavar="NAME",
        help="Iniciar uma instância LDPlayer e esperar o ADB ficar online",
    )
    parser.add_argument(
        "--start-timeout",
        type=float,
        default=120.0,
        help="Segundos máximos esperando a instância ficar online (default 120)",
    )
    parser.add_argument("--max-seconds", type=float, default=180, help="Timeout do --run")
    parser.add_argument(
        "--doctor",
        action="store_true",
        help="Checklist do primeiro uso (LDPlayer, ADB, jogo, templates, OCR)",
    )
    parser.add_argument(
        "--quick",
        action="store_true",
        help="Doctor sem ADB/instâncias (só arquivos e config)"
    )
    parser.add_argument(
        "--probe",
        nargs="?",
        const="",
        default=None,
        metavar="NAME",
        help="Teste seco: captura a tela e descreve o que a visão enxerga (sem clicar)",
    )
    parser.add_argument(
        "--plan",
        nargs="?",
        const="",
        default=None,
        metavar="NAME",
        help="Mostrar a ordem do ciclo e os pré-requisitos dos módulos "
        "(sem abrir o emulador; opcionalmente de uma instância)",
    )
    args = parser.parse_args()

    config = load_config()
    if args.serve:
        return cmd_serve(config, args.serve, args.only, once=args.once)
    if args.doctor:
        return cmd_doctor(config, deep=not args.quick)
    if args.start:
        return cmd_start(config, args.start, args.start_timeout)
    if args.run:
        return cmd_run(config, args.run, args.max_seconds)
    if args.run_all:
        return cmd_run_all(config, args.max_seconds)
    if args.probe is not None:
        return cmd_probe(config, args.probe or None)
    if args.plan is not None:
        return cmd_plan(config, args.plan or None)
    if args.screenshot is not None:
        return cmd_screenshot(config, args.screenshot or None)
    return cmd_list(config)


if __name__ == "__main__":
    raise SystemExit(main())
