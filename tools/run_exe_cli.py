"""Roda o RoKBot.exe em modo CLI capturando a saída em tempo real.

Útil para validar o executável congelado (onefile), inclusive o modo sequencial
(`--run-all`), sem depender de console visível.

Uso:
    python tools/run_exe_cli.py --list
    python tools/run_exe_cli.py --run-all --max-seconds 300 --timeout 420
    python tools/run_exe_cli.py --doctor --quick
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--timeout", type=float, default=420.0)
    ap.add_argument("--log", default=str(ROOT / "logs" / "exe_cli.txt"))
    ns, args = ap.parse_known_args()
    exe = ROOT / "RoKBot.exe"
    if not exe.exists():
        print("RoKBot.exe não encontrado na raiz do projeto.")
        return 1
    args = list(args)
    log_path = Path(ns.log)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    print(f"[run_exe_cli] {exe} {' '.join(args)} (log: {log_path})", flush=True)
    proc = subprocess.Popen(
        [str(exe), *args],
        cwd=str(ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )
    started = time.monotonic()
    timed_out = False
    with log_path.open("w", encoding="utf-8") as fh:
        try:
            assert proc.stdout is not None
            for line in proc.stdout:
                fh.write(line)
                fh.flush()
                try:
                    sys.stdout.write(line)
                    sys.stdout.flush()
                except UnicodeEncodeError:
                    pass
                if ns.timeout and time.monotonic() - started > ns.timeout:
                    timed_out = True
                    break
        finally:
            if proc.poll() is None:
                try:
                    proc.terminate()
                except Exception:
                    pass
                try:
                    proc.wait(timeout=15)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
    rc = proc.poll()
    print(f"\n[run_exe_cli] fim rc={rc} timeout={timed_out} elapsed={time.monotonic()-started:.0f}s", flush=True)
    return 0 if rc == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
