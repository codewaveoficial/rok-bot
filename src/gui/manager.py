from __future__ import annotations

import threading
import time
from typing import Any, Callable

import customtkinter as ctk

from src.gui import theme as T
from src.adb.bluestacks import (
    BlueStacksInstance,
    InstanceProbe,
    launch_instance,
    open_multi_instance_manager,
    parse_emulator_instances,
    probe_all_instances,
)
from src.config import save_config

LogFn = Callable[[str, str], None]


class InstanceManagerFrame(ctk.CTkFrame):
    """Parte 1: detecta instâncias LDPlayer, status online e meta de farms."""

    def __init__(
        self,
        master,
        config_data: dict[str, Any],
        log_fn: LogFn,
        *,
        on_changed: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(master, fg_color="transparent")
        self.config_data = config_data
        self.log_fn = log_fn
        self.on_changed = on_changed
        self.probes: list[InstanceProbe] = []
        self._scan_busy = False

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        # ---- header / summary ----
        hero = ctk.CTkFrame(
            self, fg_color=T.SURFACE_2, corner_radius=12, border_width=1, border_color=T.BORDER
        )
        hero.grid(row=0, column=0, sticky="ew", padx=4, pady=(0, 10))
        ctk.CTkLabel(
            hero,
            text="Instâncias LDPlayer",
            font=ctk.CTkFont(family=T.FONT_UI, size=20, weight="bold"),
            text_color=T.GOLD,
        ).pack(anchor="w", padx=16, pady=(14, 2))
        ctk.CTkLabel(
            hero,
            text="Detecta farms ao abrir, mostra online/offline e quantas você quer usar.",
            text_color=T.MUTED,
            font=ctk.CTkFont(family=T.FONT_UI, size=12),
        ).pack(anchor="w", padx=16, pady=(0, 12))

        summary = ctk.CTkFrame(hero, fg_color=T.SURFACE_3, corner_radius=10)
        summary.pack(fill="x", padx=16, pady=(0, 14))
        self.summary_detected = ctk.CTkLabel(
            summary,
            text="Detectadas: —",
            font=ctk.CTkFont(family=T.FONT_UI, size=15, weight="bold"),
            text_color=T.TEXT,
        )
        self.summary_detected.pack(side="left", padx=14, pady=12)
        self.summary_online = ctk.CTkLabel(summary, text="Online: —", text_color=T.GREEN)
        self.summary_online.pack(side="left", padx=14)
        self.summary_offline = ctk.CTkLabel(summary, text="Offline: —", text_color=T.RED)
        self.summary_offline.pack(side="left", padx=14)
        self.summary_gap = ctk.CTkLabel(summary, text="", text_color=T.AMBER)
        self.summary_gap.pack(side="left", padx=14)

        # ---- desired farms ----
        desire = ctk.CTkFrame(self)
        desire.grid(row=1, column=0, sticky="ew", padx=4, pady=(0, 4))
        row1 = ctk.CTkFrame(desire, fg_color="transparent")
        row1.pack(fill="x", padx=8, pady=(10, 4))
        ctk.CTkLabel(row1, text="Quero usar", font=ctk.CTkFont(weight="bold")).pack(
            side="left", padx=(6, 8)
        )
        self.desired_var = ctk.StringVar(
            value=str(int(self.config_data.get("desired_farms", 1)))
        )
        self.desired_entry = ctk.CTkEntry(row1, textvariable=self.desired_var, width=64)
        self.desired_entry.pack(side="left")
        ctk.CTkLabel(row1, text="farms / instâncias").pack(side="left", padx=8)
        ctk.CTkButton(row1, text="Salvar meta", width=110, command=self._save_desired).pack(
            side="left", padx=8
        )
        ctk.CTkButton(
            row1,
            text="Atualizar status",
            width=130,
            command=self.refresh_async,
            fg_color="#1565c0",
        ).pack(side="left", padx=4)
        ctk.CTkButton(
            row1,
            text="Abrir Multi-Instance",
            width=160,
            command=self._open_mim,
            fg_color="#455a64",
        ).pack(side="right", padx=6)

        self.hint_bar = ctk.CTkLabel(
            desire, text="", text_color="#9aa4b2", anchor="w", justify="left", wraplength=900
        )
        self.hint_bar.pack(fill="x", padx=14, pady=(0, 10))

        # ---- cards ----
        self.cards = ctk.CTkScrollableFrame(self, label_text="Instâncias LDPlayer")
        self.cards.grid(row=2, column=0, sticky="nsew", padx=4, pady=(8, 4))

        self.status_bar = ctk.CTkLabel(self, text="Pronto.", text_color="#9aa4b2", anchor="w")
        self.status_bar.grid(row=3, column=0, sticky="ew", padx=8, pady=(4, 0))

        self.after(80, self.refresh_async)

    def refresh_async(self) -> None:
        if self._scan_busy:
            return
        self._scan_busy = True
        self.status_bar.configure(text="Verificando instâncias e ADB...")
        threading.Thread(target=self._scan_worker, daemon=True).start()

    def _scan_worker(self) -> None:
        try:
            from src.adb.ldplayer import adb_path_from_config as _adb

            instances = parse_emulator_instances(self.config_data)
            adb = _adb(self.config_data)
            probes = probe_all_instances(instances, adb) if instances else []
            self.after(0, lambda: self._apply_probes(probes))
        except Exception as exc:
            self.after(0, lambda exc=exc: self._scan_failed(str(exc)))

    def _scan_failed(self, message: str) -> None:
        self._scan_busy = False
        self.status_bar.configure(text=f"Falha ao verificar: {message}")
        self.log_fn("manager", f"Falha ao verificar instâncias: {message}")

    def _apply_probes(self, probes: list[InstanceProbe]) -> None:
        self._scan_busy = False
        self.probes = probes
        self._render_cards()
        self._update_summary()
        online = sum(1 for p in probes if p.online)
        self.status_bar.configure(
            text=f"Scan OK — {len(probes)} instância(s), {online} online."
        )
        self.log_fn(
            "manager",
            f"Detectadas {len(probes)} instâncias LDPlayer ({online} online).",
        )
        if self.on_changed:
            self.on_changed()

    def _desired_count(self) -> int:
        try:
            return max(1, int(self.desired_var.get().strip()))
        except ValueError:
            return 1

    def _save_desired(self) -> None:
        n = self._desired_count()
        self.desired_var.set(str(n))
        self.config_data["desired_farms"] = n
        save_config(self.config_data)
        self._update_summary()
        self.log_fn("manager", f"Meta de farms salva: {n}")

    def _update_summary(self) -> None:
        total = len(self.probes)
        online = sum(1 for p in self.probes if p.online)
        offline = total - online
        desired = self._desired_count()
        self.summary_detected.configure(text=f"Detectadas: {total}")
        self.summary_online.configure(text=f"Online: {online}")
        self.summary_offline.configure(text=f"Offline: {offline}")
        if desired > total:
            missing = desired - total
            self.summary_gap.configure(
                text=f"Faltam {missing} — abra o Multi-Instance e clone/crie"
            )
            self.hint_bar.configure(
                text=(
                    f"Você quer {desired} farms, mas só existem {total} no LDPlayer. "
                    "Clique em “Abrir Multi-Instance” para criar/clonar, depois Atualizar status."
                )
            )
        elif online < desired:
            self.summary_gap.configure(
                text=f"Meta {desired}: ligue mais {desired - online} instância(s)"
            )
            self.hint_bar.configure(
                text=(
                    f"Meta {desired} farms. {online} online agora. "
                    "Use “Iniciar” no card ou abra pelo LDPlayer, depois Atualizar status."
                )
            )
        else:
            self.summary_gap.configure(text=f"Meta {desired}: OK")
            self.hint_bar.configure(
                text="Quantidade e status OK. Vá para a etapa Bot e marque os campos de treino."
            )

    def _render_cards(self) -> None:
        for child in self.cards.winfo_children():
            child.destroy()
        if not self.probes:
            ctk.CTkLabel(
                self.cards,
                text="Nenhuma instância LDPlayer. Abra o LDMultiPlayer e clique Atualizar.",
                text_color="#e57373",
            ).pack(anchor="w", padx=12, pady=16)
            return

        rec_w = int(self.config_data.get("recommended_width", 1280))
        rec_h = int(self.config_data.get("recommended_height", 720))
        rec_dpi = int(self.config_data.get("recommended_dpi", 240))

        for probe in self.probes:
            self._add_card(probe, rec_w, rec_h, rec_dpi)

    def _add_card(
        self, probe: InstanceProbe, rec_w: int, rec_h: int, rec_dpi: int
    ) -> None:
        inst = probe.instance
        stored = (self.config_data.get("instances") or {}).get(inst.name) or {}
        label = stored.get("label") or inst.display_name

        card = ctk.CTkFrame(self.cards, fg_color=("gray92", "#141b24"), corner_radius=12)
        card.pack(fill="x", padx=8, pady=8)

        top = ctk.CTkFrame(card, fg_color="transparent")
        top.pack(fill="x", padx=14, pady=(12, 4))
        ctk.CTkLabel(
            top, text=label, font=ctk.CTkFont(size=16, weight="bold")
        ).pack(side="left")
        ctk.CTkLabel(top, text=inst.name, text_color="#9aa4b2").pack(side="left", padx=10)

        if probe.online:
            badge = ctk.CTkLabel(
                top, text="● ONLINE", text_color="#81c784", font=ctk.CTkFont(weight="bold")
            )
        else:
            badge = ctk.CTkLabel(
                top, text="● OFFLINE", text_color="#e57373", font=ctk.CTkFont(weight="bold")
            )
        badge.pack(side="right")

        meta = ctk.CTkFrame(card, fg_color="transparent")
        meta.pack(fill="x", padx=14, pady=(0, 8))
        ctk.CTkLabel(meta, text=f"ADB {inst.serial}", text_color="#9aa4b2").pack(
            side="left", padx=(0, 16)
        )
        res_ok = inst.resolution_ok(rec_w, rec_h, rec_dpi)
        res_color = "#81c784" if res_ok else "#ffb74d"
        res_txt = inst.resolution_label + ("  ✓" if res_ok else f"  (recomendado {rec_w}x{rec_h} @{rec_dpi})")
        ctk.CTkLabel(meta, text=res_txt, text_color=res_color).pack(side="left")

        actions = ctk.CTkFrame(card, fg_color="transparent")
        actions.pack(fill="x", padx=14, pady=(0, 12))
        ctk.CTkButton(
            actions,
            text="Iniciar instância",
            width=140,
            command=lambda i=inst: self._launch(i),
            state="normal" if not probe.online else "disabled",
        ).pack(side="left")
        ctk.CTkLabel(
            actions, text=probe.detail, text_color="#6b7785"
        ).pack(side="left", padx=12)

    def _launch(self, inst: BlueStacksInstance) -> None:
        try:
            msg = launch_instance(inst, self.config_data)
            self.log_fn(inst.name, msg)
            self.status_bar.configure(
                text=f"{inst.name}: iniciando — aguardando ADB/boot (até 2 min)..."
            )
            self.after(4000, self.refresh_async)
            self._wait_online(inst)
        except Exception as exc:
            self.log_fn(inst.name, f"Falha ao iniciar: {exc}")
            self.status_bar.configure(text=f"Falha ao iniciar {inst.name}: {exc}")

    def _wait_online(self, inst: BlueStacksInstance) -> None:
        """Fica sondando o ADB até a instância terminar de subir (até ~2 min)."""

        def work() -> None:
            from src.adb.ldplayer import adb_path_from_config, probe_instance

            adb = adb_path_from_config(self.config_data)
            for _ in range(30):  # 30 x 4s = 120s
                probe = probe_instance(inst, adb)
                if probe.online:
                    self.after(0, lambda p=probe: self._mark_probe(p))
                    return
                time.sleep(4)
            self.after(
                0,
                lambda: self.status_bar.configure(
                    text=(
                        f"{inst.name}: ADB não ficou online. Ative o ADB debug "
                        "(conexão local) no LDPlayer e clique Atualizar."
                    )
                ),
            )

        threading.Thread(target=work, daemon=True).start()

    def _mark_probe(self, probe: InstanceProbe) -> None:
        for idx, current in enumerate(self.probes):
            if current.instance.name == probe.instance.name:
                self.probes[idx] = probe
                break
        else:
            self.probes.append(probe)
        self._render_cards()
        self._update_summary()
        self.log_fn(probe.instance.name, f"ADB online ({probe.detail}).")
        self.status_bar.configure(text=f"{probe.instance.name}: online.")
        if self.on_changed:
            self.on_changed()

    def _open_mim(self) -> None:
        try:
            path = open_multi_instance_manager(self.config_data)
            self.log_fn("manager", f"Multi-Instance aberto: {path}")
            self.status_bar.configure(
                text="Multi-Instance aberto. Crie/clone farms e depois Atualizar status."
            )
        except Exception as exc:
            self.log_fn("manager", f"Falha Multi-Instance: {exc}")
            self.status_bar.configure(text=str(exc))
