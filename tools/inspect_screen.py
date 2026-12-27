"""Diagnóstico de tela: captura, OCR e template matching global."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from src.adb.device import AdbDevice  # noqa: E402
from src.config import load_config  # noqa: E402
from src.vision.matcher import TemplateMatcher  # noqa: E402
from src.vision.train_ui import TRAIN_MENU_TEMPLATES  # noqa: E402

config = load_config()
out = Path(r"C:\rok-bot\captures") / "inspect_now.png"
dev = AdbDevice(config["adb_path"], "127.0.0.1:5555", input_backend="win32")
dev.connect()
shot = dev.screenshot()
Image.fromarray(shot).save(out)
print("saved", out, shot.shape)

try:
    import pytesseract

    print("=== OCR ===")
    print(pytesseract.image_to_string(Image.fromarray(shot), lang="eng+por")[:2000])
except Exception as exc:
    print("ocr err", exc)

matcher = TemplateMatcher(str(config.get("game_language", "pt")), 0.62)
print("=== global template matches (threshold 0.62) ===")
for building, tpl in TRAIN_MENU_TEMPLATES.items():
    if not matcher.has_template(tpl):
        print(f"{building}: ({tpl} missing)")
        continue
    m = matcher.find(shot, tpl, threshold=0.62, allow_small=True)
    print(f"{building}: {tpl} -> {None if m is None else (round(m.score, 3), m.center)}")

# melhores scores mesmo abaixo do threshold, usando template matching bruto
import cv2  # noqa: E402

print("=== best raw score per template ===")
for building, tpl in TRAIN_MENU_TEMPLATES.items():
    t = matcher.load(tpl, allow_small=True)
    if t is None:
        print(f"{building}: {tpl} missing")
        continue
    res = cv2.matchTemplate(shot, t, cv2.TM_CCOEFF_NORMED)
    _, mx, _, loc = cv2.minMaxLoc(res)
    th, tw = t.shape[:2]
    print(f"{building}: {tpl} max={mx:.3f} at center=({loc[0]+tw//2},{loc[1]+th//2}) size={tw}x{th}")
