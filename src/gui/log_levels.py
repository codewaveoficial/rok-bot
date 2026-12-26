"""Classificação de mensagens de log por nível (para o console da GUI)."""

from __future__ import annotations

LEVELS: tuple[str, ...] = ("err", "warn", "ok", "info", "gold", "dim")

ERROR_WORDS: tuple[str, ...] = (
    "falha",
    "falhou",
    "erro",
    "error",
    "excecao",
    "exceção",
    "exception",
    "traceback",
    "bloqueado",
    "blocked",
    "não encontrado",
    "nao encontrado",
    "timeout",
    "recusado",
    "inválido",
    "invalido",
    "sem tempo",
    "antes de iniciar",
    "nada para executar",
    "ative pelo menos",
    "pronto para rodar · ✖",
)

WARN_WORDS: tuple[str, ...] = (
    "aviso",
    "warn",
    "ainda",
    "aguardando",
    "offline",
    "faltando",
    "falta ",
    "sem tropas",
    "sem marcha",
    "não achei",
    "nao achei",
    "não consegui",
    "nao consegui",
    "não selecionei",
    "nao selecionei",
    "fraco",
    "fraque",
    "fallback",
    "ignorando",
    "persistiu",
    "continua",
    "nenhuma instância",
    "pronto para rodar · ⚠",
)

OK_WORDS: tuple[str, ...] = (
    "ok",
    "online",
    "conectado",
    "enviada",
    "enviado",
    "conclu",
    "salvo",
    "pronto",
    "sucesso",
    "ajustado",
    "voltou",
    "detectado",
    "instalado",
    "exportado",
)

INFO_WORDS: tuple[str, ...] = (
    "tap",
    "tecla",
    "abrindo",
    "clicando",
    "conectando",
    "procurando",
    "buscando",
    "subindo",
    "zerando",
    "→",
    "->",
    "status=",
)

GOLD_WORDS: tuple[str, ...] = (
    "bot iniciado",
    "parando",
    "interface pronta",
    "tarefas:",
    "ciclo",
    "iniciando",
)

ICONS: dict[str, str] = {
    "err": "✖",
    "warn": "⚠",
    "ok": "✔",
    "info": "•",
    "gold": "★",
    "dim": "·",
}


def classify(message: str) -> str:
    """Retorna o nível de uma mensagem: err | warn | ok | info | gold | dim."""
    low = (message or "").lower()
    if any(word in low for word in ERROR_WORDS):
        return "err"
    if any(word in low for word in WARN_WORDS):
        return "warn"
    if any(word in low for word in OK_WORDS):
        return "ok"
    if any(word in low for word in GOLD_WORDS):
        return "gold"
    if any(word in low for word in INFO_WORDS):
        return "info"
    return "dim"
