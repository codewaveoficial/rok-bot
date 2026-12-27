"""Utilitário de diagnóstico: OCR de um screenshot (usado em testes ao vivo).

Uso: python tools/ocr_screen.py <arquivo.png> [arquivo2.png ...]
"""
from __future__ import annotations

import sys

import pytesseract
from PIL import Image

for f in sys.argv[1:]:
    print("=" * 60)
    print("FILE:", f)
    print("=" * 60)
    img = Image.open(f)
    print("size:", img.size)
    try:
        txt = pytesseract.image_to_string(img, lang="eng+por", timeout=15)
    except Exception:
        try:
            txt = pytesseract.image_to_string(img, timeout=15)
        except Exception as exc:
            txt = f"(OCR falhou: {exc})"
    print(txt[:3000])
