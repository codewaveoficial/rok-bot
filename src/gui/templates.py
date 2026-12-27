from __future__ import annotations

from pathlib import Path
from typing import Callable

import customtkinter as ctk

from src.gui import theme as T
from PIL import Image, ImageTk

from src.adb.bluestacks import BlueStacksInstance
from src.adb.device import AdbDevice, AdbError
from src.paths import ASSETS


# Cidade, treino, coleta + templates críticos de HUD/pop-ups/verificação.
# O campo de texto da janela aceita qualquer nome; esta lista é só atalho.
TEMPLATE_CHOICES = [
    "city_button",
    "map_button",
    "close",
    "confirm",
    "claim",
    "upgrade",
    "search",
    "alliance_help",
    "quest",
    "heal",
    "captcha",
    "verify",
    "verification",
    "research",
    "scout",
    "explore",
    "hospital_wounded",
    "daily_quest",
    "chapter_quest",
    "vip_chest",
    "tavern_chest",
    "tavern_open",
    "search_barbarian",
    "train_menu_barracks",
    "train_menu_archery",
    "train_menu_stable",
    "train_menu_siege",
    "train_confirm",
    "train_speedup",
    "train_tier_t1",
    "train_tier_t2",
    "train_tier_t3",
    "train_tier_t4",
    "train_tier_t5",
    "search_food",
    "search_wood",
    "search_stone",
    "search_gold",
    "search_buscar",
    "search_lupa",
    "search_minus",
    "search_plus",
    "reunir",
    "gather",
    "march",
]

PRIORITY = set(TEMPLATE_CHOICES)

TEMPLATE_HINTS = {
    "city_button": "Botão Cidade (voltar do mapa) — vista SEM zoom",
    "map_button": "Botão Mapa — vista SEM zoom",
    "train_menu_barracks": "Prédio do Quartel (ou hex de treino após clicar)",
    "train_menu_archery": "Prédio do Campo de arqueiros (ou hex de treino)",
    "train_menu_stable": "Prédio do Estábulo (ou hex de treino)",
    "train_menu_siege": "Prédio da Oficina de cerco (ou hex de treino)",
    "train_confirm": "Só a palavra TREINAR — sem o timer",
    "train_speedup": "Botão ACELERAR (já treinando)",
    "train_tier_t1": "Painel TREINAMENTO: só o círculo do tier T1 (esquerda)",
    "train_tier_t2": "Painel TREINAMENTO: só o círculo do tier T2",
    "train_tier_t3": "Painel TREINAMENTO: só o círculo do tier T3",
    "train_tier_t4": "Painel TREINAMENTO: só o círculo do tier T4",
    "train_tier_t5": "Painel TREINAMENTO: só o círculo do tier T5 (direita)",
    "search_food": "Ícone Comida na barra da lupa (mapa)",
    "search_wood": "Ícone Madeira na barra da lupa",
    "search_stone": "Ícone Pedra na barra da lupa",
    "search_gold": "Ícone Ouro na barra da lupa",
    "search_buscar": "Botão BUSCAR do painel de busca",
    "search_lupa": "Ícone da lupa no mapa (abre a busca de recursos)",
    "search_minus": "Só o botão − (nível) do painel de busca — quadrado azul",
    "search_plus": "Só o botão + (nível) do painel de busca — quadrado azul",
    "reunir": "Botão REUNIR azul do painel branco do nó (mapa)",
    "gather": "Botão Novas tropas (popup após REUNIR — alto à direita)",
    "march": "Botão MARCHAR amarelo (enviar tropas)",
    "close": "X de fechar um painel/modal (recorte só o X)",
    "confirm": "Palavra CONFIRMAR/OK de um diálogo (sem o fundo)",
    "claim": "Palavra REIVINDICAR/RECEBER de recompensa",
    "upgrade": "Botão APRIMORAR/UPGRADE do painel do prédio",
    "search": "Botão de busca/lupa do mapa (se tiver template próprio)",
    "alliance_help": "Badge/botão de AJUDA da aliança",
    "quest": "Ícone de missão no HUD lateral",
    "heal": "Botão CURAR do hospital",
    "captcha": "Tela de verificação — recorte um trecho bem característico",
    "verify": "Tela de verificação — variante",
    "verification": "Tela de verificação — variante",
    "research": "Botão PESQUISAR da Academia",
    "scout": "Botão de enviar escoteiro",
    "explore": "Botão EXPLORAR do campo de escoteiros",
    "hospital_wounded": "Badge de feridos no hospital",
    "daily_quest": "Ícone de missão diária",
    "chapter_quest": "Ícone de missão de capítulo",
    "vip_chest": "Baú do VIP",
    "tavern_chest": "Baú da taverna",
    "tavern_open": "Botão abrir taverna",
    "search_barbarian": "Ícone de bárbaro no painel de busca",
}


