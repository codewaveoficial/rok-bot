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


def soft_card(parent, **kwargs) -> ctk.CTkFrame:
    """Cartão secundário (mais discreto) para agrupar linhas/controles."""
    kwargs.setdefault("fg_color", T.SURFACE_2)
    kwargs.setdefault("corner_radius", 14)
    kwargs.setdefault("border_width", 1)
    kwargs.setdefault("border_color", T.BORDER_SOFT)
    return ctk.CTkFrame(parent, **kwargs)


def divider(parent, *, pady: tuple[int, int] = (8, 8), padx: int = 0) -> ctk.CTkFrame:
    line = ctk.CTkFrame(parent, height=1, fg_color=T.BORDER_SOFT)
    line.pack(fill="x", padx=padx, pady=pady)
    return line


def icon_tile(
    parent,
    glyph: str,
    color: str = T.PRIMARY,
    *,
    size: int = 40,
    text_color: str | None = None,
) -> ctk.CTkLabel:
    """Quadrado arredondado colorido com um glifo (marca/ícone)."""
    return ctk.CTkLabel(
        parent,
        text=glyph,
        width=size,
        height=size,
        font=ctk.CTkFont(family=T.FONT_UI, size=max(13, int(size * 0.44)), weight="bold"),
        text_color=text_color or "#0A0E16",
        fg_color=color,
        corner_radius=max(8, int(size * 0.30)),
    )


def section_title(
    parent,
    text: str,
    subtitle: str | None = None,
    *,
    color: str = T.TEXT,
    wrap: int = 620,
) -> ctk.CTkFrame:
    """Título de seção com barrinha de acento e descrição opcional."""
    head = ctk.CTkFrame(parent, fg_color="transparent")
    row = ctk.CTkFrame(head, fg_color="transparent")
    row.pack(anchor="w")
    ctk.CTkFrame(row, width=4, height=18, corner_radius=2, fg_color=T.PRIMARY).pack(
        side="left", padx=(0, 9)
    )
    ctk.CTkLabel(
        row,
        text=text,
        font=ctk.CTkFont(family=T.FONT_UI, size=18, weight="bold"),
        text_color=color,
        anchor="w",
    ).pack(side="left")
    if subtitle:
        ctk.CTkLabel(
            head,
            text=subtitle,
            font=ctk.CTkFont(family=T.FONT_UI, size=12),
            text_color=T.MUTED,
            anchor="w",
            justify="left",
            wraplength=wrap,
        ).pack(anchor="w", pady=(3, 0))
    return head


def pill(
    parent, text: str, color: str = T.MUTED, *, fg: str | None = None
) -> ctk.CTkLabel:
    """Etiqueta de status arredondada com fundo tingido da cor."""
    return ctk.CTkLabel(
        parent,
        text=f"  {text}  ",
        font=ctk.CTkFont(family=T.FONT_UI, size=12, weight="bold"),
        text_color=color,
        fg_color=fg if fg is not None else T.tint(color),
        corner_radius=T.RADIUS_PILL,
    )


def _button(
    parent,
    text: str,
    command: Callable[[], None],
    *,
    width: int,
    height: int,
    fg: str,
    hover: str,
    text_color: str,
    border: str | None = None,
) -> ctk.CTkButton:
    kwargs = {}
    if border is not None:
        kwargs = {"border_width": 1, "border_color": border}
    return ctk.CTkButton(
        parent,
        text=text,
        command=command,
        width=width,
        height=height,
        fg_color=fg,
        hover_color=hover,
        text_color=text_color,
        font=ctk.CTkFont(family=T.FONT_UI, size=13, weight="bold"),
        corner_radius=T.RADIUS_BUTTON,
        **kwargs,
    )


def primary_button(
    parent, text: str, command: Callable[[], None], *, width: int = 140, height: int = 38
) -> ctk.CTkButton:
    return _button(
        parent, text, command, width=width, height=height,
        fg=T.PRIMARY, hover=T.PRIMARY_HOVER, text_color="#FFFFFF",
    )


def success_button(
    parent, text: str, command: Callable[[], None], *, width: int = 170, height: int = 42
) -> ctk.CTkButton:
    """Botão de ação principal (iniciar) — esmeralda."""
    return _button(
        parent, text, command, width=width, height=height,
        fg=T.GREEN, hover=T.GREEN_DARK, text_color="#042A1C",
    )


