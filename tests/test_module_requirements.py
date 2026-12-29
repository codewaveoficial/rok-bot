from src.engine.module_requirements import (
    ERR,
    OK,
    WARN,
    blocking,
    format_requirements,
    module_requirements,
)

CFG = {"barbarians": {"min_level": 5}, "gather_queues": []}
POINTS = {"city_hall": (10, 10), "hospital": (20, 20), "academy": (30, 30)}


def _reqs(name, **kw):
    kw.setdefault("config", CFG)
    kw.setdefault("instance_cfg", {"building_points": dict(POINTS)})
    kw.setdefault("has_template", lambda _n: False)
    return {r.label: r for r in module_requirements(name, **kw)}


def test_gather_needs_queue():
    off = _reqs("gather", queues_enabled=0)
    assert off["Filas de coleta"].status == ERR
    on = _reqs("gather", queues_enabled=2)
    assert on["Filas de coleta"].status == OK


def test_train_needs_marks_or_templates():
    none = module_requirements("train", config=CFG, instance_cfg={"building_points": {}})
    assert blocking(none)
    marked = module_requirements(
        "train",
        config=CFG,
        instance_cfg={
            "building_points": {
                f: (1, 1)
                for f in ("barracks", "archery_range", "stable", "siege_workshop")
            }
        },
    )
    assert not blocking(marked)


def test_train_empty_click_comes_from_ui_points():
    """`empty_click` fica em ui_points (não em building_points)."""
    marked = {
        f: (1, 1) for f in ("barracks", "archery_range", "stable", "siege_workshop")
    }
    sem = _reqs("train", instance_cfg={"building_points": dict(marked)})
    assert sem["Lugar vazio (desmarcar)"].status == WARN
    com = _reqs(
        "train",
        instance_cfg={
            "building_points": dict(marked),
            "ui_points": {"empty_click": (0.2, 0.35)},
        },
    )
    assert com["Lugar vazio (desmarcar)"].status == OK


def test_upgrade_needs_city_hall():
    ok = _reqs("upgrade")
    assert ok["Prefeitura marcada"].status == OK
    bad = module_requirements("upgrade", config=CFG, instance_cfg={"building_points": {}})
    assert blocking(bad)


def test_research_needs_template():
    bad = _reqs("research")
    assert bad["Template research"].status == ERR
    good = _reqs("research", has_template=lambda n: n == "research")
    assert good["Template research"].status == OK


def test_heal_accepts_hospital_or_template():
    assert _reqs("heal")["Hospital / botão de curar"].status == OK
    tpl = module_requirements(
        "heal", config=CFG, instance_cfg={"building_points": {}},
        has_template=lambda n: n == "heal",
    )
    assert not blocking(tpl)
    nothing = module_requirements("heal", config=CFG, instance_cfg={"building_points": {}})
    assert blocking(nothing)


def test_scout_needs_template():
    assert _reqs("scout")["Template scout/explore"].status == ERR


def test_vip_tavern_is_only_warning():
    reqs = _reqs("vip_tavern")
    assert reqs["VIP / Taverna"].status == WARN
    assert not blocking(list(reqs.values()))


def test_vision_modules_have_no_blockers():
    for name in ("popups", "city_collect", "alliance", "barbarians"):
        assert not blocking(module_requirements(name, config=CFG)), name


def test_format_requirements_icons():
    lines = format_requirements(module_requirements("upgrade", config=CFG, instance_cfg={}))
    assert lines and lines[0].strip().startswith("✖")
    lines_ok = format_requirements(module_requirements("upgrade", config=CFG, instance_cfg={"building_points": POINTS}))
    assert lines_ok[0].strip().startswith("✔")
