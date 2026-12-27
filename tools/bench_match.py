"""Benchmark de matchTemplate / _has_castle_button em capturas reais."""
from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from src.tasks.base import TaskContext  # noqa: E402
from src.vision.locator import Roi  # noqa: E402
from src.vision.matcher import TemplateMatcher  # noqa: E402

matcher = TemplateMatcher("pt", 0.82)
ctx = TaskContext(
    device=None,  # type: ignore[arg-type]
    matcher=matcher,
    config={},
    instance_cfg={},
    log=lambda _m: None,
)
print("cv2 threads:", cv2.getNumThreads(), "version:", cv2.__version__)

for path in sys.argv[1:]:
    try:
        shot = np.array(Image.open(path).convert("RGB"))
    except Exception as exc:
        print(f"{Path(path).name}: SKIP ({exc})")
        continue
    t0 = time.time()
    hb = ctx._has_builder_hammer(shot)
    t_hb = time.time() - t0
    t0 = time.time()
    castle = ctx._has_castle_button(shot)
    t_castle = time.time() - t0
    t0 = time.time()
    vision = ctx._view_kind_vision(shot)
    t_vision = time.time() - t0
    # matchTemplate puro full-screen com city_button
    tpl = matcher.load("city_button")
    hay = cv2.cvtColor(shot, cv2.COLOR_RGB2BGR)
    t0 = time.time()
    cv2.matchTemplate(hay, tpl, cv2.TM_CCOEFF_NORMED)
    t_raw = time.time() - t0
    print(
        f"{Path(path).name}: vision={vision} hammer={hb}({t_hb:.2f}s) "
        f"castle={castle}({t_castle:.2f}s) view({t_vision:.2f}s) raw_city_btn={t_raw:.3f}s"
    )
