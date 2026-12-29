"""Modo sequencial: uma instância por vez (abre → roda → fecha → próxima)."""

from __future__ import annotations

import threading

from src.adb.ldplayer import EmulatorInstance
from src.engine import sequential


def _inst(name: str, index: int) -> EmulatorInstance:
    return EmulatorInstance(
        name=name,
        display_name=f"Farm_{index + 1}",
        adb_port=5555 + 2 * index,
        width=1280,
        height=720,
        dpi=240,
        index=index,
    )


def test_launch_rok_prefers_am_start_component(monkeypatch) -> None:
    """Abre o jogo por am start (monkey falhou de forma intermitente ao vivo)."""
    calls: list[list[str]] = []

    def fake_adb(adb_path, args, timeout=15):
        calls.append(list(args))
        if "resolve-activity" in args:
            return "priority=0\ncom.lilithgame.roc.gp/com.harry.engine.MainActivity\n"
        if "am" in args:
            return "Starting: Intent { cmp=com.lilithgame.roc.gp/com.harry.engine.MainActivity }"
        return "Events injected: 1"

    monkeypatch.setattr(sequential, "_adb_run", fake_adb)
    assert sequential._launch_rok(r"C:\adb.exe", "127.0.0.1:5555", "com.lilithgame.roc.gp") is True
    tool_calls = [c for c in calls if "resolve-activity" not in c]
    assert tool_calls and "am" in tool_calls[0]
    assert "com.lilithgame.roc.gp/com.harry.engine.MainActivity" in tool_calls[0]
    assert all("monkey" not in c for c in tool_calls)


def test_launch_rok_falls_back_to_monkey_when_am_fails(monkeypatch) -> None:
    calls: list[list[str]] = []

    def fake_adb(adb_path, args, timeout=15):
        calls.append(list(args))
        if "resolve-activity" in args:
            return ""
        if "am" in args:
            return "Error: Activity class {com.lilithgame.roc.gp/com.harry.engine.MainActivity} does not exist."
        return "Events injected: 1"

    monkeypatch.setattr(sequential, "_adb_run", fake_adb)
    assert sequential._launch_rok(r"C:\adb.exe", "127.0.0.1:5555", "com.lilithgame.roc.gp") is True
    assert any("monkey" in c for c in calls)
    # tentou am start com a atividade conhecida antes do monkey
    am_calls = [c for c in calls if "am" in c]
    assert am_calls and "com.harry.engine.MainActivity" in " ".join(am_calls[0])


def test_launch_rok_returns_false_when_everything_fails(monkeypatch) -> None:
    monkeypatch.setattr(
        sequential,
        "_adb_run",
        lambda adb_path, args, timeout=15: "error: closed / no activities found",
    )
    assert sequential._launch_rok(r"C:\adb.exe", "127.0.0.1:5555", "com.lilithgame.roc.gp") is False


def test_screen_says_loading_detects_low_percentage_splash(monkeypatch) -> None:
    """Splash 'Carregando 11%' (barra quase vazia) tem de ser detectado por OCR."""
    import numpy as np
    import src.vision.screens as screens

    shot = np.zeros((720, 1280, 3), dtype=np.uint8)
    monkeypatch.setattr(screens, "read_text", lambda *a, **k: "carregando 11%")
    assert sequential.screen_says_loading(shot) is True
    monkeypatch.setattr(screens, "read_text", lambda *a, **k: "loading 5%")
    assert sequential.screen_says_loading(shot) is True
    monkeypatch.setattr(screens, "read_text", lambda *a, **k: "toque para iniciar")
    assert sequential.screen_says_loading(shot) is False
    monkeypatch.setattr(screens, "read_text", lambda *a, **k: "")
    assert sequential.screen_says_loading(shot) is False
    assert sequential.screen_says_loading(None) is False


def test_login_text_detection() -> None:
    assert sequential.login_text_indicates("toque para iniciar")
    assert sequential.login_text_indicates("i toque para iniciar 2")
    assert sequential.login_text_indicates("TAP TO START")
    assert not sequential.login_text_indicates("unidades 19.340")
    assert not sequential.login_text_indicates("")


