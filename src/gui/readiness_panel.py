"""Painel "Pronto para rodar": mostra o que pode quebrar antes de iniciar."""

from __future__ import annotations

from typing import Callable, Iterable

import customtkinter as ctk

from src.gui import theme as T
from src.gui.readiness import Check, summarize

_COLORS = {"ok": T.GREEN, "warn": T.AMBER, "err": T.RED}


class ReadinessPanel(ctk.CTkFrame):
    def __init__(self, master, *, on_recheck: Callable[[], None] | None = None) -> None:
        super().__init__(
            master,
            fg_color=T.SURFACE_3,
            corner_radius=14,
            border_width=1,
            border_color=T.BORDER_SOFT,
        )
        self._on_recheck = on_recheck
        self._rows: list[ctk.CTkFrame] = []

        head = ctk.CTkFrame(self, fg_color="transparent")
        head.pack(fill="x", padx=14, pady=(11, 4))
        ctk.CTkLabel(
            head,
            text="Pronto para rodar",
            font=ctk.CTkFont(family=T.FONT_UI, size=13, weight="bold"),
            text_color=T.TEXT,
            anchor="w",
        ).pack(side="left")
        self.summary = ctk.CTkLabel(
            head,
            text="",
            font=ctk.CTkFont(family=T.FONT_UI, size=11, weight="bold"),
            text_color=T.MUTED,
        )
        self.summary.pack(side="right", padx=(8, 0))
        ctk.CTkButton(
            head,
            text="Verificar",
            width=80,
            height=26,
            fg_color=T.SURFACE_2,
            hover_color=T.SURFACE_HOVER,
            text_color=T.TEXT_SOFT,
            command=self._recheck,
            corner_radius=8,
            border_width=1,
            border_color=T.BORDER,
            font=ctk.CTkFont(family=T.FONT_UI, size=11, weight="bold"),
        ).pack(side="right")

        self.rows_host = ctk.CTkFrame(self, fg_color="transparent")
        self.rows_host.pack(fill="x", padx=14, pady=(0, 11))

    def _recheck(self) -> None:
        if self._on_recheck is not None:
            self._on_recheck()

    def update_checks(self, checks: Iterable[Check]) -> None:
        checks = list(checks)
        for row in self._rows:
            row.destroy()
        self._rows = []

        ok, warn, err = summarize(checks)
        if err:
            text, color = f"✖ {err} pendência(s)", T.RED
        elif warn:
            text, color = f"⚠ {warn} aviso(s)", T.AMBER
        else:
            text, color = f"✔ {ok} verificado(s)", T.GREEN
        self.summary.configure(text=f"  {text}  ", text_color=color, fg_color=T.tint(color))

        pending = [c for c in checks if c.status != "ok"]
        if not pending:
            row = ctk.CTkFrame(self.rows_host, fg_color="transparent")
            row.pack(fill="x", pady=1)
            ctk.CTkLabel(
                row,
                text="✔",
                width=18,
                font=ctk.CTkFont(family=T.FONT_UI, size=12, weight="bold"),
                text_color=T.GREEN,
            ).pack(side="left")
            ctk.CTkLabel(
                row,
                text="Tudo pronto — nenhum pré-requisito pendente.",
                anchor="w",
                font=ctk.CTkFont(family=T.FONT_UI, size=12),
                text_color=T.MUTED,
            ).pack(side="left", fill="x", expand=True)
            self._rows.append(row)
            return

        # Só o que pode quebrar aparece: painel curto, informação útil.
        for check in pending:
            row = ctk.CTkFrame(self.rows_host, fg_color="transparent")
            row.pack(fill="x", pady=1)
            ctk.CTkLabel(
                row,
                text=check.icon,
                width=18,
                font=ctk.CTkFont(family=T.FONT_UI, size=12, weight="bold"),
                text_color=_COLORS.get(check.status, T.MUTED),
            ).pack(side="left")
            ctk.CTkLabel(
                row,
                text=check.label,
                width=150,
                anchor="w",
                font=ctk.CTkFont(family=T.FONT_UI, size=12, weight="bold"),
                text_color=T.TEXT if check.status != "err" else T.RED,
            ).pack(side="left")
            ctk.CTkLabel(
                row,
                text=check.detail,
                anchor="w",
                font=ctk.CTkFont(family=T.FONT_UI, size=11),
                text_color=T.MUTED,
            ).pack(side="left", fill="x", expand=True)
            self._rows.append(row)