def ghost_button(
    parent, text: str, command: Callable[[], None], *, width: int = 120, height: int = 38
) -> ctk.CTkButton:
    return _button(
        parent, text, command, width=width, height=height,
        fg=T.SURFACE_3, hover=T.SURFACE_HOVER, text_color=T.TEXT,
        border=T.BORDER,
    )


def subtle_button(
    parent, text: str, command: Callable[[], None], *, width: int = 160, height: int = 34
) -> ctk.CTkButton:
    """Botão discreto (sem preenchimento) para ações secundárias."""
    return ctk.CTkButton(
        parent,
        text=text,
        command=command,
        width=width,
        height=height,
        fg_color="transparent",
        hover_color=T.SURFACE_3,
        text_color=T.MUTED,
        font=ctk.CTkFont(family=T.FONT_UI, size=12, weight="bold"),
        corner_radius=T.RADIUS_BUTTON,
    )


def danger_button(
    parent, text: str, command: Callable[[], None], *, width: int = 130, height: int = 38
) -> ctk.CTkButton:
    return _button(
        parent, text, command, width=width, height=height,
        fg=T.RED_DARK, hover="#8E2A3A", text_color="#FFE9EC",
    )


def stat_chip(
    parent, caption: str, value: str, color: str = T.TEXT
) -> tuple[ctk.CTkFrame, ctk.CTkLabel]:
    """Mini-cartão de métrica (valor grande + legenda pequena).

    Retorna (frame, label_do_valor) para o chamador atualizar o número depois.
    """
    chip = ctk.CTkFrame(
        parent,
        fg_color=T.SURFACE_2,
        corner_radius=14,
        border_width=1,
        border_color=T.BORDER_SOFT,
    )
    value_label = ctk.CTkLabel(
        chip,
        text=value,
        font=ctk.CTkFont(family=T.FONT_UI, size=22, weight="bold"),
        text_color=color,
    )
    value_label.pack(anchor="w", padx=14, pady=(9, 0))
    ctk.CTkLabel(
        chip,
        text=caption.upper(),
        font=ctk.CTkFont(family=T.FONT_UI, size=10, weight="bold"),
        text_color=T.MUTED,
    ).pack(anchor="w", padx=14, pady=(0, 9))
    return chip, value_label


def nav_item(
    parent, number: str, label: str, command: Callable[[], None]
) -> tuple[ctk.CTkButton, ctk.CTkFrame, ctk.CTkLabel]:
    """Item de navegação lateral moderno com indicador de seleção."""
    row = ctk.CTkFrame(parent, fg_color="transparent", height=48)
    row.pack(fill="x", pady=3)
    row.pack_propagate(False)
    indicator = ctk.CTkFrame(row, width=4, height=26, corner_radius=3, fg_color="transparent")
    indicator.pack(side="left", padx=(4, 10), pady=11)

    badge = ctk.CTkLabel(
        row,
        text=number,
        width=28,
        height=28,
        font=ctk.CTkFont(family=T.FONT_UI, size=12, weight="bold"),
        text_color=T.MUTED,
        fg_color=T.SURFACE_3,
        corner_radius=14,
    )
    badge.pack(side="left", pady=10)

    btn = ctk.CTkButton(
        row,
        text=label,
        anchor="w",
        height=42,
        command=command,
        fg_color="transparent",
        hover_color=T.SURFACE_2,
        text_color=T.MUTED,
        font=ctk.CTkFont(family=T.FONT_UI, size=14, weight="bold"),
        corner_radius=T.RADIUS_BUTTON,
    )
    btn.pack(side="left", fill="x", expand=True, padx=(10, 8))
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
        text_color=T.TEXT,
        anchor="w",
    ).pack(side="left")
    if badge:
        badge_label = pill(row, badge, badge_color)
        badge_label.pack(side="right")
        # Referência para telas que atualizam o selo dinamicamente (ex.: Treino).
        head.badge_label = badge_label  # type: ignore[attr-defined]

    if subtitle:
        subtitle_label = ctk.CTkLabel(
            head,
            text=subtitle,
            text_color=T.MUTED,
            wraplength=560,
            justify="left",
            anchor="w",
        )
        subtitle_label.pack(anchor="w", pady=(4, 12))
        head.subtitle_label = subtitle_label  # type: ignore[attr-defined]
    return head


def tool_row(parent) -> ctk.CTkFrame:
    """Linha de botões de ação com espaçamento padronizado."""
    row = ctk.CTkFrame(parent, fg_color="transparent")
    row.pack(fill="x", padx=6, pady=(0, 8))
    return row
