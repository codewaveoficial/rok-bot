"""Conferência visual do zoom da cidade contra a captura de calibração.

O Treino (e os demais módulos com zoom) só funciona se a câmera da cidade
estiver exatamente na vista em que os campos foram marcados. O zoom é aplicado
por Ctrl+wheel; se o jogo não estiver em primeiro plano ou a câmera não estiver
na posição de origem, o resultado pode ser outro.

Aqui não tentamos adivinhar a "altura" do zoom por um número: guardamos uma
impressão digital de cada campo de treino na captura em que o usuário marcou os
pontos. Depois do zoom, comparamos os pequenos recortes ao redor desses pontos
com a referência. Se os campos não estiverem alinhados, o chamador (TaskContext)
volta ao mapa, retorna à cidade e reaplica o zoom.

Formato compacto: cada recorte 96x64 (em 1280x720) vira um descritor de
luminância 16x12 normalizado (média zero, norma 1), quantizado em int8 e
codificado em base64. A comparação é a correlação (produto escalar) entre os
descritores; a mesma vista dá ~0,5–1,0 e uma vista com outro zoom/deslocada
fica perto de zero.
"""
from __future__ import annotations

import base64
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable

import cv2
import numpy as np

# Mesmos nomes de src.vision.train_ui.TRAIN_BUILDINGS (evita import circular).
TRAIN_FIELDS: tuple[str, ...] = (
    "barracks",
    "archery_range",
    "stable",
    "siege_workshop",
)

PATCH_HALF_W = 48  # px em 1280 de largura
PATCH_HALF_H = 32  # px em 720 de altura
DESC_W = 16
DESC_H = 12
MIN_CORR = 0.40
MIN_MATCHES = 2
REF_VERSION = 1
RELOCATE_RADIUS_PX = 140
RELOCATE_MIN_SCORE = 0.45
RELOCATE_MIN_SEPARATION_PX = 30

FIELD_LABELS: dict[str, str] = {
    "barracks": "Quartel",
    "archery_range": "Campo de arqueiros",
    "stable": "Estábulo",
    "siege_workshop": "Oficina de cerco",
}


@dataclass
class ZoomCheck:
    """Resultado da conferência do zoom."""

    ok: bool
    matched: int
    total: int
    need: int
    scores: dict[str, float] = field(default_factory=dict)

    def score_text(self) -> str:
        if not self.scores:
            return "sem campos para comparar"
        return ", ".join(f"{name}={score:.2f}" for name, score in self.scores.items())


@dataclass
class FieldRelocation:
    """Campos de treino reencontrados pela imagem (fora dos pontos marcados)."""

    ok: bool
    points: dict[str, list[float]] = field(default_factory=dict)
    pixels: dict[str, tuple[int, int]] = field(default_factory=dict)
    scores: dict[str, float] = field(default_factory=dict)
    deltas: dict[str, tuple[int, int]] = field(default_factory=dict)
    total: int = 0
    source: str = "local"

    def summary(self) -> str:
        parts = []
        for name in self.pixels:
            px, py = self.pixels[name]
            dx, dy = self.deltas.get(name, (0, 0))
            label = FIELD_LABELS.get(name, name)
            parts.append(
                f"{label} ({px},{py}, Δ{dx:+d},{dy:+d}, {self.scores.get(name, 0.0):.2f})"
            )
        return "; ".join(parts)


def _point_ok(point: Any) -> bool:
    try:
        return len(point) == 2 and 0.0 <= float(point[0]) <= 1.0 and 0.0 <= float(point[1]) <= 1.0
    except (TypeError, ValueError):
        return False


def _patch(shot: np.ndarray, nx: float, ny: float) -> np.ndarray | None:
    if shot is None or getattr(shot, "size", 0) == 0:
        return None
    h, w = shot.shape[:2]
    if not (0.0 <= nx <= 1.0 and 0.0 <= ny <= 1.0):
        return None
    # Os recortes acompanham a resolução (o descritor é sempre 16x12).
    hw = max(8, int(round(PATCH_HALF_W * w / 1280.0)))
    hh = max(8, int(round(PATCH_HALF_H * h / 720.0)))
    x = int(round(nx * w))
    y = int(round(ny * h))
    x0, x1 = max(0, x - hw), min(w, x + hw)
    y0, y1 = max(0, y - hh), min(h, y + hh)
    if x1 - x0 < 8 or y1 - y0 < 8:
        return None
    return shot[y0:y1, x0:x1]


