"""Pré-requisitos de cada módulo — o que precisa estar pronto para ele rodar.

Serve duas frentes:

* CLI ``python -m src.cli --plan [instância]``: mostra a ordem do ciclo e
  ✔/⚠/✖ do que falta em cada módulo ativo (calibração, template, config).
* GUI: o painel "Pronto para rodar" usa a mesma ideia para os módulos ativos.

Tudo aqui é puro (sem ADB, sem tela), então dá para testar de verdade.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

HasTemplate = Callable[[str], bool]

OK = "ok"
WARN = "warn"
ERR = "err"

# Chaves reais de `building_points` (as mesmas de gui.TRAIN_BUILDINGS e de
# src/vision/train_ui.TRAIN_BUILDINGS). Antes estavam archery/stable/siege e
# a prontidão nunca via os campos marcados em leidian0.
_TRAIN_FIELDS = ("barracks", "archery_range", "stable", "siege_workshop")


@dataclass(frozen=True)
class Requirement:
    status: str  # ok | warn | err
    label: str
    detail: str = ""

    @property
    def icon(self) -> str:
        return {OK: "✔", WARN: "⚠", ERR: "✖"}.get(self.status, "·")

    @property
    def blocking(self) -> bool:
        return self.status == ERR


def _point_ok(value: Any) -> bool:
    try:
        x, y = float(value[0]), float(value[1])
    except (TypeError, ValueError, IndexError):
        return False
    return x >= 0 and y >= 0


def _points(instance_cfg: dict[str, Any] | None) -> dict[str, Any]:
    cfg = instance_cfg or {}
    chars = cfg.get("characters") or []
    active = cfg.get("active_character_id")
    for char in chars:
        if char.get("id") == active:
            pts = char.get("building_points")
            if isinstance(pts, dict) and pts:
                return dict(pts)
    pts = cfg.get("building_points")
    return dict(pts) if isinstance(pts, dict) else {}


def _ui_points(instance_cfg: dict[str, Any] | None) -> dict[str, Any]:
    """Pontos de UI (`ui_points`), ex.: ``empty_click`` do Treino."""
    cfg = instance_cfg or {}
    chars = cfg.get("characters") or []
    active = cfg.get("active_character_id")
    for char in chars:
        if char.get("id") == active:
            pts = char.get("ui_points")
            if isinstance(pts, dict) and pts:
                return dict(pts)
    pts = cfg.get("ui_points")
    return dict(pts) if isinstance(pts, dict) else {}


def _has_any(has_template: HasTemplate, names: tuple[str, ...]) -> bool:
    return any(has_template(n) for n in names)


def module_requirements(
    task_name: str,
    *,
    config: dict[str, Any] | None = None,
    instance_cfg: dict[str, Any] | None = None,
    has_template: HasTemplate = lambda _name: False,
    queues_enabled: int | None = None,
) -> list[Requirement]:
    """Lista de pré-requisitos do módulo (vazia = módulo desconhecido)."""
    cfg = config or {}
    icfg = instance_cfg or {}
    points = _points(icfg)

    if task_name == "popups":
        return [Requirement(OK, "Sem pré-requisitos", "Fecha popups e convites automaticamente.")]

    if task_name == "city_collect":
        return [
            Requirement(
                OK,
                "Visão das bolhas de recurso",
                "Reconhece milho/madeira/pedra/ouro dentro do cartão da bolha "
                "(cartão bege ou branco) e toca uma vez por tipo. Os ícones já "
                "vêm embutidos — não precisa capturar template.",
            )
        ]

    if task_name == "alliance":
        return [
            Requirement(
                OK,
                "Visão do botão de ajuda",
                "Detecta o aperto de mão da Ajuda da Aliança (template embutido), "
                "toca e confirma pelo toast 'Você ajudou todos os membros.' e pelo "
                "desaparecimento do botão.",
            )
        ]

    if task_name == "barbarians":
        cfg_barb = cfg.get("barbarians") or {}
        return [
            Requirement(
                OK,
                "Painel de busca + nível",
                f"Abre a lupa e ajusta o nível {cfg_barb.get('min_level', 1)} "
                "pelos botões −/+ (sem template).",
            )
        ]

    if task_name == "gather":
        if queues_enabled is None:
            try:
                from src.vision.gather_ui import enabled_gather_queues

                queues_enabled = len(
                    enabled_gather_queues(icfg) or enabled_gather_queues(cfg)
                )
            except Exception:
                queues_enabled = 0
        reqs = [
            Requirement(
                OK if queues_enabled > 0 else ERR,
                "Filas de coleta",
                f"{queues_enabled} fila(s) ativa(s) na aba Coletas."
                if queues_enabled
                else "Nenhuma fila ligada — crie pelo menos uma na aba Coletas.",
            ),
            Requirement(
                OK if has_template("gather") else WARN,
                "Template gather (opcional)",
                "Presente em assets — confirmação do nó mais forte."
                if has_template("gather")
                else "Sem template: usa cor/forma do nó (funciona, um pouco menos confiável).",
            ),
        ]
        return reqs

    if task_name == "train":
        ui_points = _ui_points(icfg)
        marked = sum(1 for f in _TRAIN_FIELDS if _point_ok(points.get(f)))
        empty = _point_ok(ui_points.get("empty_click"))
        reqs = [
            Requirement(
                # `TrainTask.can_run` exige ao menos 1 campo marcado (o ícone
                # train_menu_* só aparece depois de tocar o prédio; os
                # templates existirem não basta). O ideal são os 4.
                OK if marked > 0 else ERR,
                "Campos de treino",
                f"{marked}/4 campos marcados."
                if marked
                else "Marque os 4 campos na aba Treino (ao menos 1 é obrigatório).",
            ),
            Requirement(
                OK if empty else WARN,
                "Lugar vazio (desmarcar)",
                "Marcado."
                if empty
                else "Não marcado — o bot pode deixar um prédio selecionado.",
            ),
            Requirement(
                OK
                if (_has_any(has_template, tuple(f"train_tier_t{i}" for i in range(1, 6)))
                    or len(icfg.get("train_tier_points") or []) >= 5)
                else WARN,
                "Ícones de tier (T1–T5)",
                "Calibrados/templates presentes."
                if (_has_any(has_template, tuple(f"train_tier_t{i}" for i in range(1, 6)))
                    or len(icfg.get("train_tier_points") or []) >= 5)
                else "Sem calibração — usa a posição padrão do painel.",
            ),
        ]
        return reqs

    if task_name == "upgrade":
        try:
            ch = int(icfg.get("city_hall", 1) or 1)
        except (TypeError, ValueError):
            ch = 0
        try:
            from src.planner.city_hall import rush_chain

            chain = rush_chain(ch) if 1 <= ch <= 25 else []
        except Exception:
            chain = []
        try:
            from src.vision.ocr_buttons import ocr_available

            ocr_ok = ocr_available()
        except Exception:
            ocr_ok = False
        target = chain[-1] if chain else None
        return [
            Requirement(
                OK if "city_hall" in points else ERR,
                "Prefeitura marcada",
                "Ponto salvo."
                if "city_hall" in points
                else "Marque a Prefeitura na aba Construções.",
            ),
            Requirement(
                OK if target is not None else ERR,
                "Planner da Prefeitura",
                (
                    f"Nível salvo {ch} → próxima Prefeitura nv.{target.level}; "
                    "pré-requisitos: "
                    + (
                        ", ".join(
                            f"{p.building} nv.{p.level}" for p in chain[:-1]
                        )
                        or "nenhum"
                    )
                    + "."
                )
                if target is not None
                else f"Sem alvo para city_hall={ch} (use 1–25 ou atualize o nível).",
            ),
            Requirement(
                OK if ocr_ok else ERR,
                "OCR (Tesseract)",
                "Disponível — o MVP é fail-closed e exige OCR."
                if ocr_ok
                else "Indisponível: instale o Tesseract (o Construções não clica sem OCR).",
            ),
        ]

    if task_name == "research":
        return [
            Requirement(
                OK if has_template("research") else ERR,
                "Template research",
                "Presente em assets."
                if has_template("research")
                else "Capture o botão PESQUISAR (Configuração → Capturar template).",
            ),
            Requirement(
                OK if "academy" in points else WARN,
                "Academia marcada",
                "Ponto salvo." if "academy" in points else "Sem ponto: usa layout padrão.",
            ),
        ]

    if task_name == "heal":
        has_hospital = _point_ok(points.get("hospital"))
        has_tpl = _has_any(has_template, ("heal", "hospital_wounded"))
        return [
            Requirement(
                OK if (has_hospital or has_tpl) else ERR,
                "Hospital / botão de curar",
                "Hospital marcado."
                if has_hospital
                else ("Template heal/hospital_wounded presente." if has_tpl else "Marque o Hospital na aba Construções."),
            )
        ]

    if task_name == "quests":
        return [
            Requirement(
                OK if has_template("quest") else WARN,
                "Template de quest (opcional)",
                "Presente." if has_template("quest") else "Sem template: usa o badge vermelho da lateral esquerda.",
            )
        ]

    if task_name == "vip_tavern":
        has_vip = has_template("vip_chest")
        has_tavern = _point_ok(points.get("tavern"))
        return [
            Requirement(
                OK if (has_vip or has_tavern) else WARN,
                "VIP / Taverna",
                "Detectável."
                if (has_vip or has_tavern)
                else "Marque a Taverna (aba Construções) ou capture vip_chest.",
            )
        ]

    if task_name == "scout":
        has_tpl = _has_any(has_template, ("scout", "explore"))
        return [
            Requirement(
                OK if has_tpl else ERR,
                "Template scout/explore",
                "Presente." if has_tpl else "Capture o botão de explorar/scout.",
            ),
            Requirement(
                OK if _point_ok(points.get("scout_camp")) else WARN,
                "Campo de escoteiros marcado",
                "Ponto salvo." if _point_ok(points.get("scout_camp")) else "Sem ponto: depende do template.",
            ),
        ]

    return []


def blocking(reqs: list[Requirement]) -> list[Requirement]:
    """O que impede o módulo de rodar (err)."""
    return [r for r in reqs if r.blocking]


def format_requirements(reqs: list[Requirement]) -> list[str]:
    """Linhas prontas para o console/CLI."""
    if not reqs:
        return ["  · módulo sem pré-requisitos mapeados"]
    return [f"  {r.icon} {r.label} — {r.detail}" for r in reqs]
