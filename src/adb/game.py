from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass

from src.adb.bluestacks import BlueStacksInstance, InstanceProbe
from src.proc import hidden_kwargs

# Pacotes conhecidos do Rise of Kingdoms (Play / variantes)
ROK_PACKAGES: tuple[str, ...] = (
    "com.lilithgame.roc.gp",
    "com.lilithgames.rok",
    "com.lilithgame.roc.gl",
    "com.lilithgame.roc.cn",
)


@dataclass
class GameInstallStatus:
    instance: BlueStacksInstance
    online: bool
    installed: bool
    package: str | None
    detail: str


def _adb(adb_path: str, args: list[str], timeout: int = 20) -> str:
    completed = subprocess.run(
        [adb_path, *args],
        capture_output=True,
        timeout=timeout,
        check=False,
        **hidden_kwargs(),
    )
    out = completed.stdout.decode("utf-8", errors="ignore")
    err = completed.stderr.decode("utf-8", errors="ignore")
    # Prefer stdout; se vazio e stderr tiver conteudo util, usa stderr
    if out.strip():
        return out.strip()
    return err.strip()


def _ensure_shell(adb_path: str, serial: str) -> str | None:
    """Garante shell basico. Retorna mensagem de erro ou None se OK."""
    try:
        _adb(adb_path, ["connect", serial], timeout=8)
        prop = _adb(
            adb_path,
            ["-s", serial, "shell", "getprop", "ro.build.version.release"],
            timeout=10,
        )
    except Exception as exc:
        return str(exc)
    low = prop.lower()
    if "error:" in low or "not found" in low or "offline" in low:
        return prop[:160]
    if not prop:
        return "shell vazio"
    return None


def _package_installed_dumpsys(adb_path: str, serial: str, package: str) -> tuple[bool, str]:
    """BlueStacks: pm list/path costuma fechar (error: closed); dumpsys funciona."""
    try:
        text = _adb(
            adb_path,
            ["-s", serial, "shell", "dumpsys", "package", package],
            timeout=25,
        )
    except Exception as exc:
        return False, str(exc)

    low = text.lower()
    if "error: closed" in low:
        return False, "error: closed"
    if f"unable to find package: {package}".lower() in low:
        return False, "nao instalado"
    match = re.search(r"versionName=(\S+)", text)
    if match:
        return True, f"{package} v{match.group(1)}"
    # fallback: codePath costuma existir se instalado
    if "codePath=" in text and package in text:
        return True, package
    return False, "nao instalado"


def find_rok_package(adb_path: str, serial: str) -> tuple[str | None, str]:
    """Retorna (package, detail). package None se nao achar."""
    shell_err = _ensure_shell(adb_path, serial)
    if shell_err:
        # tenta reconnect uma vez
        try:
            _adb(adb_path, ["disconnect", serial], timeout=4)
        except Exception:
            pass
        shell_err = _ensure_shell(adb_path, serial)
        if shell_err:
            return None, f"ADB shell indisponivel: {shell_err}"

    last_detail = "Rise of Kingdoms nao instalado"
    for pkg in ROK_PACKAGES:
        ok, detail = _package_installed_dumpsys(adb_path, serial, pkg)
        if ok:
            return pkg, f"encontrado {detail}"
        if "closed" in detail.lower():
            # reconnect e tenta este pacote de novo
            try:
                _adb(adb_path, ["disconnect", serial], timeout=4)
                _adb(adb_path, ["connect", serial], timeout=8)
            except Exception:
                pass
            ok, detail = _package_installed_dumpsys(adb_path, serial, pkg)
            if ok:
                return pkg, f"encontrado {detail}"
            if "closed" in detail.lower():
                last_detail = detail
                continue
        last_detail = detail

    return None, last_detail


def probe_game_on_instances(
    probes: list[InstanceProbe],
    adb_path: str,
) -> list[GameInstallStatus]:
    results: list[GameInstallStatus] = []
    for probe in probes:
        inst = probe.instance
        if not probe.online:
            results.append(
                GameInstallStatus(
                    instance=inst,
                    online=False,
                    installed=False,
                    package=None,
                    detail="Instancia offline — inicie na etapa 1",
                )
            )
            continue
        pkg, detail = find_rok_package(adb_path, inst.serial)
        results.append(
            GameInstallStatus(
                instance=inst,
                online=True,
                installed=pkg is not None,
                package=pkg,
                detail=detail,
            )
        )
    return results
