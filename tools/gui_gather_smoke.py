"""Smoke test da aba Coletas (5 filas com recurso+nível) e da aba Hibernação.

Usa uma CÓPIA temporária do config.json (nunca altera o config real).
As capturas das abas (em estado estável) são geradas por
``tools/gui_bot_screenshots.py``.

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


def _check(cond: bool, msg: str) -> None:
    if cond:
        checks.append(f"OK  {msg}")
    else:
        errors.append(f"FALHOU  {msg}")


def _exercise() -> None:
    print("EXERCISE START", flush=True)
    try:
        from src.vision.gather_ui import GATHER_RESOURCE_LABELS, normalize_gather_queues

        labels_by_key = dict(GATHER_RESOURCE_LABELS)
        # As abas Coletas/Hibernação só aparecem no passo Bot; sem isso o
        # PrintWindow salvava a tela de Instâncias.
        app._show_wizard_step(2)
        app.update_idletasks()
        app.bot_tabs.set("Coletas")
        app.update_idletasks()

        rows = app.gather_rows
        _check(len(rows) == 5, f"5 filas na aba (achei {len(rows)})")
        _check(
            all("resource_var" in r and "resource_menu" in r for r in rows),
            "cada fila tem seletor de recurso",
        )

        # Estado inicial vem do config (cópia): 5 filas na ordem.
        initial = normalize_gather_queues(_char(_cfg())["gather_queues"])
        for i, q in enumerate(initial):
            label = labels_by_key.get(q["resource"], q["resource"])
            _check(
                bool(rows[i]["enabled"].get()) == bool(q["enabled"]),
                f"Fila {i + 1}: marcada inicial = {q['enabled']} (config)",
            )
            _check(
                rows[i]["resource_var"].get() == label,
                f"Fila {i + 1}: recurso inicial = {label}",
            )
            _check(
                rows[i]["level"].get() == str(q["level"]),
                f"Fila {i + 1}: nível inicial = {q['level']} (config)",
            )

        # Edita a Fila 1: Comida T5; as demais preservadas.
        rows[0]["enabled"].set(True)
        rows[0]["resource_var"].set("Comida")
        rows[0]["level"].set("5")
        app._on_gather_queue_changed()
        q = _char(_cfg())["gather_queues"]
        _check(
            q[0]["enabled"] and q[0]["resource"] == "food" and q[0]["level"] == 5,
            f"config salva Fila 1 = Comida T5: {q[0]}",
        )
        for i in range(1, 5):
            _check(
                q[i]["enabled"] == bool(initial[i]["enabled"])
                and q[i]["resource"] == initial[i]["resource"]
                and q[i]["level"] == initial[i]["level"],
                f"Fila {i + 1} preservada ao editar a Fila 1",
            )
        _check("Fila 1: Comida T5" in app.gather_status.cget("text"), "status lista Fila 1: Comida T5")

        # Pode repetir o mesmo recurso: 3 filas de Madeira T2.
        for i in range(3):
            rows[i]["enabled"].set(True)
            rows[i]["resource_var"].set("Madeira")
            rows[i]["level"].set("2")
        app._on_gather_queue_changed()
        q = _char(_cfg())["gather_queues"]
        _check(
            [(x["resource"], x["level"], x["enabled"]) for x in q[:3]]
            == [("wood", 2, True), ("wood", 2, True), ("wood", 2, True)],
            f"3 filas de Madeira T2 salvas: {q[:3]}",
        )
        status = app.gather_status.cget("text")
        _check(
            all(f"Fila {i}: Madeira T2" in status for i in (1, 2, 3)),
            f"status mostra as 3 filas de Madeira: {status[:90]}",
        )

        # Recurso diferente por fila: Fila 4 = Ouro T3, Fila 5 = Pedra T1.
        rows[3]["enabled"].set(True)
        rows[3]["resource_var"].set("Ouro")
        rows[3]["level"].set("3")
        rows[4]["enabled"].set(True)
        rows[4]["resource_var"].set("Pedra")
        rows[4]["level"].set("1")
        app._on_gather_queue_changed()
        q = _char(_cfg())["gather_queues"]
        _check(
            q[3]["resource"] == "gold" and q[3]["level"] == 3 and q[3]["enabled"],
            f"Fila 4 = Ouro T3: {q[3]}",
        )
        _check(
            q[4]["resource"] == "stone" and q[4]["level"] == 1 and q[4]["enabled"],
            f"Fila 5 = Pedra T1: {q[4]}",
        )

        # Desmarca tudo: status avisa e o worker não recebe fila ativa.
        for r in rows:
            r["enabled"].set(False)
        app._on_gather_queue_changed()
        _check("nenhuma fila marcada" in app.gather_status.cget("text"), "aviso sem fila")
        _check(all(not x["enabled"] for x in _char(_cfg())["gather_queues"]), "config sem fila ativa")

        # Volta ao estado original e testa refresh.
        for i, q0 in enumerate(initial):
            rows[i]["enabled"].set(bool(q0["enabled"]))
            rows[i]["resource_var"].set(labels_by_key.get(q0["resource"], q0["resource"]))
            rows[i]["level"].set(str(q0["level"]))
        app._on_gather_queue_changed()
        app._refresh_gather_panel()
        q = _char(_cfg())["gather_queues"]
        for i, q0 in enumerate(initial):
            _check(
                (bool(q[i]["enabled"]), q[i]["resource"], q[i]["level"])
                == (bool(q0["enabled"]), q0["resource"], q0["level"]),
                f"refresh mantém Fila {i + 1}",
            )
        # ------------------------------------------------ Hibernação (mín–máx)
        app.bot_tabs.set("Hibernação")
        app.update_idletasks()
        initial_lo = app._saved_hibernate_minutes()
        initial_hi = app._saved_hibernate_max_minutes()
        _check(
            app.hibernate_minutes.get() == app._format_hibernate(initial_lo),
            f"hibernação mín inicial={app._format_hibernate(initial_lo)}",
        )
        _check(
            app.hibernate_max_minutes.get() == app._format_hibernate(initial_hi),
            f"hibernação máx inicial={app._format_hibernate(initial_hi)}",
        )
        _check(
            ("Ligado" if initial_hi > 0 else "Desligado") in app.hibernate_hint.cget("text"),
            "dica inicial coerente com a config",
        )

        # Faixa 5–10: salva e a dica mostra sorteio.
        app.hibernate_minutes.set("5")
        app.hibernate_max_minutes.set("10")
        app._on_hibernate_focus_out()
        cfg = _cfg()
        _check(
            cfg.get("gather_hibernate_minutes") == 5.0
            and cfg.get("gather_hibernate_max_minutes") == 10.0,
            "faixa 5–10 min salva na cópia",
        )
        _check(
            "aleatório entre 5 e 10" in app.hibernate_hint.cget("text"),
            "dica mostra sorteio entre 5 e 10",
        )

        # Invertido (10–5) → normaliza para 5–10.
        app.hibernate_minutes.set("10")
        app.hibernate_max_minutes.set("5")
        app._on_hibernate_focus_out()
        _check(
            app.hibernate_minutes.get() == "5" and app.hibernate_max_minutes.get() == "10",
            "faixa invertida normalizada para 5–10",
        )

        # Inválido reverte para o salvo (5/10).
        app.hibernate_minutes.set("abc")
        app._on_hibernate_focus_out()
        _check(app.hibernate_minutes.get() == "5", "valor inválido reverte para 5")
        _check(
            _cfg().get("gather_hibernate_minutes") == 5.0
            and _cfg().get("gather_hibernate_max_minutes") == 10.0,
            "config segue 5–10 após inválido",
        )

        # 0–0 desliga.
        app.hibernate_minutes.set("0")
        app.hibernate_max_minutes.set("0")
        app._on_hibernate_focus_out()
        _check(
            _cfg().get("gather_hibernate_minutes") == 0.0
            and _cfg().get("gather_hibernate_max_minutes") == 0.0,
            "hibernação 0–0 (desligada) salva",
        )
        _check("Desligado" in app.hibernate_hint.cget("text"), "dica mostra Desligado")

        # Restaura a faixa inicial e testa refresh.
        app.hibernate_minutes.set(app._format_hibernate(initial_lo))
        app.hibernate_max_minutes.set(app._format_hibernate(initial_hi))
        app._on_hibernate_focus_out()
        app._refresh_gather_panel()
        _check(
            app.hibernate_minutes.get() == app._format_hibernate(initial_lo)
            and app.hibernate_max_minutes.get() == app._format_hibernate(initial_hi),
            "refresh mantém a faixa inicial",
        )
        _check(len(app.gather_rows) == 5, "painel continua com 5 filas")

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
app.after(7000, _finish)
app.mainloop()
print("GUI GATHER SMOKE OK" if not errors else "GUI GATHER SMOKE WITH ERRORS")
raise SystemExit(0 if not errors else 1)
