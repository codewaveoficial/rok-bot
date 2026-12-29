from src.gui.readiness import ERR, OK, WARN, checks_to_log, evaluate_readiness, summarize

BASE = {
    "tasks": {
        "popups": True,
        "train": False,
        "gather": False,
        "upgrade": False,
        "research": False,
        "scout": False,
    }
}


def _tasks(**over):
    tasks = dict(BASE["tasks"])
    tasks.update(over)
    return {**BASE, "tasks": tasks}


def test_no_instance_is_error():
    checks = evaluate_readiness(BASE, instance_selected=False)
    by_id = {c.id: c for c in checks}
    assert by_id["instance"].status == ERR
    assert by_id["modules"].status == ERR  # nada além de popups


def test_train_ok_with_marks():
    points = {
        name: (10, 10)
        for name in ("barracks", "archery_range", "stable", "siege_workshop")
    }
    checks = evaluate_readiness(
        _tasks(train=True), building_points=points, tiers_calibrated=True
    )
    by_id = {c.id: c for c in checks}
    assert by_id["train"].status == OK
    assert "4/4" in by_id["train"].detail


def test_train_error_without_marks_or_templates():
    checks = evaluate_readiness(
        _tasks(train=True), has_template=lambda _n: False, tiers_calibrated=False
    )
    by_id = {c.id: c for c in checks}
    assert by_id["train"].status == ERR
    assert by_id["train_tiers"].status == WARN


def test_train_templates_alone_do_not_replace_marked_fields():
    """can_run exige ao menos 1 campo marcado; template existir não basta."""
    checks = evaluate_readiness(
        _tasks(train=True), has_template=lambda _n: True, building_points={}
    )
    by_id = {c.id: c for c in checks}
    assert by_id["train"].status == ERR


def test_gather_needs_queue():
    off = evaluate_readiness(_tasks(gather=True), queues_enabled=0)
    on = evaluate_readiness(_tasks(gather=True), queues_enabled=2)
    assert {c.id: c for c in off}["gather"].status == ERR
    assert {c.id: c for c in on}["gather"].status == OK


def test_upgrade_needs_city_hall():
    checks = evaluate_readiness(_tasks(upgrade=True), building_points={})
    assert {c.id: c for c in checks}["upgrade"].status == ERR


def test_research_and_scout_need_templates():
    research = evaluate_readiness(_tasks(research=True), has_template=lambda n: n == "research")
    assert {c.id: c for c in research}["research"].status == OK
    scout = evaluate_readiness(
        _tasks(scout=True), has_template=lambda n: n in {"explore"}
    )
    assert {c.id: c for c in scout}["scout"].status == OK


def test_heal_needs_hospital_point_or_template():
    sem = evaluate_readiness(_tasks(heal=True), building_points={})
    assert {c.id: c for c in sem}["heal"].status == ERR
    com_ponto = evaluate_readiness(
        _tasks(heal=True), building_points={"hospital": (20, 20)}
    )
    assert {c.id: c for c in com_ponto}["heal"].status == OK
    com_tpl = evaluate_readiness(
        _tasks(heal=True), has_template=lambda n: n == "heal"
    )
    assert {c.id: c for c in com_tpl}["heal"].status == OK


def test_quests_and_vip_are_warnings_without_templates():
    checks = evaluate_readiness(
        _tasks(quests=True, vip_tavern=True), has_template=lambda _n: False
    )
    by_id = {c.id: c for c in checks}
    assert by_id["quests"].status == WARN
    assert by_id["vip_tavern"].status == WARN
    ok = evaluate_readiness(
        _tasks(quests=True, vip_tavern=True),
        has_template=lambda n: n in {"quest", "vip_chest"},
    )
    by_id_ok = {c.id: c for c in ok}
    assert by_id_ok["quests"].status == OK
    assert by_id_ok["vip_tavern"].status == OK


def test_remaining_ready_modules_are_covered():
    """Aliança, Coleta cidade e Bárbaros entram no painel (OK)."""
    checks = evaluate_readiness(
        _tasks(alliance=True, city_collect=True, barbarians=True)
    )
    by_id = {c.id: c for c in checks}
    assert by_id["alliance"].status == OK
    assert by_id["city_collect"].status == OK
    assert by_id["barbarians"].status == OK


def test_partial_modules_show_warning_in_readiness():
    checks = evaluate_readiness(
        _tasks(upgrade=True, research=True),
        building_points={"city_hall": (10, 10)},
        has_template=lambda n: n == "research",
    )
    by_id = {c.id: c for c in checks}
    assert by_id["upgrade"].status == OK
    assert by_id["upgrade_partial"].status == WARN
    assert by_id["research_partial"].status == WARN


def test_summary_and_log_lines():
    checks = evaluate_readiness(
        _tasks(train=True, gather=True), queues_enabled=0, tiers_calibrated=False
    )
    ok, warn, err = summarize(checks)
    assert err >= 2 and ok >= 2 and warn == 1
    lines = checks_to_log(checks)
    assert lines and all(level in {"err", "warn"} for level, _ in lines)
    assert any("gather" in msg.lower() or "Coletas" in msg for _, msg in lines)