def _template_status(path: Path) -> tuple[str, str]:
    """Retorna (codigo, texto_curto). codigo: ok|weak|missing."""
    if not path.exists():
        return "missing", "FALTA"
    try:
        img = Image.open(path)
        w, h = img.size
        size = path.stat().st_size
    except Exception:
        return "weak", "RUIM"
    if size < 800 or min(w, h) < 20:
        return "weak", f"FRACO {w}x{h}"
    if max(w, h) > 280:
        return "weak", f"GRANDE {w}x{h}"
    return "ok", f"OK {w}x{h}"


class TemplateCaptureWindow(ctk.CTkToplevel):
    """Captura screenshot e recorta um template PNG para assets/pt ou assets/en."""

    def __init__(
        self,
        master,
        instance: BlueStacksInstance,
        game_language: str,
        device_factory: Callable[[BlueStacksInstance], AdbDevice],
        log_fn: Callable[[str, str], None],
    ) -> None:
        super().__init__(master)
        self.instance = instance
        self.game_language = game_language
        self.device_factory = device_factory
        self.log_fn = log_fn
        self.image: Image.Image | None = None
        self.tk_image = None
        self.preview_tk = None
        self.scale = 1.0
        self.start = None
        self.rect = None
        self.end = None
        self._row_buttons: dict[str, ctk.CTkButton] = {}

        self.title(f"Capturar template - {instance.display_name}")
        self.geometry("1280x820")

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=8, pady=8)

        side = ctk.CTkFrame(body, width=300)
        side.pack(side="left", fill="y", padx=(0, 8))
        side.pack_propagate(False)

        self.summary_var = ctk.StringVar(value="Inventário")
        ctk.CTkLabel(side, textvariable=self.summary_var, font=ctk.CTkFont(weight="bold")).pack(
            anchor="w", padx=10, pady=(10, 4)
        )
        ctk.CTkLabel(
            side,
            text=(
                "Só cidade (sem zoom) + treino.\n"
                "Verde=OK · Amarelo=fraco · Vermelho=falta"
            ),
            text_color=T.MUTED,
            justify="left",
            font=ctk.CTkFont(size=11),
        ).pack(anchor="w", padx=10, pady=(0, 6))

        self.list_frame = ctk.CTkScrollableFrame(side, label_text="Templates")
        self.list_frame.pack(fill="both", expand=True, padx=6, pady=6)

        main = ctk.CTkFrame(body, fg_color="transparent")
        main.pack(side="left", fill="both", expand=True)

        bar = ctk.CTkFrame(main)
        bar.pack(fill="x", pady=(0, 8))
        ctk.CTkLabel(bar, text="Nome").pack(side="left", padx=4)
        self.name_var = ctk.StringVar(value=TEMPLATE_CHOICES[0])
        self.name_var.trace_add("write", lambda *_: self._on_name_changed())
        self.name_menu = ctk.CTkOptionMenu(
            bar, variable=self.name_var, values=TEMPLATE_CHOICES, width=200, command=self._select_name
        )
        self.name_menu.pack(side="left")
        ctk.CTkEntry(bar, textvariable=self.name_var, width=160).pack(side="left", padx=4)
        ctk.CTkLabel(bar, text=f"Pasta: assets/{game_language}").pack(side="left", padx=8)
        ctk.CTkButton(bar, text="Nova captura", command=self._capture, width=120).pack(side="left", padx=4)
        ctk.CTkButton(bar, text="Salvar recorte", command=self._save, fg_color=T.GREEN_DARK, width=120).pack(
            side="left", padx=4
        )
        ctk.CTkButton(bar, text="Atualizar lista", command=self._refresh_inventory, width=120).pack(
            side="left", padx=4
        )

        status_row = ctk.CTkFrame(main, fg_color="transparent")
        status_row.pack(fill="x", pady=(0, 4))
        self.status_var = ctk.StringVar(value="")
        self.status_label = ctk.CTkLabel(
            status_row, textvariable=self.status_var, font=ctk.CTkFont(size=13, weight="bold")
        )
        self.status_label.pack(side="left", padx=4)

        self.preview_label = ctk.CTkLabel(status_row, text="Prévia: —", text_color=T.MUTED)
        self.preview_label.pack(side="left", padx=12)
        self.preview_canvas = ctk.CTkLabel(status_row, text="")
        self.preview_canvas.pack(side="left", padx=4)

        self.hint_var = ctk.StringVar(value="")
        ctk.CTkLabel(
            main,
            textvariable=self.hint_var,
            text_color=T.MUTED,
            anchor="w",
        ).pack(fill="x", padx=4)

        ctk.CTkLabel(
            main,
            text="Cidade SEM zoom · arraste na imagem para recortar só o botão (~40–120px).",
            text_color=T.MUTED,
        ).pack(anchor="w", padx=4)

        from tkinter import Canvas

        self.canvas = Canvas(main, bg="#1a1a1a", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True, padx=0, pady=8)
        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)

        self._refresh_inventory()
        self._capture()
        self._on_name_changed()

    def _asset_path(self, name: str) -> Path:
        return ASSETS / self.game_language / f"{name}.png"

    def _refresh_inventory(self) -> None:
        for child in self.list_frame.winfo_children():
            child.destroy()
        self._row_buttons.clear()

        ok = weak = missing = 0
        for name in TEMPLATE_CHOICES:
            code, label = _template_status(self._asset_path(name))
            if code == "ok":
                ok += 1
                color = "#1b5e20"
                hover = "#2e7d32"
                prefix = "✓"
            elif code == "weak":
                weak += 1
                color = "#e65100"
                hover = "#ef6c00"
                prefix = "!"
            else:
                missing += 1
                color = "#b71c1c"
                hover = "#c62828"
                prefix = "○"

            btn = ctk.CTkButton(
                self.list_frame,
                text=f"{prefix} {name}  ·  {label}",
                anchor="w",
                fg_color=color,
                hover_color=hover,
                height=28,
                font=ctk.CTkFont(size=12),
                command=lambda n=name: self._select_name(n),
            )
            btn.pack(fill="x", pady=2)
            self._row_buttons[name] = btn

        self.summary_var.set(f"Inventário  OK {ok} · Fraco {weak} · Falta {missing}")
        self._highlight_selected()
        self._on_name_changed()

    def _select_name(self, name: str) -> None:
        self.name_var.set(name)
        self._highlight_selected()
        self._on_name_changed()

    def _highlight_selected(self) -> None:
        current = self.name_var.get().strip().removesuffix(".png")
        for name, btn in self._row_buttons.items():
            code, _ = _template_status(self._asset_path(name))
            base = {"ok": "#1b5e20", "weak": "#e65100", "missing": "#b71c1c"}[code]
            if name == current:
                btn.configure(border_width=2, border_color="#ffffff", fg_color=base)
            else:
                btn.configure(border_width=0, fg_color=base)

    def _on_name_changed(self, *_args) -> None:
        name = self.name_var.get().strip().removesuffix(".png")
        if not name:
            return
        path = self._asset_path(name)
        code, label = _template_status(path)
        colors = {"ok": "#81c784", "weak": "#ffb74d", "missing": "#e57373"}
        messages = {
            "ok": f"{name}: já mapeado ({label}) — salvar de novo substitui.",
            "weak": f"{name}: mapeado mas FRACO ({label}) — recorte de novo.",
            "missing": f"{name}: AINDA NÃO mapeado — faça o recorte.",
        }
        self.status_var.set(messages[code])
        self.status_label.configure(text_color=colors[code])
        self.hint_var.set(TEMPLATE_HINTS.get(name, ""))

        if path.exists():
            try:
                prev = Image.open(path)
                prev.thumbnail((72, 72))
                self.preview_tk = ImageTk.PhotoImage(prev)
                self.preview_canvas.configure(image=self.preview_tk, text="")
                self.preview_label.configure(text=f"Prévia atual ({prev.size[0]}x{prev.size[1]}):")
            except Exception:
                self.preview_canvas.configure(image=None, text="")
                self.preview_label.configure(text="Prévia: erro ao abrir")
        else:
            self.preview_tk = None
            self.preview_canvas.configure(image="", text="")
            self.preview_label.configure(text="Prévia: (ainda sem arquivo)")

        if name in self._row_buttons:
            self._highlight_selected()

    def _capture(self) -> None:
        try:
            device = self.device_factory(self.instance)
            device.connect()
            array = device.screenshot()
        except AdbError as exc:
            self.log_fn(self.instance.name, f"Captura template falhou: {exc}")
            return
        self.image = Image.fromarray(array)
        max_w, max_h = 900, 620
        self.scale = min(1.0, max_w / self.image.width, max_h / self.image.height)
        shown = self.image.resize(
            (int(self.image.width * self.scale), int(self.image.height * self.scale))
        )
        self.tk_image = ImageTk.PhotoImage(shown)
        self.canvas.delete("all")
        self.canvas.config(width=shown.size[0], height=shown.size[1])
        self.canvas.create_image(0, 0, anchor="nw", image=self.tk_image)
        self.start = None
        self.rect = None
        self.end = None
        self.log_fn(
            self.instance.name,
            f"Screenshot {self.image.width}x{self.image.height} pronto para recorte.",
        )

    def _on_press(self, event) -> None:
        self.start = (event.x, event.y)
        if self.rect:
            self.canvas.delete(self.rect)
            self.rect = None

    def _on_drag(self, event) -> None:
        if not self.start:
            return
        if self.rect:
            self.canvas.delete(self.rect)
        self.rect = self.canvas.create_rectangle(
            self.start[0], self.start[1], event.x, event.y, outline="#00e676", width=2
        )

    def _on_release(self, event) -> None:
        if not self.start:
            return
        self.end = (event.x, event.y)
        if self.rect:
            self.canvas.delete(self.rect)
        self.rect = self.canvas.create_rectangle(
            self.start[0], self.start[1], event.x, event.y, outline="#00e676", width=2
        )

    def _save(self) -> None:
        if self.image is None or not self.start or not getattr(self, "end", None):
            self.log_fn(self.instance.name, "Faça um recorte antes de salvar.")
            return
        x1 = min(self.start[0], self.end[0]) / self.scale
        y1 = min(self.start[1], self.end[1]) / self.scale
        x2 = max(self.start[0], self.end[0]) / self.scale
        y2 = max(self.start[1], self.end[1]) / self.scale
        if x2 - x1 < 8 or y2 - y1 < 8:
            self.log_fn(self.instance.name, "Recorte muito pequeno.")
            return
        name = self.name_var.get().strip().removesuffix(".png")
        if not name:
            return
        dest_dir = ASSETS / self.game_language
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / f"{name}.png"
        crop = self.image.crop((int(x1), int(y1), int(x2), int(y2)))
        crop.save(dest)
        w, h = crop.size
        code, label = _template_status(dest)
        self.log_fn(self.instance.name, f"Template salvo: {dest.name} ({w}x{h}) → {label}")
        self._refresh_inventory()
        self._select_name(name)
