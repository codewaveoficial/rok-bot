from __future__ import annotations

import threading
from datetime import datetime
from typing import Any

import customtkinter as ctk
from PIL import Image, ImageTk

from src.adb.bluestacks import BlueStacksInstance, instance_serial, parse_emulator_instances
from src.adb.device import AdbDevice, AdbError
from src.config import city_zoom_params, load_config, save_config
from src.engine.characters import active_character, ensure_characters
from src.engine.worker import InstanceWorker
from src.gui.game_check import GameCheckFrame
from src.gui.manager import InstanceManagerFrame
from src.gui import theme as T
from src.paths import CAPTURES, ensure_runtime_dirs
from src.vision.train_ui import TRAIN_BUILDINGS, TRAIN_BUILDING_LABELS

BUILDINGS = [
    "city_hall",
    "wall",
    "academy",
    "tavern",
    "hospital",
    "alliance_center",
    "storehouse",
    "scout_camp",
    "barracks",
    "archery_range",
    "stable",
    "siege_workshop",
    "farm",
    "lumber_mill",
    "quarry",
    "goldmine",
    "trading_post",
    "castle",
]

BUILDING_LABELS = {
    "city_hall": "Prefeitura",
    "wall": "Muralha",
    "academy": "Academia",
    "tavern": "Taverna",
    "hospital": "Hospital",
    "alliance_center": "Centro da aliança",
    "storehouse": "Armazém",
    "scout_camp": "Campo de escoteiros",
    "barracks": "Quartel",
    "archery_range": "Campo de arqueiros",
    "stable": "Estábulo",
    "siege_workshop": "Oficina de cerco",
    "farm": "Fazenda",
    "lumber_mill": "Serraria",
    "quarry": "Pedreira",
    "goldmine": "Mina de ouro",
    "trading_post": "Posto comercial",
    "castle": "Castelo",
}


def building_label(name: str) -> str:
    return BUILDING_LABELS.get(name, name)


def _point_ok(pt: Any) -> bool:
    return isinstance(pt, (list, tuple)) and len(pt) >= 2


