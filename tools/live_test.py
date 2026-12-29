"""Harness de teste ao vivo do Rok Bot (não altera config.json).

Uso:
  python tools/live_test.py --tasks train --seconds 90
  python tools/live_test.py --tasks gather --seconds 90 --instance leidian0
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

from src.adb.ldplayer import parse_emulator_instances  # noqa: E402
from src.config import load_config  # noqa: E402
from src.engine.worker import InstanceWorker  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", default="train", help="lista separada por vírgula")
    ap.add_argument("--seconds", type=float, default=60.0)
    ap.add_argument("--instance", default=None)
    ap.add_argument("--dump-stack", action="store_true", help="despeja stack se travar")
    ap.add_argument(
        "--hibernate",
        type=float,
        default=None,
        help="minutos de hibernação após a coleta (só neste teste; não altera config)",
    )
    ap.add_argument(
        "--wake-test",
        type=float,
        default=None,
        metavar="SEGUNDOS",
        help="teste do despertar: arma uma hibernação de N segundos no worker "
        "logo após iniciar e observa 'Hibernação concluída — retomando'",
    )
    ap.add_argument(
        "--queues",
        default=None,
        metavar="REC:NIVEL,...",
        help="sobrescreve as filas de coleta da instância SÓ neste teste "
        "(ex.: food:2,wood:2,stone:2). Não altera o config.json.",
    )
    args = ap.parse_args()

    config = load_config()
    # Acelera o ciclo para testes ao vivo
    config["idle_sleep_s"] = 4.0
    config["idle_after_cycles"] = 1
    config["loop_sleep_s"] = 1.5
    config["min_delay_ms"] = 250
    config["max_delay_ms"] = 500
    if args.hibernate is not None:
        config["gather_hibernate_minutes"] = max(0.0, min(720.0, args.hibernate))
        config["gather_hibernate_max_minutes"] = max(0.0, min(720.0, args.hibernate))
    enabled = {t.strip() for t in args.tasks.split(",") if t.strip()}
    for k in list((config.get("tasks") or {}).keys()):
        config["tasks"][k] = k in enabled
    # também reflete em modules para o worker/zoom
    for k, entry in (config.get("modules") or {}).items():
        if isinstance(entry, dict):
            entry["enabled"] = k in enabled

    instances = parse_emulator_instances(config)
    if not instances:
        print("nenhuma instância")
        return 1
    target = instances[0]
    if args.instance:
        for i in instances:
            if i.name == args.instance or i.display_name == args.instance:
                target = i
    print(f"[harness] instância={target.name} ({target.display_name}) tasks={sorted(enabled)}")
    print(
        "[harness] hibernação="
        f"{config.get('gather_hibernate_minutes')}–"
        f"{config.get('gather_hibernate_max_minutes')} min"
    )
    print(f"[harness] serial={target.serial}")
    if args.queues:
        from src.engine.characters import active_character, ensure_characters
        from src.vision.gather_ui import normalize_gather_queues

        raw: list[dict] = []
        for part in args.queues.split(","):
            part = part.strip()
            if not part:
                continue
            res, _sep, lvl = part.partition(":")
            try:
                level = int(lvl or 1)
            except ValueError:
                level = 1
            raw.append({"enabled": True, "resource": res.strip().lower(), "level": level})
        queues = normalize_gather_queues(raw)
        bucket = config.setdefault("instances", {}).setdefault(target.name, {})
        ensure_characters(bucket)
        char = active_character(bucket)
        char["gather_queues"] = queues
        bucket["gather_queues"] = queues
        print(
            "[harness] filas de coleta (teste): "
            + ", ".join(
                f"{q['resource']}:{q['level']}" for q in queues if q.get("enabled")
            )
        )

    stop = threading.Event()
    logs: list[str] = []

    def log(inst: str, msg: str) -> None:
        line = f"[{inst}] {msg}"
        try:
            print(line, flush=True)
        except UnicodeEncodeError:
            print(line.encode("ascii", "replace").decode("ascii"), flush=True)
        logs.append(line)

    worker = InstanceWorker(target, config, stop, log)
    worker.start()
    if args.wake_test is not None:
        wake = max(1.0, float(args.wake_test))

        def _arm_hibernation() -> None:
            # Só para teste: coloca o worker real em hibernação por N segundos,
            # sem depender de uma coleta bem-sucedida (marchas cheias etc.).
            worker._hibernate_until = time.monotonic() + wake
            print(f"[harness] hibernação de teste armada por {wake:g}s", flush=True)

        threading.Timer(4.0, _arm_hibernation).start()
    if args.dump_stack:
        import faulthandler

        faulthandler.dump_traceback_later(max(5.0, args.seconds * 0.65), repeat=True)
    time.sleep(args.seconds)
    stop.set()
    worker.join(timeout=10)
    print(f"[harness] fim. {len(logs)} linhas de log.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
