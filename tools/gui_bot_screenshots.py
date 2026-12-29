"""Captura as abas do Bot em estado estável (para inspeção visual).

Usa PrintWindow (tools/gui_capture.py), que funciona mesmo com os emuladores
abertos cobrindo a janela do bot. Cada aba é capturada numa instância nova do
app — trocar de aba na mesma janela pode deixar "fantasma" no PrintWindow.

Uso: python tools/gui_bot_screenshots.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PIL import ImageGrab  # noqa: E402

from gui_capture import capture_window  # noqa: E402
from src.gui.app import BotApp  # noqa: E402

TABS = [
    ("Central", "gui_bot_central.png"),
    ("Treino", "gui_tab_treino.png"),
    ("Construções", "gui_tab_construcoes.png"),
    ("Coletas", "gui_coletas.png"),
    ("Hibernação", "gui_tab_hibernacao.png"),
    ("Configuração", "gui_tab_config.png"),
]


def snap_tab(tab: str, filename: str) -> None:
    app = BotApp()

    def show() -> None:
        app._show_wizard_step(2)
        app.bot_tabs.set(tab)
        app.update_idletasks()
        # deixa o Tk pintar a aba antes de renderizar a janela
        app.after(1600, do_grab)

    def do_grab() -> None:
        app.update_idletasks()
        img = None
        try:
            img = capture_window(app)
        except Exception as exc:
            print("PrintWindow falhou:", exc, flush=True)
        if img is None:
            # Fallback: captura da tela (só funciona com o app em primeiro plano)
            x, y = app.winfo_rootx(), app.winfo_rooty()
            w, h = app.winfo_width(), app.winfo_height()
            img = ImageGrab.grab(bbox=(x, y, x + w, y + h))
        out = ROOT / "captures" / filename
        img.save(out)
        print("saved", out, img.size, flush=True)
        app.after(200, app.destroy)

    app.after(1000, show)
    app.mainloop()


for _tab, _filename in TABS:
    snap_tab(_tab, _filename)
print("DONE", flush=True)
