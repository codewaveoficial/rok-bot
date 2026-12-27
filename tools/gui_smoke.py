"""Smoke test da GUI: abre, navega nas etapas, captura screenshot e fecha."""
from __future__ import annotations

import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import shutil  # noqa: E402

from PIL import ImageGrab  # noqa: E402

from src.gui.app import BotApp  # noqa: E402

# Backup do config: o smoke exercita "Ativar recomendados" e restaura no fim.
_CFG = ROOT / "config.json"
_CFG_BAK = ROOT / ".config.json.guismoke"
if _CFG.exists():
    shutil.copy2(_CFG, _CFG_BAK)

errors: list[str] = []
app = BotApp()


def _report(exc, val, tb) -> None:
    errors.append(f"{exc.__name__}: {val}")
    traceback.print_exception(exc, val, tb)


app.report_callback_exception = _report  # type: ignore[method-assign]


def _snap(name: str) -> None:
    try:
        app.lift()
        app.update_idletasks()
        x, y = app.winfo_rootx(), app.winfo_rooty()
        w, h = app.winfo_width(), app.winfo_height()
        shot = ImageGrab.grab(bbox=(x, y, x + w, y + h))
        out = ROOT / "captures" / name
        shot.save(out)
        print("screenshot:", out, shot.size)
    except Exception as exc:
        print("screenshot falhou:", exc)


def _step2() -> None:
    try:
        app._show_wizard_step(2)
        app.update_idletasks()
        print("step 2 ok")
        try:
            app.enable_recommended_modules()
            print("recommended ok")
        except Exception:
            errors.append(traceback.format_exc())
        try:
            app._refresh_readiness()
            print("readiness ok")
        except Exception:
            errors.append(traceback.format_exc())
    except Exception:
        errors.append(traceback.format_exc())


def _step1() -> None:
    try:
        app._show_wizard_step(1)
        app.update_idletasks()
        print("step 1 ok")
    except Exception:
        errors.append(traceback.format_exc())


def _finish() -> None:
    print("errors:", errors)
    app.destroy()
    try:
        if _CFG_BAK.exists():
            shutil.copy2(_CFG_BAK, _CFG)
            _CFG_BAK.unlink()
    except Exception as exc:
        print("restore config falhou:", exc)


app.after(800, _step2)
app.after(3800, lambda: _snap("gui_step2.png"))
app.after(5200, _step1)
app.after(7000, lambda: _snap("gui_step1.png"))
app.after(9500, _finish)
app.mainloop()
print("GUI SMOKE OK" if not errors else "GUI SMOKE WITH ERRORS")
raise SystemExit(0 if not errors else 1)
