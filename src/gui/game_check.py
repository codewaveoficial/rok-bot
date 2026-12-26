from __future__ import annotations

import threading
from typing import Any, Callable

import customtkinter as ctk

from src.adb.bluestacks import InstanceProbe
from src.adb.game import GameInstallStatus, probe_game_on_instances
from src.config import save_config
from src.gui import theme as T

LogFn = Callable[[str, str], None]


class GameCheckFrame(ctk.CTkFrame):
    """Passo 2: verifica se Rise of Kingdoms esta instalado em cada instancia."""

    def __init__(
        self,
        master,
        config_data: dict[str, Any],
        log_fn: LogFn,
    ) -> None:
        super().__init__(master, fg_color="transparent")
        self.config_data = config_data
        self.log_fn = log_fn
        self.results: list[GameInstallStatus] = []
        self._busy = False

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        hero = ctk.CTkFrame(
            self, fg_color=T.SURFACE_2, corner_radius=12, border_width=1, border_color=T.BORDER
        )
        hero.grid(row=0, column=0, sticky="ew", padx=4, pady=(0, 10))
        ctk.CTkLabel(
            hero,
            text="Verificar jogo",
            font=ctk.CTkFont(family=T.FONT_UI, size=20, weight="bold"),
            text_color=T.GOLD,
        ).pack(anchor="w", padx=16, pady=(14, 2))
        ctk.CTkLabel(
            hero,
            text="Checa se Rise of Kingdoms está em cada farm online (via ADB).",
            text_color=T.MUTED,
            font=ctk.CTkFont(family=T.FONT_UI, size=12),
        ).pack(anchor="w", padx=16, pady=(0, 10))

        bar = ctk.CTkFrame(hero, fg_color="transparent")
        bar.pack(fill="x", padx=12, pady=(0, 12))
        self.summary = ctk.CTkLabel(
            bar,
            text="Aguardando verificação…",
            font=ctk.CTkFont(family=T.FONT_UI, size=14, weight="bold"),
            text_color=T.TEXT,
        )
        self.summary.pack(side="left", padx=4)
        ctk.CTkButton(
            bar,
            text="Verificar de novo",
            width=150,
            height=34,
            command=self.refresh_async,
            fg_color=T.GREEN_DARK,
            hover_color=T.GREEN,
            corner_radius=10,
        ).pack(side="right", padx=4)

        self.cards = ctk.CTkScrollableFrame(
            self,
            label_text="Rise of Kingdoms por farm",
            fg_color=T.SURFACE_2,
            corner_radius=12,
            border_width=1,
            border_color=T.BORDER,
            label_fg_color=T.SURFACE_3,
            label_text_color=T.GOLD,
        )
        self.cards.grid(row=1, column=0, sticky="nsew", padx=4, pady=4)

        self.status_bar = ctk.CTkLabel(self, text="", text_color=T.MUTED, anchor="w")
        self.status_bar.grid(row=2, column=0, sticky="ew", padx=8, pady=(4, 0))

        self._pending_probes: list[InstanceProbe] | None = None

    def set_probes_and_scan(self, probes: list[InstanceProbe]) -> None:
        self._pending_probes = list(probes)
        self.refresh_async()

    def refresh_async(self) -> None:
        if self._busy:
            return
        probes = self._pending_probes
        if probes is None:
            self.status_bar.configure(text="Volte ao passo 1 e atualize as instâncias.")
            return
        self._busy = True
        self.status_bar.configure(text="Verificando pacotes nas instâncias online…")
        adb = str(
            self.config_data.get(
                "adb_path", r"C:\Program Files\BlueStacks_nxt\HD-Adb.exe"
            )
        )
        threading.Thread(
            target=self._worker, args=(list(probes), adb), daemon=True
        ).start()

    def _worker(self, probes: list[InstanceProbe], adb: str) -> None:
        try:
            results = probe_game_on_instances(probes, adb)
            self.after(0, lambda: self._apply(results))
        except Exception as exc:
            self.after(0, lambda exc=exc: self._fail(str(exc)))

    def _fail(self, message: str) -> None:
        self._busy = False
        self.status_bar.configure(text=f"Falha: {message}")
        self.log_fn("game", f"Falha ao verificar RoK: {message}")

    def _apply(self, results: list[GameInstallStatus]) -> None:
        self._busy = False
        self.results = results
        for child in self.cards.winfo_children():
            child.destroy()

        installed = sum(1 for r in results if r.installed)
        online = sum(1 for r in results if r.online)
        missing_online = sum(1 for r in results if r.online and not r.installed)
        self.summary.configure(
            text=f"Online: {online}  ·  RoK instalado: {installed}  ·  Faltando: {missing_online}"
        )
        self.status_bar.configure(text="Verificação concluída.")
        self.log_fn(
            "game",
            f"RoK: {installed} instalado(s), {missing_online} faltando (entre online).",
        )

        if not results:
            ctk.CTkLabel(
                self.cards,
                text="Nenhuma instância. Volte ao passo 1.",
                text_color="#e57373",
            ).pack(anchor="w", padx=12, pady=16)
            return

        for item in results:
            self._add_card(item)
            if item.installed and item.package:
                bucket = self.config_data.setdefault("instances", {}).setdefault(
                    item.instance.name, {}
                )
                bucket["rok_package"] = item.package
                bucket["rok_installed"] = True
            elif item.online and not item.installed:
                bucket = self.config_data.setdefault("instances", {}).setdefault(
                    item.instance.name, {}
                )
                bucket["rok_installed"] = False
        try:
            save_config(self.config_data)
        except Exception:
            pass

    def _add_card(self, item: GameInstallStatus) -> None:
        inst = item.instance
        stored = (self.config_data.get("instances") or {}).get(inst.name) or {}
        label = stored.get("label") or inst.display_name

        card = ctk.CTkFrame(self.cards, fg_color=("gray92", "#141b24"), corner_radius=12)
        card.pack(fill="x", padx=8, pady=8)

        top = ctk.CTkFrame(card, fg_color="transparent")
        top.pack(fill="x", padx=14, pady=(12, 4))
        ctk.CTkLabel(top, text=label, font=ctk.CTkFont(size=16, weight="bold")).pack(
            side="left"
        )
        ctk.CTkLabel(top, text=inst.name, text_color="#9aa4b2").pack(side="left", padx=10)

        if not item.online:
            badge = ("● OFFLINE", "#e57373")
            tip = "Inicie a instância no passo 1 e verifique de novo."
        elif item.installed:
            badge = ("● RoK OK", "#81c784")
            tip = item.package or item.detail
        elif "indisponivel" in item.detail.lower() or "closed" in item.detail.lower():
            badge = ("● ADB INSTÁVEL", "#ffb74d")
            tip = (
                "Shell ADB falhou. Reinicie a instância no BlueStacks "
                "e clique Verificar de novo."
            )
        else:
            badge = ("● SEM JOGO", "#ffb74d")
            tip = item.detail
        ctk.CTkLabel(
            top, text=badge[0], text_color=badge[1], font=ctk.CTkFont(weight="bold")
        ).pack(side="right")

        meta = ctk.CTkFrame(card, fg_color="transparent")
        meta.pack(fill="x", padx=14, pady=(0, 12))
        ctk.CTkLabel(meta, text=inst.serial, text_color="#9aa4b2").pack(side="left", padx=(0, 16))
        ctk.CTkLabel(meta, text=tip, text_color="#cfd8dc").pack(side="left")
