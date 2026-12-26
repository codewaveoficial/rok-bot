"""Inventário de templates — fonte única para worker, GUI e CLI.

Evita listas hardcoded espalhadas e permite mostrar ao usuário exatamente
qual template está faltando (e como capturar).
"""

from __future__ import annotations

from dataclasses import dataclass

from src.vision.matcher import TemplateMatcher

# Templates que destravam módulos inteiros. Sem eles o bot até conecta,
# mas fica "cego" para aquela parte do HUD.
CRITICAL_TEMPLATES: tuple[str, ...] = (
    "close",
    "confirm",
    "claim",
    "upgrade",
    "search",
    "gather",
    "march",
    "alliance_help",
    "quest",
    "heal",
    "map_button",
)

# Templates que só existem em módulos específicos (não impedem o boot).
OPTIONAL_TEMPLATES: tuple[str, ...] = (
    "captcha",
    "verify",
    "verification",
    "research",
    "scout",
    "explore",
    "village",
    "cave",
    "hospital_wounded",
    "chapter_quest",
    "daily_quest",
    "vip_chest",
    "tavern_chest",
    "tavern_open",
    "search_barbarian",
    "city_button",
)

# Nome -> (o que capturar, módulo afetado)
TEMPLATE_HINTS: dict[str, tuple[str, str]] = {
    "close": ("X de fechar um painel/modal", "Pop-ups"),
    "confirm": ("Botão CONFIRMAR/OK de um diálogo", "Pop-ups"),
    "claim": ("Botão REIVINDICAR/RECEBER de recompensa", "Missões / VIP"),
    "upgrade": ("Botão APRIMORAR/UPGRADE do painel de prédio", "Construções"),
    "search": ("Botão de busca/lupa do mapa", "Coletas / Bárbaros"),
    "gather": ("Botão COLETAR no menu do recurso", "Coletas"),
    "march": ("Botão MARCHAR no painel de tropas", "Coletas / Bárbaros"),
    "alliance_help": ("Badge/botão de AJUDA da aliança", "Aliança"),
    "quest": ("Ícone de missão no HUD", "Missões"),
    "heal": ("Botão CURAR do hospital", "Hospital"),
    "map_button": ("Botão MAPA do HUD", "Navegação"),
    "captcha": ("Tela/painel de verificação (o quanto antes melhor)", "Segurança"),
    "verify": ("Tela/painel de verificação (variante)", "Segurança"),
    "verification": ("Tela/painel de verificação (variante)", "Segurança"),
    "research": ("Botão PESQUISAR da Academia", "Pesquisa"),
    "scout": ("Botão de enviar escoteiro", "Escoteiros"),
    "explore": ("Botão EXPLORAR", "Escoteiros"),
    "village": ("Ícone de vila no mapa", "Escoteiros"),
    "cave": ("Ícone de caverna no mapa", "Escoteiros"),
    "hospital_wounded": ("Badge de feridos no hospital", "Hospital"),
    "chapter_quest": ("Ícone de missão de capítulo", "Missões"),
    "daily_quest": ("Ícone de missão diária", "Missões"),
    "vip_chest": ("Baú do VIP", "VIP / Taverna"),
    "tavern_chest": ("Baú da taverna", "VIP / Taverna"),
    "tavern_open": ("Botão abrir taverna", "VIP / Taverna"),
    "search_barbarian": ("Ícone de bárbaro no painel de busca", "Bárbaros"),
    "city_button": ("Botão CIDADE do HUD", "Navegação"),
}


@dataclass(frozen=True)
class TemplateStatus:
    present: tuple[str, ...]
    missing: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return not self.missing

    @property
    def ratio(self) -> str:
        return f"{len(self.present)}/{len(self.present) + len(self.missing)}"


def template_status(
    matcher: TemplateMatcher,
    names: tuple[str, ...] | list[str] = CRITICAL_TEMPLATES,
) -> TemplateStatus:
    present = tuple(n for n in names if matcher.has_template(n))
    missing = tuple(n for n in names if n not in present)
    return TemplateStatus(present=present, missing=missing)


def missing_critical(matcher: TemplateMatcher) -> list[str]:
    return list(template_status(matcher).missing)


def hint_for(name: str) -> str:
    what, module = TEMPLATE_HINTS.get(name, (name, "—"))
    return f"{name}: {what} ({module})"
