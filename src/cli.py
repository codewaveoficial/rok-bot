from __future__ import annotations

import argparse
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.adb.bluestacks import instance_serial, parse_bluestacks_conf
from src.adb.device import AdbDevice, AdbError
from src.config import load_config
from src.engine.worker import InstanceWorker
from src.paths import CAPTURES


def main() -> int:
    parser = argparse.ArgumentParser(description="RoK BlueStacks bot — CLI")
    parser.add_argument("--list", action="store_true", help="Listar instâncias do BlueStacks")
    parser.add_argument("--screenshot", action="store_true", help="Capturar tela da primeira instância online")
    parser.add_argument("--run", metavar="NAME", help="Rodar worker até IDLE (ex: Pie64_1)")
    parser.add_argument("--max-seconds", type=float, default=180, help="Timeout do --run (default 180)")
    args = parser.parse_args()
    config = load_config()
    instances = parse_bluestacks_conf(config["bluestacks_conf"])

    if args.run:
        target = next((i for i in instances if i.name == args.run), None)
        if target is None:
            print(f"Instância '{args.run}' não encontrada.")
            for inst in instances:
                print(f"  {inst.name}")
            return 1
        # Acelera idle no teste
        config = dict(config)
        config["idle_after_cycles"] = int(config.get("idle_after_cycles", 2))
        config["idle_sleep_s"] = min(float(config.get("idle_sleep_s", 45)), 20.0)
        config["loop_sleep_s"] = min(float(config.get("loop_sleep_s", 2.5)), 2.0)
        # Só esta instância
        for name, bucket in list((config.get("instances") or {}).items()):
            bucket["enabled"] = name == target.name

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
        deadline = time.time() + float(args.max_seconds)
        while time.time() < deadline and worker.is_alive():
            if idle_hit.wait(1.0):
                print("OK: bot entrou em IDLE.", flush=True)
                stop.set()
                worker.join(timeout=8)
                return 0
        stop.set()
        worker.join(timeout=8)
        if idle_hit.is_set():
            print("OK: bot entrou em IDLE.", flush=True)
            return 0
        print("TIMEOUT: não chegou a IDLE a tempo. Últimas linhas:")
        for line in lines[-15:]:
            print(line)
        return 2

    if args.list or not args.screenshot:
        if not instances:
            print("Nenhuma instância encontrada.")
            return 1
        for inst in instances:
            print(f"{inst.name:12} {inst.serial:18} {inst.resolution_label:24} {inst.display_name}")
        if not args.screenshot:
            return 0
    for inst in instances:
        device = AdbDevice(config["adb_path"], instance_serial(inst, config))
        try:
            device.connect()
            if not device.is_online():
                print(f"{inst.name}: offline")
                continue
            dest = CAPTURES / f"{inst.name}.png"
            device.save_screenshot(dest)
            print(f"{inst.name}: screenshot -> {dest}")
            return 0
        except AdbError as exc:
            print(f"{inst.name}: {exc}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
