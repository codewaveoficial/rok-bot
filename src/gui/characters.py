from __future__ import annotations

from copy import deepcopy
from typing import Any, Callable

import customtkinter as ctk
from PIL import Image, ImageTk

from src.gui import theme as T

from src.adb.bluestacks import BlueStacksInstance
from src.adb.device import AdbDevice, AdbError
from src.config import save_config
from src.engine.characters import default_character, ensure_characters


class CharactersWindow(ctk.CTkToplevel):
    """Edita os personagens/reinos de uma instância BlueStacks."""

    def __init__(
        self,
        master,
        instance: BlueStacksInstance,
        config_data: dict[str, Any],
        device_factory: Callable[[BlueStacksInstance], AdbDevice],
        log_fn: Callable[[str, str], None],
        on_saved: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(master)
        self.instance = instance
        self.config_data = config_data
        self.device_factory = device_factory
        self.log_fn = log_fn
        self.on_saved = on_saved
        self.bucket = self.config_data.setdefault("instances", {}).setdefault(instance.name, {})
        ensure_characters(self.bucket)

        self.title(f"Personagens - {self.bucket.get('label') or instance.display_name}")
        self.geometry("720x620")
        self.minsize(640, 520)

        top = ctk.CTkFrame(self)
        top.pack(fill="x", padx=12, pady=10)
        self.switch_var = ctk.BooleanVar(value=bool(self.bucket.get("switch_characters", False)))
        ctk.CTkCheckBox(
            top,
            text="Trocar personagens automaticamente nesta instância",
            variable=self.switch_var,
        ).pack(anchor="w", padx=8, pady=4)

        opts = ctk.CTkFrame(top, fg_color="transparent")
        opts.pack(fill="x", padx=8, pady=4)
        ctk.CTkLabel(opts, text="Loops por personagem").pack(side="left")
        self.loops_var = ctk.StringVar(value=str(self.bucket.get("loops_per_character", 8)))
        ctk.CTkEntry(opts, textvariable=self.loops_var, width=60).pack(side="left", padx=8)
        ctk.CTkLabel(opts, text="Espera pós-troca (s)").pack(side="left", padx=(12, 0))
        self.wait_var = ctk.StringVar(value=str(self.bucket.get("switch_wait_s", 120)))
        ctk.CTkEntry(opts, textvariable=self.wait_var, width=60).pack(side="left", padx=8)

        ctk.CTkLabel(
            self,
            text="Cada linha = um personagem em um reino (mesmo login Google/Lilith).",
            text_color=T.MUTED,
        ).pack(anchor="w", padx=20)

        self.list_frame = ctk.CTkScrollableFrame(self, label_text="Personagens / reinos")
        self.list_frame.pack(fill="both", expand=True, padx=12, pady=8)

        buttons = ctk.CTkFrame(self)
        buttons.pack(fill="x", padx=12, pady=(0, 12))
        ctk.CTkButton(buttons, text="Adicionar personagem", command=self._add, width=160).pack(
            side="left", padx=4
        )
        ctk.CTkButton(buttons, text="Calibrar slot", command=self._calibrate_slot, width=120).pack(
            side="left", padx=4
        )
        ctk.CTkButton(buttons, text="Salvar", command=self._save, fg_color=T.GREEN_DARK, width=100).pack(
            side="right", padx=4
        )

        self.rows: list[dict[str, Any]] = []
        self._reload_rows()

    def _reload_rows(self) -> None:
        for child in self.list_frame.winfo_children():
            child.destroy()
        self.rows.clear()
        for idx, char in enumerate(self.bucket.get("characters") or []):
            self._add_row(idx, char)

    def _add_row(self, idx: int, char: dict[str, Any]) -> None:
        frame = ctk.CTkFrame(self.list_frame)
        frame.pack(fill="x", padx=4, pady=6)

        enabled = ctk.BooleanVar(value=bool(char.get("enabled", True)))
        label = ctk.StringVar(value=str(char.get("label") or f"Personagem {idx + 1}"))
        kingdom = ctk.StringVar(value=str(char.get("kingdom") or 0))
        city_hall = ctk.StringVar(value=str(char.get("city_hall") or 1))
        slot = ctk.StringVar(value=str(char.get("slot_index", idx)))

        ctk.CTkCheckBox(frame, text="", variable=enabled, width=28).grid(row=0, column=0, padx=4)
        ctk.CTkEntry(frame, textvariable=label, width=180, placeholder_text="Nome").grid(
            row=0, column=1, padx=4, pady=4
        )
        ctk.CTkLabel(frame, text="Reino").grid(row=0, column=2)
        ctk.CTkEntry(frame, textvariable=kingdom, width=70).grid(row=0, column=3, padx=4)
        ctk.CTkLabel(frame, text="CH").grid(row=0, column=4)
        ctk.CTkEntry(frame, textvariable=city_hall, width=50).grid(row=0, column=5, padx=4)
        ctk.CTkLabel(frame, text="Slot").grid(row=0, column=6)
        ctk.CTkEntry(frame, textvariable=slot, width=50).grid(row=0, column=7, padx=4)

        tap = char.get("tap_point")
        tap_txt = f"tap {tap[0]:.2f},{tap[1]:.2f}" if isinstance(tap, list) and len(tap) >= 2 else "tap: auto"
        tap_label = ctk.CTkLabel(frame, text=tap_txt, text_color=T.MUTED)
        tap_label.grid(row=1, column=1, columnspan=3, sticky="w", padx=4)

        ctk.CTkButton(
            frame, text="Remover", width=80, fg_color=T.RED_DARK, command=lambda i=idx: self._remove(i)
        ).grid(row=0, column=8, padx=6)

        self.rows.append(
            {
                "id": char.get("id") or f"char_{idx + 1}",
                "enabled": enabled,
                "label": label,
                "kingdom": kingdom,
                "city_hall": city_hall,
                "slot_index": slot,
                "tap_point": tap,
                "building_points": deepcopy(char.get("building_points") or {}),
                "tasks": deepcopy(char.get("tasks") or {}),
                "tap_label": tap_label,
                "index": idx,
            }
        )

    def _collect(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for row in self.rows:
            try:
                kingdom = int(row["kingdom"].get())
            except ValueError:
                kingdom = 0
            try:
                city_hall = int(row["city_hall"].get())
            except ValueError:
                city_hall = 1
            try:
                slot_index = int(row["slot_index"].get())
            except ValueError:
                slot_index = 0
            out.append(
                {
                    "id": row["id"],
                    "enabled": bool(row["enabled"].get()),
                    "label": row["label"].get().strip() or row["id"],
                    "kingdom": kingdom,
                    "city_hall": city_hall,
                    "slot_index": slot_index,
                    "tap_point": row["tap_point"],
                    "building_points": row["building_points"],
                    "tasks": row["tasks"],
                }
            )
        return out

    def _add(self) -> None:
        chars = self._collect()
        chars.append(default_character(len(chars)))
        self.bucket["characters"] = chars
        self._reload_rows()

    def _remove(self, index: int) -> None:
        chars = self._collect()
        if 0 <= index < len(chars) and len(chars) > 1:
            chars.pop(index)
            self.bucket["characters"] = chars
            self._reload_rows()

    def _save(self) -> None:
        self.bucket["switch_characters"] = bool(self.switch_var.get())
        try:
            self.bucket["loops_per_character"] = max(1, int(self.loops_var.get()))
        except ValueError:
            self.bucket["loops_per_character"] = 8
        try:
            self.bucket["switch_wait_s"] = max(5, int(self.wait_var.get()))
        except ValueError:
            self.bucket["switch_wait_s"] = 120
        chars = self._collect()
        self.bucket["characters"] = chars
        if chars:
            active = self.bucket.get("active_character_id")
            if not any(c["id"] == active for c in chars):
                self.bucket["active_character_id"] = chars[0]["id"]
            # espelha CH do ativo na instância (compat)
            active_char = next((c for c in chars if c["id"] == self.bucket.get("active_character_id")), chars[0])
            self.bucket["city_hall"] = active_char["city_hall"]
        save_config(self.config_data)
        self.log_fn(self.instance.name, f"Salvos {len(chars)} personagem(ns).")
        if self.on_saved:
            self.on_saved()

    def _calibrate_slot(self) -> None:
        """Abre a lista de personagens no jogo e o usuário clica no slot na screenshot."""
        self._save()
        chars = self.bucket.get("characters") or []
        if not chars:
            return
        # usa o primeiro habilitado sem tap, senão o primeiro
        target_idx = 0
        for i, char in enumerate(chars):
            if char.get("enabled", True) and not char.get("tap_point"):
                target_idx = i
                break
        try:
            device = self.device_factory(self.instance)
            device.connect()
            array = device.screenshot()
        except AdbError as exc:
            self.log_fn(self.instance.name, f"Calibrar slot falhou: {exc}")
            return
        SlotCalibrateWindow(self, array, target_idx, self._apply_tap)

    def _apply_tap(self, index: int, nx: float, ny: float) -> None:
        chars = self._collect()
        if 0 <= index < len(chars):
            chars[index]["tap_point"] = [round(nx, 4), round(ny, 4)]
            self.bucket["characters"] = chars
            save_config(self.config_data)
            self._reload_rows()
            self.log_fn(self.instance.name, f"Slot {chars[index]['label']} calibrado em ({nx:.3f}, {ny:.3f})")


class SlotCalibrateWindow(ctk.CTkToplevel):
    def __init__(self, master: CharactersWindow, screenshot, target_idx: int, on_pick) -> None:
        super().__init__(master)
        self.target_idx = target_idx
        self.on_pick = on_pick
        self.title("Calibrar slot do personagem")
        self.geometry("980x720")
        image = Image.fromarray(screenshot)
        self.origin_w, self.origin_h = image.size
        scale = min(1.0, 620 / self.origin_h)
        self.scale = scale
        shown = image.resize((int(self.origin_w * scale), int(self.origin_h * scale)))
        self.tk_image = ImageTk.PhotoImage(shown)
        ctk.CTkLabel(
            self,
            text="Abra a lista de personagens no RoK e clique no personagem desejado nesta imagem.",
        ).pack(pady=8)
        from tkinter import Canvas

        canvas = Canvas(self, width=shown.size[0], height=shown.size[1], highlightthickness=0)
        canvas.pack()
        canvas.create_image(0, 0, anchor="nw", image=self.tk_image)
        canvas.bind("<Button-1>", self._on_click)

    def _on_click(self, event) -> None:
        nx = max(0.0, min(1.0, event.x / (self.origin_w * self.scale)))
        ny = max(0.0, min(1.0, event.y / (self.origin_h * self.scale)))
        self.on_pick(self.target_idx, nx, ny)
        self.destroy()
