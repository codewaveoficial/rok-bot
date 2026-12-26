"""CLI do RoK Bot — LDPlayer 9.

Uso rápido:
  python -m src.cli --doctor          # checklist completo do primeiro uso
  python -m src.cli --list            # instâncias + status online
  python -m src.cli --screenshot      # captura a primeira instância online
  python -m src.cli --run Farm_1      # roda o worker até IDLE
"""

from __future__ import annotations

import argparse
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
from src.paths import CAPTURES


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


def cmd_module(config: dict, name: str, instance: str | None, max_seconds: float) -> int:
    """Testa UM módulo: pré-requisitos + uma execução, com log do que aconteceu."""
    from src.engine.module_requirements import blocking, format_requirements, module_requirements
    from src.tasks import TASKS
    from src.tasks.base import TaskContext
    from src.vision.matcher import TemplateMatcher

    task = next((t for t in TASKS if t.name == name), None)
    if task is None:
        _print(f"Módulo '{name}' não existe. Disponíveis:")
        _print("  " + ", ".join(sorted(t.name for t in TASKS)))
        return 1

    instances = _instances(config)
    if instance:
        instances = [i for i in instances if i.name == instance or i.display_name == instance]
    inst = instances[0] if instances else None
    icfg = ((config.get("instances") or {}).get(inst.name) or {}) if inst else {}
    matcher = TemplateMatcher(
        str(config.get("game_language", "pt")), float(config.get("match_threshold", 0.82))
    )

    where = f" em {inst.name}" if inst else ""
    _print(f"== Módulo {task.name} ({task.title}){where} ==")
    _print("Pré-requisitos:")
    reqs = module_requirements(
        task.name, config=config, instance_cfg=icfg, has_template=matcher.has_template
    )
    for line in format_requirements(reqs):
        _print(line)
    blockers = blocking(reqs)
    if blockers:
        _print("\nBLOQUEADO — corrija os itens ✖ acima e rode de novo.")
        return 1
    if inst is None:
        _print("\nSem instância LDPlayer para executar (só o checklist acima).")
        return 0

    device = AdbDevice(adb_path_from_config(config), instance_serial(inst, config))
    try:
        device.connect()
        if not device.is_online():
            _print(f"{inst.name}: offline.")
            return 1
    except AdbError as exc:
        _print(f"{inst.name}: {exc}")
        return 1

    lines: list[str] = []

    def log(_inst: str, msg: str) -> None:
        line = f"  {msg}"
        _print(line)
        lines.append(line)

    ctx = TaskContext(
        device=device,
        matcher=matcher,
        config=config,
        instance_cfg=icfg,
        log=log,
    )
    ctx.stop_event = threading.Event()
    shot = device.screenshot()
    if not task.can_run(shot, ctx):
        _print("\nCondição do módulo não atendida nesta tela (can_run = False).")
        _print("Abra a tela esperada pelo módulo e tente de novo.")
        return 2

    _print("\nExecutando uma vez…")
    try:
        did = bool(task.run(shot, ctx))
    except Exception as exc:
        _print(f"FALHA: {exc}")
        return 1
    _print("\nResultado: " + ("AÇÃO EXECUTADA ✔" if did else "sem ação nesta tela ·"))
    return 0 if did else 2


def cmd_doctor(config: dict, *, deep: bool = True) -> int:
    """Checklist do primeiro uso. `deep=False` pula ADB/instâncias (rápido)."""
    from src.doctor import format_report, run_doctor

    lines, problems = run_doctor(config, deep=deep)
    for line in format_report(lines, problems):
        _print(line)
    return 1 if problems else 0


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
        "--module",
        metavar="NAME",
        help="Testar UM módulo (ex.: gather, train, upgrade, heal): pré-requisitos + 1 execução",
    )
    parser.add_argument(
        "--instance",
        metavar="NAME",
        help="Instância usada pelo --module (padrão: a primeira online)",
    )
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
    args = parser.parse_args()

    config = load_config()
    if args.doctor:
        return cmd_doctor(config, deep=not args.quick)
    if args.start:
        return cmd_start(config, args.start, args.start_timeout)
    if args.run:
        return cmd_run(config, args.run, args.max_seconds)
    if args.module:
        return cmd_module(config, args.module, args.instance, args.max_seconds)
    if args.probe is not None:
        return cmd_probe(config, args.probe or None)
    if args.screenshot is not None:
        return cmd_screenshot(config, args.screenshot or None)
    return cmd_list(config)


if __name__ == "__main__":
    raise SystemExit(main())
