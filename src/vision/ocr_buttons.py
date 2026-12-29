from __future__ import annotations

import threading
from typing import Iterable

import cv2
import numpy as np


# pytesseract é opcional — Locator funciona só com templates se ausente
_TESS_OK: bool | None = None

# Timeout por chamada de OCR. Sem isso o tesseract pode pendurar e travar o
# worker inteiro (visto em multi-instância). Estourou → OCR retorna sem texto
# e o bot segue pelo fallback de templates/cor.
OCR_TIMEOUT_S = 8

# OCR é pesado; em multi-instância, dois workers chamando o tesseract ao mesmo
# tempo causavam travamento. Serializa as chamadas entre threads.
_OCR_LOCK = threading.Lock()


def _tesseract_available() -> bool:
    global _TESS_OK
    if _TESS_OK is not None:
        return _TESS_OK
    try:
        import pytesseract  # noqa: F401

        _TESS_OK = True
    except Exception:
        _TESS_OK = False
    return _TESS_OK


def ocr_available() -> bool:
    """True se o pytesseract/Tesseract estão disponíveis."""
    return _tesseract_available()


def _normalize(text: str) -> str:
    return (
        text.lower()
        .replace("á", "a")
        .replace("ã", "a")
        .replace("â", "a")
        .replace("é", "e")
        .replace("ê", "e")
        .replace("í", "i")
        .replace("ó", "o")
        .replace("ô", "o")
        .replace("õ", "o")
        .replace("ú", "u")
        .replace("ç", "c")
        .strip()
    )


def _match_labels(norm: str, wanted: list[str]) -> tuple[bool, float]:
    """Casa o texto OCR com os rótulos esperados. Retorna (hit, score).

    - Token exato → 0.95.
    - Substring só entre palavras de tamanho decente (>= max(4, 60% do rótulo))
      → 0.90. Antes um token de 1 letra (lixo de OCR, ex.: "e") casava com
      "prefeitura" e marcava a CIDADE como painel de upgrade — o treino então
      era bloqueado com "condição ainda não pronta".
    """
    tokens = [t for t in "".join(ch if ch.isalnum() else " " for ch in norm).split() if t]
    for label in wanted:
        if not label:
            continue
        if label in tokens or any(t == label for t in tokens):
            return True, 0.95
        if len(label) < 4:
            continue
        min_len = max(4, int(round(len(label) * 0.6)))
        if any(len(t) >= min_len and (label in t or t in label) for t in tokens):
            return True, 0.90
    return False, 0.86


def find_button_by_text(
    screenshot_rgb: np.ndarray,
    labels: Iterable[str],
    *,
    roi: object | None = None,
) -> tuple[int, int, int, int, float] | None:
    """Procura texto de botão. Retorna (x, y, w, h, score) ou None.

    Usa OCR em blobs azuis (botões RoK) dentro da ROI.
    """
    if not _tesseract_available():
        return None
    import pytesseract

    h, w = screenshot_rgb.shape[:2]
    x0 = y0 = 0
    x1, y1 = w, h
    if roi is not None and hasattr(roi, "x0"):
        x0 = int(w * float(roi.x0))  # type: ignore[attr-defined]
        y0 = int(h * float(roi.y0))  # type: ignore[attr-defined]
        x1 = int(w * float(roi.x1))  # type: ignore[attr-defined]
        y1 = int(h * float(roi.y1))  # type: ignore[attr-defined]
    region = screenshot_rgb[y0:y1, x0:x1]
    if region.size == 0:
        return None

    r = region[:, :, 0].astype(np.int16)
    g = region[:, :, 1].astype(np.int16)
    b = region[:, :, 2].astype(np.int16)
    # botões azuis típicos do RoK
    blue = (b > 120) & (b > r + 25) & (b > g + 15)
    mask = blue.astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    wanted = [_normalize(t) for t in labels]
    best: tuple[int, int, int, int, float] | None = None

    for cnt in contours:
        bx, by, bw, bh = cv2.boundingRect(cnt)
        if bw < 50 or bh < 22 or bw > 420 or bh > 120:
            continue
        aspect = bw / max(bh, 1)
        if aspect < 1.4 or aspect > 8.0:
            continue
        pad = 2
        patch = region[
            max(0, by - pad) : min(region.shape[0], by + bh + pad),
            max(0, bx - pad) : min(region.shape[1], bx + bw + pad),
        ]
        if patch.size == 0:
            continue
        gray = cv2.cvtColor(patch, cv2.COLOR_RGB2GRAY)
        gray = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]
        try:
            with _OCR_LOCK:
                text = pytesseract.image_to_string(
                    gray, lang="por+eng", config="--psm 7", timeout=OCR_TIMEOUT_S
                )
        except Exception:
            try:
                with _OCR_LOCK:
                    text = pytesseract.image_to_string(
                        gray, config="--psm 7", timeout=OCR_TIMEOUT_S
                    )
            except Exception:
                continue
        norm = _normalize(text)
        if not norm:
            continue
        hit, score = _match_labels(norm, wanted)
        if not hit:
            continue
        cand = (x0 + bx, y0 + by, bw, bh, score)
        if best is None or score > best[4]:
            best = cand
    return best