def test_sequential_rounds_order_open_run_close_and_pause(monkeypatch) -> None:
    """Ordem esperada: abre 1 → roda 1 → fecha 1 → abre 2 → roda 2 → fecha 2 → pausa."""
    insts = [_inst("leidian0", 0), _inst("leidian1", 1)]
    stop = threading.Event()
    events: list[tuple] = []
    worker_calls: list[tuple] = []

    def fake_prepare(inst, config, log, stop_event):
        events.append(("open", inst.name))
        return True

    def fake_close(inst, config, log):
        events.append(("close", inst.name))

    def fake_pause(seconds, stop_event, log, *, minutes=None, range_text=""):
        events.append(("pause", round(seconds), minutes))
        # depois da pausa, deixa a próxima rodada começar

    def fake_worker(inst, only, timeout_s):
        worker_calls.append((inst.name, only, timeout_s))
        events.append(("work", inst.name))
        if len(worker_calls) == 3:
            # 3ª visita (2ª rodada, leidian0): pede parada depois de rodar
            stop.set()

    monkeypatch.setattr(sequential, "prepare_instance", fake_prepare)
    monkeypatch.setattr(sequential, "close_instance", fake_close)
    monkeypatch.setattr(sequential, "wait_pause", fake_pause)

    cfg = {"gather_hibernate_minutes": 5.0, "sequential_visit_timeout_s": 120}
    rounds = sequential.run_sequential_rounds(
        [(insts[0], "popups,train"), (insts[1], "popups,gather")],
        cfg,
        log=lambda _i, _m: None,
        stop_event=stop,
        run_worker=fake_worker,
    )
    assert rounds == 2
    assert worker_calls[0][:2] == ("leidian0", "popups,train")
    assert worker_calls[1][:2] == ("leidian1", "popups,gather")
    assert worker_calls[0][2] == 120
    # sequência da 1ª rodada + pausa + início da 2ª
    assert events[:7] == [
        ("open", "leidian0"),
        ("work", "leidian0"),
        ("close", "leidian0"),
        ("open", "leidian1"),
        ("work", "leidian1"),
        ("close", "leidian1"),
        ("pause", 300, 5.0),
    ]
    # parada durante a 2ª rodada: fecha a instância atual e não pausa de novo
    assert events[7:] == [
        ("open", "leidian0"),
        ("work", "leidian0"),
        ("close", "leidian0"),
    ]


def test_sequential_prepare_failure_closes_and_continues(monkeypatch) -> None:
    insts = [_inst("leidian0", 0), _inst("leidian1", 1)]
    stop = threading.Event()
    events: list[tuple] = []
    ran: list[str] = []

    def fake_prepare(inst, config, log, stop_event):
        events.append(("open", inst.name))
        return inst.name != "leidian0"

    monkeypatch.setattr(sequential, "prepare_instance", fake_prepare)
    monkeypatch.setattr(
        sequential, "close_instance", lambda inst, config, log: events.append(("close", inst.name))
    )
    monkeypatch.setattr(
        sequential,
        "wait_pause",
        lambda seconds, stop_event, log, *, minutes=None, range_text="": stop.set(),
    )

    def fake_worker(inst, only, timeout_s):
        ran.append(inst.name)
        events.append(("work", inst.name))

    rounds = sequential.run_sequential_rounds(
        [(insts[0], None), (insts[1], None)],
        {"gather_hibernate_minutes": 1.0},
        log=lambda _i, _m: None,
        stop_event=stop,
        run_worker=fake_worker,
    )
    assert rounds == 1
    assert ran == ["leidian1"]
    assert events[:4] == [
        ("open", "leidian0"),
        ("close", "leidian0"),
        ("open", "leidian1"),
        ("work", "leidian1"),
    ]


def test_sequential_zero_pause_does_not_wait(monkeypatch) -> None:
    insts = [_inst("leidian0", 0)]
    stop = threading.Event()
    pauses: list[float] = []
    monkeypatch.setattr(sequential, "prepare_instance", lambda *a, **k: True)
    monkeypatch.setattr(sequential, "close_instance", lambda *a, **k: None)
    monkeypatch.setattr(
        sequential,
        "wait_pause",
        lambda seconds, stop_event, log, *, minutes=None, range_text="": pauses.append(seconds),
    )

    calls = {"n": 0}

    def fake_worker(inst, only, timeout_s):
        calls["n"] += 1
        if calls["n"] >= 2:
            stop.set()

    rounds = sequential.run_sequential_rounds(
        [(insts[0], None)],
        {"gather_hibernate_minutes": 0.0},
        log=lambda _i, _m: None,
        stop_event=stop,
        run_worker=fake_worker,
    )
    assert rounds == 2
    assert pauses == []


def test_sequential_pause_is_drawn_inside_configured_range(monkeypatch) -> None:
    """Com faixa 5–10, cada pausa é sorteada dentro dela (não fixa em 10)."""
    insts = [_inst("leidian0", 0)]
    stop = threading.Event()
    pauses: list[float] = []
    monkeypatch.setattr(sequential, "prepare_instance", lambda *a, **k: True)
    monkeypatch.setattr(sequential, "close_instance", lambda *a, **k: None)

    def fake_pause(seconds, stop_event, log, *, minutes=None, range_text=""):
        pauses.append(float(minutes or 0.0))
        stop.set()

    monkeypatch.setattr(sequential, "wait_pause", fake_pause)
    rounds = sequential.run_sequential_rounds(
        [(insts[0], None)],
        {"gather_hibernate_minutes": 5.0, "gather_hibernate_max_minutes": 10.0},
        log=lambda _i, _m: None,
        stop_event=stop,
        run_worker=lambda *a: None,
    )
    assert rounds == 1
    assert len(pauses) == 1
    assert 5.0 <= pauses[0] <= 10.0
