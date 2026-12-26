from src.gui.log_levels import classify


def test_error_words():
    assert classify("ADB: falhou ao conectar") == "err"
    assert classify("Traceback (most recent call last)") == "err"
    assert classify("Timeout ao esperar popup") == "err"


def test_warn_words():
    assert classify("Aviso: ainda aguardando tela") == "warn"
    assert classify("Sem tropas disponíveis") == "warn"


def test_ok_and_info():
    assert classify("Conexão online") == "ok"
    assert classify("tap 120,340") == "info"


def test_empty_is_dim():
    assert classify("") == "dim"


def test_blocked_start_is_error():
    assert classify("Selecione uma conta antes de iniciar.") == "err"
    assert classify("Ative pelo menos um módulo de ação antes de iniciar.") == "err"


def test_readiness_lines_are_classified():
    assert classify("Pronto para rodar · ✖ Treino: nenhum campo marcado") == "err"
    assert classify("Pronto para rodar · ⚠ Ícones de tier: sem calibração") == "warn"
