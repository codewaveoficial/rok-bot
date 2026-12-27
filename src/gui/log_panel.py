"""Console de logs com filtros, contadores e exportação.

Objetivo: facilitar enxergar **onde** o bot quebrou. Cada linha ganha um nível
(erro/aviso/ok/info), um ícone e cor; dá para filtrar por nível ou buscar texto,
e os contadores de erros/avisos ficam sempre visíveis no cabeçalho.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

import customtkinter as ctk

from src.gui import theme as T
from src.gui.log_levels import ICONS, classify

LogStatsFn = Callable[[int, int], None]


@dataclass(frozen=True)
class LogEntry:
    stamp: str
    scope: str
    level: str
    message: str

    def render(self) -> str:
        icon = ICONS.get(self.level, "·")
        return f"[{self.stamp}] {icon} [{self.scope}] {self.message}\n"


class LogPanel(ctk.CTkFrame):
    """Painel de console com filtro por nível, busca, contadores e exportação."""

    MAX_ENTRIES = 4000

    def __init__(self, master, *, on_stats: LogStatsFn | None = None) -> None:
        super().__init__(
            master,
            fg_color=T.SURFACE,
            corner_radius=T.RADIUS_CARD,
            border_width=1,
            border_color=T.BORDER,
        )
        self._entries: list[LogEntry] = []
        self._filter = "all"
        self._search = ""
        self._errors = 0
        self._warnings = 0
        self._on_stats = on_stats
        self._log_file: Path | None = None
        self._err_file: Path | None = None

        head = ctk.CTkFrame(self, fg_color="transparent")
        head.pack(fill="x", padx=14, pady=(14, 6))

        ctk.CTkLabel(
            head,
            text="Console ao vivo",
            font=ctk.CTkFont(family=T.FONT_UI, size=15, weight="bold"),
            text_color=T.TEXT,
        ).pack(side="left")
        ctk.CTkLabel(
            head,
            text="  ● ao vivo  ",
            font=ctk.CTkFont(family=T.FONT_UI, size=10, weight="bold"),
            text_color=T.GREEN,
            fg_color=T.tint(T.GREEN),
            corner_radius=T.RADIUS_PILL,
        ).pack(side="left", padx=(8, 0), pady=(1, 0))

        self.stats_label = ctk.CTkLabel(
            head,
            text="",
            font=ctk.CTkFont(family=T.FONT_UI, size=11, weight="bold"),
            text_color=T.MUTED,
        )
        self.stats_label.pack(side="right", padx=(8, 4))

        ctk.CTkButton(
            head,
            text="Exportar",
            width=72,
            height=26,
            fg_color=T.SURFACE_3,
            hover_color=T.SURFACE_HOVER,
            text_color=T.MUTED,
            command=self.export,
            corner_radius=8,
            border_width=1,
            border_color=T.BORDER_SOFT,
            font=ctk.CTkFont(family=T.FONT_UI, size=11, weight="bold"),
        ).pack(side="right", padx=(0, 6))

        ctk.CTkButton(
            head,
            text="Limpar",
            width=60,
            height=26,
            fg_color=T.SURFACE_3,
            hover_color=T.SURFACE_HOVER,
            text_color=T.MUTED,
            command=self.clear,
            corner_radius=8,
            border_width=1,
            border_color=T.BORDER_SOFT,
            font=ctk.CTkFont(family=T.FONT_UI, size=11, weight="bold"),
        ).pack(side="right", padx=(0, 6))

        # ---- filtros + busca ----
        tools = ctk.CTkFrame(self, fg_color="transparent")
        tools.pack(fill="x", padx=14, pady=(0, 8))

        self.filter_btn = ctk.CTkSegmentedButton(
            tools,
            values=["Tudo", "Erros", "Avisos"],
            command=self._on_filter,
            height=28,
            fg_color=T.SURFACE_3,
            unselected_color=T.SURFACE_3,
            selected_color=T.PRIMARY,
            selected_hover_color=T.PRIMARY_HOVER,
            unselected_hover_color=T.SURFACE_HOVER,
            text_color=T.TEXT,
            font=ctk.CTkFont(family=T.FONT_UI, size=12, weight="bold"),
            corner_radius=8,
        )
        self.filter_btn.set("Tudo")
        self.filter_btn.pack(side="left")

        self.search_var = ctk.StringVar()
        self.search_var.trace_add("write", lambda *_: self._on_search())
        ctk.CTkEntry(
            tools,
            textvariable=self.search_var,
            placeholder_text="Filtrar por texto…",
            width=190,
            height=28,
            corner_radius=8,
            fg_color=T.SURFACE_3,
            border_color=T.BORDER,
            text_color=T.TEXT,
        ).pack(side="right")

        self.count_label = ctk.CTkLabel(
            tools,
            text="0 linhas",
            text_color=T.DIM,
            font=ctk.CTkFont(family=T.FONT_UI, size=11),
        )
        self.count_label.pack(side="right", padx=(0, 10))

        # ---- texto ----
        self.textbox = ctk.CTkTextbox(
            self,
            font=ctk.CTkFont(family=T.FONT_MONO, size=12),
            fg_color="#070B12",
            text_color=T.TEXT,
            border_width=1,
            border_color=T.BORDER_SOFT,
            corner_radius=12,
            wrap="word",
        )
        self.textbox.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self.textbox.configure(state="disabled")

        try:
            tb = self.textbox._textbox  # noqa: SLF001
            tb.tag_configure("err", foreground=T.RED, background=T.tint(T.RED, 0.16))
            tb.tag_configure("warn", foreground=T.AMBER, background=T.tint(T.AMBER, 0.14))
            tb.tag_configure("ok", foreground=T.GREEN)
            tb.tag_configure("info", foreground=T.BLUE)
            tb.tag_configure("gold", foreground=T.GOLD)
            tb.tag_configure("dim", foreground=T.MUTED)
        except Exception:
            pass

    # ------------------------------------------------------------------ API
    def append(self, scope: str, message: str) -> None:
        entry = LogEntry(
            stamp=datetime.now().strftime("%H:%M:%S"),
            scope=scope or "app",
            level=classify(message),
            message=message,
        )
        self._entries.append(entry)
        if len(self._entries) > self.MAX_ENTRIES:
            self._entries = self._entries[-self.MAX_ENTRIES :]
        if entry.level == "err":
            self._errors += 1
        elif entry.level == "warn":
            self._warnings += 1
        self._write_file(entry)
        self._update_stats()
        self._append_visible(entry)

    def clear(self) -> None:
        self._entries.clear()
        self._errors = 0
        self._warnings = 0
        self._render()
        self._update_stats()

    def export(self) -> None:
        """Salva todas as linhas em logs/console_export_<data>.txt."""
        try:
            from src.paths import LOGS, ensure_runtime_dirs

            ensure_runtime_dirs()
            path = LOGS / f"console_export_{time.strftime('%Y%m%d_%H%M%S')}.txt"
            path.write_text("".join(e.render() for e in self._entries), encoding="utf-8")
            self.append("log", f"Log exportado: {path}")
        except Exception as exc:
            self.append("log", f"Falha ao exportar log: {exc}")

    # ------------------------------------------------------------- internals
    def _write_file(self, entry: LogEntry) -> None:
        try:
            if self._log_file is None:
                from src.paths import LOGS, ensure_runtime_dirs

                ensure_runtime_dirs()
                self._log_file = LOGS / "console.log"
                self._err_file = LOGS / "errors.log"
            with self._log_file.open("a", encoding="utf-8") as fh:
                fh.write(entry.render())
            if entry.level in {"err", "warn"}:
                assert self._err_file is not None
                with self._err_file.open("a", encoding="utf-8") as fh:
                    fh.write(entry.render())
        except Exception:
            self._log_file = None

    def _update_stats(self) -> None:
        parts = [f"{len(self._entries)} linhas"]
        if self._errors:
            parts.append(f"✖ {self._errors} erro(s)")
        if self._warnings:
            parts.append(f"⚠ {self._warnings} aviso(s)")
        self.count_label.configure(text=" · ".join(parts))
        self.stats_label.configure(
            text=(
                f"✖ {self._errors}   ⚠ {self._warnings}"
                if (self._errors or self._warnings)
                else "sem falhas"
            ),
            text_color=T.RED if self._errors else (T.AMBER if self._warnings else T.GREEN),
        )
        if self._on_stats is not None:
            try:
                self._on_stats(self._errors, self._warnings)
            except Exception:
                pass

    def _matches(self, entry: LogEntry) -> bool:
        if self._filter == "err" and entry.level != "err":
            return False
        if self._filter == "warn" and entry.level != "warn":
            return False
        if self._search and self._search not in entry.render().lower():
            return False
        return True

    def _append_visible(self, entry: LogEntry) -> None:
        if not self._matches(entry):
            return
        try:
            tb = self.textbox._textbox  # noqa: SLF001
            at_bottom = tb.yview()[1] > 0.98
            self.textbox.configure(state="normal")
            start = tb.index("end-1c")
            tb.insert("end", entry.render())
            end = tb.index("end-1c")
            tb.tag_add(entry.level, start, end)
            self.textbox.configure(state="disabled")
            if at_bottom:
                tb.see("end")
        except Exception:
            pass

    def _render(self) -> None:
        try:
            tb = self.textbox._textbox  # noqa: SLF001
            self.textbox.configure(state="normal")
            tb.delete("1.0", "end")
            for entry in self._entries:
                if not self._matches(entry):
                    continue
                start = tb.index("end-1c")
                tb.insert("end", entry.render())
                end = tb.index("end-1c")
                tb.tag_add(entry.level, start, end)
            self.textbox.configure(state="disabled")
            tb.see("end")
        except Exception:
            pass

    def _on_filter(self, value: str) -> None:
        self._filter = {"Erros": "err", "Avisos": "warn"}.get(value, "all")
        self._render()

    def _on_search(self) -> None:
        self._search = (self.search_var.get() or "").strip().lower()
        self._render()
