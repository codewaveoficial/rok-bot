"""Pacote da GUI.

``run`` é importado sob demanda para que módulos leves (tema, classificação de
log, prontidão) possam ser usados em testes sem instalar o customtkinter.
"""

from typing import Any


def __getattr__(name: str) -> Any:
    if name == "run":
        from src.gui.app import run

        return run
    raise AttributeError(f"module 'src.gui' has no attribute {name!r}")


__all__ = ["run"]
