"""Smoke de layout da etapa Bot: abas visíveis + controles de Coletas na tela.

Regressão do problema em que a barra de abas (Central/Treino/Construções/
Coletas/Configuração) ficava espremida a 36 px, fora da janela, porque o
cartão de módulos ocupava toda a altura. Também garante que o campo de
hibernação aparece sem rolar e que nenhum cartão de módulo fica cortado.

Usa uma CÓPIA temporária do config (não altera o config real).
Para os prints das abas em estado estável: python tools/gui_bot_screenshots.py

Uso: python tools/gui_bot_layout_smoke.py
"""
from __future__ import annotations

import json
import shutil
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import src.config as config_mod  # noqa: E402

_REAL_CFG = ROOT / "config.json"
_TMP_CFG = ROOT / "captures" / "_gui_layout_smoke_config.json"
if _REAL_CFG.exists():
    shutil.copy2(_REAL_CFG, _TMP_CFG)
config_mod.CONFIG_PATH = _TMP_CFG

from src.gui.app import BotApp  # noqa: E402

errors: list[str] = []
checks: list[str] = []
app = BotApp()


def _report(exc, val, tb) -> None:
    errors.append(f"{exc.__name__}: {val}")
    traceback.print_exception(exc, val, tb)


app.report_callback_exception = _report  # type: ignore[method-assign]


def _check(cond: bool, msg: str) -> None:
    (checks if cond else errors).append(("OK  " if cond else "FALHOU  ") + msg)


def _on_screen(widget, *, what: str) -> None:
    """Garante que o widget está mapeado e dentro dos limites da janela."""
    win_top = app.winfo_rooty()
    win_bottom = win_top + app.winfo_height()
    win_left = app.winfo_rootx()
    win_right = win_left + app.winfo_width()
    top = widget.winfo_rooty()
    bottom = top + widget.winfo_height()
    left = widget.winfo_rootx()
    right = left + widget.winfo_width()
    _check(
        bool(widget.winfo_ismapped())
        and top >= win_top - 1
        and bottom <= win_bottom + 1
        and left >= win_left - 1
        and right <= win_right + 1,
        f"{what} visível na janela (y={top}..{bottom}, janela {win_top}..{win_bottom})",
    )