def _descriptor(patch: np.ndarray | None) -> np.ndarray:
    """Descritor de luminância 16x12, média zero e norma 1 (float32)."""
    if patch is None or patch.size == 0:
        return np.zeros(DESC_W * DESC_H, dtype=np.float32)
    if patch.ndim == 3:
        gray = cv2.cvtColor(patch, cv2.COLOR_RGB2GRAY)
    else:
        gray = patch
    small = cv2.resize(gray, (DESC_W, DESC_H), interpolation=cv2.INTER_AREA).astype(
        np.float32
    )
    flat = small.reshape(-1)
    flat -= float(flat.mean())
    norm = float(np.linalg.norm(flat))
    if norm < 1e-6:
        return np.zeros(DESC_W * DESC_H, dtype=np.float32)
    return flat / norm


def _encode(desc: np.ndarray) -> str:
    q = np.clip(np.round(desc * 127.0), -127, 127).astype(np.int8)
    return base64.b64encode(q.tobytes()).decode("ascii")


def _decode(value: str) -> np.ndarray:
    try:
        raw = base64.b64decode(str(value or ""), validate=True)
        if len(raw) != DESC_W * DESC_H:
            return np.zeros(DESC_W * DESC_H, dtype=np.float32)
        arr = np.frombuffer(raw, dtype=np.int8).astype(np.float32)
        norm = float(np.linalg.norm(arr))
        return arr / norm if norm > 1e-6 else np.zeros_like(arr)
    except Exception:
        return np.zeros(DESC_W * DESC_H, dtype=np.float32)


def _gray_descriptor(gray: np.ndarray, x: int, y: int, hw: int, hh: int) -> np.ndarray | None:
    h, w = gray.shape[:2]
    if x - hw < 0 or y - hh < 0 or x + hw > w or y + hh > h:
        return None
    patch = gray[y - hh : y + hh, x - hw : x + hw]
    if patch.size == 0:
        return None
    small = cv2.resize(patch, (DESC_W, DESC_H), interpolation=cv2.INTER_AREA).astype(
        np.float32
    )
    flat = small.reshape(-1)
    flat -= float(flat.mean())
    norm = float(np.linalg.norm(flat))
    if norm < 1e-6:
        return None
    return flat / norm


def _best_relocation_peak(
    gray: np.ndarray,
    ref: np.ndarray,
    cx: int,
    cy: int,
    *,
    radius: int,
    bounds: tuple[int, int, int, int],
    step: int = 4,
) -> tuple[float, int, int]:
    """Melhor posição do descritor dentro de uma janela (busca grosseira + fina)."""
    h, w = gray.shape[:2]
    hw = max(8, int(round(PATCH_HALF_W * w / 1280.0)))
    hh = max(8, int(round(PATCH_HALF_H * h / 720.0)))
    bx0, by0, bx1, by1 = bounds
    x0 = max(bx0, hw, cx - radius)
    x1 = min(bx1, w - hw, cx + radius)
    y0 = max(by0, hh, cy - radius)
    y1 = min(by1, h - hh, cy + radius)
    if x1 < x0 or y1 < y0:
        return (-2.0, cx, cy)
    best = (-2.0, cx, cy)
    for y in range(y0, y1 + 1, step):
        for x in range(x0, x1 + 1, step):
            desc = _gray_descriptor(gray, x, y, hw, hh)
            if desc is None:
                continue
            score = float(np.dot(ref, desc))
            if score > best[0]:
                best = (score, x, y)
    if best[0] <= -1.0:
        return best
    # Refina em passo 1 px ao redor do pico (o centro do campo fica exato).
    _score, bx, by = best
    for y in range(max(y0, by - step), min(y1, by + step) + 1):
        for x in range(max(x0, bx - step), min(x1, bx + step) + 1):
            desc = _gray_descriptor(gray, x, y, hw, hh)
            if desc is None:
                continue
            score = float(np.dot(ref, desc))
            if score > best[0]:
                best = (score, x, y)
    return best