class BotApp(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()
        ensure_runtime_dirs()
        self.config_data = load_config()
        self.instances: list[BlueStacksInstance] = []
        self.workers: list[InstanceWorker] = []
        self.stop_event = threading.Event()
        self.instance_enabled: dict[str, ctk.BooleanVar] = {}
        self.selected_name = ctk.StringVar(value="")
        self.wizard_step = 0  # 0 instancias, 1 jogo, 2 bot
        self.slot_labels: dict[str, ctk.CTkLabel] = {}

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("dark-blue")
        self.configure(fg_color=T.BG)
        self.title("RoK Bot — LDPlayer")
        self.geometry("1380x860")
        self.minsize(1100, 720)
        self._build()
        self.refresh_instances()
        self.append_log("app", "Interface pronta. Selecione a farm e marque o treino.")

    def _build(self) -> None:
        header = ctk.CTkFrame(self, fg_color=T.SURFACE, corner_radius=14, border_width=1, border_color=T.BORDER)
        header.pack(fill="x", padx=14, pady=(14, 8))

        brand = ctk.CTkFrame(header, fg_color="transparent")
        brand.pack(fill="x", padx=18, pady=(14, 6))
        ctk.CTkLabel(
            brand,
            text="ROK BOT",
            font=ctk.CTkFont(family=T.FONT_UI, size=26, weight="bold"),
            text_color=T.GOLD,
        ).pack(side="left")
        ctk.CTkLabel(
            brand,
            text="  ·  LDPlayer",
            font=ctk.CTkFont(family=T.FONT_UI, size=14),
            text_color=T.MUTED,
        ).pack(side="left", pady=(8, 0))
        self.status_pill = ctk.CTkLabel(
            brand,
            text="  parado  ",
            font=ctk.CTkFont(family=T.FONT_UI, size=12, weight="bold"),
            text_color=T.BG,
            fg_color=T.DIM,
            corner_radius=10,
        )
        self.status_pill.pack(side="right", pady=(4, 0))

        self.warn_label = ctk.CTkLabel(
            header,
            text="",
            text_color=T.AMBER,
            font=ctk.CTkFont(family=T.FONT_UI, size=12),
            anchor="w",
        )
        self.warn_label.pack(fill="x", padx=18, pady=(0, 4))

        steps = ctk.CTkFrame(header, fg_color="transparent")
        steps.pack(fill="x", padx=14, pady=(4, 14))
        self.step_labels: list[ctk.CTkLabel] = []
        self.step_dots: list[ctk.CTkFrame] = []
        titles = ["Instâncias", "Jogo", "Bot"]
        for i, title in enumerate(titles):
            cell = ctk.CTkFrame(steps, fg_color="transparent")
            cell.pack(side="left", padx=(0, 22))
            dot = ctk.CTkFrame(cell, width=10, height=10, corner_radius=5, fg_color=T.STEP_IDLE)
            dot.pack(side="left", padx=(0, 8))
            self.step_dots.append(dot)
            lbl = ctk.CTkLabel(
                cell,
                text=f"{i + 1}. {title}",
                font=ctk.CTkFont(family=T.FONT_UI, size=14, weight="bold"),
                text_color=T.STEP_IDLE,
            )
            lbl.pack(side="left")
            self.step_labels.append(lbl)

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=14, pady=(0, 8))
        body.grid_columnconfigure(0, weight=3)
        body.grid_columnconfigure(1, weight=2)
        body.grid_rowconfigure(0, weight=1)

        left = ctk.CTkFrame(body, fg_color="transparent")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))

        self.content = ctk.CTkFrame(
            left, fg_color=T.SURFACE, corner_radius=14, border_width=1, border_color=T.BORDER
        )
        self.content.pack(fill="both", expand=True)

        nav = ctk.CTkFrame(left, fg_color="transparent")
        nav.pack(fill="x", pady=(8, 0))
        self.back_btn = ctk.CTkButton(
            nav,
            text="← Voltar",
            width=120,
            height=36,
            command=self._wizard_back,
            fg_color=T.SURFACE_3,
            hover_color=T.BORDER,
            text_color=T.TEXT,
            corner_radius=10,
        )
        self.back_btn.pack(side="left")
        self.next_btn = ctk.CTkButton(
            nav,
            text="Próximo →",
            width=140,
            height=36,
            command=self._wizard_next,
            fg_color=T.GREEN,
            hover_color=T.GREEN_DARK,
            font=ctk.CTkFont(family=T.FONT_UI, weight="bold"),
            corner_radius=10,
        )
        self.next_btn.pack(side="right")

        log_frame = ctk.CTkFrame(
            body, fg_color=T.SURFACE, corner_radius=14, border_width=1, border_color=T.BORDER
        )
        log_frame.grid(row=0, column=1, sticky="nsew")
        log_head = ctk.CTkFrame(log_frame, fg_color="transparent")
        log_head.pack(fill="x", padx=12, pady=(12, 4))
        ctk.CTkLabel(
            log_head,
            text="Console ao vivo",
            font=ctk.CTkFont(family=T.FONT_UI, size=15, weight="bold"),
            text_color=T.GOLD,
        ).pack(side="left")
        ctk.CTkButton(
            log_head,
            text="Limpar",
            width=72,
            height=28,
            fg_color=T.SURFACE_3,
            hover_color=T.BORDER,
            command=self._clear_log,
            corner_radius=8,
        ).pack(side="right")
        self.log_count_label = ctk.CTkLabel(
            log_head, text="0 linhas", text_color=T.MUTED, font=ctk.CTkFont(size=11)
        )
        self.log_count_label.pack(side="right", padx=(0, 10))

        self.log_box = ctk.CTkTextbox(
            log_frame,
            font=ctk.CTkFont(family=T.FONT_MONO, size=12),
            fg_color="#0a0e13",
            text_color=T.TEXT,
            border_width=0,
            wrap="word",
        )
        self.log_box.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self._log_line_count = 0
        try:
            tb = self.log_box._textbox  # noqa: SLF001
            tb.tag_configure("ok", foreground=T.GREEN)
            tb.tag_configure("warn", foreground=T.AMBER)
            tb.tag_configure("err", foreground=T.RED)
            tb.tag_configure("info", foreground=T.BLUE)
            tb.tag_configure("dim", foreground=T.MUTED)
            tb.tag_configure("gold", foreground=T.GOLD)
        except Exception:
            pass

        self.step_instances = ctk.CTkFrame(self.content, fg_color="transparent")
        self.step_game = ctk.CTkFrame(self.content, fg_color="transparent")
        self.step_bot = ctk.CTkFrame(self.content, fg_color="transparent")

        self.manager = InstanceManagerFrame(
            self.step_instances,
            self.config_data,
            self.append_log,
            on_changed=self._on_manager_changed,
        )
        self.manager.pack(fill="both", expand=True, padx=8, pady=8)

        self.game_check = GameCheckFrame(self.step_game, self.config_data, self.append_log)
        self.game_check.pack(fill="both", expand=True, padx=8, pady=8)

        self._build_bot_tab(self.step_bot)
        self._show_wizard_step(0)

    def _show_wizard_step(self, step: int) -> None:
        self.wizard_step = max(0, min(2, step))
        for frame in (self.step_instances, self.step_game, self.step_bot):
            frame.pack_forget()
        frames = (self.step_instances, self.step_game, self.step_bot)
        frames[self.wizard_step].pack(fill="both", expand=True)

        for i, lbl in enumerate(self.step_labels):
            if i == self.wizard_step:
                lbl.configure(text_color=T.STEP_ACTIVE)
                if i < len(getattr(self, "step_dots", [])):
                    self.step_dots[i].configure(fg_color=T.STEP_ACTIVE)
            elif i < self.wizard_step:
                lbl.configure(text_color=T.STEP_DONE)
                if i < len(getattr(self, "step_dots", [])):
                    self.step_dots[i].configure(fg_color=T.STEP_DONE)
            else:
                lbl.configure(text_color=T.STEP_IDLE)
                if i < len(getattr(self, "step_dots", [])):
                    self.step_dots[i].configure(fg_color=T.STEP_IDLE)

        self.back_btn.configure(state="normal" if self.wizard_step > 0 else "disabled")
        if self.wizard_step >= 2:
            self.next_btn.configure(state="disabled", text="Pronto")
            self._refresh_buildings_panel()
            self._refresh_gather_panel()
            self._refresh_train_panel()
        else:
            self.next_btn.configure(state="normal", text="Próximo →")

    def _wizard_back(self) -> None:
        if self.wizard_step > 0:
            self._show_wizard_step(self.wizard_step - 1)

    def _wizard_next(self) -> None:
        if self.wizard_step == 0:
            try:
                self.manager._save_desired()
            except Exception:
                pass
            probes = list(getattr(self.manager, "probes", []) or [])
            if not probes:
                self.append_log("manager", "Nenhuma instância detectada — atualize antes.")
                return
            self._show_wizard_step(1)
            self.game_check.set_probes_and_scan(probes)
            return
        if self.wizard_step == 1:
            self.refresh_instances()
            self._show_wizard_step(2)
            return

    def _on_manager_changed(self) -> None:
        self.refresh_instances()

    def _build_bot_tab(self, parent) -> None:
        """Etapa Bot: Treino em destaque, painel limpo."""
        shared = ctk.CTkFrame(
            parent, fg_color=T.SURFACE_2, corner_radius=12, border_width=1, border_color=T.BORDER
        )
        shared.pack(fill="x", padx=10, pady=(10, 6))

        top = ctk.CTkFrame(shared, fg_color="transparent")
        top.pack(fill="x", padx=14, pady=(12, 4))
        ctk.CTkLabel(
            top,
            text="Controle do bot",
            font=ctk.CTkFont(family=T.FONT_UI, size=17, weight="bold"),
            text_color=T.GOLD,
        ).pack(side="left")
        self.stop_btn = ctk.CTkButton(
            top,
            text="Parar",
            width=110,
            height=36,
            command=self.stop_bot,
            fg_color=T.RED_DARK,
            hover_color=T.RED,
            state="disabled",
            corner_radius=10,
        )
        self.stop_btn.pack(side="right", padx=(8, 0))
        self.start_btn = ctk.CTkButton(
            top,
            text="▶  Iniciar",
            width=140,
            height=36,
            command=self.start_bot,
            fg_color=T.GREEN,
            hover_color=T.GREEN_DARK,
            font=ctk.CTkFont(family=T.FONT_UI, weight="bold"),
            corner_radius=10,
        )
        self.start_btn.pack(side="right")

        ctk.CTkLabel(
            shared,
            text="1) Selecione a farm  ·  2) Marque o treino  ·  3) Ative o módulo  ·  4) Iniciar",
            text_color=T.MUTED,
            font=ctk.CTkFont(family=T.FONT_UI, size=12),
            anchor="w",
        ).pack(fill="x", padx=14, pady=(0, 6))

        modules = ctk.CTkFrame(shared, fg_color="transparent")
        modules.pack(fill="x", padx=14, pady=(0, 4))
        ctk.CTkLabel(
            modules,
            text="Módulos:",
            font=ctk.CTkFont(family=T.FONT_UI, weight="bold"),
            text_color=T.TEXT,
        ).pack(side="left", padx=(0, 12))
        tasks_cfg = self.config_data.get("tasks") or {}
        self.module_train = ctk.BooleanVar(value=bool(tasks_cfg.get("train", True)))
        self.module_upgrade = ctk.BooleanVar(value=bool(tasks_cfg.get("upgrade", False)))
        self.module_gather = ctk.BooleanVar(value=bool(tasks_cfg.get("gather", False)))
        for text_label, var in (
            ("Treino", self.module_train),
            ("Construções", self.module_upgrade),
            ("Coletas", self.module_gather),
        ):
            ctk.CTkCheckBox(
                modules,
                text=text_label,
                variable=var,
                command=self._on_modules_changed,
                width=120,
                fg_color=T.GREEN,
                hover_color=T.GREEN_DARK,
                border_color=T.BORDER,
                text_color=T.TEXT,
            ).pack(side="left", padx=(0, 10))

        actions_bar = ctk.CTkFrame(shared, fg_color="transparent")
        actions_bar.pack(fill="x", padx=14, pady=(4, 12))
        ctk.CTkButton(
            actions_bar,
            text="Marcar treino",
            width=150,
            height=36,
            command=self.calibrate_train_fields,
            fg_color=T.GREEN_DARK,
            hover_color=T.GREEN,
            font=ctk.CTkFont(family=T.FONT_UI, weight="bold"),
            corner_radius=10,
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            actions_bar,
            text="Abrir marcação",
            width=140,
            height=36,
            command=self.calibrate_selected,
            fg_color=T.SURFACE_3,
            hover_color=T.BORDER,
            corner_radius=10,
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            actions_bar,
            text="Filas de coleta",
            width=140,
            height=36,
            command=self._open_gather_window,
            fg_color=T.SURFACE_3,
            hover_color=T.BORDER,
            corner_radius=10,
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            actions_bar,
            text="Limpar marcas",
            width=120,
            height=36,
            command=self._clear_all_marks,
            fg_color=T.SURFACE_3,
            hover_color=T.RED_DARK,
            corner_radius=10,
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            actions_bar,
            text="Capturar template",
            width=150,
            height=36,
            command=self.open_template_capture,
            fg_color=T.SURFACE_3,
            hover_color=T.BORDER,
            corner_radius=10,
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            actions_bar,
            text="Testar ADB",
            width=110,
            height=36,
            command=self.test_selected,
            fg_color=T.SURFACE_3,
            hover_color=T.BORDER,
            corner_radius=10,
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            actions_bar,
            text="Ajustar 1280×720",
            width=140,
            height=36,
            command=self.fix_display_size,
            fg_color=T.SURFACE_3,
            hover_color=T.BORDER,
            corner_radius=10,
        ).pack(side="left")

        body = ctk.CTkFrame(parent, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        body.grid_columnconfigure(0, weight=1)
        body.grid_columnconfigure(1, weight=3)
        body.grid_rowconfigure(0, weight=1)

        self.instance_frame = ctk.CTkScrollableFrame(
            body,
            label_text="Farm",
            fg_color=T.SURFACE_2,
            corner_radius=12,
            border_width=1,
            border_color=T.BORDER,
            label_fg_color=T.SURFACE_3,
            label_text_color=T.GOLD,
        )
        self.instance_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 6), pady=0)

        right = ctk.CTkFrame(body, fg_color="transparent")
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 0), pady=0)

        self.bot_tabs = ctk.CTkTabview(
            right,
            fg_color=T.SURFACE_2,
            segmented_button_fg_color=T.SURFACE_3,
            segmented_button_selected_color=T.GREEN_DARK,
            segmented_button_selected_hover_color=T.GREEN,
            segmented_button_unselected_color=T.SURFACE_3,
            segmented_button_unselected_hover_color=T.BORDER,
            text_color=T.TEXT,
            corner_radius=12,
            border_width=1,
            border_color=T.BORDER,
        )
        self.bot_tabs.pack(fill="both", expand=True)
        tab_train = self.bot_tabs.add("Treino")
        tab_buildings = self.bot_tabs.add("Construções")
        tab_collect = self.bot_tabs.add("Coletas")
        tab_peace = self.bot_tabs.add("Paz")
        self.bot_tabs.set("Treino")

        self._build_train_module(tab_train)
        self._build_buildings_module(tab_buildings)
        self._build_gather_module(tab_collect)
        self._build_placeholder_module(
            tab_peace,
            "Manutenção da paz",
            "Bárbaros e manutenção da paz — em breve.",
        )

    def _build_train_module(self, parent) -> None:
        from src.engine.modules import module_use_zoom

        zoom_on = module_use_zoom(self.config_data, "train")
        wrap = ctk.CTkFrame(parent, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=14, pady=14)
        ctk.CTkLabel(
            wrap,
            text="Treino de tropas",
            font=ctk.CTkFont(family=T.FONT_UI, size=16, weight="bold"),
            text_color=T.GOLD,
        ).pack(anchor="w")
        ctk.CTkLabel(
            wrap,
            text=(
                f"Zoom: {'ligado' if zoom_on else 'desligado'} · "
                "Marque os 4 campos na mesma vista que o bot usa. "
                "Marque também um lugar VAZIO (grama) para desmarcar sem acertar a taberna."
            ),
            text_color=T.MUTED,
            wraplength=520,
            justify="left",
            anchor="w",
        ).pack(anchor="w", pady=(4, 12))
        ctk.CTkButton(
            wrap,
            text="Marcar campos de treino",
            width=220,
            height=40,
            command=self.calibrate_train_fields,
            fg_color=T.GREEN,
            hover_color=T.GREEN_DARK,
            font=ctk.CTkFont(family=T.FONT_UI, weight="bold"),
            corner_radius=10,
        ).pack(anchor="w")
        ctk.CTkButton(
            wrap,
            text="Marcar lugar vazio",
            width=220,
            height=40,
            command=self.calibrate_empty_click,
            fg_color=T.GREEN_DARK,
            hover_color=T.GREEN,
            font=ctk.CTkFont(family=T.FONT_UI, weight="bold"),
            corner_radius=10,
        ).pack(anchor="w", pady=(10, 0))
        self.train_status_label = ctk.CTkLabel(
            wrap,
            text="Nenhum campo marcado ainda.",
            text_color=T.DIM,
            anchor="w",
        )
        self.train_status_label.pack(anchor="w", pady=(14, 0))
        self.train_button_status = ctk.CTkLabel(
            wrap,
            text="Lugar vazio: não marcado.",
            text_color=T.DIM,
            anchor="w",
        )
        self.train_button_status.pack(anchor="w", pady=(6, 0))

    def _build_placeholder_module(self, parent, title: str, message: str) -> None:
        wrap = ctk.CTkFrame(parent)
        wrap.pack(fill="both", expand=True, padx=12, pady=12)
        ctk.CTkLabel(
            wrap,
            text=title,
            font=ctk.CTkFont(size=15, weight="bold"),
        ).pack(anchor="w", pady=(8, 4))
        ctk.CTkLabel(
            wrap,
            text=message,
            text_color="#9aa4b2",
            anchor="w",
            wraplength=520,
        ).pack(anchor="w")

    def _build_gather_module(self, parent) -> None:
        """Aba Coletas: status; configuração pela barra acima (Abrir filas de coleta)."""
        wrap = ctk.CTkFrame(parent, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=12, pady=10)
        ctk.CTkLabel(
            wrap,
            text="Coletas no mapa",
            font=ctk.CTkFont(size=15, weight="bold"),
        ).pack(anchor="w", pady=(4, 4))
        ctk.CTkLabel(
            wrap,
            text=(
                "Use o botão Abrir filas de coleta acima para configurar até 5 filas.\n"
                "Fluxo: cidade → mapa → lupa → recurso → nível → BUSCAR. "
                "Sem nível, tenta 1 abaixo; sem tropas/marcha, cancela o resto."
            ),
            text_color="#9aa4b2",
            anchor="w",
            justify="left",
            wraplength=560,
        ).pack(anchor="w", pady=(0, 8))
        self.gather_status = ctk.CTkLabel(wrap, text="", text_color="#cfd8dc", anchor="w")
        self.gather_status.pack(fill="x")
        self.gather_rows = []  # type: ignore[attr-defined]
        try:
            self._refresh_gather_panel()
        except Exception:
            pass

    def _open_gather_window(self) -> None:
        inst = self.selected_instance()
        if not inst:
            self.append_log("app", "Selecione uma conta antes de configurar a coleta.")
            return
        GatherQueuesWindow(self, inst, self.config_data, self.append_log)

    def _gather_queues_from_ui(self) -> list[dict[str, Any]]:
        """Mantido por compatibilidade — filas vêm do config / janela."""
        from src.vision.gather_ui import normalize_gather_queues

        inst = self.selected_instance()
        if not inst:
            return normalize_gather_queues(self.config_data.get("gather_queues"))
        bucket = (self.config_data.get("instances") or {}).get(inst.name) or {}
        ensure_characters(bucket)
        char = active_character(bucket)
        return normalize_gather_queues(
            char.get("gather_queues") or bucket.get("gather_queues") or self.config_data.get("gather_queues")
        )

    def _apply_gather_queues_to_ui(self, queues: list[dict[str, Any]]) -> None:
        # Controles ficam na janela; aqui só atualiza o status da aba
        from src.vision.gather_ui import normalize_gather_queues

        queues = normalize_gather_queues(queues)
        active = sum(1 for q in queues if q.get("enabled"))
        if hasattr(self, "gather_status"):
            inst = self.selected_instance()
            name = inst.name if inst else "—"
            parts = []
            for i, q in enumerate(queues, start=1):
                if not q.get("enabled"):
                    continue
                from src.vision.gather_ui import GATHER_RESOURCE_LABELS

                parts.append(
                    f"{i}:{GATHER_RESOURCE_LABELS.get(str(q.get('resource')), '?')}≤{q.get('level', 1)}"
                )
            detail = ", ".join(parts) if parts else "nenhuma ativa"
            self.gather_status.configure(
                text=f"Conta {name} — {active}/5 ativas ({detail})"
            )

    def _save_gather_queues(self) -> None:
        # Salvo pela janela GatherQueuesWindow
        self._refresh_gather_panel()

    def _refresh_gather_panel(self) -> None:
        from src.vision.gather_ui import normalize_gather_queues

        inst = self.selected_instance()
        queues: list = []
        if inst:
            bucket = (self.config_data.get("instances") or {}).get(inst.name) or {}
            ensure_characters(bucket)
            char = active_character(bucket)
            queues = char.get("gather_queues") or bucket.get("gather_queues") or []
        if not queues:
            queues = self.config_data.get("gather_queues") or []
        self._apply_gather_queues_to_ui(normalize_gather_queues(queues))

    def _build_buildings_module(self, parent) -> None:
        """Aba Construções: status/CH/slots; ações principais ficam na barra acima das abas."""
        head = ctk.CTkFrame(parent, fg_color="transparent")
        head.pack(side="top", fill="x", padx=8, pady=(8, 4))
        ctk.CTkLabel(
            head,
            text="Marcar construções da cidade",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).pack(anchor="w", padx=4, pady=(2, 2))
        self.buildings_status = ctk.CTkLabel(
            head, text="", text_color="#cfd8dc", anchor="w"
        )
        self.buildings_status.pack(fill="x", padx=4, pady=(0, 4))

        ch_row = ctk.CTkFrame(head, fg_color="transparent")
        ch_row.pack(fill="x", padx=4, pady=(0, 4))
        ctk.CTkLabel(ch_row, text="Nível da Prefeitura").pack(side="left")
        self.ch_var = ctk.StringVar(value="1")
        self.ch_entry = ctk.CTkEntry(ch_row, textvariable=self.ch_var, width=50)
        self.ch_entry.pack(side="left", padx=8)
        ctk.CTkButton(
            ch_row,
            text="Salvar CH",
            width=90,
            command=self._save_city_hall_level,
            fg_color="#455a64",
        ).pack(side="left")
        ctk.CTkLabel(
            head,
            text="Marcar construções — módulo usa zoom (marque com zoom ligado).",
            text_color="#9aa4b2",
            anchor="w",
        ).pack(fill="x", padx=4, pady=(0, 4))

        slots = ctk.CTkScrollableFrame(parent, label_text="Slots das construções")
        slots.pack(side="top", fill="both", expand=True, padx=8, pady=(0, 8))
        self.slot_labels.clear()
        for name in BUILDINGS:
            line = ctk.CTkFrame(slots, fg_color="transparent")
            line.pack(fill="x", padx=6, pady=3)
            lbl = ctk.CTkLabel(
                line,
                text=f"○  {building_label(name)}",
                anchor="w",
                text_color="#9aa4b2",
            )
            lbl.pack(side="left", fill="x", expand=True)
            self.slot_labels[name] = lbl

    def _building_points(self, inst: BlueStacksInstance | None = None) -> dict:
        inst = inst or self.selected_instance()
        if not inst:
            return {}
        bucket = (self.config_data.get("instances") or {}).get(inst.name) or {}
        ensure_characters(bucket)
        char = active_character(bucket)
        return dict(char.get("building_points") or bucket.get("building_points") or {})

    def _refresh_train_panel(self) -> None:
        lbl = getattr(self, "train_status_label", None)
        btn_lbl = getattr(self, "train_button_status", None)
        inst = self.selected_instance()
        if lbl is not None:
            if not inst:
                lbl.configure(text="Selecione uma farm à esquerda.", text_color=T.DIM)
            else:
                points = self._building_points(inst)
                marked = [
                    TRAIN_BUILDING_LABELS.get(n, n)
                    for n in TRAIN_BUILDINGS
                    if _point_ok(points.get(n))
                ]
                if not marked:
                    lbl.configure(
                        text="Nenhum campo marcado ainda — use Marcar campos de treino.",
                        text_color=T.AMBER,
                    )
                else:
                    lbl.configure(
                        text=f"Marcados ({len(marked)}): {', '.join(marked)}",
                        text_color=T.GREEN,
                    )
        if btn_lbl is not None:
            if not inst:
                btn_lbl.configure(text="Lugar vazio: —", text_color=T.DIM)
            else:
                bucket = (self.config_data.get("instances") or {}).get(inst.name) or {}
                ui = bucket.get("ui_points") or {}
                if _point_ok(ui.get("empty_click")):
                    pt = ui["empty_click"]
                    btn_lbl.configure(
                        text=f"Lugar vazio marcado em ({float(pt[0]):.3f}, {float(pt[1]):.3f})",
                        text_color=T.GREEN,
                    )
                else:
                    btn_lbl.configure(
                        text="Lugar vazio: não marcado — clique numa grama sem prédio.",
                        text_color=T.AMBER,
                    )

    def _refresh_buildings_panel(self) -> None:
        if not hasattr(self, "buildings_status"):
            return
        points = self._building_points()
        ok = 0
        for name in BUILDINGS:
            done = _point_ok(points.get(name))
            if done:
                ok += 1
            lbl = self.slot_labels.get(name)
            if not lbl:
                continue
            if done:
                pt = points[name]
                lbl.configure(
                    text=f"✓  {building_label(name)}  ({float(pt[0]):.3f}, {float(pt[1]):.3f})",
                    text_color="#81c784",
                )
            else:
                lbl.configure(
                    text=f"○  {building_label(name)}  — vazio",
                    text_color="#9aa4b2",
                )
        total = len(BUILDINGS)
        inst = self.selected_instance()
        name = inst.display_name if inst else "—"
        self.buildings_status.configure(
            text=f"Conta: {name}  ·  {ok}/{total} marcados"
            + ("  ·  completo" if ok == total else "")
        )

    def _clear_all_marks(self) -> None:
        inst = self.selected_instance()
        if not inst:
            self.append_log("app", "Selecione uma conta antes.")
            return
        bucket = self.config_data.setdefault("instances", {}).setdefault(inst.name, {})
        ensure_characters(bucket)
        char = active_character(bucket)
        char["building_points"] = {}
        bucket["building_points"] = {}
        save_config(self.config_data)
        self._refresh_buildings_panel()
        self.append_log(inst.name, "Marcações de construções limpas.")

    def selected_instance(self) -> BlueStacksInstance | None:
        name = self.selected_name.get()
        for inst in self.instances:
            if inst.name == name:
                return inst
        return self.instances[0] if self.instances else None

    def refresh_instances(self) -> None:
        if not hasattr(self, "instance_frame"):
            return
        for child in self.instance_frame.winfo_children():
            child.destroy()
        self.instance_enabled.clear()
        self.instances = parse_emulator_instances(self.config_data)
        stored = self.config_data.setdefault("instances", {})
        if not self.instances:
            ctk.CTkLabel(self.instance_frame, text="Nenhuma instância LDPlayer encontrada").pack(
                anchor="w", padx=8
            )
            return
        ctk.CTkLabel(
            self.instance_frame,
            text="Selecione a farm (ex.: Farm_1) para marcar treino.",
            text_color=T.MUTED,
            wraplength=280,
        ).pack(anchor="w", padx=8, pady=(4, 8))
        if not self.selected_name.get() or not any(
            i.name == self.selected_name.get() for i in self.instances
        ):
            self.selected_name.set(self.instances[0].name)
        warnings = []
        for inst in self.instances:
            stored.setdefault(
                inst.name,
                {
                    "enabled": True,
                    "label": inst.display_name,
                    "city_hall": 1,
                    "building_points": {},
                    "switch_characters": False,
                    "loops_per_character": 8,
                    "switch_wait_s": 25,
                    "characters": [],
                },
            )
            ensure_characters(stored[inst.name])
            var = ctk.BooleanVar(value=bool(stored[inst.name].get("enabled", True)))
            self.instance_enabled[inst.name] = var
            row = ctk.CTkFrame(self.instance_frame, fg_color="transparent")
            row.pack(fill="x", padx=4, pady=4)
            ctk.CTkRadioButton(
                row,
                text=f"{stored[inst.name].get('label', inst.display_name)}",
                variable=self.selected_name,
                value=inst.name,
                command=self._on_select_instance,
            ).pack(side="left", padx=(0, 8))
            ctk.CTkLabel(
                self.instance_frame,
                text=f"  {inst.serial} | {inst.resolution_label}",
                text_color="#9aa4b2",
            ).pack(anchor="w", padx=26)
            if not inst.is_landscape:
                warnings.append(inst.display_name)
        rec_w = self.config_data.get("recommended_width", 1280)
        rec_h = self.config_data.get("recommended_height", 720)
        if warnings:
            self.warn_label.configure(
                text=f"Retrato detectado em: {', '.join(warnings)}. Use {rec_w}x{rec_h} paisagem, DPI 240."
            )
        else:
            self.warn_label.configure(
                text=f"Resolução OK ({rec_w}x{rec_h}). Selecione a conta no Bot."
            )
        self._sync_config()
        self._refresh_buildings_panel()
        self._on_select_instance()

    def _on_select_instance(self) -> None:
        inst = self.selected_instance()
        if not inst:
            return
        bucket = (self.config_data.get("instances") or {}).get(inst.name) or {}
        ensure_characters(bucket)
        char = active_character(bucket)
        if hasattr(self, "ch_var"):
            self.ch_var.set(str(int(char.get("city_hall", bucket.get("city_hall", 1)))))
        self.append_log("app", f"Conta selecionada: {inst.name}")
        self._refresh_buildings_panel()
        self._refresh_gather_panel()
        self._refresh_train_panel()

    def _save_city_hall_level(self) -> None:
        inst = self.selected_instance()
        if not inst:
            self.append_log("app", "Selecione uma conta.")
            return
        try:
            ch = max(1, min(25, int(self.ch_var.get())))
        except ValueError:
            self.append_log("app", "Nível da Prefeitura inválido.")
            return
        self.ch_var.set(str(ch))
        bucket = self.config_data.setdefault("instances", {}).setdefault(inst.name, {})
        ensure_characters(bucket)
        char = active_character(bucket)
        char["city_hall"] = ch
        bucket["city_hall"] = ch
        save_config(self.config_data)
        self.append_log(inst.name, f"Prefeitura salva: nível {ch}")

    def _on_modules_changed(self) -> None:
        self._persist_module_flags()
        save_config(self.config_data)
        parts = []
        if hasattr(self, "module_upgrade") and self.module_upgrade.get():
            parts.append("construções")
        if hasattr(self, "module_gather") and self.module_gather.get():
            parts.append("coletas")
        if hasattr(self, "module_train") and self.module_train.get():
            parts.append("treino")
        self.append_log(
            "app",
            "Módulos: " + (", ".join(parts) if parts else "nenhum ativo") + ".",
        )

    def _persist_module_flags(self) -> None:
        from src.engine.modules import sync_modules_from_tasks

        tasks = self.config_data.setdefault("tasks", {})
        if hasattr(self, "module_upgrade"):
            tasks["upgrade"] = bool(self.module_upgrade.get())
        if hasattr(self, "module_gather"):
            tasks["gather"] = bool(self.module_gather.get())
        if hasattr(self, "module_train"):
            tasks["train"] = bool(self.module_train.get())
        sync_modules_from_tasks(self.config_data)

    def _sync_config(self) -> None:
        for inst in self.instances:
            bucket = self.config_data.setdefault("instances", {}).setdefault(inst.name, {})
            if inst.name in self.instance_enabled:
                bucket["enabled"] = bool(self.instance_enabled[inst.name].get())
            bucket["label"] = bucket.get("label") or inst.display_name
        selected = self.selected_instance()
        if selected and hasattr(self, "ch_var"):
            try:
                ch = max(1, min(25, int(self.ch_var.get())))
            except ValueError:
                ch = 1
            bucket = self.config_data["instances"].setdefault(selected.name, {})
            ensure_characters(bucket)
            char = active_character(bucket)
            char["city_hall"] = ch
            bucket["city_hall"] = ch
        if selected and hasattr(self, "gather_rows"):
            # Filas são editadas na janela; só espelha o que já está no config
            pass
        self._persist_module_flags()
        save_config(self.config_data)

    def _log_tag(self, message: str) -> str:
        low = message.lower()
        if any(k in low for k in ("falha", "erro", "error", "blocked", "bloqueado")):
            return "err"
        if any(k in low for k in ("aviso", "warn", "ainda", "aguardando", "offline", "sem ")):
            return "warn"
        if any(
            k in low
            for k in ("ok", "iniciado", "salvo", "coletado", "pronto", "online", "conectado", "ciclo conclu")
        ):
            return "ok"
        if any(k in low for k in ("->", "tap", "tecla", " status=", "abrindo", "conectando", "treino")):
            return "info"
        if any(k in low for k in ("bot iniciado", "parando", "interface pronta", "tarefas:")):
            return "gold"
        return "dim"

    def append_log(self, instance: str, message: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        line = f"[{stamp}] [{instance}] {message}\n"
        tag = self._log_tag(message)
        try:
            from src.paths import ensure_runtime_dirs

            ensure_runtime_dirs()
            from src.paths import LOGS

            log_path = LOGS / "console.log"
            with log_path.open("a", encoding="utf-8") as fh:
                fh.write(line)
        except Exception:
            pass

        def _write() -> None:
            box = getattr(self, "log_box", None)
            if box is None:
                return
            try:
                tb = box._textbox  # noqa: SLF001
                start_idx = tb.index("end-1c")
                tb.insert("end", line)
                end_idx = tb.index("end-1c")
                tb.tag_add(tag, start_idx, end_idx)
                tb.see("end")
            except Exception:
                box.insert("end", line)
                box.see("end")
            self._log_line_count = getattr(self, "_log_line_count", 0) + 1
            lbl = getattr(self, "log_count_label", None)
            if lbl is not None:
                lbl.configure(text=f"{self._log_line_count} linhas")

        self.after(0, _write)

    def _device_for(self, inst: BlueStacksInstance) -> AdbDevice:
        from src.adb.ldplayer import adb_path_from_config

        return AdbDevice(
            adb_path_from_config(self.config_data),
            instance_serial(inst, self.config_data),
            input_backend=str(self.config_data.get("input_backend", "win32")),
            window_title=inst.display_name,
        )

    def test_selected(self) -> None:
        inst = self.selected_instance()
        if not inst:
            self.append_log("app", "Nenhuma conta selecionada.")
            return
        device = self._device_for(inst)
        try:
            info = device.connect()
            online = device.is_online()
            self.append_log(inst.name, f"connect={info!r} online={online}")
            if online:
                shot = device.screenshot()
                h, w = shot.shape[:2]
                self.append_log(inst.name, f"Screenshot OK: {w}x{h}")
        except AdbError as exc:
            self.append_log(inst.name, f"ADB: {exc}")

    def open_template_capture(self) -> None:
        """Abre a janela para recortar e salvar templates PNG (treino, coleta, etc.)."""
        from src.gui.templates import TemplateCaptureWindow

        inst = self.selected_instance()
        if not inst:
            self.append_log("app", "Selecione uma farm na lista.")
            return
        lang = str(self.config_data.get("game_language", "pt") or "pt")
        win = TemplateCaptureWindow(
            self,
            inst,
            lang,
            self._device_for,
            self.append_log,
        )
        win.lift()
        win.focus_force()

    def fix_display_size(self) -> None:
        """Força Android + janela LDPlayer em 1280×720 (1:1 com ADB)."""
        inst = self.selected_instance()
        if not inst:
            self.append_log("app", "Selecione uma farm antes.")
            return

        def work() -> None:
            try:
                from src.adb.ldplayer import ensure_display_matches_adb

                rec_w = int(self.config_data.get("recommended_width", 1280))
                rec_h = int(self.config_data.get("recommended_height", 720))
                rec_dpi = int(self.config_data.get("recommended_dpi", 240))
                self.append_log(inst.name, "Ajustando LDPlayer para 1280x720 (1:1 ADB)...")
                ensure_display_matches_adb(
                    inst,
                    self.config_data,
                    width=rec_w,
                    height=rec_h,
                    dpi=rec_dpi,
                    apply_android_resolution=True,
                    reboot_if_needed=not inst.resolution_ok(rec_w, rec_h, rec_dpi),
                    log=lambda m: self.append_log(inst.name, m),
                )
                self.append_log(
                    inst.name,
                    "Display alinhado. Se reiniciou, espere o RoK abrir e remarque o treino se precisar.",
                )
            except Exception as exc:
                self.append_log(inst.name, f"Ajuste de display falhou: {exc}")

        threading.Thread(target=work, daemon=True).start()

    def _capture_city_zoomed(self, inst: BlueStacksInstance, *, zoom: bool = True):
        """Entra na cidade e captura tela. Com zoom=True aplica o zoom do bot (construções)."""
        from src.adb.win_input import focus_window
        from src.tasks.base import TaskContext
        from src.vision.matcher import TemplateMatcher

        self.config_data = load_config()
        enabled, steps, wheel_delta = city_zoom_params(self.config_data)
        if zoom and not enabled:
            self.config_data["city_zoom_out"] = True
            save_config(self.config_data)
            _, steps, wheel_delta = city_zoom_params(self.config_data)

        device = self._device_for(inst)
        device.connect()
        instance_cfg = (self.config_data.get("instances") or {}).get(inst.name) or {}
        matcher = TemplateMatcher(
            self.config_data.get("game_language", "pt"),
            float(self.config_data.get("match_threshold", 0.82)),
        )

        def _log(msg: str) -> None:
            self.append_log(inst.name, msg)

        ctx = TaskContext(
            device=device,
            matcher=matcher,
            config=self.config_data,
            instance_cfg=instance_cfg,
            log=_log,
        )
        ctx.city_view_ready = False  # type: ignore[attr-defined]

        if zoom:
            self.append_log(
                inst.name,
                f"Aplicando zoom do bot (Ctrl+wheel x{steps}, delta={wheel_delta})...",
            )
        else:
            self.append_log(inst.name, "Captura da cidade sem zoom (treino)...")
        try:
            focus_window(inst.name)
        except Exception as exc:
            self.append_log(inst.name, f"Aviso foco: {exc}")

        ok = ctx.prepare_city_view_for_marking(zoom=zoom)
        if not ok:
            raise AdbError(
                "Não consegui deixar a cidade limpa"
                + (" com o zoom do bot." if zoom else " para marcar.")
            )
        shot = ctx.shot(refresh=True)
        h, w = shot.shape[:2]
        bucket = self.config_data.setdefault("instances", {}).setdefault(inst.name, {})
        bucket["calibration_zoom"] = {
            "steps": steps if zoom else 0,
            "wheel_delta": wheel_delta if zoom else 0,
            "resolution": [w, h],
            "same_as_bot": zoom,
            "no_zoom": not zoom,
        }
        save_config(self.config_data)
        self.append_log(
            inst.name,
            f"{'Zoom do bot OK' if zoom else 'Captura sem zoom OK'} — {w}x{h}.",
        )
        return shot

    def _open_calibrate_window(
        self,
        inst: BlueStacksInstance,
        array,
        *,
        buildings: list[str] | None = None,
        title_suffix: str = "construções",
    ) -> None:
        try:
            self.deiconify()
            self.lift()
        except Exception:
            pass
        win = CalibrateWindow(
            self,
            inst,
            array,
            self.config_data,
            self.append_log,
            buildings=buildings,
            title_suffix=title_suffix,
        )
        win.lift()
        win.focus_force()
        try:
            win.attributes("-topmost", True)
            win.after(400, lambda: win.attributes("-topmost", False))
        except Exception:
            pass

    def calibrate_selected(self) -> None:
        from src.engine.modules import module_use_zoom

        zoom = module_use_zoom(self.config_data, "upgrade")
        self._calibrate_with_list(BUILDINGS, "construções", zoom=zoom)

    def calibrate_train_fields(self) -> None:
        """Marca campos de treino — zoom conforme módulo train."""
        from src.engine.modules import module_use_zoom

        zoom = module_use_zoom(self.config_data, "train")
        self._calibrate_with_list(list(TRAIN_BUILDINGS), "treino", zoom=zoom)

    def calibrate_empty_click(self) -> None:
        """Marca um lugar vazio na cidade (sem zoom) para desmarcar prédios."""
        inst = self.selected_instance()
        if not inst:
            self.append_log("app", "Selecione uma farm na lista.")
            return
        self._sync_config()
        self.append_log(
            inst.name,
            "Cidade sem zoom: clique numa grama VAZIA (longe de taberna/prédios). Capturando em 1s...",
        )
        try:
            self.withdraw()
        except Exception:
            pass

        def work() -> None:
            import time

            time.sleep(1.0)
            try:
                from src.adb.ldplayer import ensure_display_matches_adb

                ensure_display_matches_adb(
                    inst,
                    self.config_data,
                    reboot_if_needed=False,
                    log=lambda m: self.append_log(inst.name, m),
                )
                array = self._capture_city_zoomed(inst, zoom=False)
            except Exception as exc:
                def _fail() -> None:
                    try:
                        self.deiconify()
                    except Exception:
                        pass
                    self.append_log(inst.name, f"Marcar lugar vazio falhou: {exc}")

                self.after(0, _fail)
                return
            self.after(0, lambda: self._open_mark_empty_click_window(inst, array))

        threading.Thread(target=work, daemon=True).start()

    def _open_mark_empty_click_window(self, inst: BlueStacksInstance, array) -> None:
        try:
            self.deiconify()
            self.lift()
        except Exception:
            pass
        win = MarkEmptyClickWindow(self, inst, array, self.config_data, self.append_log)
        win.lift()
        win.focus_force()

    def _calibrate_with_list(
        self, buildings: list[str], title_suffix: str, *, zoom: bool = True
    ) -> None:
        inst = self.selected_instance()
        if not inst:
            self.append_log("app", "Selecione uma conta na lista.")
            return
        self._sync_config()
        if zoom:
            _, steps, delta = city_zoom_params(self.config_data)
            self.append_log(
                inst.name,
                f"Abrindo marcação de {title_suffix} (zoom x{steps}, delta={delta}). Não mexa no mouse...",
            )
        else:
            self.append_log(
                inst.name,
                f"Abrindo marcação de {title_suffix} (sem zoom). Não mexa no mouse...",
            )
        try:
            self.withdraw()
        except Exception:
            pass

        def work() -> None:
            try:
                array = self._capture_city_zoomed(inst, zoom=zoom)
            except Exception as exc:
                def _fail() -> None:
                    try:
                        self.deiconify()
                    except Exception:
                        pass
                    self.append_log(inst.name, f"Marcar falhou: {exc}")

                self.after(0, _fail)
                return
            self.after(
                0,
                lambda: self._open_calibrate_window(
                    inst, array, buildings=buildings, title_suffix=title_suffix
                ),
            )

        threading.Thread(target=work, daemon=True).start()

    def _set_status_pill(self, running: bool) -> None:
        pill = getattr(self, "status_pill", None)
        if pill is None:
            return
        if running:
            pill.configure(text="  rodando  ", fg_color=T.GREEN, text_color="#04110c")
        else:
            pill.configure(text="  parado  ", fg_color=T.DIM, text_color=T.BG)

    def _clear_log(self) -> None:
        box = getattr(self, "log_box", None)
        if box is not None:
            box.delete("1.0", "end")
        self._log_line_count = 0
        lbl = getattr(self, "log_count_label", None)
        if lbl is not None:
            lbl.configure(text="0 linhas")

    def start_bot(self) -> None:
        self._sync_config()
        selected = self.selected_instance()
        if not selected:
            self.append_log("app", "Selecione uma conta antes de iniciar.")
            return

        from src.vision.gather_ui import enabled_gather_queues

        want_upgrade = bool(getattr(self, "module_upgrade", None) and self.module_upgrade.get())
        want_gather = bool(getattr(self, "module_gather", None) and self.module_gather.get())
        want_train = bool(getattr(self, "module_train", None) and self.module_train.get())
        if not want_upgrade and not want_gather and not want_train:
            self.append_log("app", "Ative pelo menos um módulo (Construções, Coletas ou Treino).")
            return

        bucket = (self.config_data.get("instances") or {}).get(selected.name) or {}
        ensure_characters(bucket)
        char = active_character(bucket)
        queues = enabled_gather_queues(char) or enabled_gather_queues(bucket) or enabled_gather_queues(
            self.config_data
        )

        points = self._building_points(selected)
        marked = sum(1 for n in BUILDINGS if _point_ok(points.get(n)))
        train_marked = sum(1 for n in TRAIN_BUILDINGS if _point_ok(points.get(n)))
        run_upgrade = want_upgrade
        run_gather = want_gather and bool(queues)
        run_train = want_train and train_marked > 0

        if want_gather and not queues:
            self.append_log(
                selected.name,
                "Coletas marcadas, mas nenhuma fila ativa — configure em Abrir filas de coleta.",
            )
        if want_upgrade and marked == 0:
            self.append_log(
                selected.name,
                "Construções marcadas, mas nenhum prédio calibrado — use Abrir marcação.",
            )
        if want_train and train_marked == 0:
            self.append_log(
                selected.name,
                "Treino ativo, mas nenhum campo marcado — use Marcar treino (quartel/arqueiros/estábulo/cerco).",
            )
        if not run_upgrade and not run_gather and not run_train:
            self.append_log(
                selected.name,
                "Nada para executar — configure o módulo ativo (prédios, filas ou treino).",
            )
            return

        tasks = self.config_data.setdefault("tasks", {})
        for name in list(tasks.keys()):
            tasks[name] = False
        tasks["popups"] = True
        tasks["upgrade"] = run_upgrade
        tasks["gather"] = run_gather
        tasks["train"] = run_train
        if hasattr(self, "module_upgrade"):
            self.module_upgrade.set(want_upgrade)
        if hasattr(self, "module_gather"):
            self.module_gather.set(want_gather)
        if hasattr(self, "module_train"):
            self.module_train.set(want_train)

        for name, b in (self.config_data.get("instances") or {}).items():
            b["enabled"] = name == selected.name
        save_config(self.config_data)

        self.stop_event = threading.Event()
        self.workers = [
            InstanceWorker(selected, self.config_data, self.stop_event, self.append_log)
        ]
        for worker in self.workers:
            worker.start()
        self.start_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self._set_status_pill(True)
        parts = ["popups"]
        if run_upgrade:
            parts.append(f"construções({marked})")
        if run_gather:
            parts.append(f"coleta({len(queues)} filas)")
        if run_train:
            parts.append(f"treino({train_marked})")
        self.append_log(
            "app",
            f"Bot iniciado em {selected.display_name} — tarefas: {', '.join(parts)}.",
        )
        self.append_log("app", "Console ao vivo: cada clique, tecla e status aparecem aqui.")

    def stop_bot(self) -> None:
        self.stop_event.set()
        self.start_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")
        self._set_status_pill(False)
        self.append_log("app", "Parando bot...")

    def on_close(self) -> None:
        self.stop_event.set()
        self._sync_config()
        self.destroy()


class MarkEmptyClickWindow(ctk.CTkToplevel):
    """Marca um ponto vazio na cidade para desmarcar prédios sem acertar taberna."""

    def __init__(
        self,
        master: BotApp,
        instance: BlueStacksInstance,
        screenshot,
        config_data: dict[str, Any],
        log_fn,
    ) -> None:
        super().__init__(master)
        self.instance = instance
        self.config_data = config_data
        self.log_fn = log_fn
        self.title(f"Marcar lugar vazio — {instance.display_name}")
        self.geometry("1100x720")
        self.minsize(900, 600)
        self.transient(master)

        tip = ctk.CTkFrame(self)
        tip.pack(fill="x", padx=12, pady=(12, 6))
        ctk.CTkLabel(
            tip,
            text="Clique numa grama VAZIA (sem prédio, taberna, missões ou HUD).",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).pack(anchor="w", padx=10, pady=(10, 2))
        ctk.CTkLabel(
            tip,
            text="O bot usa este ponto para desmarcar o campo antes de ir ao próximo.",
            text_color="#9aa4b2",
        ).pack(anchor="w", padx=10, pady=(0, 10))
        self.status = ctk.CTkLabel(tip, text="", text_color="#f0c36a", anchor="w")
        self.status.pack(fill="x", padx=10, pady=(0, 8))

        from tkinter import Canvas

        wrap = ctk.CTkFrame(self)
        wrap.pack(fill="both", expand=True, padx=12, pady=6)
        self.canvas = Canvas(wrap, highlightthickness=0, bg="#111")
        self.canvas.pack(padx=4, pady=4)
        self.canvas.bind("<Button-1>", self._on_click)

        image = Image.fromarray(screenshot)
        self.origin_w, self.origin_h = image.size
        max_w, max_h = 980, 560
        self.scale = min(1.0, max_w / self.origin_w, max_h / self.origin_h)
        shown = image.resize((int(self.origin_w * self.scale), int(self.origin_h * self.scale)))
        self.tk_image = ImageTk.PhotoImage(shown)
        self.canvas.config(width=shown.width, height=shown.height)
        self.canvas.create_image(0, 0, anchor="nw", image=self.tk_image)
        self.marker = None

        bucket = config_data.setdefault("instances", {}).setdefault(instance.name, {})
        ui = bucket.get("ui_points") or {}
        pt = ui.get("empty_click")
        if _point_ok(pt):
            self._draw_marker(float(pt[0]), float(pt[1]))
            self.status.configure(
                text=f"Atual: ({float(pt[0]):.3f}, {float(pt[1]):.3f}) — clique para atualizar"
            )

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(50, self.lift)

    def _draw_marker(self, nx: float, ny: float) -> None:
        if self.marker is not None:
            self.canvas.delete(self.marker)
        x = nx * self.origin_w * self.scale
        y = ny * self.origin_h * self.scale
        r = 10
        self.marker = self.canvas.create_oval(
            x - r, y - r, x + r, y + r, outline="#00e676", width=3
        )

    def _on_click(self, event) -> None:
        if self.scale <= 0:
            return
        nx = max(0.0, min(1.0, event.x / (self.origin_w * self.scale)))
        ny = max(0.0, min(1.0, event.y / (self.origin_h * self.scale)))
        bucket = self.config_data.setdefault("instances", {}).setdefault(self.instance.name, {})
        ui = bucket.setdefault("ui_points", {})
        ui["empty_click"] = [round(nx, 4), round(ny, 4)]
        ensure_characters(bucket)
        char = active_character(bucket)
        char.setdefault("ui_points", {})["empty_click"] = ui["empty_click"]
        save_config(self.config_data)
        self._draw_marker(nx, ny)
        self.status.configure(text=f"Salvo lugar vazio em ({nx:.3f}, {ny:.3f})")
        self.log_fn(self.instance.name, f"Lugar vazio marcado em ({nx:.3f}, {ny:.3f})")

    def _on_close(self) -> None:
        master = self.master
        if isinstance(master, BotApp):
            master._refresh_train_panel()
        self.destroy()


class CalibrateWindow(ctk.CTkToplevel):
    """Marca o centro de cada construção — captura já com o zoom do bot."""

    def __init__(
        self,
        master: BotApp,
        instance: BlueStacksInstance,
        screenshot,
        config_data: dict[str, Any],
        log_fn,
        *,
        buildings: list[str] | None = None,
        title_suffix: str = "construções",
    ) -> None:
        super().__init__(master)
        self.instance = instance
        self.config_data = config_data
        self.log_fn = log_fn
        self.marker = None
        self.list_buttons: dict[str, ctk.CTkButton] = {}
        self.buildings = list(buildings) if buildings else list(BUILDINGS)
        self.title_suffix = title_suffix
        from src.engine.modules import module_use_zoom

        task_key = "train" if title_suffix == "treino" else "upgrade"
        self.no_zoom = not module_use_zoom(config_data, task_key)
        cal = ((config_data.get("instances") or {}).get(instance.name) or {}).get(
            "calibration_zoom"
        ) or {}
        if "no_zoom" in cal:
            self.no_zoom = bool(cal.get("no_zoom"))
        self.title(f"Marcar {title_suffix} — {instance.display_name} ({instance.name})")
        self.geometry("1180x780")
        self.minsize(980, 680)
        self.transient(master)

        top = ctk.CTkFrame(self)
        top.pack(fill="x", padx=10, pady=(10, 4))
        tip = (
            "Sem zoom — selecione o prédio e clique no centro na imagem."
            if self.no_zoom
            else "Zoom do bot já aplicado. Selecione o prédio à esquerda e clique no centro na imagem."
        )
        ctk.CTkLabel(
            top,
            text=tip,
            font=ctk.CTkFont(size=13, weight="bold"),
        ).pack(anchor="w", padx=8, pady=(8, 2))
        self.status = ctk.CTkLabel(top, text="", text_color="#f0c36a", anchor="w")
        self.status.pack(fill="x", padx=8, pady=(0, 8))

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=10, pady=4)

        side = ctk.CTkFrame(body, width=250)
        side.pack(side="left", fill="y", padx=(0, 8))
        side.pack_propagate(False)
        ctk.CTkLabel(side, text="Construções", font=ctk.CTkFont(weight="bold")).pack(
            anchor="w", padx=10, pady=(10, 4)
        )
        self.list_frame = ctk.CTkScrollableFrame(side, width=230)
        self.list_frame.pack(fill="both", expand=True, padx=6, pady=4)

        first_missing = self._first_missing() or self.buildings[0]
        self.building = ctk.StringVar(value=first_missing)
        for name in self.buildings:
            btn = ctk.CTkButton(
                self.list_frame,
                text=self._list_text(name),
                anchor="w",
                height=28,
                fg_color="transparent",
                text_color="#cfd8dc",
                hover_color="#37474f",
                command=lambda n=name: self._select_building(n),
            )
            btn.pack(fill="x", pady=1)
            self.list_buttons[name] = btn

        actions = ctk.CTkFrame(side, fg_color="transparent")
        actions.pack(fill="x", padx=6, pady=(6, 10))
        ctk.CTkButton(
            actions,
            text="Recapturar (sem zoom)" if self.no_zoom else "Reaplicar zoom do bot",
            command=self._reload,
            height=32,
        ).pack(fill="x", pady=2)
        ctk.CTkButton(
            actions,
            text="Apagar selecionado",
            command=self._clear_selected,
            height=32,
            fg_color="#5d4037",
        ).pack(fill="x", pady=2)

        canvas_wrap = ctk.CTkFrame(body)
        canvas_wrap.pack(side="left", fill="both", expand=True)
        from tkinter import Canvas

        self.canvas = Canvas(canvas_wrap, highlightthickness=0, bg="#111")
        self.canvas.pack(padx=4, pady=4)
        self.canvas.bind("<Button-1>", self._on_click)

        self._show_image(screenshot)
        self._refresh_list()
        self.after(50, self.lift)
        self.after(80, self.focus_force)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _on_close(self) -> None:
        master = self.master
        if isinstance(master, BotApp):
            master._refresh_buildings_panel()
        self.destroy()

    def _points(self) -> dict:
        bucket = self.config_data.setdefault("instances", {}).setdefault(self.instance.name, {})
        ensure_characters(bucket)
        char = active_character(bucket)
        return char.setdefault("building_points", {})

    def _first_missing(self) -> str | None:
        points = self._points()
        for name in self.buildings:
            if not _point_ok(points.get(name)):
                return name
        return None

    def _list_text(self, name: str) -> str:
        points = self._points()
        done = _point_ok(points.get(name))
        mark = "✓" if done else "○"
        return f"{mark}  {building_label(name)}"

    def _select_building(self, name: str) -> None:
        self.building.set(name)
        self._refresh_list()
        self._redraw_markers()
        self.status.configure(
            text=f"Selecionado: {building_label(name)} — clique no centro do prédio"
        )

    def _refresh_list(self) -> None:
        current = self.building.get()
        points = self._points()
        ok = sum(1 for n in self.buildings if _point_ok(points.get(n)))
        for name, btn in self.list_buttons.items():
            done = _point_ok(points.get(name))
            btn.configure(text=self._list_text(name))
            if name == current:
                btn.configure(fg_color="#1565c0", text_color="#ffffff")
            elif done:
                btn.configure(fg_color="#1b5e20", text_color="#c8e6c9")
            else:
                btn.configure(fg_color="transparent", text_color="#cfd8dc")
        zoom = (self.config_data.get("instances") or {}).get(self.instance.name, {}).get(
            "calibration_zoom"
        ) or {}
        res = zoom.get("resolution") or [
            getattr(self, "origin_w", 1280),
            getattr(self, "origin_h", 720),
        ]
        self.status.configure(
            text=(
                f"Zoom do bot x{zoom.get('steps', 1)} · {res[0]}x{res[1]} · "
                f"{ok}/{len(self.buildings)} · agora: {building_label(current)}"
            )
        )

    def _show_image(self, screenshot) -> None:
        image = Image.fromarray(screenshot)
        self.origin_w, self.origin_h = image.size
        max_w, max_h = 880, 640
        self.scale = min(1.0, max_w / self.origin_w, max_h / self.origin_h)
        shown = image.resize((int(self.origin_w * self.scale), int(self.origin_h * self.scale)))
        self.tk_image = ImageTk.PhotoImage(shown)
        self.canvas.delete("all")
        self.canvas.config(width=shown.size[0], height=shown.size[1])
        self.canvas.create_image(0, 0, anchor="nw", image=self.tk_image, tags=("bg",))
        self.marker = None
        self._redraw_markers()
        self._refresh_list()

    def _redraw_markers(self) -> None:
        self.canvas.delete("marker")
        self.marker = None
        points = self._points()
        current = self.building.get()
        for name, pt in points.items():
            if not _point_ok(pt):
                continue
            x = float(pt[0]) * self.origin_w * self.scale
            y = float(pt[1]) * self.origin_h * self.scale
            color = "#ff5252" if name == current else "#4caf50"
            self.canvas.create_oval(
                x - 8, y - 8, x + 8, y + 8, outline=color, width=2, tags=("marker", name)
            )
            self.canvas.create_text(
                x + 12,
                y,
                text=building_label(name),
                fill=color,
                anchor="w",
                tags=("marker", name),
            )

    def _reload(self) -> None:
        master = self.master
        if not isinstance(master, BotApp):
            self.status.configure(text="Não foi possível recarregar.")
            return
        self.status.configure(
            text="Recapturando sem zoom..." if self.no_zoom else "Reaplicando zoom do bot..."
        )
        try:
            self.attributes("-topmost", False)
            self.withdraw()
        except Exception:
            pass

        def work() -> None:
            try:
                array = master._capture_city_zoomed(self.instance, zoom=not self.no_zoom)
            except Exception as exc:
                self.after(0, lambda: self._reload_done(None, str(exc)))
                return
            self.after(0, lambda: self._reload_done(array, None))

        threading.Thread(target=work, daemon=True).start()

    def _reload_done(self, array, error: str | None) -> None:
        try:
            self.deiconify()
            self.lift()
        except Exception:
            pass
        if error:
            self.status.configure(text=f"Falha: {error}")
            return
        self.config_data = load_config()
        self._show_image(array)

    def _clear_selected(self) -> None:
        name = self.building.get()
        points = self._points()
        points.pop(name, None)
        bucket = self.config_data.setdefault("instances", {}).setdefault(self.instance.name, {})
        bucket.setdefault("building_points", {}).pop(name, None)
        save_config(self.config_data)
        self._redraw_markers()
        self._refresh_list()
        self.log_fn(self.instance.name, f"Removido: {building_label(name)}")

    def _on_click(self, event) -> None:
        if self.scale <= 0:
            return
        nx = event.x / (self.origin_w * self.scale)
        ny = event.y / (self.origin_h * self.scale)
        nx = max(0.0, min(1.0, nx))
        ny = max(0.0, min(1.0, ny))
        bucket = self.config_data.setdefault("instances", {}).setdefault(self.instance.name, {})
        ensure_characters(bucket)
        char = active_character(bucket)
        points = char.setdefault("building_points", {})
        name = self.building.get()
        points[name] = [round(nx, 4), round(ny, 4)]
        bucket.setdefault("building_points", {})[name] = points[name]
        save_config(self.config_data)

        self._redraw_markers()
        r = 10
        self.marker = self.canvas.create_oval(
            event.x - r,
            event.y - r,
            event.x + r,
            event.y + r,
            outline="#ff5252",
            width=3,
            tags=("marker", "pulse"),
        )
        self.log_fn(
            self.instance.name,
            f"Marcado {building_label(name)} em ({nx:.3f}, {ny:.3f})",
        )

        nxt = self._first_missing()
        if nxt and nxt != name:
            self.building.set(nxt)
            self.status.configure(
                text=f"OK {building_label(name)} → próximo: {building_label(nxt)}"
            )
        elif nxt is None:
            self.status.configure(text="Todos os prédios marcados. Pode fechar.")
        else:
            self.status.configure(text=f"OK {building_label(name)} — clique de novo para ajustar")
        self._refresh_list()
        self._redraw_markers()
        try:
            master = self.master
            if isinstance(master, BotApp):
                master._refresh_buildings_panel()
        except Exception:
            pass