def _exercise() -> None:
    try:
        app._show_wizard_step(2)
        app.update_idletasks()

        sw, sh = app.winfo_screenwidth(), app.winfo_screenheight()
        wx, wy = app.winfo_rootx(), app.winfo_rooty()
        ww, wh = app.winfo_width(), app.winfo_height()
        _check(
            wy + wh <= sh + 1 and wx + ww <= sw + 1,
            f"janela dentro da tela {sw}x{sh} (x={wx}, y={wy}, {ww}x{wh})",
        )

        tabs = app.bot_tabs
        _check(bool(tabs.winfo_ismapped()), "barra de abas mapeada")
        _check(tabs.winfo_height() >= 300, f"abas com altura útil (h={tabs.winfo_height()})")
        labels = [
            "Central",
            "Treino",
            "Construções",
            "Coletas",
            "Hibernação",
            "Configuração",
        ]
        tab_names = getattr(tabs, "_tab_dict", None) or {}
        if tab_names:
            _check(
                all(name in tab_names for name in labels),
                f"abas existem: {list(tab_names.keys())}",
            )

        # Central: hero + módulos acessíveis (a aba rola, se precisar)
        tabs.set("Central")
        app.update_idletasks()
        _check(bool(app.start_all_btn.winfo_ismapped()), "Central: botão Iniciar todas visível")
        _check(bool(app.rec_btn.winfo_ismapped()), "Central: Ativar recomendados visível")
        order_text = app.order_hint.cget("text") if hasattr(app, "order_hint") else ""
        _check(
            "Ordem ativa:" in order_text and "Verificação/captcha" in order_text,
            f"Central: ordem ativa visível ({order_text[:80]})",
        )
        cards = list(getattr(app, "_module_cards", []))
        mf = getattr(app, "_modules_frame", None)
        if cards and mf is not None:
            mf_right = mf.winfo_rootx() + mf.winfo_width()
            clipped = [
                c
                for c in cards
                if c.winfo_width() < 150
                or c.winfo_rootx() + c.winfo_width() > mf_right + 1
            ]
            _check(
                not clipped,
                f"{len(cards)} cartões de módulo sem corte horizontal "
                f"(área {mf.winfo_width()}px, cortados={len(clipped)})",
            )

        # Passa por todas as abas sem erro e confirma que cada uma abre.
        for name in labels:
            tabs.set(name)
            app.update_idletasks()
            try:
                page = tabs.tab(name) if hasattr(tabs, "tab") else None
            except Exception:
                page = None
            if page is not None:
                _check(bool(page.winfo_ismapped()), f"aba {name} abre")

        # Coletas: 5 filas (recurso + nível) precisam aparecer SEM rolar.
        tabs.set("Coletas")
        app.update_idletasks()
        _check(len(app.gather_rows) == 5, "Coletas: 5 filas")
        _check(
            all("resource_menu" in r for r in app.gather_rows),
            "Coletas: cada fila tem seletor de recurso",
        )
        _check(bool(app.gather_status.winfo_ismapped()), "Coletas: status visível")
        _on_screen(app.gather_status, what="Coletas: status")
        _on_screen(app.gather_rows[0]["resource_menu"], what="Coletas: recurso da Fila 1")
        _on_screen(app.gather_rows[4]["lvl_menu"], what="Coletas: nível da Fila 5")

        # Hibernação: aba própria com faixa mín–máx visível sem rolar.
        tabs.set("Hibernação")
        app.update_idletasks()
        _check(bool(app.hibernate_entry.winfo_ismapped()), "Hibernação: campo mínimo visível")
        _on_screen(app.hibernate_entry, what="Hibernação: mínimo")
        _on_screen(app.hibernate_max_entry, what="Hibernação: máximo")
        _on_screen(app.hibernate_hint, what="Hibernação: dica")

        # Barra de farm: troca de farm pelo menu do topo.
        vals = list(app.farm_menu.cget("values"))
        _check(len(vals) >= 2, f"menu de farms com {len(vals)} opção(ões): {vals}")
        if len(vals) >= 2:
            before = app.selected_name.get()
            target = next((v for v in vals if app._farm_label_to_name.get(v) != before), vals[1])
            app._on_farm_menu_changed(target)
            app.update_idletasks()
            expected = app._farm_label_to_name.get(target)
            _check(
                app.selected_name.get() == expected,
                f"troca de farm pelo menu: {before} → {app.selected_name.get()}",
            )
            _check(expected in app.farm_info.cget("text"), "info da farm atualizada")
            # volta para a farm original
            back = next((v for v in vals if app._farm_label_to_name.get(v) == before), vals[0])
            app._on_farm_menu_changed(back)
            app.update_idletasks()
            _check(app.selected_name.get() == before, f"voltou para a farm {before}")

        # Hibernação continua editável na nova aba (faixa 5–10).
        app.hibernate_minutes.set("5")
        app.hibernate_max_minutes.set("10")
        app._on_hibernate_focus_out()
        cfg = json.loads(_TMP_CFG.read_text(encoding="utf-8"))
        _check(
            cfg.get("gather_hibernate_minutes") == 5.0
            and cfg.get("gather_hibernate_max_minutes") == 10.0,
            "hibernação 5–10 min salva na cópia",
        )
        app.hibernate_minutes.set("10")
        app.hibernate_max_minutes.set("10")
        app._on_hibernate_focus_out()

        # Treino: checkbox de zoom salva modules.train.use_zoom e atualiza o selo.
        app._show_wizard_step(2)
        app.bot_tabs.set("Treino")
        app.update_idletasks()
        initial_zoom = bool(app.train_zoom_var.get())
        new_zoom = not initial_zoom
        app.train_zoom_var.set(new_zoom)
        app._on_train_zoom_changed()
        app.update_idletasks()
        cfg = json.loads(_TMP_CFG.read_text(encoding="utf-8"))
        _check(
            bool(cfg["modules"]["train"].get("use_zoom")) is new_zoom,
            f"treino: checkbox de zoom salva use_zoom={new_zoom} na cópia",
        )
        badge_text = app.train_zoom_badge.cget("text")
        _check(
            ("zoom ligado" if new_zoom else "zoom desligado") in badge_text,
            f"treino: selo atualizado ({badge_text.strip()})",
        )
        app.train_zoom_var.set(initial_zoom)
        app._on_train_zoom_changed()
        app.update_idletasks()

        # Personagens ESTRELA: checkbox por farm salva switch_characters.
        app._show_wizard_step(2)
        app.update_idletasks()
        app.char_switch_var.set(True)
        app._on_character_switch_changed()
        app.update_idletasks()
        cfg = json.loads(_TMP_CFG.read_text(encoding="utf-8"))
        _check(
            bool(cfg["instances"]["leidian0"].get("switch_characters")) is True,
            "personagens: ligar salva switch_characters=true na cópia",
        )
        _check("LIGADO" in app.char_switch_help.cget("text"), "personagens: texto mostra LIGADO")
        app.char_switch_var.set(False)
        app._on_character_switch_changed()
        app.update_idletasks()
        cfg = json.loads(_TMP_CFG.read_text(encoding="utf-8"))
        _check(
            bool(cfg["instances"]["leidian0"].get("switch_characters")) is False,
            "personagens: desligar salva switch_characters=false na cópia",
        )
        _check("DESLIGADO" in app.char_switch_help.cget("text"), "personagens: texto mostra DESLIGADO")
    except BaseException:
        errors.append(traceback.format_exc())
        print("EXERCISE FAILED", flush=True)


def _finish() -> None:
    print("FINISH", len(checks), "checks", len(errors), "errors", flush=True)
    app.destroy()
    print("\n".join(checks))
    print("errors:", errors)
    try:
        if _TMP_CFG.exists():
            _TMP_CFG.unlink()
    except Exception as exc:
        print("limpar config temporária falhou:", exc)


app.after(1300, _exercise)
app.after(5200, _finish)
app.mainloop()
print("GUI BOT LAYOUT SMOKE OK" if not errors else "GUI BOT LAYOUT SMOKE WITH ERRORS")
raise SystemExit(0 if not errors else 1)
