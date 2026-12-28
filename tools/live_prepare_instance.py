"""Teste ao vivo da preparação sequencial de UMA instância.

Abre o LDPlayer (se fechado), abre o Rise of Kingdoms (am start), toca em
"Toque para Iniciar" se aparecer, espera detectar cidade/mapa. Depois fecha a
instância (a menos que --keep-open).

Útil para depurar o modo sequencial sem rodar o bot inteiro.

Uso:
    python tools/live_prepare_instance.py --instance leidian1
    python tools/live_prepare_instance.py --instance leidian0 --keep-open
"""
from __future__ import annotations

import argparse
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.adb.ldplayer import parse_emulator_instances  # noqa: E402
from src.config import load_config  # noqa: E402
from src.engine.sequential import close_instance, prepare_instance  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--instance", default=None)
    ap.add_argument("--keep-open", action="store_true", help="não fechar no fim")
    args = ap.parse_args()

    config = load_config()
    instances = parse_emulator_instances(config)
    if not instances:
        print("Nenhuma instância LDPlayer encontrada.")
        return 1
    target = instances[0]
    if args.instance:
        for inst in instances:
            if inst.name == args.instance or inst.display_name == args.instance:
                target = inst
    stop = threading.Event()

    def log(inst: str, msg: str) -> None:
        line = f"[{inst}] {msg}"
        try:
            print(line, flush=True)
        except UnicodeEncodeError:
            print(line.encode("ascii", "replace").decode("ascii"), flush=True)

    ok = prepare_instance(target, config, log, stop)
    print(f"PREPARED={ok}", flush=True)
    if not args.keep_open:
        close_instance(target, config, log)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
