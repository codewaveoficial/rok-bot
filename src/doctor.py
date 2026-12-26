"""Diagnóstico do primeiro uso — compartilhado entre CLI e GUI."""

from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Any

from src.adb.device import AdbDevice, AdbError
from src.adb.ldplayer import (
    EmulatorInstance,
    adb_path_from_config,
    console_path,
    instance_serial,
    parse_emulator_instances,
)
from src.config import validate_config
from src.vision.captcha import VERIFICATION_TEMPLATES
from src.vision.inventory import CRITICAL_TEMPLATES, OPTIONAL_TEMPLATES, template_status
from src.vision.matcher import TemplateMatcher
from src.vision.screen_state import is_black_frame


def _ok(ok: bool) -> str:
    return "[ OK ]" if ok else "[FALHA]"


def _probe(inst: EmulatorInstance, config: dict[str, Any]) -> tuple[bool, str]:
    device = AdbDevice(adb_path_from_config(config), instance_serial(inst, config))
    try:
        device.connect()
        if device.is_online():
            return True, "online"
        return False, "offline"
    except Exception as exc:  # diagnóstico nunca pode quebrar por causa do ADB
        return False, str(exc)


def run_doctor(config: dict[str, Any], *, deep: bool = True) -> tuple[list[str], list[str]]:
    """Executa o checklist. Retorna (linhas, problemas).

    `deep=False` pula ADB/instâncias (útil para checagem rápida sem emulador).
    """
    lines: list[str] = []
    problems: list[str] = []

    # --- Python -----------------------------------------------------------
    py = sys.version_info
    lines.append(f"{_ok(py >= (3, 10))} Python {py.major}.{py.minor}.{py.micro}")
    if py < (3, 10):
        problems.append("Python 3.10+ é obrigatório.")

    # --- LDPlayer / ADB ---------------------------------------------------
    adb = adb_path_from_config(config)
    adb_ok = Path(adb).exists()
    lines.append(f"{_ok(adb_ok)} adb.exe: {adb}")
    if not adb_ok:
        problems.append("adb.exe não encontrado — ajuste ldplayer_path/adb_path.")

    console = console_path(config)
    console_ok = console.exists()
    lines.append(f"{_ok(console_ok)} ldconsole: {console}")
    if not console_ok:
        problems.append("ldconsole.exe não encontrado — o LDPlayer 9 está instalado?")

    # --- Instâncias -------------------------------------------------------
    instances = parse_emulator_instances(config)
    lines.append(f"{_ok(bool(instances))} instâncias LDPlayer: {len(instances)}")
    for inst in instances:
        lines.append(f"       - {inst.name} ({inst.display_name}) {inst.resolution_label}")
        if not inst.resolution_ok(
            int(config.get("recommended_width", 1280)),
            int(config.get("recommended_height", 720)),
            int(config.get("recommended_dpi", 240)),
        ):
            problems.append(
                f"{inst.name}: resolução {inst.resolution_label} ≠ 1280x720@240. "
                "Use 'Ajustar 1280x720' na GUI."
            )
    if not instances:
        problems.append("Nenhuma instância LDPlayer — crie uma no LDPlayer 9.")

    # --- Conexão / jogo ---------------------------------------------------
    online_inst: EmulatorInstance | None = None
    if deep and instances:
        for inst in instances:
            online, detail = _probe(inst, config)
            lines.append(f"{_ok(online)} ADB {inst.name}: {detail}")
            if online and online_inst is None:
                online_inst = inst
        if online_inst is not None:
            try:
                from src.adb.game import find_rok_package

                pkg, detail = find_rok_package(adb, instance_serial(online_inst, config))
                lines.append(f"{_ok(pkg is not None)} Rise of Kingdoms: {detail}")
                if pkg is None:
                    problems.append("RoK não instalado na instância online.")
            except Exception as exc:
                lines.append(f"[ AVISO] checagem do jogo falhou: {exc}")
            try:
                device = AdbDevice(adb, instance_serial(online_inst, config))
                device.connect()
                booted = device.boot_completed()
                lines.append(
                    f"{_ok(booted)} boot_completed: "
                    + ("sim" if booted else "não (ainda iniciando?)")
                )
                shot = device.screenshot()
                if is_black_frame(shot):
                    lines.append(
                        "[ AVISO] screenshot preto — possível bloqueio de tela do LDPlayer."
                    )
                    lines.append("        tentando acordar/desbloquear: " + device.wake_up())
                    time.sleep(2.0)
                    shot = device.screenshot()
                    if is_black_frame(shot):
                        problems.append(
                            "Tela continua preta — verifique o bloqueio de tela do LDPlayer."
                        )
                h, w = shot.shape[:2]
                lines.append(f"{_ok(w == 1280 and h == 720)} screenshot ADB: {w}x{h}")
                if (w, h) != (1280, 720):
                    problems.append("Screenshot ≠ 1280x720 — os templates não vão bater.")
            except Exception as exc:
                lines.append(f"[FALHA] screenshot: {exc}")
                problems.append("Não foi possível capturar screenshot via ADB.")
    elif deep:
        lines.append("[ AVISO] nenhuma instância online para teste de ADB/jogo.")
        lines.append(
            "        Se a instância está aberta e mesmo assim offline, ative o ADB debug "
            "(conexão local) nas configurações do LDPlayer."
        )
        if instances:
            problems.append(
                "Nenhuma instância online — inicie o LDPlayer (ou use --start <instância>)."
            )

    # --- OCR --------------------------------------------------------------
    try:
        import pytesseract  # noqa: F401

        try:
            version = pytesseract.get_tesseract_version()
            lines.append(f"{_ok(True)} Tesseract OCR: {version}")
        except Exception:
            lines.append(
                "[ AVISO] pytesseract instalado, mas o binário tesseract não está no PATH."
            )
            lines.append("        OCR de botões fica desligado (templates continuam funcionando).")
    except Exception:
        lines.append("[ AVISO] pytesseract não instalado — OCR de botões desligado.")

    # --- Templates --------------------------------------------------------
    lang = str(config.get("game_language", "pt") or "pt")
    matcher = TemplateMatcher(lang, float(config.get("match_threshold", 0.82)))
    status = template_status(matcher, CRITICAL_TEMPLATES)
    lines.append(f"{_ok(bool(status.present))} templates críticos em assets/{lang}/: {status.ratio}")
    for name in status.missing:
        lines.append(f"       - falta: {name}")
    if status.missing:
        lines.append(
            "[ AVISO] templates críticos ausentes: o bot usa fallback por cor/layout, "
            "mas fica menos confiável. Capture via GUI → Capturar template."
        )
    optional_missing = [n for n in OPTIONAL_TEMPLATES if not matcher.has_template(n)]
    if optional_missing:
        lines.append(f"[ INFO] templates opcionais ausentes: {', '.join(optional_missing)}")
    if not any(matcher.has_template(n) for n in VERIFICATION_TEMPLATES):
        lines.append("[ AVISO] sem templates de verificação — usando fallback OCR para captcha.")

    # --- Config -----------------------------------------------------------
    for warning in validate_config(config):
        lines.append(f"[ AVISO] {warning}")
    tasks = [k for k, v in (config.get("tasks") or {}).items() if v]
    lines.append(f"[ INFO] módulos ativos: {', '.join(tasks) or 'nenhum'}")

    return lines, problems


def format_report(lines: list[str], problems: list[str]) -> list[str]:
    """Cabeçalho + linhas + veredito, pronto para imprimir/logar."""
    out = ["=" * 64, "RoK Bot — diagnóstico do primeiro uso", "=" * 64]
    out.extend(lines)
    out.append("-" * 64)
    if problems:
        out.append("Corrija antes de testar:")
        out.extend(f"  • {p}" for p in problems)
    else:
        out.append("Tudo pronto. Próximo passo: python main.py (ou --run <instância>).")
    return out
