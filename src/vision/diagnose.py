"""Teste seco: captura a tela e descreve o que a visão computacional enxerga.

Não clica em nada. Serve para validar resolução, idioma, templates e estado da
tela antes de deixar o bot agir.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from src.tasks.base import TaskContext
from src.vision.captcha import VERIFICATION_TEMPLATES
from src.vision.inventory import CRITICAL_TEMPLATES, OPTIONAL_TEMPLATES
from src.vision.matcher import TemplateMatcher
from src.vision.screen_state import is_black_frame

# Templates que valem a pena reportar com score/posição
_REPORT_TEMPLATES: tuple[str, ...] = (
    *CRITICAL_TEMPLATES,
    "train_menu_barracks",
    "train_menu_archery",
    "train_menu_stable",
    "train_menu_siege",
    "train_confirm",
    "train_speedup",
    "search_lupa",
    "search_buscar",
    "search_food",
    "search_wood",
    "search_stone",
    "search_gold",
    "reunir",
)


def diagnose_screenshot(
    screenshot: np.ndarray,
    matcher: TemplateMatcher,
    config: dict[str, Any],
    instance_cfg: dict[str, Any] | None = None,
) -> list[str]:
    """Retorna linhas legíveis descrevendo o frame. Nunca clica."""
    h, w = screenshot.shape[:2]
    lines: list[str] = [f"Resolução do frame: {w}x{h}"]
    if is_black_frame(screenshot):
        lines.append(
            "Tela: PRETA/VAZIA — possível bloqueio de tela do LDPlayer. "
            "O worker tenta acordar/desbloquear sozinho."
        )
    if (w, h) != (1280, 720):
        lines.append("  ⚠ Esperado 1280x720 — templates podem não bater.")

    ctx = TaskContext(
        device=None,  # type: ignore[arg-type]  # diagnóstico não usa device
        matcher=matcher,
        config=config,
        instance_cfg=instance_cfg or {},
        log=lambda _msg: None,
    )

    try:
        if ctx.is_loading_screen(screenshot):
            lines.append("Tela: CARREGANDO")
        elif ctx.is_verification(screenshot)[0]:
            lines.append("Tela: VERIFICAÇÃO/CAPTCHA (o bot pausaria aqui)")
        elif ctx.has_blocking_overlay(screenshot):
            lines.append("Tela: overlay/modal aberto")
        elif ctx.is_in_city(screenshot):
            lines.append("Tela: CIDADE")
        elif ctx.is_on_map(screenshot):
            lines.append("Tela: MAPA")
        else:
            lines.append("Tela: indefinida (nem cidade nem mapa)")
    except Exception as exc:
        lines.append(f"Tela: não classificada ({exc})")

    try:
        from src.vision.close_button import find_close_button, looks_like_promo_panel

        if ctx.has_blocking_overlay(screenshot) and looks_like_promo_panel(screenshot):
            lines.append("Tela: popup de evento/loja (painel colorido, fundo escurecido)")
        hit = find_close_button(screenshot)
        if hit is not None:
            lines.append(
                f"X (forma): encontrado em ({hit.x},{hit.y}) — cor={hit.color} "
                f"tamanho={hit.size}px score={hit.score:.2f}"
            )
        else:
            lines.append("X (forma): não encontrado neste frame")
        if matcher.has_template("close"):
            usable = matcher.is_usable("close", allow_small=True)
            lines.append(
                "Template close: "
                + ("utilizável" if usable else "RECUSADO pelo filtro (pequeno/sem contraste)")
            )
    except Exception as exc:
        lines.append(f"X (forma): erro ao analisar ({exc})")

    found: list[str] = []
    missing: list[str] = []
    for name in _REPORT_TEMPLATES:
        match = matcher.find(screenshot, name)
        if match is not None:
            cx, cy = match.center
            found.append(f"{name} {match.score:.2f} @({cx},{cy})")
        elif matcher.has_template(name):
            missing.append(name)

    if found:
        lines.append(f"Templates visíveis ({len(found)}):")
        lines.extend(f"  ✓ {item}" for item in found)
    else:
        lines.append("Templates visíveis: nenhum (normal se estiver em tela cheia de HUD).")

    if missing:
        lines.append("Templates existentes mas não encontrados neste frame: " + ", ".join(missing))

    points = (instance_cfg or {}).get("building_points") or {}
    if points:
        lines.append(f"Prédios marcados nesta conta: {len(points)} — " + ", ".join(sorted(points)))
    else:
        lines.append("Prédios marcados: nenhum (marque na aba Construções).")

    optional = [n for n in OPTIONAL_TEMPLATES if matcher.has_template(n)]
    if optional:
        lines.append("Templates opcionais presentes: " + ", ".join(optional))
    if not any(matcher.has_template(n) for n in VERIFICATION_TEMPLATES):
        lines.append("Verificação: sem template — fallback OCR ativo.")
    return lines


def collect_probe(
    matcher: TemplateMatcher,
    config: dict[str, Any],
    screenshot: np.ndarray,
    instance_cfg: dict[str, Any] | None = None,
) -> list[str]:
    """Conveniência para GUI/CLI."""
    return diagnose_screenshot(screenshot, matcher, config, instance_cfg)
