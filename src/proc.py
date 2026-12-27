"""Execução de subprocessos no Windows sem piscar janelas de console.

Quando o bot roda como executável sem console (``console=False`` no PyInstaller),
cada chamada a ``adb.exe`` / ``ldconsole.exe`` abre uma janela de console que
pisca e fecha. Passamos ``CREATE_NO_WINDOW`` + ``STARTUPINFO(SW_HIDE)`` para
que tudo rode escondido e a experiência fique limpa.
"""
from __future__ import annotations

import subprocess
import sys

IS_WINDOWS = sys.platform.startswith("win")
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)


def hidden_kwargs() -> dict:
    """kwargs para ``subprocess.run`` / ``Popen`` rodarem sem janela no Windows."""
    if not IS_WINDOWS:
        return {}
    try:
        si = subprocess.STARTUPINFO()  # type: ignore[attr-defined]
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW  # type: ignore[attr-defined]
        si.wShowWindow = 0  # SW_HIDE
        return {"creationflags": CREATE_NO_WINDOW, "startupinfo": si}
    except Exception:
        return {"creationflags": CREATE_NO_WINDOW}
