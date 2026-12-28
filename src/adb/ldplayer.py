"""LDPlayer 9 — descoberta de instâncias e ADB."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from src.proc import hidden_kwargs


DEFAULT_LD_DIR = Path(r"C:\LDPlayer\LDPlayer9")
DEFAULT_ADB = DEFAULT_LD_DIR / "adb.exe"
DEFAULT_CONSOLE = DEFAULT_LD_DIR / "ldconsole.exe"
DEFAULT_VMS_CONFIG = DEFAULT_LD_DIR / "vms" / "config"


@dataclass(frozen=True)
class EmulatorInstance:
    """Instância do emulador (LDPlayer). Mantém API compatível com o worker/GUI."""

    name: str  # id interno: leidian0, leidian1, ...
    display_name: str  # Farm_1, etc.
    adb_port: int
    width: int
    height: int
    dpi: int
    index: int = 0

    @property
    def serial(self) -> str:
        return f"127.0.0.1:{self.adb_port}"

    @property
    def is_landscape(self) -> bool:
        return self.width >= self.height

    @property
    def resolution_label(self) -> str:
        return f"{self.width}x{self.height} @ {self.dpi}dpi"

    def resolution_ok(self, width: int = 1280, height: int = 720, dpi: int = 240) -> bool:
        return (
            self.width == width
            and self.height == height
            and self.dpi == dpi
            and self.is_landscape
        )


# Alias para não quebrar imports antigos
BlueStacksInstance = EmulatorInstance


@dataclass
class InstanceProbe:
    instance: EmulatorInstance
    online: bool
    detail: str = ""


def detect_ldplayer_dir() -> Path | None:
    """Tenta achar a instalação do LDPlayer 9 em caminhos comuns.

    Retorna None se não encontrar (Linux/CI, por exemplo).
    """
    candidates: list[Path] = []
    for env in ("LDPLAYER_HOME", "LD_PLAYER_HOME"):
        raw = os.environ.get(env)
        if raw:
            candidates.append(Path(raw))

    drives = ["C:", "D:", "E:"]
    subs = [
        "LDPlayer/LDPlayer9",
        "LDPlayer/LDPlayer9.1",
        "Program Files/LDPlayer/LDPlayer9",
        "Program Files (x86)/LDPlayer/LDPlayer9",
        "leidian/LDPlayer9",
    ]
    for drive in drives:
        for sub in subs:
            candidates.append(Path(drive + "/") / sub)
        base = Path(drive + "/LDPlayer")
        if base.exists():
            candidates.extend(sorted(base.glob("LDPlayer9*")))

    for candidate in candidates:
        if (candidate / "ldconsole.exe").exists() or (candidate / "adb.exe").exists():
            return candidate

    for exe in ("ldconsole.exe", "dnconsole.exe"):
        found = shutil.which(exe)
        if found:
            return Path(found).parent
    return None


def ldplayer_dir(config: dict[str, Any] | None = None) -> Path:
    if config:
        raw = config.get("ldplayer_path") or config.get("bluestacks_path")
        if raw:
            return Path(str(raw))
    return DEFAULT_LD_DIR


def adb_path_from_config(config: dict[str, Any]) -> str:
    raw = config.get("adb_path")
    if raw and Path(str(raw)).exists():
        return str(raw)
    candidate = ldplayer_dir(config) / "adb.exe"
    if candidate.exists():
        return str(candidate)
    found = shutil.which("adb.exe") or shutil.which("adb")
    if found:
        return str(found)
    return str(DEFAULT_ADB)


def console_path(config: dict[str, Any] | None = None) -> Path:
    base = ldplayer_dir(config)
    for name in ("ldconsole.exe", "dnconsole.exe"):
        p = base / name
        if p.exists():
            return p
    for name in ("ldconsole.exe", "dnconsole.exe"):
        found = shutil.which(name)
        if found:
            return Path(found)
    return DEFAULT_CONSOLE


def _adb_port_for_index(index: int) -> int:
    # LDPlayer: índice 0 → 5555, 1 → 5557, 2 → 5559...
    return 5555 + int(index) * 2


def _parse_list2_line(line: str) -> EmulatorInstance | None:
    """Formato list2: index,title,topWnd,bindWnd,androidStarted,pid,vboxPid,width,height,dpi.

    Aceita também o `list` antigo (7 campos, sem resolução) e aspas nos campos.
    """
    parts = [p.strip().strip('"') for p in line.strip().split(",")]
    if len(parts) < 7:
        return None
    try:
        index = int(parts[0])
        display = parts[1] or f"LDPlayer-{index}"
        width = int(parts[7]) if len(parts) > 7 else 0
        height = int(parts[8]) if len(parts) > 8 else 0
        dpi = int(parts[9]) if len(parts) > 9 else 0
    except ValueError:
        return None
    name = f"leidian{index}"
    return EmulatorInstance(
        name=name,
        display_name=display,
        adb_port=_adb_port_for_index(index),
        width=width,
        height=height,
        dpi=dpi,
        index=index,
    )


def _parse_vm_config(path: Path) -> EmulatorInstance | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    stem = path.stem  # leidian0
    if not stem.startswith("leidian"):
        return None
    try:
        index = int(stem.replace("leidian", ""))
    except ValueError:
        return None
    res = data.get("advancedSettings.resolution") or {}
    try:
        width = int(res.get("width") or 0)
        height = int(res.get("height") or 0)
        dpi = int(data.get("advancedSettings.resolutionDpi") or 0)
    except (TypeError, ValueError):
        width = height = dpi = 0
    display = str(data.get("statusSettings.playerName") or stem)
    raw_port = data.get("advancedSettings.adbPort") or data.get("adbPort")
    try:
        adb_port = int(raw_port) if raw_port else _adb_port_for_index(index)
    except (TypeError, ValueError):
        adb_port = _adb_port_for_index(index)
    return EmulatorInstance(
        name=stem,
        display_name=display,
        adb_port=adb_port,
        width=width,
        height=height,
        dpi=dpi,
        index=index,
    )


def _run_console_list(config: dict[str, Any] | None, command: str) -> str:
    exe = console_path(config)
    if not exe.exists():
        return ""
    try:
        completed = subprocess.run(
            [str(exe), command],
            cwd=str(exe.parent),
            capture_output=True,
            text=True,
            timeout=12,
            check=False,
            encoding="utf-8",
            errors="ignore",
            **hidden_kwargs(),
        )
    except Exception:
        return ""
    return completed.stdout or ""


def list_instances_via_console(config: dict[str, Any] | None = None) -> list[EmulatorInstance]:
    """Lista instâncias via ldconsole. Tenta `list2` e, se vazio, `list`."""
    out: list[EmulatorInstance] = []
    for command in ("list2", "list"):
        for line in _run_console_list(config, command).splitlines():
            inst = _parse_list2_line(line)
            if inst is not None and all(i.name != inst.name for i in out):
                out.append(inst)
        if out:
            break
    return sorted(out, key=lambda i: i.index)


def parse_ldplayer_vms(config_dir: str | Path | None = None) -> list[EmulatorInstance]:
    root = Path(config_dir) if config_dir else DEFAULT_VMS_CONFIG
    if not root.exists():
        return []
    out: list[EmulatorInstance] = []
    for path in sorted(root.glob("leidian*.config")):
        if path.name == "leidians.config":
            continue
        inst = _parse_vm_config(path)
        if inst is not None:
            out.append(inst)
    return sorted(out, key=lambda i: i.index)


def parse_emulator_instances(config: dict[str, Any]) -> list[EmulatorInstance]:
    """Lista instâncias LDPlayer.

    O console (`ldconsole list2`) é a fonte principal; os `.config` das VMs
    complementam porta ADB e resolução (o console nem sempre informa a porta
    real usada pelo LDPlayer).
    """
    via_console = list_instances_via_console(config)
    vms = parse_ldplayer_vms(config.get("ldplayer_vms_config"))
    if not via_console:
        return vms

    by_name = {inst.name: inst for inst in vms}
    merged: list[EmulatorInstance] = []
    for inst in via_console:
        vm = by_name.get(inst.name)
        if vm is None:
            merged.append(inst)
            continue
        merged.append(
            EmulatorInstance(
                name=inst.name,
                display_name=inst.display_name or vm.display_name,
                adb_port=vm.adb_port or inst.adb_port,
                width=vm.width or inst.width,
                height=vm.height or inst.height,
                dpi=vm.dpi or inst.dpi,
                index=inst.index,
            )
        )
    return merged


# Compat: GUI antiga chama parse_bluestacks_conf
def parse_bluestacks_conf(path: str | Path | None = None) -> list[EmulatorInstance]:
    if path:
        p = Path(path)
        # Se apontar para pasta/arquivo LD, usa parse de VMs
        if p.is_dir() or "leidian" in p.name.lower() or "ldplayer" in str(p).lower():
            return parse_ldplayer_vms(p if p.is_dir() else p.parent)
    return parse_ldplayer_vms()


def instance_serial(inst: EmulatorInstance, config: dict[str, Any] | None = None) -> str:
    overrides = (config or {}).get("adb_serial_overrides") or {}
    if inst.name in overrides:
        return str(overrides[inst.name])
    if inst.display_name in overrides:
        return str(overrides[inst.display_name])
    return inst.serial


def _run_console(config: dict[str, Any] | None, args: list[str], timeout: int = 30) -> str:
    exe = console_path(config)
    if not exe.exists():
        return f"ldconsole não encontrado: {exe}"
    try:
        completed = subprocess.run(
            [str(exe), *args],
            cwd=str(exe.parent),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            encoding="utf-8",
            errors="ignore",
            **hidden_kwargs(),
        )
    except Exception as exc:
        return str(exc)
    return (completed.stdout or completed.stderr or "").strip()


def launch_instance(inst: EmulatorInstance, config: dict[str, Any] | None = None) -> str:
    return _run_console(config, ["launch", "--index", str(inst.index)])


def quit_instance(
    inst: EmulatorInstance, config: dict[str, Any] | None = None
) -> str:
    """Fecha a instância no LDPlayer (usado pelo modo sequencial)."""
    return _run_console(config, ["quit", "--index", str(inst.index)], timeout=30)


def reboot_instance(inst: EmulatorInstance, config: dict[str, Any] | None = None) -> str:
    return _run_console(config, ["reboot", "--index", str(inst.index)], timeout=60)


def set_resolution(
    inst: EmulatorInstance,
    width: int = 1280,
    height: int = 720,
    dpi: int = 240,
    config: dict[str, Any] | None = None,
) -> str:
    return _run_console(
        config,
        [
            "modify",
            "--index",
            str(inst.index),
            "--resolution",
            f"{width},{height},{dpi}",
        ],
    )


def ensure_display_matches_adb(
    inst: EmulatorInstance,
    config: dict[str, Any] | None = None,
    *,
    width: int = 1280,
    height: int = 720,
    dpi: int = 240,
    reboot_if_needed: bool = False,
    apply_android_resolution: bool = False,
    log: Callable[[str], None] | None = None,
) -> list[str]:
    """Alinha a janela ao ADB. Por padrão NÃO reinicia a instância (não fecha o RoK).

    - apply_android_resolution=True: chama ldconsole modify (só use no botão manual).
    - reboot_if_needed=True: reinicia após modify (só use no botão manual).
    """
    messages: list[str] = []

    def _log(msg: str) -> None:
        messages.append(msg)
        if log:
            log(msg)

    # 1) Resolução Android (guest) — nunca reboot automático no start do bot
    if not inst.resolution_ok(width, height, dpi):
        _log(
            f"Resolução Android {inst.resolution_label} ≠ {width}x{height}@{dpi}"
        )
        if apply_android_resolution:
            _log("Ajustando via ldconsole modify...")
            out = set_resolution(inst, width, height, dpi, config)
            if out:
                _log(f"ldconsole modify: {out}")
            if reboot_if_needed:
                _log("Reiniciando instância para aplicar resolução...")
                reboot_instance(inst, config)
                import time as _time

                _time.sleep(8.0)
        else:
            _log(
                "Mantendo a instância aberta (sem reboot). "
                "Use 'Ajustar display' na GUI se quiser forçar 1280x720."
            )
    else:
        _log(f"Resolução Android OK: {inst.resolution_label}")

    # 2) Só redimensiona a janela Windows (não fecha o emulador)
    try:
        from src.adb.win_input import resize_window_to_game_size

        msg = resize_window_to_game_size(inst.display_name, width, height)
        _log(msg)
    except Exception as exc:
        _log(f"Resize da janela falhou: {exc}")

    return messages


def open_multi_instance_manager(config: dict[str, Any] | None = None) -> str:
    base = ldplayer_dir(config)
    multi = base / "dnmultiplayer.exe"
    if multi.exists():
        try:
            subprocess.Popen([str(multi)], cwd=str(base))
            return f"Aberto: {multi}"
        except Exception as exc:
            return str(exc)
    return _run_console(config, ["list2"])


def probe_instance(
    inst: EmulatorInstance,
    adb_path: str,
    *,
    attempts: int = 2,
    delay_s: float = 1.0,
) -> InstanceProbe:
    """Conecta e verifica ADB/boot. Repete algumas vezes (boot do emulador é lento)."""
    from src.adb.device import AdbDevice

    device = AdbDevice(adb_path, inst.serial, input_backend="win32", window_title=inst.display_name)
    last = ""
    for attempt in range(max(1, int(attempts))):
        try:
            device.connect()
            if device.is_online():
                booted = device.boot_completed()
                return InstanceProbe(inst, True, "online" if booted else "online (iniciando)")
            last = "offline"
        except Exception as exc:
            last = str(exc)
        if attempt + 1 < max(1, int(attempts)):
            time.sleep(max(0.0, float(delay_s)))
    return InstanceProbe(inst, False, last or "offline")


def probe_all_instances(
    instances: list[EmulatorInstance], adb_path: str
) -> list[InstanceProbe]:
    return [probe_instance(inst, adb_path) for inst in instances]
