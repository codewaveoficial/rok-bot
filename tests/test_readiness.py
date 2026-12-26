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
    points = {name: (10, 10) for name in ("barracks", "archery", "stable", "siege")}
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


def test_summary_and_log_lines():
    checks = evaluate_readiness(
        _tasks(train=True, gather=True), queues_enabled=0, tiers_calibrated=False
    )
    ok, warn, err = summarize(checks)
    assert err >= 2 and ok >= 2 and warn == 1
    lines = checks_to_log(checks)
    assert lines and all(level in {"err", "warn"} for level, _ in lines)
    assert any("gather" in msg.lower() or "Coletas" in msg for _, msg in lines)