class GatherQueuesWindow(ctk.CTkToplevel):
    """Janela separada para configurar as 5 filas de coleta."""

    def __init__(
        self,
        master: BotApp,
        instance: BlueStacksInstance,
        config_data: dict[str, Any],
        log_fn,
    ) -> None:
        super().__init__(master)
        from src.vision.gather_ui import (
            GATHER_RESOURCE_LABELS,
            GATHER_RESOURCES,
            normalize_gather_queues,
        )

        self.master_app = master
        self.instance = instance
        self.config_data = config_data
        self.log_fn = log_fn
        self._label_to_key = {GATHER_RESOURCE_LABELS[k]: k for k in GATHER_RESOURCES}
        labels = [GATHER_RESOURCE_LABELS[r] for r in GATHER_RESOURCES]

        self.title(f"Filas de coleta — {instance.display_name} ({instance.name})")
        self.geometry("640x520")
        self.minsize(560, 460)
        self.transient(master)
        self.grab_set()

        top = ctk.CTkFrame(self)
        top.pack(fill="x", padx=12, pady=(12, 6))
        ctk.CTkLabel(
            top,
            text="Ative as filas, escolha recurso e nível máximo (1–8).",
            font=ctk.CTkFont(size=13, weight="bold"),
        ).pack(anchor="w", padx=8, pady=(8, 2))
        ctk.CTkLabel(
            top,
            text="Se não achar o nível, o bot tenta 1 abaixo. Sem tropas/marcha, cancela o resto.",
            text_color="#9aa4b2",
            anchor="w",
        ).pack(fill="x", padx=8, pady=(0, 8))

        body = ctk.CTkFrame(self)
        body.pack(fill="both", expand=True, padx=12, pady=6)

        bucket = config_data.setdefault("instances", {}).setdefault(instance.name, {})
        ensure_characters(bucket)
        char = active_character(bucket)
        queues = normalize_gather_queues(
            char.get("gather_queues") or bucket.get("gather_queues") or config_data.get("gather_queues")
        )

        self.rows: list[dict[str, Any]] = []
        for i in range(5):
            q = queues[i]
            row = ctk.CTkFrame(body, fg_color=("gray90", "gray17"), corner_radius=8)
            row.pack(fill="x", padx=8, pady=6)
            enabled = ctk.BooleanVar(value=bool(q.get("enabled")))
            ctk.CTkCheckBox(row, text=f"Fila {i + 1}", variable=enabled, width=100).pack(
                side="left", padx=(12, 8), pady=12
            )
            ctk.CTkLabel(row, text="Recurso").pack(side="left")
            res = str(q.get("resource", "food"))
            res_var = ctk.StringVar(value=GATHER_RESOURCE_LABELS.get(res, labels[0]))
            ctk.CTkOptionMenu(row, values=labels, variable=res_var, width=140).pack(
                side="left", padx=8
            )
            ctk.CTkLabel(row, text="Nível máx.").pack(side="left", padx=(8, 4))
            lvl_var = ctk.StringVar(value=str(int(q.get("level", 1))))
            ctk.CTkEntry(row, textvariable=lvl_var, width=52).pack(side="left", padx=(0, 12))
            self.rows.append(
                {"enabled": enabled, "resource_label": res_var, "level": lvl_var}
            )

        foot = ctk.CTkFrame(self, fg_color="transparent")
        foot.pack(fill="x", padx=12, pady=(6, 14))
        ctk.CTkButton(
            foot,
            text="Salvar e fechar",
            width=160,
            height=36,
            command=self._save,
            fg_color="#2e7d32",
            font=ctk.CTkFont(weight="bold"),
        ).pack(side="right", padx=4)
        ctk.CTkButton(
            foot,
            text="Cancelar",
            width=110,
            height=36,
            command=self.destroy,
            fg_color="#455a64",
        ).pack(side="right", padx=4)
        self.status = ctk.CTkLabel(foot, text="", text_color="#cfd8dc")
        self.status.pack(side="left", padx=4)

    def _queues_from_rows(self) -> list[dict[str, Any]]:
        from src.vision.gather_ui import normalize_gather_queues

        raw: list[dict[str, Any]] = []
        for row in self.rows:
            label = row["resource_label"].get()
            key = self._label_to_key.get(label, "food")
            try:
                lvl = int(row["level"].get())
            except (TypeError, ValueError):
                lvl = 1
            raw.append(
                {
                    "enabled": bool(row["enabled"].get()),
                    "resource": key,
                    "level": max(1, min(lvl, 8)),
                }
            )
        return normalize_gather_queues(raw)

    def _save(self) -> None:
        queues = self._queues_from_rows()
        bucket = self.config_data.setdefault("instances", {}).setdefault(self.instance.name, {})
        ensure_characters(bucket)
        char = active_character(bucket)
        char["gather_queues"] = queues
        bucket["gather_queues"] = queues
        self.config_data["gather_queues"] = queues
        save_config(self.config_data)
        active = sum(1 for q in queues if q.get("enabled"))
        self.log_fn(self.instance.name, f"Filas de coleta salvas ({active} ativas).")
        try:
            self.master_app._refresh_gather_panel()
        except Exception:
            pass
        self.destroy()


def run() -> None:
    app = BotApp()
    app.protocol("WM_DELETE_WINDOW", app.on_close)
    app.mainloop()