def find_text(
    screenshot_rgb: np.ndarray,
    labels: Iterable[str],
    *,
    roi: object | None = None,
    psm: int = 6,
    max_width: int = 720,
) -> tuple[str, float] | None:
    """Procura qualquer texto (não só botão azul) numa ROI. Retorna (label, score).

    Usado para detecção de verificação/captcha quando não há template.
    Faz downscale antes do OCR para não custar meio segundo por ciclo.
    """
    if not _tesseract_available():
        return None
    import pytesseract

    h, w = screenshot_rgb.shape[:2]
    x0 = y0 = 0
    x1, y1 = w, h
    if roi is not None and hasattr(roi, "x0"):
        x0 = int(w * float(roi.x0))  # type: ignore[attr-defined]
        y0 = int(h * float(roi.y0))  # type: ignore[attr-defined]
        x1 = int(w * float(roi.x1))  # type: ignore[attr-defined]
        y1 = int(h * float(roi.y1))  # type: ignore[attr-defined]
    region = screenshot_rgb[y0:y1, x0:x1]
    if region.size == 0:
        return None

    gray = cv2.cvtColor(region, cv2.COLOR_RGB2GRAY)
    if gray.shape[1] > max_width:
        scale = max_width / float(gray.shape[1])
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    gray = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]

    try:
        with _OCR_LOCK:
            text = pytesseract.image_to_string(
                gray, lang="por+eng", config=f"--psm {psm}", timeout=OCR_TIMEOUT_S
            )
    except Exception:
        try:
            with _OCR_LOCK:
                text = pytesseract.image_to_string(
                    gray, config=f"--psm {psm}", timeout=OCR_TIMEOUT_S
                )
        except Exception:
            return None

    norm = _normalize(text)
    if not norm:
        return None
    for label in labels:
        needle = _normalize(label)
        if not needle:
            continue
        if needle in norm:
            return label, 0.9
        tokens = [t for t in " ".join(ch if ch.isalnum() else " " for ch in norm).split() if t]
        if any(t == needle for t in tokens):
            return label, 0.85
    return None


def read_text(
    screenshot_rgb: np.ndarray,
    *,
    roi: object | None = None,
    psm: int = 6,
    max_width: int = 1100,
    normalize: bool = True,
    scale: float = 1.0,
    otsu: bool = True,
) -> str:
    """OCR livre de uma ROI (lista de textos, não só botões azuis).

    Retorna o texto (normalizado: minúsculas, sem acentos) ou "" se o OCR
    falhar/indisponível. Usado para ler os status do painel "Tropas"
    (ex.: "Coleta 00:54:37", "A caminho de coletar").
    """
    if not _tesseract_available():
        return ""
    import pytesseract

    h, w = screenshot_rgb.shape[:2]
    x0 = y0 = 0
    x1, y1 = w, h
    if roi is not None and hasattr(roi, "x0"):
        x0 = int(w * float(roi.x0))  # type: ignore[attr-defined]
        y0 = int(h * float(roi.y0))  # type: ignore[attr-defined]
        x1 = int(w * float(roi.x1))  # type: ignore[attr-defined]
        y1 = int(h * float(roi.y1))  # type: ignore[attr-defined]
    region = screenshot_rgb[y0:y1, x0:x1]
    if region.size == 0:
        return ""
    gray = cv2.cvtColor(region, cv2.COLOR_RGB2GRAY)
    # Miniaturas/botões pequenos (ex.: "Ir" 100x40) só são lidos pelo OCR
    # depois de ampliados; scale=2 é o ajuste validado nos painéis reais.
    if abs(float(scale) - 1.0) > 1e-6:
        gray = cv2.resize(
            gray,
            None,
            fx=float(scale),
            fy=float(scale),
            interpolation=cv2.INTER_CUBIC,
        )
    if gray.shape[1] > max_width:
        scale = max_width / float(gray.shape[1])
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    if otsu:
        gray = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]
    try:
        with _OCR_LOCK:
            text = pytesseract.image_to_string(
                gray, lang="por+eng", config=f"--psm {psm}", timeout=OCR_TIMEOUT_S
            )
    except Exception:
        try:
            with _OCR_LOCK:
                text = pytesseract.image_to_string(
                    gray, config=f"--psm {psm}", timeout=OCR_TIMEOUT_S
                )
        except Exception:
            return ""
    return _normalize(text) if normalize else text
