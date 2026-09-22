"""Pontos de UI relativos para Rise of Kingdoms em paisagem (base 1280x720).

Valores = fração da largura/altura da tela. Funcionam como fallback quando
não há template PNG. Calibração por personagem tem prioridade.
"""

from __future__ import annotations

# Layout típico do cliente RoK em landscape 16:9.
LAYOUT_1280x720: dict[str, tuple[float, float]] = {
    # HUD
    "governor_avatar": (0.055, 0.085),
    # Cidade: globo canto inferior esquerdo = ir ao mapa
    # No mapa o mesmo canto vira castelo = voltar à cidade
    "build_menu": (0.04, 0.72),
    "map_button": (0.055, 0.92),
    # Mapa: lupa (search) + castelo (voltar à cidade)
    "search": (0.055, 0.78),
    "city_button": (0.055, 0.92),
    "quest": (0.035, 0.42),
    "alliance": (0.035, 0.55),
    "mail": (0.035, 0.28),
    "events": (0.035, 0.18),
    "inventory": (0.80, 0.92),
    "more": (0.96, 0.92),
    # Popups comuns
    "close": (0.78, 0.18),
    "confirm": (0.62, 0.72),
    "claim": (0.50, 0.78),
    "collect": (0.50, 0.78),
    # Cidade — coleta de recursos (bolhas flutuantes / ícones)
    "resource_food": (0.42, 0.55),
    "resource_wood": (0.55, 0.48),
    "resource_stone": (0.48, 0.62),
    "resource_gold": (0.62, 0.58),
    # Upgrade / construção
    "upgrade": (0.72, 0.78),
    "builder_hammer": (0.50, 0.45),
    "second_builder": (0.55, 0.42),
    # Pesquisa / treino / cura
    "research": (0.70, 0.78),
    "train": (0.70, 0.78),
    "heal": (0.70, 0.78),
    "training_complete": (0.50, 0.55),
    # VIP / Tavern / Quests
    "vip_chest": (0.78, 0.18),
    "tavern_chest": (0.55, 0.55),
    "tavern_open": (0.55, 0.72),
    "chapter_quest": (0.55, 0.45),
    "daily_quest": (0.55, 0.55),
    # Aliança
    "alliance_help": (0.89, 0.92),
    "alliance_gift": (0.55, 0.45),
    "donate": (0.70, 0.75),
    # Mapa — barra de busca (ícones embaixo após abrir a lupa)
    "search_food": (0.34, 0.905),
    "search_wood": (0.46, 0.905),
    "search_stone": (0.58, 0.905),
    "search_gold": (0.70, 0.905),
    "search_barbarian": (0.22, 0.905),
    "search_level_minus": (0.36, 0.55),
    "search_level_plus": (0.64, 0.55),
    "search_buscar": (0.50, 0.66),
    "gather": (0.55, 0.72),
    "attack": (0.55, 0.72),
    "march": (0.78, 0.85),
    "scout": (0.20, 0.80),
    "explore": (0.55, 0.70),
    # Troca de personagem
    "character_manage": (0.78, 0.88),
    "manage_characters": (0.78, 0.88),
    "character_management": (0.78, 0.88),
    "character_enter": (0.55, 0.82),
    "enter": (0.55, 0.82),
    # Prédios (centro aproximado da cidade — melhor calibrar)
    "city_hall": (0.50, 0.48),
    "wall": (0.50, 0.78),
    "academy": (0.62, 0.42),
    "tavern": (0.38, 0.42),
    "hospital": (0.68, 0.55),
    "alliance_center": (0.32, 0.55),
    "storehouse": (0.45, 0.38),
    "scout_camp": (0.28, 0.48),
    "barracks": (0.58, 0.62),
    "archery_range": (0.65, 0.48),
    "stable": (0.40, 0.62),
    "siege_workshop": (0.72, 0.62),
    "farm": (0.35, 0.35),
    "lumber_mill": (0.55, 0.32),
    "quarry": (0.48, 0.68),
    "goldmine": (0.62, 0.35),
}

# Ordem de recursos para gather no search
GATHER_SEQUENCE = ["search_food", "search_wood", "search_stone", "search_gold"]

# Prédios militares para treino
TRAIN_BUILDINGS = ["barracks", "archery_range", "stable", "siege_workshop"]
