from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
ASSETS = SRC / "assets"
DATA = SRC / "data"
CAPTURES = ROOT / "captures"
LOGS = ROOT / "logs"
CONFIG_PATH = ROOT / "config.json"
CONFIG_EXAMPLE = ROOT / "config.example.json"


def ensure_runtime_dirs() -> None:
    CAPTURES.mkdir(parents=True, exist_ok=True)
    LOGS.mkdir(parents=True, exist_ok=True)
    (ASSETS / "pt").mkdir(parents=True, exist_ok=True)
    (ASSETS / "en").mkdir(parents=True, exist_ok=True)