def _relocation_from_peaks(
    *,
    peaks: dict[str, tuple[float, int, int]],
    current_pixels: dict[str, tuple[int, int]],
    total: int,
    w: int,
    h: int,
    source: str,
    min_score: float,
) -> FieldRelocation:
    found = {
        name: peak
        for name, peak in peaks.items()
        if peak[0] >= min_score
    }
    # Dois campos de treino nunca ficam colados: se dois descritores caíram no
    # mesmo lugar, a localização não é confiável (provável falso positivo).
    unique = True
    pts = list(found.values())
    for i in range(len(pts)):
        for j in range(i + 1, len(pts)):
            if ((pts[i][1] - pts[j][1]) ** 2 + (pts[i][2] - pts[j][2]) ** 2) ** 0.5 < RELOCATE_MIN_SEPARATION_PX:
                unique = False
                break
        if not unique:
            break
    ok = len(found) == total and unique
    points: dict[str, list[float]] = {}
    pixels: dict[str, tuple[int, int]] = {}
    scores: dict[str, float] = {}
    deltas: dict[str, tuple[int, int]] = {}
    for name, (score, x, y) in peaks.items():
        if not ok and name not in found:
            continue
        pixels[name] = (int(x), int(y))
        scores[name] = round(float(score), 4)
        points[name] = [round(x / w, 4), round(y / h, 4)]
        if name in current_pixels:
            cx, cy = current_pixels[name]
            deltas[name] = (int(x - cx), int(y - cy))
    return FieldRelocation(
        ok=ok,
        points=points,
        pixels=pixels,
        scores=scores,
        deltas=deltas,
        total=total,
        source=source,
    )


def relocate_train_fields(
    shot: np.ndarray,
    building_points: dict[str, Any],
    ref: dict[str, Any] | None,
    *,
    radius_px: int = RELOCATE_RADIUS_PX,
    min_score: float = RELOCATE_MIN_SCORE,
    allow_global: bool = True,
) -> FieldRelocation:
    """Reencontra os campos de treino pela imagem quando os pontos não batem.

    Primeiro procura cada campo perto do ponto configurado (por exemplo, o F2
    herda os pontos do F1 e fica ~10–25 px deslocado). Se algum não aparecer,
    faz uma varredura da área jogável da cidade. Só devolve ``ok`` quando TODOS
    os campos com referência são encontrados com pontuação mínima e em posições
    distintas. O chamador decide o que fazer com os pontos localizados.
    """
    if shot is None or getattr(shot, "size", 0) == 0:
        return FieldRelocation(ok=False, source="none")
    patches = ref.get("patches") if isinstance(ref, dict) else None
    if not isinstance(patches, dict) or not patches:
        return FieldRelocation(ok=False, source="none")
    h, w = shot.shape[:2]
    gray = cv2.cvtColor(shot, cv2.COLOR_RGB2GRAY)
    hw = max(8, int(round(PATCH_HALF_W * w / 1280.0)))
    hh = max(8, int(round(PATCH_HALF_H * h / 720.0)))
    radius = max(20, int(round(radius_px * w / 1280.0)))
    bounds = (0, 0, w, h)
    fields: list[str] = []
    current_pixels: dict[str, tuple[int, int]] = {}
    refs: dict[str, np.ndarray] = {}
    for name in TRAIN_FIELDS:
        point = (building_points or {}).get(name)
        if name not in patches or not _point_ok(point):
            continue
        desc = _decode(patches.get(name, ""))
        if float(np.linalg.norm(desc)) < 1e-6:
            continue
        fields.append(name)
        current_pixels[name] = (int(round(float(point[0]) * w)), int(round(float(point[1]) * h)))
        refs[name] = desc
    if not fields:
        return FieldRelocation(ok=False, source="none")

    local: dict[str, tuple[float, int, int]] = {}
    for name in fields:
        cx, cy = current_pixels[name]
        local[name] = _best_relocation_peak(
            gray, refs[name], cx, cy, radius=radius, bounds=bounds
        )
    local_res = _relocation_from_peaks(
        peaks=local,
        current_pixels=current_pixels,
        total=len(fields),
        w=w,
        h=h,
        source="local",
        min_score=min_score,
    )
    if local_res.ok or not allow_global:
        return local_res

    # Fallback: a cidade inteira (longe da HUD/barras). Custa alguns segundos,
    # mas encontra o campo mesmo se o personagem tiver outro layout.
    area = (int(w * 0.12), int(h * 0.10), int(w * 0.88), int(h * 0.80))
    glob: dict[str, tuple[float, int, int]] = {}
    for name in fields:
        glob[name] = _best_relocation_peak(
            gray,
            refs[name],
            w // 2,
            h // 2,
            radius=max(w, h),
            bounds=area,
        )
    global_res = _relocation_from_peaks(
        peaks=glob,
        current_pixels=current_pixels,
        total=len(fields),
        w=w,
        h=h,
        source="global",
        min_score=min_score,
    )
    return global_res if global_res.ok else local_res


def descriptor_at(shot: np.ndarray, point: Any) -> np.ndarray:
    """Descritor do recorte ao redor de um ponto normalizado (0..1)."""
    if not _point_ok(point):
        return np.zeros(DESC_W * DESC_H, dtype=np.float32)
    return _descriptor(_patch(shot, float(point[0]), float(point[1])))


