"""Smoke test da aba Coletas: recursos, níveis e hibernação.

Usa uma CÓPIA temporária do config.json (nunca altera o config real) e tira
um print da aba em captures/gui_coletas.png.

Uso: python tools/gui_gather_smoke.py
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

from PIL import ImageGrab  # noqa: E402

from gui_capture import capture_window  # noqa: E402

# Isola a config ANTES de importar a GUI: load_config/save_config usam
# src.config.CONFIG_PATH em tempo de execução.
import src.config as config_mod  # noqa: E402

_REAL_CFG = ROOT / "config.json"
_TMP_CFG = ROOT / "captures" / "_gui_gather_smoke_config.json"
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


def _cfg() -> dict:
    return json.loads(_TMP_CFG.read_text(encoding="utf-8"))


def _char(cfg: dict) -> dict:
    return cfg["instances"]["leidian0"]["characters"][0]


def _snap(name: str) -> None:
    try:
        app.update_idletasks()
        shot = None
        try:
            shot = capture_window(app)  # funciona mesmo coberta pelos emuladores
        except Exception:
            shot = None
        if shot is None:
            x, y = app.winfo_rootx(), app.winfo_rooty()
            w, h = app.winfo_width(), app.winfo_height()
            shot = ImageGrab.grab(bbox=(x, y, x + w, y + h))
        out = ROOT / "captures" / name
        shot.save(out)
        checks.append(f"screenshot {out} {shot.size}")
    except Exception as exc:
        checks.append(f"screenshot falhou: {exc}")


def _check(cond: bool, msg: str) -> None:
    if cond:
        checks.append(f"OK  {msg}")
    else:
        errors.append(f"FALHOU  {msg}")


def _exercise() -> None:
    print("EXERCISE START", flush=True)
    try:
        app.bot_tabs.set("Coletas")
        app.update_idletasks()

        rows = app.gather_rows
        _check(len(rows) == 4, f"4 recursos na aba (achei {len(rows)})")
        keys = [r["resource_key"] for r in rows]
        _check(keys == ["food", "wood", "stone", "gold"], f"ordem dos recursos {keys}")

        # Estado inicial vem do config (cópia): o teste não assume quais
        # recursos estão marcados nem o valor da hibernação.
        from src.vision.gather_ui import resource_selection

        initial = resource_selection(_char(_cfg())["gather_queues"])
        initial_hib = float(_cfg().get("gather_hibernate_minutes", 10.0) or 0.0)
        initial_hib_text = app._format_hibernate(initial_hib)
        by_key = {r["resource_key"]: r for r in rows}
        for key in ("food", "wood", "stone", "gold"):
            exp = initial[key]
            _check(
                bool(by_key[key]["enabled"].get()) == bool(exp["enabled"]),
                f"{key}: marcado inicial = {exp['enabled']} (config)",
            )
            _check(
                by_key[key]["level"].get() == str(exp["level"]),
                f"{key}: nível inicial = {exp['level']} (config)",
            )
        _check(
            app.hibernate_minutes.get() == initial_hib_text,
            f"hibernação inicial={initial_hib_text} (achei {app.hibernate_minutes.get()!r})",
        )
        _check(
            ("Ligado" if initial_hib > 0 else "Desligado")
            in app.hibernate_hint.cget("text"),
            "dica inicial coerente com a config",
        )

        # Marca Comida nível 5 (simula o usuário) e persiste; Madeira não muda.
        by_key["food"]["enabled"].set(True)
        by_key["food"]["level"].set("5")
        app._on_gather_queue_changed()
        cfg = _cfg()
        q = _char(cfg)["gather_queues"]
        qmap = {x["resource"]: x for x in q[:4]}
        _check(
            bool(qmap["food"]["enabled"]) and qmap["food"]["level"] == 5,
            f"config salva Comida T5: {qmap['food']}",
        )
        w0 = initial["wood"]
        _check(
            qmap["wood"]["enabled"] == bool(w0["enabled"])
            and qmap["wood"]["level"] == int(w0["level"]),
            f"Madeira preservada ao editar Comida: {qmap['wood']}",
        )
        _check("Comida T5" in app.gather_status.cget("text"), "status lista Comida T5")
        if w0["enabled"]:
            _check(
                f"Madeira T{w0['level']}" in app.gather_status.cget("text"),
                f"status lista Madeira T{w0['level']}",
            )

        # Hibernação: digita 3 (trace salva), inválido reverte, 0 desliga,
        # depois restaura o valor inicial da cópia.
        app.hibernate_minutes.set("3")
        _check(_cfg().get("gather_hibernate_minutes") == 3.0, "hibernação 3 min salva")
        app.hibernate_minutes.set("abc")
        app._on_hibernate_focus_out()
        _check(app.hibernate_minutes.get() == "3", "valor inválido reverte para 3")
        _check(_cfg().get("gather_hibernate_minutes") == 3.0, "config segue 3 após inválido")
        app.hibernate_minutes.set("0")
        _check(_cfg().get("gather_hibernate_minutes") == 0.0, "hibernação 0 (desligada) salva")
        _check("Desligado" in app.hibernate_hint.cget("text"), "dica mostra Desligado")
        app.hibernate_minutes.set(initial_hib_text)
        app._on_hibernate_focus_out()
        _check(
            _cfg().get("gather_hibernate_minutes") == initial_hib,
            f"hibernação {initial_hib_text} restaurada",
        )
        _check(
            ("Ligado" if initial_hib > 0 else "Desligado")
            in app.hibernate_hint.cget("text"),
            "dica voltou ao estado inicial",
        )

        # Desmarca tudo: status avisa e o worker não recebe fila ativa.
        for r in rows:
            r["enabled"].set(False)
        app._on_gather_queue_changed()
        _check("nenhum recurso marcado" in app.gather_status.cget("text"), "aviso sem recurso")
        _check(all(not x["enabled"] for x in _char(_cfg())["gather_queues"]), "config sem fila ativa")

        # Volta ao estado original da cópia e testa refresh.
        for key, exp in initial.items():
            by_key[key]["enabled"].set(bool(exp["enabled"]))
            by_key[key]["level"].set(str(exp["level"]))
        app._on_gather_queue_changed()
        app._refresh_gather_panel()
        for key in ("food", "wood", "stone", "gold"):
            exp = initial[key]
            _check(
                bool(by_key[key]["enabled"].get()) == bool(exp["enabled"]),
                f"refresh mantém {key} marcado={exp['enabled']}",
            )
            _check(
                by_key[key]["level"].get() == str(exp["level"]),
                f"refresh mantém {key} nível={exp['level']}",
            )
        _check(
            app.hibernate_minutes.get() == initial_hib_text,
            f"refresh mantém hibernação {initial_hib_text}",
        )

        # Troca de instância só para checar que o painel se atualiza.
        app._refresh_gather_panel()
        _check(len(app.gather_rows) == 4, "painel continua com 4 recursos")

        # Captura depois que o Tk pintar a aba (ImageGrab imediato pega tela
        # ainda sem texto). O screenshot definitivo sai em gui_bot_screenshots.py.
        app.after(700, lambda: _snap("gui_coletas.png"))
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


app.after(1500, _exercise)
app.after(6000, _finish)
app.mainloop()
print("GUI GATHER SMOKE OK" if not errors else "GUI GATHER SMOKE WITH ERRORS")
raise SystemExit(0 if not errors else 1)
