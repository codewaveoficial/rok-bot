import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# DPI antes de qualquer janela/clique Win32 (evita toque deslocado)
try:
    from src.adb.win_input import ensure_dpi_awareness

    ensure_dpi_awareness()
except Exception:
    pass

from src.gui.app import run

if __name__ == "__main__":
    run()