def _score(ref: np.ndarray, live: np.ndarray) -> float:
    if float(np.linalg.norm(ref)) < 1e-6 or float(np.linalg.norm(live)) < 1e-6:
        return 0.0
    return float(np.clip(np.dot(ref, live), -1.0, 1.0))


def ref_matches_settings(
    ref: dict[str, Any] | None, *, steps: int, wheel_delta: int
) -> bool:
    """A referência só vale para o mesmo zoom com que foi capturada."""
    if not isinstance(ref, dict) or not isinstance(ref.get("patches"), dict):
        return False
    if not ref.get("patches"):
        return False
    try:
        if int(ref.get("steps", -1)) != int(steps):
            return False
        if int(ref.get("wheel_delta", 0)) != int(wheel_delta):
            return False
    except (TypeError, ValueError):
        return False
    return True


def build_train_zoom_ref(
    shot: np.ndarray,
    building_points: dict[str, Any],
    *,
    steps: int,
    wheel_delta: int,
    fields: Iterable[str] = TRAIN_FIELDS,
) -> dict[str, Any]:
    """Cria a referência do zoom a partir da captura de calibração."""
    h, w = shot.shape[:2]
    patches: dict[str, str] = {}
    for name in fields:
        point = (building_points or {}).get(name)
        if not _point_ok(point):
            continue
        desc = descriptor_at(shot, point)
        if float(np.linalg.norm(desc)) < 1e-6:
            continue
        patches[name] = _encode(desc)
    return {
        "version": REF_VERSION,
        "resolution": [int(w), int(h)],
        "steps": int(steps),
        "wheel_delta": int(wheel_delta),
        "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "patches": patches,
    }


def update_train_zoom_ref_patch(
    ref: dict[str, Any] | None,
    shot: np.ndarray,
    name: str,
    point: Any,
    *,
    steps: int,
    wheel_delta: int,
) -> dict[str, Any] | None:
    """Atualiza (ou cria) a referência para um campo recém-marcado."""
    if name not in TRAIN_FIELDS or not _point_ok(point):
        return ref
    desc = descriptor_at(shot, point)
    if float(np.linalg.norm(desc)) < 1e-6:
        return ref
    out = dict(ref) if isinstance(ref, dict) else {}
    out.setdefault("version", REF_VERSION)
    if shot is not None and getattr(shot, "shape", None):
        out.setdefault("resolution", [int(shot.shape[1]), int(shot.shape[0])])
    out.setdefault("steps", int(steps))
    out.setdefault("wheel_delta", int(wheel_delta))
    out.setdefault("created", datetime.now(timezone.utc).isoformat(timespec="seconds"))
    patches = dict(out.get("patches") or {})
    patches[name] = _encode(desc)
    out["patches"] = patches
    return out


def remove_train_zoom_ref_patch(
    ref: dict[str, Any] | None, name: str
) -> dict[str, Any] | None:
    if not isinstance(ref, dict):
        return ref
    out = dict(ref)
    patches = dict(out.get("patches") or {})
    if name in patches:
        patches.pop(name, None)
        out["patches"] = patches
    return out


def verify_train_zoom(
    shot: np.ndarray,
    building_points: dict[str, Any],
    ref: dict[str, Any] | None,
    *,
    min_corr: float = MIN_CORR,
    min_matches: int = MIN_MATCHES,
) -> ZoomCheck:
    """Compara os campos marcados na tela atual com a referência do zoom."""
    patches = ref.get("patches") if isinstance(ref, dict) else None
    if not isinstance(patches, dict) or not patches:
        return ZoomCheck(False, 0, 0, 0, {})
    scores: dict[str, float] = {}
    for name in TRAIN_FIELDS:
        if name not in patches:
            continue
        point = (building_points or {}).get(name)
        if not _point_ok(point):
            continue
        live = descriptor_at(shot, point)
        if float(np.linalg.norm(live)) < 1e-6:
            scores[name] = 0.0
            continue
        scores[name] = round(_score(_decode(patches.get(name, "")), live), 4)
    total = len(scores)
    if total == 0:
        return ZoomCheck(False, 0, 0, 0, {})
    matched = sum(1 for value in scores.values() if value >= min_corr)
    # Com 4 campos, exige 2 alinhados (tolera um campo coberto por banner/menu).
    # Com apenas 1 campo marcado, a verificação é possível mas mais fraca.
    need = 1 if total == 1 else min(max(1, int(min_matches)), total)
    return ZoomCheck(matched >= need, matched, total, need, scores)
