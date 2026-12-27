"""Captura as abas do Bot com o app em estado estável (para inspeção visual)."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PIL import ImageGrab

from src.gui.app import BotApp

app = BotApp()


def grab(name: str) -> None:
    app.update_idletasks()
    x, y = app.winfo_rootx(), app.winfo_rooty()
    w, h = app.winfo_width(), app.winfo_height()
    shot = ImageGrab.grab(bbox=(x, y, x + w, y + h))
    out = ROOT / "captures" / name
    shot.save(out)
    print("saved", out, shot.size, flush=True)


TABS = [
    ("Central", "gui_bot_central.png"),
    ("Treino", "gui_tab_treino.png"),
    ("Construções", "gui_tab_construcoes.png"),
    ("Coletas", "gui_coletas.png"),
    ("Configuração", "gui_tab_config.png"),
]


def show_bot() -> None:
    app._show_wizard_step(2)
    app.update_idletasks()
    next_tab(0)


def next_tab(i: int) -> None:
    if i >= len(TABS):
        app.after(200, app.destroy)
        return
    name, filename = TABS[i]
    app.bot_tabs.set(name)
    app.update_idletasks()

    def do_grab() -> None:
        grab(filename)
        app.after(250, lambda: next_tab(i + 1))

    # deixa o Tk pintar tudo antes de capturar
    app.after(800, do_grab)


app.after(1200, show_bot)
app.mainloop()
print("DONE", flush=True)
