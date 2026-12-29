from __future__ import annotations

import threading
import time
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
from src.gui.log_panel import LogPanel
from src.gui.manager import InstanceManagerFrame
from src.gui.readiness import Check, checks_to_log, evaluate_readiness
from src.gui.readiness_panel import ReadinessPanel
from src.gui import components as C
from src.gui import theme as T
from src.paths import ensure_runtime_dirs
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
        self.worker_procs: list[tuple[str, Any]] = []
        self.stop_event = threading.Event()
        # Modo sequencial (uma instância por vez): thread orquestradora na GUI.
        self._seq_running = False
        self._seq_thread: threading.Thread | None = None
        self.instance_enabled: dict[str, ctk.BooleanVar] = {}
        self.selected_name = ctk.StringVar(value="")
        self.wizard_step = 0  # 0 instancias, 1 jogo, 2 bot
        self.slot_labels: dict[str, ctk.CTkLabel] = {}

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("dark-blue")
        self.configure(fg_color=T.BG)
        self.title("RoK Bot — Centro de Controle")
        # Janela cabe na tela (inclusive atrás da barra de tarefas) e centralizada.
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        win_w = min(1420, max(1000, sw - 40))
        win_h = min(880, max(660, sh - 80))
        pos_x = max(0, (sw - win_w) // 2)
        pos_y = max(0, min(10, sh - win_h - 80))
        self.geometry(f"{win_w}x{win_h}+{pos_x}+{pos_y}")
        self.minsize(min(1140, win_w), min(700, win_h))
        try:
            from src.paths import ASSETS

            icon = ASSETS / "icon.ico"
            if icon.exists():
                self.iconbitmap(str(icon))
        except Exception:
            pass
        self._build()
        self.refresh_instances()
        self.append_log("app", "Interface pronta. Selecione a farm e marque o treino.")

    def _build(self) -> None:
        # ------------------------------------------------------------- sidebar
        self.sidebar = ctk.CTkFrame(self, width=252, corner_radius=0, fg_color=T.SIDEBAR)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)

        # faixa de acento no topo
        ctk.CTkFrame(self.sidebar, height=3, fg_color=T.PRIMARY).pack(fill="x")

        brand = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        brand.pack(fill="x", padx=18, pady=(20, 14))
        C.icon_tile(brand, "R", T.PRIMARY, size=42).pack(side="left")
        name_box = ctk.CTkFrame(brand, fg_color="transparent")
        name_box.pack(side="left", padx=(11, 0))
        ctk.CTkLabel(
            name_box,
            text="RoK Bot",
            font=ctk.CTkFont(family=T.FONT_UI, size=20, weight="bold"),
            text_color=T.TEXT,
            anchor="w",
        ).pack(anchor="w")
        ctk.CTkLabel(
            name_box,
            text="Centro de controle",
            font=ctk.CTkFont(family=T.FONT_UI, size=11),
            text_color=T.MUTED,
            anchor="w",
        ).pack(anchor="w")

        ctk.CTkLabel(
            self.sidebar,
            text="FLUXO DE CONFIGURAÇÃO",
            font=ctk.CTkFont(family=T.FONT_UI, size=10, weight="bold"),
            text_color=T.DIM,
            anchor="w",
        ).pack(fill="x", padx=22, pady=(4, 6))

        nav = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        nav.pack(fill="x", padx=8)
        self.nav_buttons: list[ctk.CTkButton] = []
        self.nav_indicators: list[ctk.CTkFrame] = []
        self.nav_badges: list[ctk.CTkLabel] = []
        for i, (num, label) in enumerate(
            (("1", "Instâncias"), ("2", "Jogo"), ("3", "Bot"))
        ):
            btn, indicator, badge = C.nav_item(
                nav, num, label, lambda step=i: self._show_wizard_step(step)
            )
            self.nav_buttons.append(btn)
            self.nav_indicators.append(indicator)
            self.nav_badges.append(badge)

        # status do sistema (rodapé da sidebar)
        footer = ctk.CTkFrame(
            self.sidebar,
            fg_color=T.SURFACE,
            corner_radius=14,
            border_width=1,
            border_color=T.BORDER_SOFT,
        )
        footer.pack(side="bottom", fill="x", padx=14, pady=(0, 14))
        frow = ctk.CTkFrame(footer, fg_color="transparent")
        frow.pack(fill="x", padx=14, pady=(11, 2))
        self.side_status_dot = ctk.CTkLabel(
            frow,
            text="●",
            font=ctk.CTkFont(family=T.FONT_UI, size=12),
            text_color=T.GREEN,
        )
        self.side_status_dot.pack(side="left")
        self.side_status = ctk.CTkLabel(
            frow,
            text="Sistema pronto",
            font=ctk.CTkFont(family=T.FONT_UI, size=12, weight="bold"),
            text_color=T.TEXT,
            anchor="w",
        )
        self.side_status.pack(side="left", padx=(6, 0))
        ctk.CTkLabel(
            footer,
            text="v1.1 · Windows · LDPlayer 9",
            font=ctk.CTkFont(family=T.FONT_UI, size=11),
            text_color=T.DIM,
            anchor="w",
        ).pack(fill="x", padx=14, pady=(0, 11))

        # ---------------------------------------------------------------- main
        main = ctk.CTkFrame(self, corner_radius=0, fg_color=T.BG)
        main.pack(side="left", fill="both", expand=True)

        topbar = ctk.CTkFrame(main, fg_color="transparent")
        topbar.pack(fill="x", padx=24, pady=(20, 8))
        self.step_title = ctk.CTkLabel(
            topbar,
            text="Instâncias",
            font=ctk.CTkFont(family=T.FONT_UI, size=24, weight="bold"),
            text_color=T.TEXT,
            anchor="w",
        )
        self.step_title.pack(side="left")
        self.step_subtitle = ctk.CTkLabel(
            topbar,
            text="",
            font=ctk.CTkFont(family=T.FONT_UI, size=12),
            text_color=T.MUTED,
            anchor="w",
        )
        self.step_subtitle.pack(side="left", padx=(14, 0), pady=(10, 0))
        self.status_pill = C.pill(topbar, "parado", T.MUTED)
        self.status_pill.pack(side="right", padx=(10, 0))
        self.alert_pill = C.pill(topbar, "", T.RED, fg=T.tint(T.RED))
        self.alert_pill.configure(text="")
        self.goto_bot_btn = C.subtle_button(
            topbar, "Ir para o Bot  →", self._goto_bot, width=140, height=32
        )
        self.goto_bot_btn.pack(side="right", padx=(0, 6))
        self.step_progress = ctk.CTkProgressBar(
            topbar,
            width=120,
            height=6,
            corner_radius=3,
            progress_color=T.PRIMARY,
            fg_color=T.SURFACE_3,
        )
        self.step_progress.set(1 / 3)
        self.step_progress.pack(side="right", padx=(12, 0))

        self.warn_label = ctk.CTkLabel(
            main,
            text="",
            text_color=T.AMBER,
            font=ctk.CTkFont(family=T.FONT_UI, size=12),
            anchor="w",
        )
        self.warn_label.pack(fill="x", padx=24, pady=(0, 4))

        body = ctk.CTkFrame(main, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=24, pady=(0, 18))
        body.grid_columnconfigure(0, weight=3)
        body.grid_columnconfigure(1, weight=2)
        body.grid_rowconfigure(0, weight=1)

        left = ctk.CTkFrame(body, fg_color="transparent")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))

        self.content = C.card(left)
        self.content.pack(fill="both", expand=True)

        nav_row = ctk.CTkFrame(left, fg_color="transparent")
        nav_row.pack(fill="x", pady=(10, 0))
        self.back_btn = C.ghost_button(nav_row, "←  Voltar", self._wizard_back, width=124)
        self.back_btn.pack(side="left")
        self.next_btn = C.primary_button(nav_row, "Próximo  →", self._wizard_next, width=150)
        self.next_btn.pack(side="right")

        # ------------------------------------------------------------- console
        self.log_panel = LogPanel(body, on_stats=self._on_log_stats)
        self.log_panel.grid(row=0, column=1, sticky="nsew")
        self.log_box = self.log_panel.textbox
        self.log_count_label = self.log_panel.count_label

        self.step_instances = ctk.CTkFrame(self.content, fg_color="transparent")
        self.step_game = ctk.CTkFrame(self.content, fg_color="transparent")
        self.step_bot = ctk.CTkFrame(self.content, fg_color="transparent")

        self.manager = InstanceManagerFrame(
            self.step_instances,
            self.config_data,
            self.append_log,
            on_changed=self._on_manager_changed,
        )
        self.manager.pack(fill="both", expand=True)

        self.game_check = GameCheckFrame(self.step_game, self.config_data, self.append_log)
        self.game_check.pack(fill="both", expand=True)

        self._build_bot_tab(self.step_bot)
        self._show_wizard_step(0)

    def _show_wizard_step(self, step: int) -> None:
        self.wizard_step = max(0, min(2, step))
        frames = (self.step_instances, self.step_game, self.step_bot)
        for frame in frames:
            frame.pack_forget()
        frames[self.wizard_step].pack(fill="both", expand=True, padx=12, pady=12)

        titles = (
            ("Instâncias", "Detecte as farms do LDPlayer e defina quantas usar."),
            ("Jogo", "Valide o ADB, a resolução e capture os templates."),
            ("Bot", "Configure os módulos e inicie a automação."),
        )
        title, subtitle = titles[self.wizard_step]
        self.step_title.configure(text=title)
        self.step_subtitle.configure(text=subtitle)

        for i, btn in enumerate(self.nav_buttons):
            indicator = self.nav_indicators[i]
            badge = self.nav_badges[i]
            if i == self.wizard_step:
                btn.configure(text_color=T.TEXT, fg_color=T.SURFACE_3)
                indicator.configure(fg_color=T.PRIMARY)
                badge.configure(text_color="#FFFFFF", fg_color=T.PRIMARY)
            elif i < self.wizard_step:
                btn.configure(text_color=T.TEXT_SOFT, fg_color="transparent")
                indicator.configure(fg_color=T.GREEN)
                badge.configure(text_color=T.GREEN, fg_color=T.tint(T.GREEN))
            else:
                btn.configure(text_color=T.MUTED, fg_color="transparent")
                indicator.configure(fg_color="transparent")
                badge.configure(text_color=T.MUTED, fg_color=T.SURFACE_3)
        self.step_progress.set((self.wizard_step + 1) / 3.0)

        if hasattr(self, "goto_bot_btn"):
            if self.wizard_step >= 2:
                self.goto_bot_btn.pack_forget()
            else:
                self.goto_bot_btn.pack(side="right", padx=(0, 6))

        self.back_btn.configure(state="normal" if self.wizard_step > 0 else "disabled")
        if self.wizard_step >= 2:
            self.next_btn.configure(state="disabled", text="Pronto")
            self._refresh_train_panel()
            self._refresh_train_tier_vars()
            self._refresh_gather_panel()
            self._refresh_config_panel()
        else:
            self.next_btn.configure(state="normal", text="Próximo  →")

    def _goto_bot(self) -> None:
        """Atalho: pula direto para a etapa Bot (quando o setup já está OK)."""
        self.refresh_instances()
        self._show_wizard_step(2)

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
        self._refresh_readiness()

    def _build_bot_tab(self, parent) -> None:
        """Etapa Bot: barra de farm + abas (Central, Treino, Construções, Coletas, Hibernação, Configuração)."""
        # ---- barra de farm: fica visível em todas as abas ----
        farm_bar = ctk.CTkFrame(parent, fg_color="transparent")
        farm_bar.pack(fill="x", padx=14, pady=(10, 2))
        ctk.CTkLabel(
            farm_bar,
            text="FARM",
            font=ctk.CTkFont(family=T.FONT_UI, size=11, weight="bold"),
            text_color=T.GOLD,
        ).pack(side="left", padx=(0, 8))
        self.farm_var = ctk.StringVar(value="—")
        self._farm_label_to_name: dict[str, str] = {}
        self.farm_menu = ctk.CTkOptionMenu(
            farm_bar,
            values=["—"],
            variable=self.farm_var,
            command=self._on_farm_menu_changed,
            width=210,
            height=32,
            fg_color=T.SURFACE_3,
            button_color=T.SURFACE_HOVER,
            button_hover_color=T.BORDER,
            dropdown_fg_color=T.SURFACE_2,
            dropdown_hover_color=T.SURFACE_3,
            corner_radius=8,
            font=ctk.CTkFont(family=T.FONT_UI, size=13, weight="bold"),
        )
        self.farm_menu.pack(side="left")
        self.farm_info = ctk.CTkLabel(
            farm_bar,
            text="",
            text_color=T.MUTED,
            font=ctk.CTkFont(family=T.FONT_UI, size=12),
            anchor="w",
        )
        self.farm_info.pack(side="left", padx=(12, 0))

        # ---- abas principais do Bot: cada uma usa a altura toda da janela ----
        self.bot_tabs = ctk.CTkTabview(
            parent,
            fg_color=T.SURFACE_2,
            segmented_button_fg_color=T.SURFACE_3,
            segmented_button_selected_color=T.PRIMARY,
            segmented_button_selected_hover_color=T.PRIMARY_HOVER,
            segmented_button_unselected_color=T.SURFACE_3,
            segmented_button_unselected_hover_color=T.SURFACE_HOVER,
            text_color=T.TEXT,
            corner_radius=14,
            border_width=1,
            border_color=T.BORDER,
        )
        self.bot_tabs.pack(fill="both", expand=True, padx=10, pady=(6, 8))
        tab_home = self.bot_tabs.add("Central")
        tab_train = self.bot_tabs.add("Treino")
        tab_buildings = self.bot_tabs.add("Construções")
        tab_gather = self.bot_tabs.add("Coletas")
        tab_hibernate = self.bot_tabs.add("Hibernação")
        tab_config = self.bot_tabs.add("Configuração")
        self.bot_tabs.set("Central")

        center_wrap = ctk.CTkScrollableFrame(tab_home, fg_color="transparent")
        center_wrap.pack(fill="both", expand=True)

        hero = C.card(center_wrap, fg_color=T.SURFACE)
        hero.pack(fill="x", padx=2, pady=(2, 6))

        head = ctk.CTkFrame(hero, fg_color="transparent")
        head.pack(fill="x", padx=18, pady=(16, 2))
        title_row = ctk.CTkFrame(head, fg_color="transparent")
        title_row.pack(anchor="w")
        ctk.CTkLabel(
            title_row,
            text="Central de controle",
            font=ctk.CTkFont(family=T.FONT_UI, size=20, weight="bold"),
            text_color=T.TEXT,
        ).pack(side="left")
        self.hero_badge = C.pill(title_row, "parado", T.MUTED)
        self.hero_badge.pack(side="left", padx=(10, 0))
        self.next_step_label = ctk.CTkLabel(
            head,
            text="",
            font=ctk.CTkFont(family=T.FONT_UI, size=12),
            text_color=T.MUTED,
            anchor="w",
            justify="left",
            wraplength=560,
        )
        self.next_step_label.pack(anchor="w", pady=(6, 0))

        actions = ctk.CTkFrame(hero, fg_color="transparent")
        actions.pack(fill="x", padx=18, pady=(10, 2))
        self.start_all_btn = C.success_button(
            actions, "▶▶  Iniciar todas", self.start_all_bot, width=168, height=40
        )
        self.start_all_btn.pack(side="left")
        self.start_btn = C.ghost_button(
            actions, "▶  Só esta", self.start_bot, width=104, height=40
        )
        self.start_btn.pack(side="left", padx=(8, 0))
        self.stop_btn = C.danger_button(actions, "■  Parar", self.stop_bot, width=100, height=40)
        self.stop_btn.configure(state="disabled")
        self.stop_btn.pack(side="left", padx=(8, 0))

        hint_bar = ctk.CTkFrame(hero, fg_color="transparent")
        hint_bar.pack(fill="x", padx=18, pady=(6, 14))
        ctk.CTkLabel(
            hint_bar,
            text="1 · Farm     2 · Calibração     3 · Módulos     4 · Iniciar",
            text_color=T.MUTED,
            font=ctk.CTkFont(family=T.FONT_UI, size=12),
            anchor="w",
        ).pack(side="left")
        self.rec_btn = C.subtle_button(
            hint_bar,
            "✨ Ativar recomendados",
            self.enable_recommended_modules,
            width=190,
            height=30,
        )
        self.rec_btn.pack(side="right")

        # ---- módulos ----
        modules_wrap = C.soft_card(center_wrap)
        modules_wrap.pack(fill="x", padx=2, pady=(0, 6))
        mhead = ctk.CTkFrame(modules_wrap, fg_color="transparent")
        mhead.pack(fill="x", padx=16, pady=(12, 2))
        ctk.CTkLabel(
            mhead,
            text="Módulos",
            font=ctk.CTkFont(family=T.FONT_UI, size=14, weight="bold"),
            text_color=T.TEXT,
        ).pack(side="left")
        ctk.CTkLabel(
            mhead,
            text="ligue o que o bot deve fazer — Pop-ups é sempre ativo",
            font=ctk.CTkFont(family=T.FONT_UI, size=11),
            text_color=T.MUTED,
        ).pack(side="left", padx=(10, 0), pady=(2, 0))

        # Ordem ativa (só os módulos ligados, na sequência do ciclo). Fica
        # ANTES dos cartões para aparecer sem rolar; atualiza junto com a
        # prontidão, sempre que o usuário marca/desmarca um módulo.
        self.order_hint = ctk.CTkLabel(
            modules_wrap,
            text="",
            font=ctk.CTkFont(family=T.FONT_UI, size=11),
            text_color=T.MUTED,
            anchor="w",
            justify="left",
            wraplength=600,
        )
        self.order_hint.pack(fill="x", padx=18, pady=(4, 2))

        modules = ctk.CTkFrame(modules_wrap, fg_color="transparent")
        modules.pack(fill="x", padx=14, pady=(6, 12))
        self._modules_frame = modules
        self._module_cards: list[ctk.CTkFrame] = []

        # Cards dinâmicos: qualquer módulo novo em MODULES aparece aqui.
        from src.engine.modules import MODULES

        tasks_cfg = self.config_data.get("tasks") or {}
        self.module_vars: dict[str, ctk.BooleanVar] = {}
        status_colors = {"pronto": T.GREEN, "parcial": T.AMBER, "incompleto": T.RED}
        status_text = {"pronto": "Pronto", "parcial": "Parcial", "incompleto": "Incompleto"}
        row: ctk.CTkFrame | None = None
        # 2 colunas: com 3 o 3º cartão era cortado na largura padrão da janela
        # (o painel de módulos agora divide a largura com o console).
        per_row = 2
        for idx, mod in enumerate(MODULES):
            if idx % per_row == 0:
                row = ctk.CTkFrame(modules, fg_color="transparent")
                row.pack(fill="x", pady=(0, 6))
            var = ctk.BooleanVar(value=bool(tasks_cfg.get(mod.task, False)))
            self.module_vars[mod.id] = var
            # Aliases usados pelo restante da GUI
            if mod.id == "train":
                self.module_train = var
            elif mod.id == "gather":
                self.module_gather = var
            elif mod.id == "upgrade":
                self.module_upgrade = var

            card = ctk.CTkFrame(
                row,
                fg_color=T.SURFACE_3,
                corner_radius=14,
                border_width=1,
                border_color=T.BORDER_SOFT,
            )
            card.pack(side="left", fill="x", expand=True, padx=(0, 6))
            self._module_cards.append(card)
            top = ctk.CTkFrame(card, fg_color="transparent")
            top.pack(fill="x", padx=10, pady=(9, 0))
            box = ctk.CTkCheckBox(
                top,
                text=mod.title,
                variable=var,
                command=self._on_modules_changed,
                fg_color=T.PRIMARY,
                hover_color=T.PRIMARY_HOVER,
                border_color=T.BORDER,
                text_color=T.TEXT,
                font=ctk.CTkFont(family=T.FONT_UI, size=13, weight="bold"),
                corner_radius=6,
            )
            box.pack(side="left")
            C.pill(
                top, status_text.get(mod.status, mod.status), status_colors.get(mod.status, T.MUTED)
            ).pack(side="right")
            ctk.CTkLabel(
                card,
                text=mod.description,
                text_color=T.MUTED,
                font=ctk.CTkFont(family=T.FONT_UI, size=11),
                wraplength=230,
                justify="left",
                anchor="w",
            ).pack(anchor="w", padx=10, pady=(3, 9))
            if mod.id == "popups":
                # Pop-ups é obrigatório: o worker sempre roda essa task.
                var.set(True)
                box.configure(state="disabled")

        self.readiness_panel = ReadinessPanel(modules_wrap, on_recheck=self._recheck_readiness)
        self.readiness_panel.pack(fill="x", padx=14, pady=(0, 12))

        self._build_train_module(tab_train)
        self._build_buildings_module(tab_buildings)
        self._build_gather_module(tab_gather)
        self._build_hibernate_module(tab_hibernate)
        self._build_config_module(tab_config)
        self._refresh_readiness()

    def _build_train_module(self, parent) -> None:
        from src.engine.modules import module_use_zoom

        zoom_on = module_use_zoom(self.config_data, "train")
        wrap = ctk.CTkScrollableFrame(parent, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=8, pady=8)

        head = C.module_header(
            wrap,
            "Treino de tropas",
            (
                "Marque os 4 campos e um lugar VAZIO (grama) na MESMA vista COM o zoom "
                "do módulo — o zoom é aplicado antes de procurar os campos."
                if zoom_on
                else "Marque os 4 campos e um lugar VAZIO (grama) na MESMA vista SEM zoom "
                "(vista padrão da cidade)."
            ),
            badge="zoom ligado" if zoom_on else "zoom desligado",
            badge_color=T.GREEN if zoom_on else T.MUTED,
        )
        self.train_zoom_badge = getattr(head, "badge_label", None)
        self.train_zoom_subtitle = getattr(head, "subtitle_label", None)

        zoom_row = ctk.CTkFrame(wrap, fg_color="transparent")
        zoom_row.pack(fill="x", padx=6, pady=(0, 4))
        self.train_zoom_var = ctk.BooleanVar(value=zoom_on)
        self.train_zoom_cb = ctk.CTkCheckBox(
            zoom_row,
            text="Usar zoom da cidade no treino (recomendado — acha os campos em qualquer lugar)",
            variable=self.train_zoom_var,
            command=self._on_train_zoom_changed,
            fg_color=T.PRIMARY,
            hover_color=T.PRIMARY_HOVER,
            border_color=T.BORDER,
            text_color=T.TEXT,
            font=ctk.CTkFont(family=T.FONT_UI, size=12, weight="bold"),
            corner_radius=6,
        )
        self.train_zoom_cb.pack(anchor="w", padx=8, pady=2)
        self.train_zoom_note = ctk.CTkLabel(
            wrap,
            text=(
                "Ao mudar o zoom, use “Marcar campos de treino” e “Marcar lugar vazio” "
                "para recalibrar os pontos na mesma vista. O lugar vazio fica salvo em "
                "ui_points.empty_click e só o Treino usa. A captura com zoom salva uma "
                "referência: o bot confere os 4 campos após aplicar o zoom e, se não "
                "baterem, abre o mapa, volta à cidade e reaplica."
            ),
            text_color=T.MUTED,
            wraplength=560,
            justify="left",
            anchor="w",
        )
        self.train_zoom_note.pack(anchor="w", padx=14, pady=(0, 6))
        self._refresh_train_zoom_ui()

        actions = ctk.CTkFrame(wrap, fg_color="transparent")
        actions.pack(fill="x", padx=6, pady=(0, 8))
        ctk.CTkButton(
            actions,
            text="Marcar campos de treino",
            width=210,
            height=40,
            command=self.calibrate_train_fields,
            fg_color=T.GREEN,
            hover_color=T.GREEN_DARK,
            font=ctk.CTkFont(family=T.FONT_UI, weight="bold"),
            corner_radius=10,
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            actions,
            text="Marcar lugar vazio",
            width=180,
            height=40,
            command=self.calibrate_empty_click,
            fg_color=T.GREEN_DARK,
            hover_color=T.GREEN,
            font=ctk.CTkFont(family=T.FONT_UI, weight="bold"),
            corner_radius=10,
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            actions,
            text="Limpar marcas",
            width=130,
            height=40,
            command=self._clear_train_marks,
            fg_color=T.SURFACE_3,
            hover_color=T.RED_DARK,
            corner_radius=10,
        ).pack(side="left")

        status_box = ctk.CTkFrame(
            wrap, fg_color=T.SURFACE_3, corner_radius=10, border_width=1, border_color=T.BORDER
        )
        status_box.pack(fill="x", padx=6, pady=(8, 6))
        ctk.CTkLabel(
            status_box,
            text="Status das marcações",
            font=ctk.CTkFont(family=T.FONT_UI, size=13, weight="bold"),
            text_color=T.TEXT,
        ).pack(anchor="w", padx=12, pady=(10, 4))
        self.train_status_label = ctk.CTkLabel(
            status_box,
            text="Nenhum campo marcado ainda.",
            text_color=T.DIM,
            anchor="w",
            wraplength=540,
            justify="left",
        )
        self.train_status_label.pack(anchor="w", padx=12, pady=(0, 4))
        self.train_button_status = ctk.CTkLabel(
            status_box,
            text="Lugar vazio: não marcado.",
            text_color=T.DIM,
            anchor="w",
            wraplength=540,
            justify="left",
        )
        self.train_button_status.pack(anchor="w", padx=12, pady=(0, 12))

        # Escolha de tropa / tier por campo
        tiers_box = ctk.CTkFrame(
            wrap, fg_color=T.SURFACE_3, corner_radius=10, border_width=1, border_color=T.BORDER
        )
        tiers_box.pack(fill="x", padx=6, pady=(10, 6))
        ctk.CTkLabel(
            tiers_box,
            text="Tropa a treinar (tier)",
            font=ctk.CTkFont(family=T.FONT_UI, size=13, weight="bold"),
            text_color=T.TEXT,
        ).pack(anchor="w", padx=12, pady=(10, 2))
        ctk.CTkLabel(
            tiers_box,
            text="O bot clica neste tier no painel antes de TREINAR. Se estiver bloqueado, tenta T1.",
            text_color=T.MUTED,
            wraplength=540,
            justify="left",
            anchor="w",
        ).pack(anchor="w", padx=12, pady=(0, 8))

        from src.vision.train_ui import TRAIN_UNIT_LABELS, preferred_train_tiers

        self.train_tier_vars: dict[str, ctk.StringVar] = {}
        self.train_tier_menus: dict[str, ctk.CTkOptionMenu] = {}
        self._train_tiers_ui_farm: str | None = None
        self._suppress_tier_persist = False
        current = preferred_train_tiers(self._train_tiers_source())
        for building in TRAIN_BUILDINGS:
            row = ctk.CTkFrame(tiers_box, fg_color="transparent")
            row.pack(fill="x", padx=12, pady=3)
            unit = TRAIN_UNIT_LABELS.get(building, building)
            field = TRAIN_BUILDING_LABELS.get(building, building)
            ctk.CTkLabel(
                row,
                text=f"{unit}  ({field})",
                width=220,
                anchor="w",
                text_color=T.TEXT,
            ).pack(side="left")
            var = ctk.StringVar(value=f"T{current.get(building, 1)}")
            self.train_tier_vars[building] = var
            menu = ctk.CTkOptionMenu(
                row,
                values=["T1", "T2", "T3", "T4", "T5"],
                variable=var,
                width=80,
                height=30,
                command=lambda _v, b=building: self._on_train_tier_changed(b),
                fg_color=T.SURFACE_2,
                button_color=T.GREEN_DARK,
                button_hover_color=T.GREEN,
                dropdown_fg_color=T.SURFACE_2,
                corner_radius=8,
            )
            menu.pack(side="right")
            self.train_tier_menus[building] = menu

        cal_row = ctk.CTkFrame(tiers_box, fg_color="transparent")
        cal_row.pack(fill="x", padx=12, pady=(10, 4))
        ctk.CTkButton(
            cal_row,
            text="Calibrar ícones T1–T5",
            width=200,
            height=34,
            command=self.calibrate_train_tiers,
            fg_color=T.GREEN_DARK,
            hover_color=T.GREEN,
            font=ctk.CTkFont(family=T.FONT_UI, weight="bold"),
            corner_radius=8,
        ).pack(side="left")
        self.train_tier_cal_status = ctk.CTkLabel(
            cal_row,
            text="",
            text_color=T.DIM,
            anchor="w",
        )
        self.train_tier_cal_status.pack(side="left", padx=(12, 0))
        ctk.CTkLabel(
            tiers_box,
            text=(
                "Abra o painel TREINAMENTO no jogo, clique no botão e marque T1→T5 "
                "na ordem (esquerda→direita). Ou capture templates train_tier_t1…t5."
            ),
            text_color=T.MUTED,
            wraplength=540,
            justify="left",
            anchor="w",
        ).pack(anchor="w", padx=12, pady=(0, 10))
        self._refresh_train_tier_cal_status()

    def _on_train_zoom_changed(self) -> None:
        """Liga/desliga o zoom da cidade no Treino (salva em modules.train)."""
        on = bool(self.train_zoom_var.get())
        bucket = self.config_data.setdefault("modules", {}).setdefault("train", {})
        bucket["use_zoom"] = on
        save_config(self.config_data)
        self._refresh_train_zoom_ui()
        self.append_log(
            "app",
            "Treino: zoom da cidade "
            + ("LIGADO" if on else "DESLIGADO")
            + " — recalibre 'Marcar campos de treino' e 'Marcar lugar vazio' "
            "na mesma vista.",
        )

    def _refresh_train_zoom_ui(self) -> None:
        """Atualiza selo, subtítulo e checkbox do zoom do Treino."""
        from src.engine.modules import module_use_zoom

        on = module_use_zoom(self.config_data, "train")
        var = getattr(self, "train_zoom_var", None)
        if var is not None:
            var.set(on)
        color = T.GREEN if on else T.MUTED
        badge = getattr(self, "train_zoom_badge", None)
        if badge is not None:
            try:
                badge.configure(
                    text=f"  {'zoom ligado' if on else 'zoom desligado'}  ",
                    text_color=color,
                    fg_color=T.tint(color),
                )
            except Exception:
                pass
        subtitle = getattr(self, "train_zoom_subtitle", None)
        if subtitle is not None:
            try:
                subtitle.configure(
                    text=(
                        "Marque os 4 campos e um lugar VAZIO (grama) na MESMA vista COM o "
                        "zoom do módulo — o zoom é aplicado antes de procurar os campos."
                        if on
                        else "Marque os 4 campos e um lugar VAZIO (grama) na MESMA vista "
                        "SEM zoom (vista padrão da cidade)."
                    )
                )
            except Exception:
                pass

    def _build_config_module(self, parent) -> None:
        wrap = ctk.CTkScrollableFrame(parent, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=8, pady=8)

        C.module_header(
            wrap,
            "Configuração da farm",
            "Ferramentas da farm selecionada: ADB, resolução da janela e captura "
            "de templates em src/assets/pt/.",
            badge="ferramentas",
            badge_color=T.BLUE,
        )

        row1 = ctk.CTkFrame(wrap, fg_color="transparent")
        row1.pack(fill="x", padx=6, pady=(0, 8))
        C.ghost_button(row1, "Testar ADB", self.test_selected, width=150).pack(
            side="left", padx=(0, 8)
        )
        C.ghost_button(row1, "Ajustar 1280×720", self.fix_display_size, width=170).pack(
            side="left", padx=(0, 8)
        )
        C.primary_button(
            row1, "Capturar template", self.open_template_capture, width=180
        ).pack(side="left", padx=(0, 8))
        row2 = ctk.CTkFrame(wrap, fg_color="transparent")
        row2.pack(fill="x", padx=6, pady=(0, 8))
        C.ghost_button(row2, "Diagnóstico", self.run_doctor, width=140).pack(
            side="left", padx=(0, 8)
        )
        C.ghost_button(row2, "Teste seco (sem clicar)", self.run_probe, width=200).pack(
            side="left", padx=(0, 8)
        )
        C.ghost_button(row2, "Acordar tela", self.wake_screen, width=140).pack(side="left")

        # Troca automática pelos personagens ESTRELA (lidos no jogo).
        chars = C.card(wrap, fg_color=T.SURFACE_3, corner_radius=12)
        chars.pack(fill="x", padx=6, pady=(10, 6))
        ctk.CTkLabel(
            chars,
            text="Personagens estrela",
            font=ctk.CTkFont(family=T.FONT_UI, size=13, weight="bold"),
            text_color=T.TEXT,
        ).pack(anchor="w", padx=12, pady=(10, 2))
        self.char_switch_var = ctk.BooleanVar(value=False)
        self.char_switch_cb = ctk.CTkCheckBox(
            chars,
            text="Trocar automaticamente pelos personagens ESTRELA desta instância",
            variable=self.char_switch_var,
            command=self._on_character_switch_changed,
            fg_color=T.PRIMARY,
            hover_color=T.PRIMARY_HOVER,
            border_color=T.BORDER,
            text_color=T.TEXT,
            font=ctk.CTkFont(family=T.FONT_UI, size=12, weight="bold"),
            corner_radius=6,
        )
        self.char_switch_cb.pack(anchor="w", padx=12, pady=(4, 2))
        self.char_switch_help = ctk.CTkLabel(
            chars,
            text="",
            text_color=T.MUTED,
            wraplength=560,
            justify="left",
            anchor="w",
        )
        self.char_switch_help.pack(anchor="w", padx=12, pady=(0, 10))
        self._refresh_character_panel()

        tips = C.card(wrap, fg_color=T.SURFACE_3, corner_radius=12)
        tips.pack(fill="x", padx=6, pady=(10, 6))
        ctk.CTkLabel(
            tips,
            text="Templates de treino",
            font=ctk.CTkFont(family=T.FONT_UI, size=13, weight="bold"),
            text_color=T.TEXT,
        ).pack(anchor="w", padx=12, pady=(10, 4))
        ctk.CTkLabel(
            tips,
            text=(
                "Na cidade na vista do Treino (com zoom por padrão), recorte o hex flutuante de cada campo "
                "(train_menu_barracks / archery / stable / siege) e o botão TREINAR "
                "(train_confirm). Guia: src/assets/pt/LEIA-ME.txt"
            ),
            text_color=T.MUTED,
            wraplength=540,
            justify="left",
            anchor="w",
        ).pack(anchor="w", padx=12, pady=(0, 8))
        self.config_status_label = ctk.CTkLabel(
            tips,
            text="",
            text_color=T.DIM,
            anchor="w",
            wraplength=540,
            justify="left",
        )
        self.config_status_label.pack(anchor="w", padx=12, pady=(0, 12))
        self._refresh_config_panel()

    def _on_character_switch_changed(self) -> None:
        """Liga/desliga a rotação automática pelos personagens ESTRELA."""
        inst = self.selected_instance()
        if not inst:
            return
        bucket = self.config_data.setdefault("instances", {}).setdefault(inst.name, {})
        bucket["switch_characters"] = bool(self.char_switch_var.get())
        bucket.setdefault("switch_wait_s", 120)
        save_config(self.config_data)
        self.append_log(
            inst.name,
            "Troca automática de personagens ESTRELA: "
            + (
                "LIGADA (avatar → Configurações → Personagens; volta ao primeiro "
                "e encerra a instância)."
                if bucket["switch_characters"]
                else "DESLIGADA (processa apenas o personagem ativo)."
            ),
        )
        self._refresh_character_panel()

    def _refresh_character_panel(self) -> None:
        """Atualiza o cartão de personagens para a farm selecionada."""
        var = getattr(self, "char_switch_var", None)
        lbl = getattr(self, "char_switch_help", None)
        if var is None or lbl is None:
            return
        inst = self.selected_instance()
        if not inst:
            var.set(False)
            lbl.configure(
                text="Selecione uma farm para configurar a troca de personagens.",
                text_color=T.DIM,
            )
            return
        bucket = (self.config_data.get("instances") or {}).get(inst.name) or {}
        ensure_characters(bucket)
        on = bool(bucket.get("switch_characters", False))
        var.set(on)
        configured = [
            str(c.get("label") or c.get("discovered_name") or c.get("id"))
            for c in bucket.get("characters") or []
            if c.get("star") or c.get("discovered_name")
        ]
        extra = (
            f"\nJá configurados: {', '.join(configured)}."
            if configured
            else "\nA lista de estrelas é lida do jogo a cada rodada; não precisa marcar slots."
        )
        lbl.configure(
            text=(
                ("LIGADO — " if on else "DESLIGADO — ")
                + "o bot lê avatar → Perfil → Configurações → Personagens e percorre "
                "SÓ os cartões com estrela dourada, na ordem da lista. Em cada um roda "
                "o ciclo completo; ao terminar, reativa o primeiro e encerra a instância "
                "(o modo sequencial fecha o emulador e vai para a próxima). "
                "Sem estrela marcada, segue com o personagem ativo."
                + extra
            ),
            text_color=T.TEXT if on else T.MUTED,
        )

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
            text_color=T.MUTED,
            anchor="w",
            wraplength=520,
        ).pack(anchor="w")

    def _build_gather_module(self, parent) -> None:
        """Aba Coletas: recursos (Comida/Madeira/Pedra/Ouro), nível e hibernação."""
        from src.vision.gather_ui import (
            GATHER_RESOURCE_LABELS,
            GATHER_RESOURCES,
            normalize_gather_queues,
        )

        wrap = ctk.CTkScrollableFrame(parent, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=8, pady=8)

        C.module_header(
            wrap,
            "Coletas no mapa",
            None,
            badge="Filas",
            badge_color=T.BLUE,
        )

        # As bolhas da cidade são um módulo separado (Bot → Central → Módulos).
        # Explica também que cada linha abaixo é UMA fila de marcha.
        note = ctk.CTkFrame(wrap, fg_color=T.SURFACE_2, corner_radius=12)
        note.pack(fill="x", padx=6, pady=(0, 4))
        ctk.CTkLabel(
            note,
            text=(
                "Cada linha é uma fila de marcha: marque a fila, escolha o recurso e "
                "o nível. Pode repetir o mesmo recurso em filas diferentes (ex.: "
                "3× Madeira) — cada fila marcada envia 1 marcha. As bolhas da cidade "
                "são o módulo “Coleta cidade” (Central → Módulos) e vêm ligadas; "
                "1 toque coleta todas as bolhas do mesmo recurso."
            ),
            text_color=T.MUTED,
            justify="left",
            anchor="w",
            wraplength=545,
        ).pack(anchor="w", padx=14, pady=8)

        self._gather_res_by_label = {GATHER_RESOURCE_LABELS[r]: r for r in GATHER_RESOURCES}
        self.gather_rows = []  # type: ignore[attr-defined]
        self._suppress_gather_persist = False
        self._suppress_hibernate_persist = False
        self._gather_ui_farm: str | None = None

        # ---------------------------------------------------------- recursos
        res_card = C.card(wrap, fg_color=T.SURFACE_2, corner_radius=14)
        res_card.pack(fill="x", padx=6, pady=(0, 6))
        res_inner = ctk.CTkFrame(res_card, fg_color="transparent")
        res_inner.pack(fill="x", padx=14, pady=8)
        C.section_title(
            res_inner,
            "Filas de coleta (cada fila = 1 marcha)",
            None,
        ).pack(fill="x", anchor="w")

        head = ctk.CTkFrame(res_inner, fg_color="transparent")
        head.pack(fill="x", padx=6, pady=(8, 2))
        head_font = ctk.CTkFont(family=T.FONT_UI, size=11, weight="bold")
        ctk.CTkLabel(head, text="FILA", text_color=T.MUTED, font=head_font).pack(
            side="left", padx=(12, 0)
        )
        ctk.CTkLabel(head, text="RECURSO", text_color=T.MUTED, font=head_font).pack(
            side="left", padx=(54, 0)
        )
        ctk.CTkLabel(head, text="NÍVEL", text_color=T.MUTED, font=head_font).pack(
            side="left", padx=(96, 0)
        )

        queues = normalize_gather_queues(self._gather_queues_source())
        labels = [GATHER_RESOURCE_LABELS.get(r, r) for r in GATHER_RESOURCES]
        for i, q in enumerate(queues):
            row = ctk.CTkFrame(res_inner, fg_color=T.SURFACE_3, corner_radius=10)
            row.pack(fill="x", padx=4, pady=2)
            enabled = ctk.BooleanVar(value=bool(q.get("enabled")))
            ctk.CTkCheckBox(
                row,
                text=f"Fila {i + 1}",
                variable=enabled,
                width=88,
                command=self._on_gather_queue_changed,
                fg_color=T.GREEN,
                hover_color=T.GREEN_DARK,
                border_color=T.BORDER,
                text_color=T.TEXT,
                font=ctk.CTkFont(family=T.FONT_UI, size=13, weight="bold"),
            ).pack(side="left", padx=(10, 6), pady=7)
            res_key = str(q.get("resource", "food"))
            res_label = GATHER_RESOURCE_LABELS.get(res_key, labels[0])
            res_var = ctk.StringVar(value=res_label)
            res_menu = ctk.CTkOptionMenu(
                row,
                values=labels,
                variable=res_var,
                width=140,
                height=30,
                command=lambda _v: self._on_gather_queue_changed(),
                fg_color=T.SURFACE_2,
                button_color=T.SURFACE_HOVER,
                button_hover_color=T.BORDER,
                dropdown_fg_color=T.SURFACE_2,
                dropdown_hover_color=T.SURFACE_3,
                corner_radius=8,
            )
            res_menu.pack(side="left", padx=(0, 10))
            ctk.CTkLabel(row, text="Nível", text_color=T.MUTED).pack(side="left")
            lvl = max(1, min(12, int(q.get("level", 1))))
            lvl_var = ctk.StringVar(value=str(lvl))
            lvl_menu = ctk.CTkOptionMenu(
                row,
                values=[str(n) for n in range(1, 13)],
                variable=lvl_var,
                width=72,
                height=30,
                command=lambda _v: self._on_gather_queue_changed(),
                fg_color=T.SURFACE_2,
                button_color=T.SURFACE_HOVER,
                button_hover_color=T.BORDER,
                dropdown_fg_color=T.SURFACE_2,
                dropdown_hover_color=T.SURFACE_3,
                corner_radius=8,
            )
            lvl_menu.pack(side="left", padx=(8, 0))
            self.gather_rows.append(
                {
                    "enabled": enabled,
                    "resource_var": res_var,
                    "resource_menu": res_menu,
                    "level": lvl_var,
                    "lvl_menu": lvl_menu,
                }
            )

        self.gather_status = ctk.CTkLabel(
            res_inner,
            text="",
            text_color=T.DIM,
            anchor="w",
            wraplength=520,
            justify="left",
        )
        self.gather_status.pack(anchor="w", padx=4, pady=(6, 2))

        self._refresh_gather_panel()

    def _build_hibernate_module(self, parent) -> None:
        """Aba Hibernação: faixa de pausa sorteada (mín–máx) + ordem do ciclo."""
        wrap = ctk.CTkScrollableFrame(parent, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=8, pady=8)

        C.module_header(
            wrap,
            "Hibernação / pausa entre rodadas",
            "O tempo é sorteado a cada rodada dentro da faixa escolhida.",
            badge="sorteio",
            badge_color=T.BLUE,
        )

        card = C.card(wrap, fg_color=T.SURFACE_2, corner_radius=14)
        card.pack(fill="x", padx=6, pady=(0, 6))
        inner = ctk.CTkFrame(card, fg_color="transparent")
        inner.pack(fill="x", padx=14, pady=10)
        C.section_title(
            inner,
            "Faixa de hibernação",
            "No modo sequencial o emulador é fechado ao final de cada instância; "
            "depois de todas, o bot sorteia um tempo entre o mínimo e o máximo e "
            "espera com os emuladores fechados. Use 0 para desligar.",
            wrap=520,
        ).pack(fill="x", anchor="w")

        row = ctk.CTkFrame(inner, fg_color="transparent")
        row.pack(fill="x", padx=4, pady=(10, 2))
        ctk.CTkLabel(
            row,
            text="Hibernar entre",
            text_color=T.TEXT_SOFT,
            font=ctk.CTkFont(family=T.FONT_UI, size=13, weight="bold"),
        ).pack(side="left")
        self.hibernate_minutes = ctk.StringVar(value="5")
        self.hibernate_entry = ctk.CTkEntry(
            row,
            textvariable=self.hibernate_minutes,
            width=72,
            height=32,
            justify="center",
            font=ctk.CTkFont(family=T.FONT_UI, size=14, weight="bold"),
        )
        self.hibernate_entry.pack(side="left", padx=(10, 6))
        ctk.CTkLabel(row, text="e", text_color=T.MUTED).pack(side="left")
        self.hibernate_max_minutes = ctk.StringVar(value="10")
        self.hibernate_max_entry = ctk.CTkEntry(
            row,
            textvariable=self.hibernate_max_minutes,
            width=72,
            height=32,
            justify="center",
            font=ctk.CTkFont(family=T.FONT_UI, size=14, weight="bold"),
        )
        self.hibernate_max_entry.pack(side="left", padx=(6, 6))
        ctk.CTkLabel(row, text="minutos", text_color=T.MUTED).pack(side="left")
        for entry in (self.hibernate_entry, self.hibernate_max_entry):
            entry.bind("<FocusOut>", self._on_hibernate_focus_out)
            entry.bind("<Return>", self._on_hibernate_focus_out)
        self.hibernate_minutes.trace_add("write", self._on_hibernate_var_changed)
        self.hibernate_max_minutes.trace_add("write", self._on_hibernate_var_changed)

        self.hibernate_hint = ctk.CTkLabel(
            inner,
            text="",
            text_color=T.MUTED,
            anchor="w",
            justify="left",
            wraplength=520,
        )
        self.hibernate_hint.pack(anchor="w", padx=4, pady=(8, 0))
        self._refresh_hibernate_ui()

        cycle_card = C.card(wrap, fg_color=T.SURFACE_2, corner_radius=14)
        cycle_card.pack(fill="x", padx=6, pady=(0, 6))
        cyc = ctk.CTkFrame(cycle_card, fg_color="transparent")
        cyc.pack(fill="x", padx=14, pady=10)
        C.section_title(
            cyc,
            "Ordem do ciclo",
            "Aliança → Coleta cidade → Treino → Hospital → Missões → VIP/Taverna "
            "→ Construções → Pesquisa → Coleta (mapa).",
            wrap=520,
        ).pack(fill="x", anchor="w")
        ctk.CTkLabel(
            cyc,
            text=(
                "Verificação/captcha e pop-ups entram antes como segurança (e a "
                "verificação é conferida de novo entre as fases). Hospital, Missões "
                "e VIP/Taverna rodam na vista normal; Construções e Pesquisa usam "
                "zoom e ficam juntos no fim da cidade. Escoteiros e Bárbaros vêm "
                "antes da Coleta. No modo sequencial, ao terminar a coleta a "
                "instância é fechada e o bot passa para a próxima; depois de todas, "
                "cumpre a hibernação sorteada."
            ),
            text_color=T.MUTED,
            anchor="w",
            justify="left",
            wraplength=520,
        ).pack(anchor="w", padx=4, pady=(8, 0))

    def _gather_queues_source(self) -> Any:
        inst = self.selected_instance()
        if not inst:
            return self.config_data.get("gather_queues")
        bucket = (self.config_data.get("instances") or {}).get(inst.name) or {}
        ensure_characters(bucket)
        char = active_character(bucket)
        return char.get("gather_queues") or bucket.get("gather_queues") or self.config_data.get(
            "gather_queues"
        )

    def _gather_queues_from_ui(self) -> list[dict[str, Any]]:
        from src.vision.gather_ui import normalize_gather_queues

        rows = getattr(self, "gather_rows", None) or []
        if not rows:
            return normalize_gather_queues(self._gather_queues_source())
        raw: list[dict[str, Any]] = []
        for row in rows:
            res_var = row.get("resource_var")
            label = str(res_var.get()) if res_var is not None else ""
            res = self._gather_res_by_label.get(label, "food")
            try:
                lvl = int(row["level"].get())
            except (TypeError, ValueError):
                lvl = 1
            raw.append(
                {
                    "enabled": bool(row["enabled"].get()),
                    "resource": res,
                    "level": max(1, min(12, lvl)),
                }
            )
        return normalize_gather_queues(raw)

    def _on_gather_queue_changed(self) -> None:
        if getattr(self, "_suppress_gather_persist", False):
            return
        self._persist_gather_queues()
        self._update_gather_status_label()
        self._refresh_readiness()

    def _persist_gather_queues(self) -> None:
        if getattr(self, "_suppress_gather_persist", False):
            return
        if not getattr(self, "gather_rows", None):
            return
        inst = self.selected_instance()
        if not inst:
            return
        if getattr(self, "_gather_ui_farm", None) != inst.name:
            return
        queues = self._gather_queues_from_ui()
        bucket = self.config_data.setdefault("instances", {}).setdefault(inst.name, {})
        ensure_characters(bucket)
        char = active_character(bucket)
        char["gather_queues"] = queues
        bucket["gather_queues"] = queues
        self.config_data["gather_queues"] = queues
        save_config(self.config_data)

    def _reload_gather_queues_from_disk(self) -> None:
        inst = self.selected_instance()
        if not inst:
            return
        try:
            disk = load_config()
        except Exception:
            return
        disk_bucket = (disk.get("instances") or {}).get(inst.name)
        if not isinstance(disk_bucket, dict):
            return
        mem = self.config_data.setdefault("instances", {}).setdefault(inst.name, {})
        if disk_bucket.get("gather_queues"):
            mem["gather_queues"] = list(disk_bucket["gather_queues"])
        ensure_characters(mem)
        for dch in disk_bucket.get("characters") or []:
            did = dch.get("id")
            for mch in mem.get("characters") or []:
                if mch.get("id") == did and dch.get("gather_queues"):
                    mch["gather_queues"] = list(dch["gather_queues"])
                    break

    def _refresh_gather_panel(self) -> None:
        rows = getattr(self, "gather_rows", None)
        if not rows:
            return
        from src.vision.gather_ui import GATHER_RESOURCE_LABELS, normalize_gather_queues

        self._reload_gather_queues_from_disk()
        queues = normalize_gather_queues(self._gather_queues_source())
        self._suppress_gather_persist = True
        try:
            for i, row in enumerate(rows):
                q = queues[i] if i < len(queues) else {
                    "enabled": False,
                    "resource": "food",
                    "level": 1,
                }
                row["enabled"].set(bool(q.get("enabled")))
                res_key = str(q.get("resource", "food"))
                label = GATHER_RESOURCE_LABELS.get(res_key, res_key)
                res_var = row.get("resource_var")
                if res_var is not None:
                    res_var.set(label)
                lvl = str(max(1, min(12, int(q.get("level", 1)))))
                row["level"].set(lvl)
                try:
                    row["lvl_menu"].set(lvl)
                except Exception:
                    pass
            inst = self.selected_instance()
            self._gather_ui_farm = inst.name if inst else None
        finally:
            self._suppress_gather_persist = False
        self._refresh_hibernate_ui()
        self._update_gather_status_label()

    def _update_gather_status_label(self) -> None:
        lbl = getattr(self, "gather_status", None)
        if lbl is None:
            return
        from src.vision.gather_ui import GATHER_RESOURCE_LABELS, enabled_gather_queues

        queues = self._gather_queues_from_ui()
        active = enabled_gather_queues({"gather_queues": queues})
        inst = self.selected_instance()
        name = inst.display_name if inst else "—"
        if not active:
            lbl.configure(
                text=(
                    f"Farm: {name} — nenhuma fila marcada. "
                    "Marque ao menos uma fila (cada fila = 1 marcha)."
                ),
                text_color=T.AMBER,
            )
            return
        parts: list[str] = []
        for i, q in enumerate(queues, start=1):
            if not q.get("enabled"):
                continue
            res = GATHER_RESOURCE_LABELS.get(q["resource"], q["resource"])
            parts.append(f"Fila {i}: {res} T{q['level']}")
        lbl.configure(
            text=(
                f"Farm: {name} — {len(active)} fila(s) marcada(s): "
                f"{', '.join(parts)}. Cada fila envia 1 marcha."
            ),
            text_color=T.GREEN,
        )

    # ----------------------------------------------------------- hibernação
    def _saved_hibernate_minutes(self) -> float:
        try:
            value = float(self.config_data.get("gather_hibernate_minutes", 0) or 0)
        except (TypeError, ValueError):
            value = 0.0
        return max(0.0, min(720.0, value))

    def _saved_hibernate_max_minutes(self) -> float:
        raw = self.config_data.get("gather_hibernate_max_minutes")
        if raw is None:
            return self._saved_hibernate_minutes()
        try:
            value = float(raw or 0)
        except (TypeError, ValueError):
            return self._saved_hibernate_minutes()
        return max(0.0, min(720.0, value))

    @staticmethod
    def _parse_hibernate_text(raw: Any) -> float | None:
        text = str(raw or "").strip().replace(",", ".")
        if not text:
            return None
        try:
            value = float(text)
        except ValueError:
            return None
        return max(0.0, min(720.0, value))

    def _hibernate_range_from_ui(self) -> tuple[float, float] | None:
        """(mínimo, máximo) lidos dos campos; None se algum estiver inválido."""
        var = getattr(self, "hibernate_minutes", None)
        if var is None:
            return None
        low = self._parse_hibernate_text(var.get())
        if low is None:
            return None
        max_var = getattr(self, "hibernate_max_minutes", None)
        if max_var is None:
            return (low, low)
        high = self._parse_hibernate_text(max_var.get())
        if high is None:
            return None
        if high < low:
            low, high = high, low
        return (low, high)

    def _hibernate_minutes_from_ui(self) -> float:
        parsed = self._hibernate_range_from_ui()
        return parsed[0] if parsed is not None else self._saved_hibernate_minutes()

    @staticmethod
    def _format_hibernate(minutes: float) -> str:
        whole = int(round(minutes))
        if abs(minutes - whole) < 1e-9:
            return str(whole)
        return f"{minutes:g}".replace(".", ",")

    def _apply_hibernate_range(self, low: float, high: float, *, save: bool) -> None:
        from src.config import save_config as _save

        low = max(0.0, min(720.0, float(low)))
        high = max(0.0, min(720.0, float(high)))
        if high < low:
            low, high = high, low
        old_low = self.config_data.get("gather_hibernate_minutes")
        old_high = self.config_data.get("gather_hibernate_max_minutes")
        self.config_data["gather_hibernate_minutes"] = low
        self.config_data["gather_hibernate_max_minutes"] = high
        if save and (old_low != low or old_high != high):
            _save(self.config_data)
        self._update_hibernate_hint()

    def _on_hibernate_var_changed(self, *_args) -> None:
        if getattr(self, "_suppress_hibernate_persist", False):
            return
        var = getattr(self, "hibernate_minutes", None)
        if var is None:
            return
        parsed = self._hibernate_range_from_ui()
        if parsed is None:
            # Campo vazio ou texto inválido durante a digitação: só avisa.
            self._update_hibernate_hint(draft_invalid=True)
            return
        self._apply_hibernate_range(parsed[0], parsed[1], save=True)

    def _on_hibernate_focus_out(self, _event=None) -> None:
        var = getattr(self, "hibernate_minutes", None)
        if var is None:
            return
        max_var = getattr(self, "hibernate_max_minutes", None)
        parsed = self._hibernate_range_from_ui()
        if parsed is None:
            low = self._parse_hibernate_text(var.get())
            high = (
                self._parse_hibernate_text(max_var.get())
                if max_var is not None
                else low
            )
            if low is None:
                low = self._saved_hibernate_minutes()
            if high is None:
                high = self._saved_hibernate_max_minutes()
            if high < low:
                low, high = high, low
            parsed = (low, high)
        self._suppress_hibernate_persist = True
        try:
            var.set(self._format_hibernate(parsed[0]))
            if max_var is not None:
                max_var.set(self._format_hibernate(parsed[1]))
        finally:
            self._suppress_hibernate_persist = False
        self._apply_hibernate_range(parsed[0], parsed[1], save=True)

    def _refresh_hibernate_ui(self) -> None:
        var = getattr(self, "hibernate_minutes", None)
        if var is None:
            return
        low = self._saved_hibernate_minutes()
        high = self._saved_hibernate_max_minutes()
        if high < low:
            low, high = high, low
        self._suppress_hibernate_persist = True
        try:
            var.set(self._format_hibernate(low))
            max_var = getattr(self, "hibernate_max_minutes", None)
            if max_var is not None:
                max_var.set(self._format_hibernate(high))
        finally:
            self._suppress_hibernate_persist = False
        self._update_hibernate_hint()

    def _update_hibernate_hint(self, *, draft_invalid: bool = False) -> None:
        import time as _time

        lbl = getattr(self, "hibernate_hint", None)
        if lbl is None:
            return
        if draft_invalid:
            lbl.configure(
                text=(
                    "Digite números (minutos, 0 a 720). Se o mínimo passar do "
                    "máximo, o bot troca a ordem."
                ),
                text_color=T.AMBER,
            )
            return
        parsed = self._hibernate_range_from_ui()
        if parsed is None:
            low = self._saved_hibernate_minutes()
            high = self._saved_hibernate_max_minutes()
        else:
            low, high = parsed
        seq = bool(self.config_data.get("sequential_instances", True))
        if high <= 0:
            lbl.configure(
                text=(
                    "Desligado — o bot repete as rodadas sem pausa entre elas."
                    if seq
                    else "Desligado — o bot verifica as coletas ativas a cada ciclo, "
                    "sem pausa."
                ),
                text_color=T.MUTED,
            )
            return
        if high > low:
            range_txt = (
                f"um tempo aleatório entre {self._format_hibernate(low)} e "
                f"{self._format_hibernate(high)} min"
            )
            chosen = (low + high) / 2.0
        else:
            range_txt = f"{self._format_hibernate(high)} min fixos"
            chosen = high
        resume = _time.strftime(
            "%H:%M", _time.localtime(_time.time() + chosen * 60.0)
        )
        if seq:
            text = (
                f"Ligado — a cada rodada sorteia {range_txt}; depois de todas as "
                "instâncias, fecha os emuladores e espera "
                f"(ex.: retomaria às {resume})."
            )
        else:
            text = (
                f"Ligado — a cada coleta sorteia {range_txt} de pausa "
                f"(ex.: retomaria às {resume})."
            )
        lbl.configure(text=text, text_color=T.GREEN)

    def _build_buildings_module(self, parent) -> None:
        """Aba Construções: marcação de prédios + status de pré-requisitos."""
        head = ctk.CTkFrame(parent, fg_color="transparent")
        head.pack(side="top", fill="x", padx=8, pady=(8, 4))
        ctk.CTkLabel(
            head,
            text="Marcar construções da cidade",
            font=ctk.CTkFont(family=T.FONT_UI, size=16, weight="bold"),
            text_color=T.GOLD,
            anchor="w",
        ).pack(anchor="w", padx=4, pady=(2, 2))
        ctk.CTkLabel(
            head,
            text=(
                "Marque a Prefeitura para o módulo Construções, a Academia para Pesquisa, "
                "o Hospital para Curar e o Campo de escoteiros para Escoteiros. "
                "Marque e rode no MESMO zoom do módulo."
            ),
            text_color=T.MUTED,
            anchor="w",
            wraplength=560,
            justify="left",
        ).pack(fill="x", padx=4, pady=(0, 6))
        self.buildings_status = ctk.CTkLabel(
            head, text="", text_color=T.MUTED, anchor="w"
        )
        self.buildings_status.pack(fill="x", padx=4, pady=(0, 4))

        actions = ctk.CTkFrame(head, fg_color="transparent")
        actions.pack(fill="x", padx=4, pady=(0, 8))
        ctk.CTkButton(
            actions,
            text="Marcar prédios",
            width=150,
            height=36,
            command=self.calibrate_selected,
            fg_color=T.GREEN,
            hover_color=T.GREEN_DARK,
            font=ctk.CTkFont(family=T.FONT_UI, weight="bold"),
            corner_radius=10,
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            actions,
            text="Marcar campo de treino",
            width=190,
            height=36,
            command=self.calibrate_train_fields,
            fg_color=T.GREEN_DARK,
            hover_color=T.GREEN,
            corner_radius=10,
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            actions,
            text="Limpar todas as marcas",
            width=180,
            height=36,
            command=self._clear_all_marks,
            fg_color=T.SURFACE_3,
            hover_color=T.RED_DARK,
            corner_radius=10,
        ).pack(side="left")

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
            fg_color=T.SURFACE_3,
        ).pack(side="left")
        ctk.CTkLabel(
            head,
            text="Marcar construções — módulo usa zoom (marque com zoom ligado).",
            text_color=T.MUTED,
            anchor="w",
        ).pack(fill="x", padx=4, pady=(0, 4))

        slots = ctk.CTkScrollableFrame(
            parent,
            label_text="Slots das construções",
            fg_color=T.SURFACE_2,
            corner_radius=12,
            border_width=1,
            border_color=T.BORDER,
            label_fg_color=T.SURFACE_3,
            label_text_color=T.GOLD,
        )
        slots.pack(side="top", fill="both", expand=True, padx=8, pady=(0, 8))
        self.slot_labels.clear()
        for name in BUILDINGS:
            line = ctk.CTkFrame(slots, fg_color="transparent")
            line.pack(fill="x", padx=6, pady=3)
            lbl = ctk.CTkLabel(
                line,
                text=f"○  {building_label(name)}",
                anchor="w",
                text_color=T.MUTED,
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

    def _train_tiers_source(self) -> dict[str, Any]:
        """Config efetiva da farm (personagem ativo) para ler/gravar train_tiers."""
        inst = self.selected_instance()
        if not inst:
            return self.config_data
        bucket = (self.config_data.get("instances") or {}).get(inst.name) or {}
        ensure_characters(bucket)
        char = active_character(bucket)
        char_tiers = char.get("train_tiers")
        if isinstance(char_tiers, dict) and char_tiers:
            return char
        bucket_tiers = bucket.get("train_tiers")
        if isinstance(bucket_tiers, dict) and bucket_tiers:
            return bucket
        return char if isinstance(char_tiers, dict) else bucket

    def _reload_train_tiers_from_disk(self) -> None:
        """Garante que train_tiers salvos no config.json voltem para a memória."""
        inst = self.selected_instance()
        if not inst:
            return
        try:
            disk = load_config()
        except Exception:
            return
        disk_bucket = (disk.get("instances") or {}).get(inst.name)
        if not isinstance(disk_bucket, dict):
            return
        mem = self.config_data.setdefault("instances", {}).setdefault(inst.name, {})
        if disk_bucket.get("train_tiers"):
            mem["train_tiers"] = dict(disk_bucket["train_tiers"])
        if disk_bucket.get("train_tier_points"):
            mem["train_tier_points"] = list(disk_bucket["train_tier_points"])
        ensure_characters(mem)
        for dch in disk_bucket.get("characters") or []:
            did = dch.get("id")
            for mch in mem.get("characters") or []:
                if mch.get("id") != did:
                    continue
                if dch.get("train_tiers"):
                    mch["train_tiers"] = dict(dch["train_tiers"])
                if dch.get("train_tier_points"):
                    mch["train_tier_points"] = list(dch["train_tier_points"])
                break

    def _refresh_train_tier_vars(self) -> None:
        vars_map = getattr(self, "train_tier_vars", None)
        if not vars_map:
            return
        from src.vision.train_ui import preferred_train_tiers

        self._reload_train_tiers_from_disk()
        current = preferred_train_tiers(self._train_tiers_source())
        self._suppress_tier_persist = True
        try:
            for building, var in vars_map.items():
                value = f"T{current.get(building, 1)}"
                var.set(value)
                menu = (getattr(self, "train_tier_menus", {}) or {}).get(building)
                if menu is not None:
                    try:
                        menu.set(value)
                    except Exception:
                        pass
            inst = self.selected_instance()
            self._train_tiers_ui_farm = inst.name if inst else None
        finally:
            self._suppress_tier_persist = False

    def _on_train_tier_changed(self, building: str) -> None:
        if getattr(self, "_suppress_tier_persist", False):
            return
        self._persist_train_tiers()
        from src.vision.train_ui import TRAIN_UNIT_LABELS

        var = (getattr(self, "train_tier_vars", {}) or {}).get(building)
        tier = var.get() if var is not None else "?"
        unit = TRAIN_UNIT_LABELS.get(building, building)
        self.append_log("app", f"Treino: {unit} → {tier}")

    def _persist_train_tiers(self) -> None:
        if getattr(self, "_suppress_tier_persist", False):
            return
        vars_map = getattr(self, "train_tier_vars", None)
        if not vars_map:
            return
        inst = self.selected_instance()
        if not inst:
            return
        # Não grava defaults T1 antes de carregar o que estava salvo para esta farm
        if getattr(self, "_train_tiers_ui_farm", None) != inst.name:
            return
        from src.vision.train_ui import clamp_train_tier

        tiers: dict[str, int] = {}
        for building, var in vars_map.items():
            raw = str(var.get() or "T1").upper().replace("T", "")
            tiers[building] = clamp_train_tier(raw, 1)
        bucket = self.config_data.setdefault("instances", {}).setdefault(inst.name, {})
        ensure_characters(bucket)
        char = active_character(bucket)
        char["train_tiers"] = dict(tiers)
        bucket["train_tiers"] = dict(tiers)
        save_config(self.config_data)

    def _refresh_train_panel(self) -> None:
        self._refresh_readiness()
        self._refresh_train_zoom_ui()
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

    def _refresh_config_panel(self) -> None:
        lbl = getattr(self, "config_status_label", None)
        if lbl is None:
            return
        inst = self.selected_instance()
        if not inst:
            lbl.configure(text="Selecione uma farm à esquerda.", text_color=T.DIM)
            return
        from src.paths import ASSETS
        from src.vision.inventory import CRITICAL_TEMPLATES, template_status
        from src.vision.matcher import TemplateMatcher

        lang = str(self.config_data.get("game_language") or "pt")
        asset_dir = ASSETS / lang
        needed = (
            "train_menu_barracks",
            "train_menu_archery",
            "train_menu_stable",
            "train_menu_siege",
            "train_confirm",
        )
        present = sum(1 for n in needed if (asset_dir / f"{n}.png").exists())
        matcher = TemplateMatcher(
            lang, float(self.config_data.get("match_threshold", 0.82))
        )
        critical = template_status(matcher, CRITICAL_TEMPLATES)
        missing = ", ".join(critical.missing[:6]) + ("…" if len(critical.missing) > 6 else "")
        lbl.configure(
            text=(
                f"Farm: {inst.display_name} ({inst.serial}) · {inst.resolution_label}\n"
                f"Templates de treino: {present}/{len(needed)} · "
                f"críticos: {critical.ratio} em assets/{lang}/"
                + (f"\nFaltam: {missing}" if missing else "")
            ),
            text_color=T.GREEN if critical.ok and present == len(needed) else T.AMBER,
        )

    def wake_screen(self) -> None:
        """Acorda/desbloqueia a tela do emulador manualmente (caso o auto falhe)."""
        inst = self.selected_instance()
        if not inst:
            self.append_log("app", "Selecione uma farm antes de acordar a tela.")
            return

        def work() -> None:
            try:
                device = self._device_for(inst)
                device.connect()
                result = device.wake_up()
                self.after(0, lambda: self.append_log(inst.name, f"Acordar tela: {result}"))
            except Exception as exc:
                self.after(
                    0,
                    lambda exc=exc: self.append_log(inst.name, f"Acordar tela falhou: {exc}"),
                )

        threading.Thread(target=work, daemon=True).start()

    def run_probe(self) -> None:
        """Teste seco: captura a tela e loga o que a visão enxerga (sem clicar)."""
        inst = self.selected_instance()
        if not inst:
            self.append_log("app", "Selecione uma farm antes do teste seco.")
            return
        self.append_log(inst.name, "Teste seco: capturando tela (nenhum clique)...")

        def work() -> None:
            try:
                from src.vision.diagnose import diagnose_screenshot
                from src.vision.matcher import TemplateMatcher

                device = self._device_for(inst)
                device.connect()
                if not device.is_online():
                    raise AdbError("instância offline")
                shot = device.screenshot()
                from src.vision.screen_state import is_black_frame

                if is_black_frame(shot):
                    import time as _time

                    self.append_log(
                        inst.name,
                        "Tela preta — possível bloqueio de tela. Tentando acordar...",
                    )
                    self.append_log(inst.name, device.wake_up())
                    _time.sleep(2.0)
                    shot = device.screenshot()
                matcher = TemplateMatcher(
                    str(self.config_data.get("game_language", "pt")),
                    float(self.config_data.get("match_threshold", 0.82)),
                )
                instance_cfg = (self.config_data.get("instances") or {}).get(inst.name) or {}
                lines = diagnose_screenshot(shot, matcher, self.config_data, instance_cfg)
                self.after(0, lambda: [self.append_log(inst.name, line) for line in lines])
            except Exception as exc:
                self.after(
                    0, lambda exc=exc: self.append_log(inst.name, f"Teste seco falhou: {exc}")
                )

        threading.Thread(target=work, daemon=True).start()

    def run_doctor(self) -> None:
        """Roda o checklist do primeiro uso e joga o resultado no console da GUI."""
        from src.doctor import format_report, run_doctor

        self.append_log("app", "Rodando diagnóstico (LDPlayer, ADB, jogo, templates)...")

        def work() -> None:
            try:
                lines, problems = run_doctor(self.config_data, deep=True)
                report = format_report(lines, problems)
            except Exception as exc:
                report = [f"[FALHA] diagnóstico: {exc}"]
            self.after(0, lambda: [self.append_log("doctor", line) for line in report])

        threading.Thread(target=work, daemon=True).start()

    def _clear_train_marks(self) -> None:
        """Remove só as marcas dos 4 campos de treino + lugar vazio."""
        inst = self.selected_instance()
        if not inst:
            self.append_log("app", "Selecione uma conta antes.")
            return
        bucket = self.config_data.setdefault("instances", {}).setdefault(inst.name, {})
        ensure_characters(bucket)
        char = active_character(bucket)
        points = dict(char.get("building_points") or bucket.get("building_points") or {})
        for name in TRAIN_BUILDINGS:
            points.pop(name, None)
        char["building_points"] = points
        bucket["building_points"] = dict(points)
        ui = dict(bucket.get("ui_points") or {})
        ui.pop("empty_click", None)
        bucket["ui_points"] = ui
        save_config(self.config_data)
        self._refresh_train_panel()
        self.append_log(inst.name, "Marcações de treino limpas (campos + lugar vazio).")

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
                    text_color=T.GREEN,
                )
            else:
                lbl.configure(
                    text=f"○  {building_label(name)}  — vazio",
                    text_color=T.MUTED,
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
        if not hasattr(self, "farm_menu"):
            return
        self.instance_enabled.clear()
        self.instances = parse_emulator_instances(self.config_data)
        stored = self.config_data.setdefault("instances", {})
        label_to_name: dict[str, str] = {}
        if not self.instances:
            self._farm_label_to_name = {}
            try:
                self.farm_menu.configure(values=["—"])
                self.farm_var.set("—")
                self.farm_info.configure(text="Nenhuma instância LDPlayer encontrada")
            except Exception:
                pass
            return
        if not self.selected_name.get() or not any(
            i.name == self.selected_name.get() for i in self.instances
        ):
            self.selected_name.set(self.instances[0].name)
        labels: list[str] = []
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
                    "switch_wait_s": 120,
                    "characters": [],
                },
            )
            ensure_characters(stored[inst.name])
            var = ctk.BooleanVar(value=bool(stored[inst.name].get("enabled", True)))
            self.instance_enabled[inst.name] = var
            label = str(stored[inst.name].get("label", inst.display_name))
            display = label
            if display in label_to_name:
                display = f"{label} ({inst.name})"
            suffix = 2
            base = display
            while display in label_to_name:
                display = f"{base} #{suffix}"
                suffix += 1
            label_to_name[display] = inst.name
            labels.append(display)
        self._farm_label_to_name = label_to_name
        names_to_label = {name: label for label, name in label_to_name.items()}
        current = self.selected_name.get()
        try:
            self.farm_menu.configure(values=labels)
            self.farm_var.set(names_to_label.get(current, labels[0]))
        except Exception:
            pass
        cur_inst = self.selected_instance()
        if cur_inst is not None:
            self.farm_info.configure(
                text=f"{cur_inst.name} · {cur_inst.serial} · {cur_inst.resolution_label}"
            )
        warnings = [i.display_name for i in self.instances if not i.is_landscape]
        rec_w = self.config_data.get("recommended_width", 1280)
        rec_h = self.config_data.get("recommended_height", 720)
        if warnings:
            self.warn_label.configure(
                text=f"Retrato detectado em: {', '.join(warnings)}. Use {rec_w}x{rec_h} paisagem, DPI 240."
            )
        else:
            self.warn_label.configure(
                text=f"Resolução OK ({rec_w}x{rec_h}). Escolha a farm no topo do Bot."
            )
        self._sync_config()
        self._refresh_buildings_panel()
        self._on_select_instance()

    def _on_farm_menu_changed(self, label: str) -> None:
        """Troca a farm selecionada pelo menu do topo (vale para todas as abas)."""
        name = (getattr(self, "_farm_label_to_name", {}) or {}).get(label)
        if not name:
            return
        if self.selected_name.get() == name:
            return
        self.selected_name.set(name)
        self._on_select_instance()

    def _on_select_instance(self) -> None:
        inst = self.selected_instance()
        if not inst:
            return
        bucket = (self.config_data.get("instances") or {}).get(inst.name) or {}
        ensure_characters(bucket)
        char = active_character(bucket)
        if hasattr(self, "farm_info"):
            try:
                self.farm_info.configure(
                    text=f"{inst.name} · {inst.serial} · {inst.resolution_label}"
                )
            except Exception:
                pass
        if hasattr(self, "ch_var"):
            self.ch_var.set(str(int(char.get("city_hall", bucket.get("city_hall", 1)))))
        self.append_log("app", f"Conta selecionada: {inst.name}")
        self._refresh_train_panel()
        self._refresh_train_tier_vars()
        self._refresh_train_tier_cal_status()
        self._refresh_gather_panel()
        self._refresh_config_panel()
        self._refresh_character_panel()
        self._refresh_readiness()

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

    def _tiers_calibrated(self) -> bool:
        """True se há pontos de tier calibrados ou os 5 templates em assets."""
        try:
            src = self._train_tiers_source()
            pts = src.get("train_tier_points") if isinstance(src, dict) else None
            if isinstance(pts, list) and len(pts) >= 5:
                return True
            from src.paths import ASSETS

            asset_dir = ASSETS / str(self.config_data.get("game_language") or "pt")
            return all((asset_dir / f"train_tier_t{i}.png").exists() for i in range(1, 6))
        except Exception:
            return False

    def _current_readiness_checks(self) -> list[Check]:
        """Avalia a prontidão com o estado ATUAL da interface (sem salvar em disco)."""
        from src.engine.modules import MODULES
        from src.vision.matcher import TemplateMatcher

        cfg = dict(self.config_data)
        tasks = dict(cfg.get("tasks") or {})
        for mod in MODULES:
            var = (getattr(self, "module_vars", None) or {}).get(mod.id)
            if var is not None:
                tasks[mod.task] = bool(var.get())
        cfg["tasks"] = tasks

        queues = 0
        try:
            queues = sum(1 for q in self._gather_queues_from_ui() if q.get("enabled"))
        except Exception:
            queues = 0

        matcher = TemplateMatcher(
            str(cfg.get("game_language", "pt")),
            float(cfg.get("match_threshold", 0.82)),
        )
        return evaluate_readiness(
            cfg,
            instance_selected=bool(self.selected_instance()),
            building_points=self._building_points(),
            has_template=matcher.has_template,
            queues_enabled=queues,
            tiers_calibrated=self._tiers_calibrated(),
        )

    def _refresh_readiness(self) -> None:
        panel = getattr(self, "readiness_panel", None)
        if panel is None:
            return
        self._update_cycle_order_hint()
        try:
            checks = self._current_readiness_checks()
        except Exception as exc:
            self.append_log("app", f"Falha ao verificar prontidão: {exc}")
            return
        self._last_checks = checks
        panel.update_checks(checks)
        self._update_next_step(checks)

    def _update_cycle_order_hint(self) -> None:
        """Mostra a ordem ativa (só módulos ligados) na Central."""
        lbl = getattr(self, "order_hint", None)
        if lbl is None:
            return
        try:
            from src.engine.modules import MODULES
            from src.engine.sequence import plan_line

            module_vars = getattr(self, "module_vars", None) or {}
            tasks = {
                mod.task: bool(module_vars[mod.id].get())
                for mod in MODULES
                if mod.id in module_vars
            }
            lbl.configure(text=f"Ordem ativa: {plan_line(tasks)}")
        except Exception:
            pass

    def _update_next_step(self, checks) -> None:
        """Atualiza a linha 'Próximo passo' do hero de controle."""
        label = getattr(self, "next_step_label", None)
        if label is None:
            return
        try:
            inst = self.selected_instance()
            if inst is None:
                text, color = "Selecione uma farm na lista ao lado para começar.", T.AMBER
            else:
                errs = [c for c in checks if c.status == "err"]
                warns = [c for c in checks if c.status == "warn"]
                if errs:
                    c = errs[0]
                    text = f"Próximo passo: {c.label} — {c.detail}"
                    color = T.AMBER
                elif warns:
                    c = warns[0]
                    text = f"Quase pronto: {c.label} — {c.detail}"
                    color = T.MUTED
                else:
                    seq = bool(self.config_data.get("sequential_instances", True))
                    mode = " (1 instância por vez)" if seq else ""
                    text = (
                        f"Tudo pronto em {inst.display_name} — clique em "
                        f"▶▶ Iniciar todas{mode}."
                    )
                    color = T.GREEN
        except Exception:
            text, color = "", T.MUTED
        try:
            label.configure(text=text, text_color=color)
        except Exception:
            pass

    def enable_recommended_modules(self) -> None:
        """Um clique: liga os módulos seguros e os que já têm pré-requisitos prontos."""
        from src.vision.gather_ui import enabled_gather_queues
        from src.vision.matcher import TemplateMatcher

        inst = self.selected_instance()
        if inst is None:
            self.append_log("app", "Selecione uma farm antes de ativar os módulos.")
            return
        points = self._building_points(inst)
        bucket = (self.config_data.get("instances") or {}).get(inst.name) or {}
        ensure_characters(bucket)
        char = active_character(bucket)
        queues = (
            enabled_gather_queues(char)
            or enabled_gather_queues(bucket)
            or enabled_gather_queues(self.config_data)
        )
        matcher = TemplateMatcher(
            str(self.config_data.get("game_language", "pt")),
            float(self.config_data.get("match_threshold", 0.82)),
        )
        marked = sum(1 for n in TRAIN_BUILDINGS if _point_ok(points.get(n)))
        train_tpl = all(
            matcher.has_template(f"train_menu_{s}")
            for s in ("barracks", "archery", "stable", "siege")
        )
        wants = {
            "train": marked > 0 or train_tpl,
            "gather": bool(queues),
            "city_collect": True,
            "alliance": True,
        }
        turned_on: list[str] = []
        for mod_id, var in self.module_vars.items():
            if mod_id == "popups":
                var.set(True)
                continue
            if mod_id in wants:
                var.set(bool(wants[mod_id]))
                if wants[mod_id]:
                    turned_on.append(mod_id)
        self._on_modules_changed()
        self.append_log(
            "app",
            "Módulos recomendados ativados: " + (", ".join(turned_on) or "nenhum"),
        )

    def _recheck_readiness(self) -> None:
        """Botão 'Verificar': reavalia e escreve as pendências no console."""
        self._refresh_readiness()
        checks = getattr(self, "_last_checks", None) or []
        pendencias = checks_to_log(checks)
        for level, message in pendencias:
            self.append_log("pronto", message)
        if not pendencias:
            self.append_log("pronto", "Pronto para rodar: nenhuma pendência encontrada.")
        else:
            self.append_log(
                "pronto",
                f"Pronto para rodar: {len(pendencias)} pendência(s) — corrija antes de iniciar.",
            )

    def _on_modules_changed(self) -> None:
        self._persist_module_flags()
        save_config(self.config_data)
        from src.engine.modules import MODULES

        parts = [
            mod.title
            for mod in MODULES
            if (self.module_vars.get(mod.id) is not None and self.module_vars[mod.id].get())
        ]
        self.append_log(
            "app",
            "Módulos: " + (", ".join(parts) if parts else "nenhum") + ".",
        )
        self._refresh_readiness()

    def _persist_module_flags(self) -> None:
        """Espelha os checkboxes em config['tasks'] — nunca força módulo desligado."""
        from src.engine.modules import MODULES, sync_modules_from_tasks

        module_vars = getattr(self, "module_vars", None) or {}
        if not module_vars:
            return
        tasks = self.config_data.setdefault("tasks", {})
        for mod in MODULES:
            var = module_vars.get(mod.id)
            if var is not None:
                tasks[mod.task] = bool(var.get())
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
            self._persist_gather_queues()
        if hasattr(self, "hibernate_minutes"):
            parsed_range = self._hibernate_range_from_ui()
            if parsed_range is None:
                parsed_range = (
                    self._saved_hibernate_minutes(),
                    self._saved_hibernate_max_minutes(),
                )
            self._apply_hibernate_range(
                parsed_range[0], parsed_range[1], save=False
            )
        self._persist_module_flags()
        self._persist_train_tiers()
        save_config(self.config_data)

    def append_log(self, instance: str, message: str) -> None:
        """Registra uma linha no console (com nível, ícone e cor)."""
        panel = getattr(self, "log_panel", None)
        if panel is None:
            return

        def _write() -> None:
            try:
                panel.append(instance, message)
            except Exception:
                pass

        try:
            self.after(0, _write)
        except RuntimeError:
            _write()

    def _on_log_stats(self, errors: int, warnings: int) -> None:
        """Mostra/oculta o pill de alerta da topbar conforme falhas do log."""
        pill = getattr(self, "alert_pill", None)
        if pill is None:
            return
        try:
            if errors:
                pill.configure(text=f"  ✖ {errors} erro(s)  ", text_color=T.RED)
                pill.pack(side="right", padx=(10, 0))
            elif warnings:
                pill.configure(text=f"  ⚠ {warnings} aviso(s)  ", text_color=T.AMBER)
                pill.pack(side="right", padx=(10, 0))
            else:
                pill.pack_forget()
        except Exception:
            pass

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
            if not online:
                self.append_log(
                    inst.name,
                    "Instância offline — ative o ADB debug (conexão local) no LDPlayer "
                    "e clique Atualizar status.",
                )
            if online:
                shot = device.screenshot()
                from src.vision.screen_state import is_black_frame

                if is_black_frame(shot):
                    self.append_log(
                        inst.name,
                        "Tela preta — possível bloqueio de tela. Tentando acordar...",
                    )
                    self.append_log(inst.name, device.wake_up())
                    import time as _time

                    _time.sleep(2.0)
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

    def _wake_if_black(self, inst: BlueStacksInstance, device: AdbDevice) -> None:
        """Se o screencap vier preto (tela bloqueada), tenta acordar/desbloquear."""
        from src.vision.screen_state import is_black_frame

        try:
            shot = device.screenshot()
            if not is_black_frame(shot):
                return
            self.append_log(
                inst.name, "Tela preta — possível bloqueio. Tentando acordar/desbloquear..."
            )
            self.append_log(inst.name, device.wake_up())
            import time as _time

            _time.sleep(2.0)
        except Exception as exc:
            self.append_log(inst.name, f"Aviso ao acordar tela: {exc}")

    def _capture_city_zoomed(self, inst: BlueStacksInstance, *, zoom: bool = True):
        """Entra na cidade e captura tela. Com zoom=True aplica o zoom do bot."""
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
        self._wake_if_black(inst, device)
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
            self.append_log(inst.name, "Captura da cidade sem zoom do bot...")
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
        """Marca um lugar vazio na MESMA vista do Treino para desmarcar prédios."""
        from src.engine.modules import module_use_zoom

        inst = self.selected_instance()
        if not inst:
            self.append_log("app", "Selecione uma farm na lista.")
            return
        self._sync_config()
        train_zoom = module_use_zoom(self.config_data, "train")
        self.append_log(
            inst.name,
            "Cidade "
            + ("COM zoom do Treino" if train_zoom else "SEM zoom do Treino")
            + ": clique numa grama VAZIA (longe de taberna/prédios). Capturando em 1s...",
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
                array = self._capture_city_zoomed(inst, zoom=train_zoom)
            except Exception as exc:
                def _fail(exc: Exception = exc) -> None:
                    try:
                        self.deiconify()
                    except Exception:
                        pass
                    self.append_log(inst.name, f"Marcar lugar vazio falhou: {exc}")

                self.after(0, _fail)
                return
            self.after(0, lambda: self._open_mark_empty_click_window(inst, array))

        threading.Thread(target=work, daemon=True).start()

    def calibrate_train_tiers(self) -> None:
        """Marca T1…T5 no painel TREINAMENTO (clique na ordem esquerda→direita)."""
        inst = self.selected_instance()
        if not inst:
            self.append_log("app", "Selecione uma farm na lista.")
            return
        self._sync_config()
        self.append_log(
            inst.name,
            "Abra o painel TREINAMENTO no jogo (com os 5 círculos de tier visíveis). Capturando em 2s...",
        )
        try:
            self.withdraw()
        except Exception:
            pass

        def work() -> None:
            import time

            time.sleep(2.0)
            try:
                device = self._device_for(inst)
                device.connect()
                self._wake_if_black(inst, device)
                array = device.screenshot()
            except Exception as exc:
                def _fail(exc: Exception = exc) -> None:
                    try:
                        self.deiconify()
                    except Exception:
                        pass
                    self.append_log(inst.name, f"Calibrar tiers falhou: {exc}")

                self.after(0, _fail)
                return
            self.after(0, lambda: self._open_mark_train_tiers_window(inst, array))

        threading.Thread(target=work, daemon=True).start()

    def _open_mark_train_tiers_window(self, inst: BlueStacksInstance, array) -> None:
        try:
            self.deiconify()
            self.lift()
        except Exception:
            pass
        win = MarkTrainTiersWindow(self, inst, array, self.config_data, self.append_log)
        win.lift()
        win.focus_force()

    def _refresh_train_tier_cal_status(self) -> None:
        lbl = getattr(self, "train_tier_cal_status", None)
        if lbl is None:
            return
        src = self._train_tiers_source()
        pts = src.get("train_tier_points") if isinstance(src, dict) else None
        if isinstance(pts, list) and len(pts) >= 5:
            lbl.configure(text="Ícones T1–T5 calibrados ✓", text_color=T.GREEN)
        else:
            from src.paths import ASSETS

            lang = str(self.config_data.get("game_language") or "pt")
            asset_dir = ASSETS / lang
            n = sum(1 for i in range(1, 6) if (asset_dir / f"train_tier_t{i}.png").exists())
            if n == 5:
                lbl.configure(text="Templates train_tier_t1…t5 OK", text_color=T.GREEN)
            elif n > 0:
                lbl.configure(text=f"Templates tier {n}/5 — complete ou calibre", text_color=T.AMBER)
            else:
                lbl.configure(text="Usando layout padrão (calibre se errar)", text_color=T.AMBER)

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
                def _fail(exc: Exception = exc) -> None:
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
        for attr in ("status_pill", "hero_badge"):
            pill = getattr(self, attr, None)
            if pill is None:
                continue
            try:
                if running:
                    pill.configure(text="  rodando  ", fg_color=T.GREEN, text_color="#042A1C")
                else:
                    pill.configure(text="  parado  ", fg_color=T.tint(T.MUTED), text_color=T.MUTED)
            except Exception:
                pass
        dot = getattr(self, "side_status_dot", None)
        status = getattr(self, "side_status", None)
        if dot is not None and status is not None:
            try:
                dot.configure(text_color=T.GREEN if running else T.MUTED)
                status.configure(text="Bot rodando" if running else "Sistema pronto")
            except Exception:
                pass

    def _clear_log(self) -> None:
        panel = getattr(self, "log_panel", None)
        if panel is not None:
            panel.clear()

    def _instance_run_flags(
        self, inst: BlueStacksInstance, enabled_modules
    ) -> tuple[dict[str, bool], list[str]]:
        """Valida pré-requisitos de UMA instância e devolve (run_flags, logs)."""
        from src.vision.gather_ui import enabled_gather_queues
        from src.vision.matcher import TemplateMatcher

        logs: list[str] = []
        points = self._building_points(inst)
        bucket = (self.config_data.get("instances") or {}).get(inst.name) or {}
        ensure_characters(bucket)
        char = active_character(bucket)
        queues = (
            enabled_gather_queues(char)
            or enabled_gather_queues(bucket)
            or enabled_gather_queues(self.config_data)
        )
        train_marked = sum(1 for n in TRAIN_BUILDINGS if _point_ok(points.get(n)))
        matcher = TemplateMatcher(
            str(self.config_data.get("game_language", "pt")),
            float(self.config_data.get("match_threshold", 0.82)),
        )
        run_flags: dict[str, bool] = {mod.task: True for mod in enabled_modules}

        # Validação por módulo: desliga só o que não tem pré-requisito nesta instância.
        if run_flags.get("train") and train_marked == 0:
            logs.append(
                "Treino ativo, mas nenhum campo marcado — abra a aba Treino e "
                "marque os 4 campos (Quartel, Arqueiros, Estábulo, Cerco)."
            )
            run_flags["train"] = False
        if run_flags.get("gather") and not queues:
            logs.append("Coletas ativas, mas nenhuma fila ligada — use a aba Coletas.")
            run_flags["gather"] = False
        if run_flags.get("upgrade") and "city_hall" not in points:
            logs.append("Construções ativas, mas a Prefeitura não está marcada — aba Construções.")
            run_flags["upgrade"] = False
        if run_flags.get("upgrade"):
            from src.planner.city_hall import rush_chain

            try:
                ch = int(char.get("city_hall", bucket.get("city_hall", 1)) or 1)
            except (TypeError, ValueError):
                ch = 0
            if ch < 1 or ch > 25 or not rush_chain(ch):
                logs.append(
                    "Construções ativas, mas o nível da Prefeitura "
                    f"({ch}) não tem alvo no planner — ajuste o nível na aba "
                    "Construções (1–25)."
                )
                run_flags["upgrade"] = False
            try:
                from src.vision.ocr_buttons import ocr_available

                if not ocr_available():
                    logs.append(
                        "Construções ativas, mas o OCR (Tesseract) não está "
                        "disponível — o MVP não clica sem OCR."
                    )
                    run_flags["upgrade"] = False
            except Exception:
                pass
        if run_flags.get("research") and not matcher.has_template("research"):
            logs.append("Pesquisa ativa, mas falta o template research (capture o botão PESQUISAR).")
            run_flags["research"] = False
        if run_flags.get("scout") and not any(
            matcher.has_template(n) for n in ("scout", "explore")
        ):
            logs.append("Escoteiros ativos, mas falta o template scout/explore.")
            run_flags["scout"] = False
        if run_flags.get("heal") and not (
            _point_ok(points.get("hospital"))
            or any(matcher.has_template(n) for n in ("heal", "hospital_wounded"))
        ):
            logs.append(
                "Hospital ativo, mas o Hospital não está marcado (aba Construções) "
                "nem há template heal/hospital_wounded."
            )
            run_flags["heal"] = False

        run_flags = {name: on for name, on in run_flags.items() if on}
        if run_flags.get("train"):
            logs.append(f"Treino: {train_marked} campo(s) marcado(s).")
        if run_flags.get("gather"):
            from src.vision.gather_ui import GATHER_RESOURCE_LABELS

            parts = ", ".join(
                f"Fila {i}: "
                f"{GATHER_RESOURCE_LABELS.get(str(q.get('resource')), q.get('resource'))}"
                f" nv.{q.get('level', 1)}"
                for i, q in enumerate(queues, start=1)
            )
            logs.append(f"Coleta: {len(queues)} fila(s) ativa(s) ({parts}).")
            if len(queues) < 3:
                # Ajuda a perceber que as filas são POR FARM e por fila: cada
                # fila marcada envia 1 marcha (pode repetir o recurso).
                logs.append(
                    f"Coleta: só {len(queues)} fila(s) marcada(s) nesta farm — "
                    "cada fila marcada envia 1 marcha (pode repetir o mesmo "
                    "recurso). Se a conta tem mais vagas de marcha (ex.: 3), "
                    "marque mais filas na aba Coletas com esta farm selecionada "
                    "no topo."
                )
        return run_flags, logs

    def start_bot(self) -> None:
        """Inicia o worker da instância selecionada."""
        self._start_workers(multi=False)

    def start_all_bot(self) -> None:
        """Multi-instância: inicia um worker para cada instância habilitada."""
        self._start_workers(multi=True)

    def _start_workers(self, *, multi: bool) -> None:
        self._sync_config()
        from src.engine.modules import MODULES
        from src.tasks import TASKS

        enabled_modules = [
            mod
            for mod in MODULES
            if self.module_vars.get(mod.id) is not None and self.module_vars[mod.id].get()
        ]
        if not any(mod.id != "popups" for mod in enabled_modules):
            self.append_log("app", "Ative pelo menos um módulo de ação antes de iniciar.")
            return

        if multi:
            targets = [
                inst
                for inst in self.instances
                if (self.instance_enabled.get(inst.name) is None
                    or bool(self.instance_enabled[inst.name].get()))
            ]
            if not targets:
                self.append_log("app", "Nenhuma instância habilitada para iniciar.")
                return
        else:
            selected = self.selected_instance()
            if not selected:
                self.append_log("app", "Selecione uma conta antes de iniciar.")
                return
            targets = [selected]

        plans: list[tuple[BlueStacksInstance, dict[str, bool]]] = []
        for inst in targets:
            run_flags, logs = self._instance_run_flags(inst, enabled_modules)
            for line in logs:
                self.append_log(inst.name, line)
            if not run_flags:
                self.append_log(
                    inst.name,
                    "Nada para executar — marque prédios/crie filas antes de iniciar.",
                )
                continue
            plans.append((inst, run_flags))

        if not plans:
            self.append_log("app", "Nada para executar — marque prédios/crie filas antes de iniciar.")
            return

        # tasks globais = união dos módulos em execução (popups sempre; cada
        # worker recebe suas próprias task_flags validadas por instância).
        tasks = self.config_data.setdefault("tasks", {})
        union = {task_name for _inst, flags in plans for task_name, on in flags.items() if on}
        for task in TASKS:
            tasks[task.name] = bool(task.name in union or task.name == "popups")
        save_config(self.config_data)

        self.stop_event = threading.Event()
        if bool(self.config_data.get("sequential_instances", True)):
            if getattr(self, "_seq_running", False):
                self.append_log("app", "O modo sequencial já está em execução.")
                return
            self._start_sequential_workers(plans)
            self.start_btn.configure(state="disabled")
            if hasattr(self, "start_all_btn"):
                self.start_all_btn.configure(state="disabled")
            self.stop_btn.configure(state="normal")
            self._set_status_pill(True)
            names = ", ".join(p[0].display_name for p in plans)
            self.append_log(
                "app",
                f"Modo sequencial: {len(plans)} instância(s) ({names}) — uma por vez; "
                "abre o LDPlayer, roda, fecha e passa para a próxima.",
            )
            self.append_log(
                "app",
                "Ao terminar todas, espera a hibernação configurada e recomeça a rodada.",
            )
            return

        use_processes = multi and len(plans) > 1
        if use_processes:
            # Um processo Python por instância: isolamento total (OpenCV, OCR/
            # tesseract, caches, GIL). Evita conflito entre workers no mesmo processo.
            self.workers = []
            self._start_process_workers(plans)
        else:
            self.workers = [
                InstanceWorker(
                    inst,
                    self.config_data,
                    self.stop_event,
                    self.append_log,
                    task_flags=run_flags,
                )
                for inst, run_flags in plans
            ]
            for worker in self.workers:
                worker.start()
        self.start_btn.configure(state="disabled")
        if hasattr(self, "start_all_btn"):
            self.start_all_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self._set_status_pill(True)

        if len(plans) == 1:
            inst, run_flags = plans[0]
            parts = ", ".join(run_flags)
            self.append_log(
                "app",
                f"Bot iniciado em {inst.display_name} — tarefas: {parts}.",
            )
        else:
            names = ", ".join(p[0].display_name for p in plans)
            self.append_log(
                "app",
                f"Bot iniciado em {len(plans)} instâncias: {names}.",
            )
        self.append_log("app", "Console ao vivo: cada clique, tecla e status aparecem aqui.")

    def _start_process_workers(self, plans) -> None:
        """Multi-instância: um processo Python por instância (--serve <nome>)."""
        import os
        import subprocess

        from src.cli import worker_command
        from src.paths import ROOT as APP_ROOT
        from src.proc import hidden_kwargs

        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUNBUFFERED"] = "1"
        self.worker_procs = []
        for inst, run_flags in plans:
            only = ",".join(k for k, v in run_flags.items() if v)
            cmd = worker_command(inst.name, only)
            try:
                proc = subprocess.Popen(
                    cmd,
                    cwd=str(APP_ROOT),
                    env=env,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    bufsize=1,
                    **hidden_kwargs(),
                )
            except Exception as exc:
                self.append_log(inst.name, f"Falha ao iniciar processo do worker: {exc}")
                continue
            self.worker_procs.append((inst.name, proc))
            threading.Thread(
                target=self._pump_process, args=(inst.name, proc), daemon=True
            ).start()
            self.append_log(
                inst.name, f"Worker em processo separado iniciado (PID {proc.pid})."
            )

    def _pump_process(self, inst_name: str, proc) -> None:
        """Repassa a saída do processo do worker para o console da GUI."""
        try:
            if proc.stdout is None:
                return
            prefix = f"[{inst_name}] "
            for line in proc.stdout:
                text = line.rstrip("\r\n")
                if text.startswith(prefix):
                    text = text[len(prefix):]
                self.append_log(inst_name, text)
        except Exception:
            pass

    # ------------------------------------------------------- modo sequencial
    def _start_sequential_workers(self, plans) -> None:
        """Inicia a orquestração sequencial (uma instância por vez)."""
        targets = []
        for inst, run_flags in plans:
            only = ",".join(k for k, v in run_flags.items() if v)
            targets.append((inst, only))
        self._seq_running = True
        self._seq_thread = threading.Thread(
            target=self._sequential_loop, args=(targets,), daemon=True
        )
        self._seq_thread.start()

    def _sequential_loop(self, targets) -> None:
        from src.engine.sequential import run_sequential_rounds

        try:
            run_sequential_rounds(
                targets,
                self.config_data,
                log=self.append_log,
                stop_event=self.stop_event,
                run_worker=self._run_worker_once,
            )
        except Exception as exc:
            self.append_log("app", f"Erro no modo sequencial: {exc}")
        finally:
            self._seq_running = False
            try:
                self.after(0, self._on_sequential_finished)
            except Exception:
                pass

    def _run_worker_once(self, inst, only, timeout_s: float) -> None:
        """Roda o worker da instância em processo separado por UMA rodada."""
        import os
        import subprocess
        import time as _time

        from src.cli import worker_command
        from src.paths import ROOT as APP_ROOT
        from src.proc import hidden_kwargs

        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUNBUFFERED"] = "1"
        cmd = worker_command(inst.name, only, once=True)
        try:
            proc = subprocess.Popen(
                cmd,
                cwd=str(APP_ROOT),
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                **hidden_kwargs(),
            )
        except Exception as exc:
            self.append_log(inst.name, f"Falha ao iniciar worker da rodada: {exc}")
            return
        self.worker_procs = [(inst.name, proc)]
        pump = threading.Thread(
            target=self._pump_process, args=(inst.name, proc), daemon=True
        )
        pump.start()
        self.append_log(
            inst.name, f"Worker da rodada iniciado (PID {proc.pid}, uma rodada)."
        )
        deadline = _time.monotonic() + max(10.0, float(timeout_s))
        timed_out = False
        while proc.poll() is None:
            if self.stop_event.is_set():
                break
            if _time.monotonic() > deadline:
                timed_out = True
                self.append_log(
                    inst.name,
                    f"Tempo limite da visita ({timeout_s:.0f}s) — encerrando worker.",
                )
                break
            _time.sleep(0.4)
        if proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass
            try:
                proc.wait(timeout=10)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        pump.join(timeout=2.0)
        self.worker_procs = []
        if not self.stop_event.is_set() and not timed_out:
            rc = proc.poll()
            if rc not in (0, None):
                self.append_log(inst.name, f"Worker terminou com código {rc}.")

    def _on_sequential_finished(self) -> None:
        if getattr(self, "_seq_running", False):
            return
        self._seq_thread = None
        self.start_btn.configure(state="normal")
        if hasattr(self, "start_all_btn"):
            self.start_all_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")
        self._set_status_pill(False)
        if self.stop_event.is_set():
            self.append_log("app", "Bot parado.")
        else:
            self.append_log("app", "Modo sequencial encerrado.")

    def _terminate_process_workers(self) -> None:
        for _name, proc in list(getattr(self, "worker_procs", [])):
            try:
                if proc.poll() is None:
                    proc.terminate()
            except Exception:
                pass
        self.worker_procs = []

    def stop_bot(self) -> None:
        self.stop_event.set()
        self._terminate_process_workers()
        if getattr(self, "_seq_running", False):
            # A thread sequencial encerra o worker, fecha a instância atual e
            # reabilita os botões em _on_sequential_finished.
            self.stop_btn.configure(state="disabled")
            self.append_log("app", "Parando bot... fechando a instância atual.")
            return
        self.start_btn.configure(state="normal")
        if hasattr(self, "start_all_btn"):
            self.start_all_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")
        self._set_status_pill(False)
        self.append_log("app", "Parando bot...")

    def on_close(self) -> None:
        """Fecha a janela sem travar o loop do Tk.

        Se o modo sequencial estiver rodando, esconde a janela, pede parada e
        espera (de forma assíncrona) a thread fechar a instância atual antes de
        encerrar o processo. Bloquear o loop com join impediria os callbacks de
        log do Tk e atrasaria o fechamento do emulador.
        """
        if getattr(self, "_closing", False):
            return
        self._closing = True
        self.stop_event.set()
        self._terminate_process_workers()
        thread = getattr(self, "_seq_thread", None)
        if thread is not None and thread.is_alive():
            try:
                self.withdraw()
            except Exception:
                pass
            self._close_deadline = time.monotonic() + 60.0
            try:
                self.after(300, self._finish_close_when_thread_ends)
            except Exception:
                self._finalize_close()
            return
        self._finalize_close()

    def _finish_close_when_thread_ends(self) -> None:
        thread = getattr(self, "_seq_thread", None)
        if (
            thread is not None
            and thread.is_alive()
            and time.monotonic() < getattr(self, "_close_deadline", 0.0)
        ):
            try:
                self.after(400, self._finish_close_when_thread_ends)
            except Exception:
                pass
            return
        self._finalize_close()

    def _finalize_close(self) -> None:
        try:
            self._sync_config()
        except Exception:
            pass
        try:
            self.destroy()
        except Exception:
            pass


class MarkTrainTiersWindow(ctk.CTkToplevel):
    """Marca T1…T5 no painel TREINAMENTO (5 cliques, esquerda→direita)."""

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
        self.points: list[list[float]] = []
        self.markers: list = []
        self.title(f"Calibrar tiers T1–T5 — {instance.display_name}")
        self.geometry("1100x720")
        self.minsize(900, 600)
        self.transient(master)

        tip = ctk.CTkFrame(self)
        tip.pack(fill="x", padx=12, pady=(12, 6))
        ctk.CTkLabel(
            tip,
            text="Clique nos 5 círculos de tropa na ordem: T1 → T2 → T3 → T4 → T5 (esquerda→direita).",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).pack(anchor="w", padx=10, pady=(10, 2))
        ctk.CTkLabel(
            tip,
            text="O painel TREINAMENTO deve estar aberto na captura. Clique em Reiniciar para recomeçar.",
            text_color=T.MUTED,
        ).pack(anchor="w", padx=10, pady=(0, 8))
        self.status = ctk.CTkLabel(
            tip, text="Próximo: T1", text_color=T.GOLD, anchor="w"
        )
        self.status.pack(fill="x", padx=10, pady=(0, 8))
        btns = ctk.CTkFrame(tip, fg_color="transparent")
        btns.pack(fill="x", padx=10, pady=(0, 8))
        ctk.CTkButton(btns, text="Reiniciar", width=100, command=self._reset).pack(
            side="left", padx=(0, 8)
        )
        ctk.CTkButton(
            btns,
            text="Salvar",
            width=100,
            command=self._save,
            fg_color=T.GREEN_DARK,
            hover_color=T.GREEN,
        ).pack(side="left")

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
        shown = image.resize(
            (int(self.origin_w * self.scale), int(self.origin_h * self.scale))
        )
        self.tk_image = ImageTk.PhotoImage(shown)
        self.canvas.config(width=shown.width, height=shown.height)
        self.canvas.create_image(0, 0, anchor="nw", image=self.tk_image)

        bucket = config_data.setdefault("instances", {}).setdefault(instance.name, {})
        existing = bucket.get("train_tier_points")
        if isinstance(existing, list) and len(existing) >= 5:
            for i, pt in enumerate(existing[:5]):
                if _point_ok(pt):
                    self.points.append([float(pt[0]), float(pt[1])])
                    self._draw_marker(float(pt[0]), float(pt[1]), i + 1)
            self.status.configure(
                text="Já calibrado — clique Salvar ou Reiniciar para marcar de novo"
            )

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(50, self.lift)

    def _reset(self) -> None:
        for m in self.markers:
            self.canvas.delete(m)
        self.markers.clear()
        self.points.clear()
        self.status.configure(text="Próximo: T1")

    def _draw_marker(self, nx: float, ny: float, tier: int) -> None:
        x = nx * self.origin_w * self.scale
        y = ny * self.origin_h * self.scale
        r = 12
        oval = self.canvas.create_oval(
            x - r, y - r, x + r, y + r, outline="#00e676", width=2
        )
        txt = self.canvas.create_text(
            x, y, text=f"T{tier}", fill="#00e676", font=("Segoe UI", 10, "bold")
        )
        self.markers.extend([oval, txt])

    def _on_click(self, event) -> None:
        if self.scale <= 0 or len(self.points) >= 5:
            return
        nx = max(0.0, min(1.0, event.x / (self.origin_w * self.scale)))
        ny = max(0.0, min(1.0, event.y / (self.origin_h * self.scale)))
        self.points.append([round(nx, 4), round(ny, 4)])
        tier = len(self.points)
        self._draw_marker(nx, ny, tier)
        if tier < 5:
            self.status.configure(text=f"Marcado T{tier} — próximo: T{tier + 1}")
        else:
            self.status.configure(text="T1–T5 marcados — clique Salvar")

    def _save(self) -> None:
        if len(self.points) < 5:
            self.status.configure(text=f"Faltam {5 - len(self.points)} clique(s) — T1→T5")
            return
        # Garante ordem esquerda→direita
        ordered = sorted(self.points, key=lambda p: p[0])
        bucket = self.config_data.setdefault("instances", {}).setdefault(
            self.instance.name, {}
        )
        bucket["train_tier_points"] = [list(p) for p in ordered]
        ensure_characters(bucket)
        char = active_character(bucket)
        char["train_tier_points"] = [list(p) for p in ordered]
        save_config(self.config_data)
        self.log_fn(
            self.instance.name,
            "Tiers T1–T5 calibrados: "
            + ", ".join(f"T{i+1}=({p[0]:.3f},{p[1]:.3f})" for i, p in enumerate(ordered)),
        )
        self.status.configure(text="Salvo! Pode fechar esta janela.")
        master = self.master
        if isinstance(master, BotApp):
            master._refresh_train_tier_cal_status()

    def _on_close(self) -> None:
        master = self.master
        if isinstance(master, BotApp):
            master._refresh_train_tier_cal_status()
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
            text_color=T.MUTED,
        ).pack(anchor="w", padx=10, pady=(0, 10))
        self.status = ctk.CTkLabel(tip, text="", text_color=T.GOLD, anchor="w")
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
        self.capture = screenshot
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
        self.status = ctk.CTkLabel(top, text="", text_color=T.GOLD, anchor="w")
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
                text_color=T.TEXT_SOFT,
                hover_color=T.SURFACE_HOVER,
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
            fg_color=T.SURFACE_3,
        ).pack(fill="x", pady=2)

        canvas_wrap = ctk.CTkFrame(body)
        canvas_wrap.pack(side="left", fill="both", expand=True)
        from tkinter import Canvas

        self.canvas = Canvas(canvas_wrap, highlightthickness=0, bg="#111")
        self.canvas.pack(padx=4, pady=4)
        self.canvas.bind("<Button-1>", self._on_click)

        self._show_image(screenshot)
        self._refresh_list()
        self._save_train_zoom_ref()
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

    def _zoom_capture_settings(self) -> tuple[int, int]:
        from src.config import city_zoom_params

        bucket = (self.config_data.get("instances") or {}).get(self.instance.name) or {}
        cal = bucket.get("calibration_zoom") or {}
        _, steps, delta = city_zoom_params(self.config_data)
        try:
            steps = int(cal.get("steps", steps))
        except (TypeError, ValueError):
            pass
        try:
            delta = int(cal.get("wheel_delta", delta))
        except (TypeError, ValueError):
            pass
        return int(steps), int(delta)

    def _save_train_zoom_ref(self, *, announce: bool = True) -> None:
        """Salva a referência do zoom do Treino a partir da captura calibrada.

        A captura de ``Marcar campos de treino`` já vem com a câmera renovada
        (mapa → cidade) e o zoom do módulo aplicado. Guardar os recortes dos
        campos permite ao worker conferir se a vista do treino bateu antes de
        clicar. Se o usuário só abrir a tela e fechar, a referência dos pontos
        já marcados é renovada; ao clicar num campo, o recorte dele é atualizado.
        """
        if self.title_suffix != "treino" or self.no_zoom or self.capture is None:
            return
        from src.vision.city_zoom import build_train_zoom_ref

        bucket = self.config_data.setdefault("instances", {}).setdefault(self.instance.name, {})
        steps, delta = self._zoom_capture_settings()
        ref = build_train_zoom_ref(
            self.capture, self._points(), steps=steps, wheel_delta=delta
        )
        if not ref.get("patches"):
            return
        bucket["train_zoom_ref"] = ref
        save_config(self.config_data)
        if announce:
            self.log_fn(
                self.instance.name,
                f"Referência de zoom do Treino salva ({len(ref['patches'])} campo(s)) "
                "— o bot confere a vista antes de treinar.",
            )

    def _update_train_zoom_patch(self, name: str, point) -> None:
        if self.title_suffix != "treino" or self.no_zoom or self.capture is None:
            return
        from src.vision.city_zoom import update_train_zoom_ref_patch

        bucket = self.config_data.setdefault("instances", {}).setdefault(self.instance.name, {})
        steps, delta = self._zoom_capture_settings()
        ref = update_train_zoom_ref_patch(
            bucket.get("train_zoom_ref"),
            self.capture,
            name,
            point,
            steps=steps,
            wheel_delta=delta,
        )
        if ref is not None:
            bucket["train_zoom_ref"] = ref

    def _remove_train_zoom_patch(self, name: str) -> None:
        if self.title_suffix != "treino" or self.no_zoom:
            return
        from src.vision.city_zoom import remove_train_zoom_ref_patch

        bucket = (self.config_data.get("instances") or {}).get(self.instance.name) or {}
        if not isinstance(bucket.get("train_zoom_ref"), dict):
            return
        ref = remove_train_zoom_ref_patch(bucket.get("train_zoom_ref"), name)
        if ref is not None and ref.get("patches"):
            bucket["train_zoom_ref"] = ref
        else:
            bucket.pop("train_zoom_ref", None)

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
                btn.configure(fg_color=T.PRIMARY, text_color="#FFFFFF")
            elif done:
                btn.configure(fg_color=T.GREEN_DARK, text_color="#D7F5E6")
            else:
                btn.configure(fg_color="transparent", text_color=T.TEXT_SOFT)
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
            color = T.RED if name == current else T.GREEN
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
                self.after(0, lambda exc=exc: self._reload_done(None, str(exc)))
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
        self.capture = array
        self._show_image(array)
        self._save_train_zoom_ref()

    def _clear_selected(self) -> None:
        name = self.building.get()
        points = self._points()
        points.pop(name, None)
        bucket = self.config_data.setdefault("instances", {}).setdefault(self.instance.name, {})
        bucket.setdefault("building_points", {}).pop(name, None)
        self._remove_train_zoom_patch(name)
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
        self._update_train_zoom_patch(name, points[name])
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
            text_color=T.MUTED,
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
            fg_color=T.GREEN_DARK,
            font=ctk.CTkFont(weight="bold"),
        ).pack(side="right", padx=4)
        ctk.CTkButton(
            foot,
            text="Cancelar",
            width=110,
            height=36,
            command=self.destroy,
            fg_color=T.SURFACE_3,
        ).pack(side="right", padx=4)
        self.status = ctk.CTkLabel(foot, text="", text_color=T.TEXT_SOFT)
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
