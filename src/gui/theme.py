"""Paleta, tipografia e tokens de layout da GUI — visual moderno "command center"."""

# Fundo e superfícies (azul-noite profundo)
BG = "#0A0E16"
SIDEBAR = "#0C111B"
SURFACE = "#111827"
SURFACE_2 = "#141D2E"
SURFACE_3 = "#1B263B"
SURFACE_HOVER = "#263653"
BORDER = "#27354D"
BORDER_SOFT = "#1B2638"

TEXT = "#F2F6FC"
TEXT_SOFT = "#CBD5E8"
MUTED = "#93A4BE"
DIM = "#607290"

# Acentos: índigo (ações/primário) + esmeralda (iniciar) + ouro (marca RoK)
PRIMARY = "#6B7CFF"
PRIMARY_HOVER = "#5A6BF2"
PRIMARY_SOFT = "#1E2647"
ACCENT = "#3ED6C5"
ACCENT_DARK = "#1F9E93"

GOLD = "#F5C45B"
GOLD_DIM = "#C99A3C"
GREEN = "#3DDC97"
GREEN_DARK = "#1E9E6C"
RED = "#FF6B7A"
RED_DARK = "#B33A4B"
BLUE = "#63A9FF"
AMBER = "#FFC65C"

FONT_UI = "Segoe UI"
FONT_MONO = "Cascadia Mono"

STEP_IDLE = DIM
STEP_DONE = GREEN
STEP_ACTIVE = PRIMARY

# Tokens de layout
RADIUS_CARD = 18
RADIUS_BUTTON = 10
RADIUS_PILL = 999
PAD = 16


def _rgb(color: str) -> tuple[int, int, int]:
    c = color.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def blend(color: str, over: str = BG, alpha: float = 0.16) -> str:
    """Mistura `color` sobre `over` (alpha = peso de color, 0..1)."""
    r1, g1, b1 = _rgb(color)
    r2, g2, b2 = _rgb(over)
    r = int(round(r1 * alpha + r2 * (1 - alpha)))
    g = int(round(g1 * alpha + g2 * (1 - alpha)))
    b = int(round(b1 * alpha + b2 * (1 - alpha)))
    return f"#{r:02x}{g:02x}{b:02x}"


def tint(color: str, alpha: float = 0.20) -> str:
    """Fundo escuro levemente tingido da cor (para pills/badges modernos)."""
    return blend(color, SURFACE_2, alpha)
