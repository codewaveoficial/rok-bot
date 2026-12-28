"""Smoke ao vivo do modo sequencial pela GUI (abre → roda → fecha → próxima).

Requer LDPlayer instalado e as instâncias FECHADAS para testar o ciclo completo
(abrir LDPlayer, entrar no RoK, rodar uma rodada, fechar e passar para a
próxima). Demora alguns minutos (boot do emulador + carregar o jogo).

A GUI usa uma CÓPIA temporária do config; os workers filhos leem o config real,
que NÃO é alterado (conferido pelo hash antes/depois).

IMPORTANTE: o término é assíncrono (via app.after) — bloquear o loop da GUI
com thread.join impede o processamento dos callbacks e trava o fechamento.

Uso: python tools/gui_sequential_smoke.py
"""
from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import src.config as config_mod  # noqa: E402

_REAL_CFG = ROOT / "config.json"
_TMP_CFG = ROOT / "captures" / "_gui_seq_smoke_config.json"
if _REAL_CFG.exists():
    shutil.copy2(_REAL_CFG, _TMP_CFG)
config_mod.CONFIG_PATH = _TMP_CFG
_REAL_HASH_BEFORE = hashlib.sha256(_REAL_CFG.read_bytes()).hexdigest()

from src.gui.app import BotApp  # noqa: E402

errors: list[str] = []
checks: list[str] = []
app = BotApp()
_started = time.monotonic()
_out_file = ROOT / "logs" / "gui_sequential_smoke.txt"
_state = {
    "finishing": False,
    "seq_logged": False,
    "stop_deadline": 0.0,
    "offline_deadline": 0.0,
}


def _report(exc, val, tb) -> None:
    errors.append(f"{exc.__name__}: {val}")
    traceback.print_exception(exc, val, tb)


app.report_callback_exception = _report  # type: ignore[method-assign]


def _messages() -> list[str]:
    try:
        return [e.message for e in app.log_panel._entries]  # noqa: SLF001
    except Exception:
        return []


def _adb_online() -> list[str]:
    adb = r"C:\LDPlayer\LDPlayer9\adb.exe"
    try:
        out = subprocess.run(
            [adb, "devices"], capture_output=True, text=True, timeout=15
        ).stdout
    except Exception as exc:
        errors.append(f"adb devices falhou: {exc}")
        return []
    online = []
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[1] == "device" and parts[0].startswith("127.0.0.1"):
            online.append(parts[0])
    return online


def _start() -> None:
    try:
        app._show_wizard_step(2)
        app.update_idletasks()
        online_before = _adb_online()
        checks.append(f"instâncias online antes de iniciar: {online_before or 'nenhuma'}")
        app.start_all_bot()
        checks.append("start_all_bot chamado (modo sequencial)")
        app.after(2500, _poll)
    except BaseException:
        errors.append(traceback.format_exc())
        _begin_finish()


def _poll() -> None:
    try:
        msgs = _messages()
        if not _state["seq_logged"] and any("Modo sequencial" in m for m in msgs):
            _state["seq_logged"] = True
            checks.append("GUI entrou no modo sequencial")
        if any("Todas as instâncias concluídas" in m for m in msgs):
            checks.append("pausa entre rodadas atingida (instâncias fechadas)")
            _begin_finish()
            return
        if time.monotonic() - _started > 900.0:
            errors.append("timeout de 900s sem chegar à pausa entre rodadas")
            _begin_finish()
            return
    except BaseException:
        errors.append(traceback.format_exc())
        _begin_finish()
        return
    app.after(2000, _poll)


def _begin_finish() -> None:
    if _state["finishing"]:
        return
    _state["finishing"] = True
    try:
        app.stop_bot()
    except Exception as exc:
        errors.append(f"stop_bot: {exc}")
    _state["stop_deadline"] = time.monotonic() + 75.0
    app.after(600, _await_thread)


def _await_thread() -> None:
    """Espera a thread sequencial encerrar SEM bloquear o loop da GUI."""
    thread = getattr(app, "_seq_thread", None)
    if thread is not None and thread.is_alive():
        if time.monotonic() < _state["stop_deadline"]:
            app.after(600, _await_thread)
            return
        errors.append("thread sequencial não encerrou em 75s")
    else:
        checks.append("thread sequencial encerrada")
    _state["offline_deadline"] = time.monotonic() + 45.0
    app.after(1000, _await_offline)


def _await_offline() -> None:
    online = _adb_online()
    if online and time.monotonic() < _state["offline_deadline"]:
        app.after(1500, _await_offline)
        return
    if online:
        errors.append(f"instâncias ainda online no fim: {online}")
    else:
        checks.append("emuladores fechados no fim")
    _finalize()


def _finalize() -> None:
    msgs = _messages()
    try:
        _out_file.write_text("\n".join(msgs), encoding="utf-8")
    except Exception as exc:
        errors.append(f"salvar log: {exc}")
    if _REAL_CFG.exists():
        after = hashlib.sha256(_REAL_CFG.read_bytes()).hexdigest()
        if after == _REAL_HASH_BEFORE:
            checks.append("config.json real inalterado")
        else:
            errors.append("config.json real mudou durante o smoke!")
    for key in (
        "Modo sequencial",
        "Rodada 1:",
        "toquei em 'Toque para Iniciar'",
        "Tela de login",
        "Rodada concluída",
        "Instância LDPlayer fechada",
        "Instância Farm_2 fechada",
        "Todas as instâncias concluídas",
        "Hibernando por",
    ):
        hits = [m for m in msgs if key in m]
        checks.append(f"log '{key}': {len(hits)} ocorrência(s)")
    try:
        app.destroy()
    except Exception:
        pass
    try:
        _TMP_CFG.unlink()
    except Exception:
        pass


app.after(1200, _start)
app.mainloop()
print("\n".join(checks))
print("errors:", errors)
print("log em", _out_file)
raise SystemExit(0 if not errors else 1)
