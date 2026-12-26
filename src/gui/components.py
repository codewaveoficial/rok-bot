"""Componentes reutilizáveis da GUI — visual moderno e consistente."""

from __future__ import annotations

from typing import Callable

import customtkinter as ctk

from src.gui import theme as T


def card(parent, **kwargs) -> ctk.CTkFrame:
    """Cartão padrão: superfície elevada, borda sutil e cantos arredondados."""
    kwargs.setdefault("fg_color", T.SURFACE)
    kwargs.setdefault("corner_radius", T.RADIUS_CARD)
    kwargs.setdefault("border_width", 1)
    kwargs.setdefault("border_color", T.BORDER)
    return ctk.CTkFrame(parent, **kwargs)


def section_title(
    parent, text: str, subtitle: str | None = None, *, color: str = T.GOLD
) -> ctk.CTkFrame:
    """Título de seção com descrição opcional."""
    head = ctk.CTkFrame(parent, fg_color="transparent")
    ctk.CTkLabel(
        head,
        text=text,
        font=ctk.CTkFont(family=T.FONT_UI, size=18, weight="bold"),
        text_color=color,
        anchor="w",
    ).pack(anchor="w")
    if subtitle:
        ctk.CTkLabel(
            head,
            text=subtitle,
            font=ctk.CTkFont(family=T.FONT_UI, size=12),
            text_color=T.MUTED,
            anchor="w",
            justify="left",
            wraplength=620,
        ).pack(anchor="w", pady=(2, 0))
    return head


def pill(
    parent, text: str, color: str = T.MUTED, *, fg: str = T.SURFACE_3
) -> ctk.CTkLabel:
    """Etiqueta de status arredondada (ex.: ONLINE, OFFLINE, parado)."""
    return ctk.CTkLabel(
        parent,
        text=f"  {text}  ",
        font=ctk.CTkFont(family=T.FONT_UI, size=12, weight="bold"),
        text_color=color,
        fg_color=fg,
        corner_radius=T.RADIUS_PILL,
    )


def primary_button(
    parent, text: str, command: Callable[[], None], *, width: int = 140, height: int = 38
) -> ctk.CTkButton:
    return ctk.CTkButton(
        parent,
        text=text,
        command=command,
        width=width,
        height=height,
        fg_color=T.GREEN,
        hover_color=T.GREEN_DARK,
        text_color="#04140e",
        font=ctk.CTkFont(family=T.FONT_UI, size=13, weight="bold"),
        corner_radius=T.RADIUS_BUTTON,
    )


def ghost_button(
    parent, text: str, command: Callable[[], None], *, width: int = 120, height: int = 38
) -> ctk.CTkButton:
    return ctk.CTkButton(
        parent,
        text=text,
        command=command,
        width=width,
        height=height,
        fg_color=T.SURFACE_3,
        hover_color=T.SURFACE_HOVER,
        text_color=T.TEXT,
        font=ctk.CTkFont(family=T.FONT_UI, size=13),
        corner_radius=T.RADIUS_BUTTON,
    )


def danger_button(
    parent, text: str, command: Callable[[], None], *, width: int = 130, height: int = 38
) -> ctk.CTkButton:
    return ctk.CTkButton(
        parent,
        text=text,
        command=command,
        width=width,
        height=height,
        fg_color=T.RED_DARK,
        hover_color="#7f1d1d",
        text_color=T.TEXT,
        font=ctk.CTkFont(family=T.FONT_UI, size=13, weight="bold"),
        corner_radius=T.RADIUS_BUTTON,
    )


def stat_chip(
    parent, caption: str, value: str, color: str = T.TEXT
) -> tuple[ctk.CTkFrame, ctk.CTkLabel]:
    """Mini-cartão de métrica (valor grande + legenda pequena).

    Retorna (frame, label_do_valor) para o chamador atualizar o número depois.
    """
    chip = ctk.CTkFrame(parent, fg_color=T.SURFACE_3, corner_radius=12)
    value_label = ctk.CTkLabel(
        chip,
        text=value,
        font=ctk.CTkFont(family=T.FONT_UI, size=20, weight="bold"),
        text_color=color,
    )
    value_label.pack(anchor="w", padx=14, pady=(8, 0))
    ctk.CTkLabel(
        chip,
        text=caption,
        font=ctk.CTkFont(family=T.FONT_UI, size=11),
        text_color=T.MUTED,
    ).pack(anchor="w", padx=14, pady=(0, 8))
    return chip, value_label


def nav_item(
    parent, number: str, label: str, command: Callable[[], None]
) -> tuple[ctk.CTkButton, ctk.CTkFrame, ctk.CTkLabel]:
    """Item de navegação lateral com indicador de seleção."""
    row = ctk.CTkFrame(parent, fg_color="transparent", height=48)
    row.pack(fill="x", pady=2)
    row.pack_propagate(False)
    indicator = ctk.CTkFrame(row, width=3, height=24, corner_radius=2, fg_color="transparent")
    indicator.pack(side="left", padx=(0, 10), pady=12)

    badge = ctk.CTkLabel(
        row,
        text=number,
        width=26,
        height=26,
        font=ctk.CTkFont(family=T.FONT_UI, size=12, weight="bold"),
        text_color=T.MUTED,
        fg_color=T.SURFACE_3,
        corner_radius=13,
    )
    badge.pack(side="left", pady=11)

    btn = ctk.CTkButton(
        row,
        text=label,
        anchor="w",
        height=40,
        command=command,
        fg_color="transparent",
        hover_color=T.SURFACE_2,
        text_color=T.MUTED,
        font=ctk.CTkFont(family=T.FONT_UI, size=14, weight="bold"),
        corner_radius=T.RADIUS_BUTTON,
    )
    btn.pack(side="left", fill="x", expand=True, padx=(10, 0))
    return btn, indicator, badge


def module_header(
    parent,
    title: str,
    subtitle: str | None = None,
    *,
    badge: str = "",
    badge_color: str = T.GREEN,
) -> ctk.CTkFrame:
    """Cabeçalho padrão das abas de módulo: título, selo de estado e descrição."""
    head = ctk.CTkFrame(parent, fg_color="transparent")
    head.pack(fill="x", padx=6, pady=(6, 0))

    row = ctk.CTkFrame(head, fg_color="transparent")
    row.pack(fill="x")
    ctk.CTkLabel(
        row,
        text=title,
        font=ctk.CTkFont(family=T.FONT_UI, size=16, weight="bold"),
        text_color=T.GOLD,
        anchor="w",
    ).pack(side="left")
    if badge:
        pill(row, badge, badge_color, fg=T.BG).pack(side="right")

    if subtitle:
        ctk.CTkLabel(
            head,
            text=subtitle,
            text_color=T.MUTED,
            wraplength=560,
            justify="left",
            anchor="w",
        ).pack(anchor="w", pady=(4, 12))
    return head


def tool_row(parent) -> ctk.CTkFrame:
    """Linha de botões de ação com espaçamento padronizado."""
    row = ctk.CTkFrame(parent, fg_color="transparent")
    row.pack(fill="x", padx=6, pady=(0, 8))
    return row
