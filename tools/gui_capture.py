"""Captura a janela do app via PrintWindow (Windows), mesmo coberta.

ImageGrab captura a tela — com os emuladores abertos, a janela do bot pode
ficar atrás e o print sai com o jogo/emulador. PrintWindow pede ao Windows
para renderizar a própria janela, independente de estar em primeiro plano.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt

from PIL import Image

_user32 = ctypes.windll.user32
_gdi32 = ctypes.windll.gdi32


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wt.DWORD),
        ("biWidth", wt.LONG),
        ("biHeight", wt.LONG),
        ("biPlanes", wt.WORD),
        ("biBitCount", wt.WORD),
        ("biCompression", wt.DWORD),
        ("biSizeImage", wt.DWORD),
        ("biXPelsPerMeter", wt.LONG),
        ("biYPelsPerMeter", wt.LONG),
        ("biClrUsed", wt.DWORD),
        ("biClrImportant", wt.DWORD),
    ]


def capture_window(app) -> Image.Image | None:
    """Renderiza a janela Tk (área cliente) num PIL.Image; None se falhar."""
    hwnd = int(app.winfo_id())
    rect = wt.RECT()
    if not _user32.GetClientRect(hwnd, ctypes.byref(rect)):
        return None
    w, h = int(rect.right - rect.left), int(rect.bottom - rect.top)
    if w <= 0 or h <= 0:
        return None
    hdc = _user32.GetDC(hwnd)
    mfc = _gdi32.CreateCompatibleDC(hdc)
    bmp = _gdi32.CreateCompatibleBitmap(hdc, w, h)
    old = _gdi32.SelectObject(mfc, bmp)
    try:
        ok = _user32.PrintWindow(hwnd, mfc, 2)  # PW_RENDERFULLCONTENT
        if not ok:
            return None
        bmi = _BITMAPINFOHEADER()
        bmi.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
        bmi.biWidth = w
        bmi.biHeight = -h
        bmi.biPlanes = 1
        bmi.biBitCount = 32
        bmi.biCompression = 0
        buf = ctypes.create_string_buffer(w * h * 4)
        _gdi32.GetDIBits(mfc, bmp, 0, h, buf, ctypes.byref(bmi), 0)
        return Image.frombuffer("RGBA", (w, h), buf, "raw", "BGRA", 0, 1).convert(
            "RGB"
        )
    finally:
        _gdi32.SelectObject(mfc, old)
        _gdi32.DeleteObject(bmp)
        _gdi32.DeleteDC(mfc)
        _user32.ReleaseDC(hwnd, hdc)
