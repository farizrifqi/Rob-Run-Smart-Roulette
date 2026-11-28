"""Budget cap, confidence, and skip rules. No game, no spin file writes."""

import json
import os
import tempfile

from budget_signal import (
    apply_new_spins,
    build_signal,
    choose_auto,
    cold_reserve,
    outcome_summary,
    round_cap,
    save_bankroll,
)


def check(name, condition, detail):
    if not condition:
        raise SystemExit(f"FAIL {name}: {detail}")
    print(f"PASS {name}: {detail}")


def test_caps():
    check("flat cap", round_cap(30000, 30000) == 3000, round_cap(30000, 30000))
    check("down cap", round_cap(27000, 30000) == 2700, round_cap(27000, 30000))
    check("up cap", round_cap(36000, 30000) == 3600, round_cap(36000, 30000))
    check("tiny cap", round_cap(8000, 30000) == 800, round_cap(8000, 30000))
    for remaining, starting in ((30000, 30000), (27000, 30000), (36000, 30000), (1500, 1500), (1, 1)):
        cap = round_cap(remaining, starting)
        check(
            f"cap below stack {remaining}",
            cap < remaining and cap <= int(remaining * 0.15),
            f"cap {cap}",
        )


def test_skip_when_cap_cannot_fund_a_chip():
    signal = build_signal([17] * 20, {"starting": 30000, "remaining": 8000, "strategy": "auto"})
    check("skip under 1000", signal["action"] == "SKIP" and signal["total_stake"] == 0, signal["action"])
    check("skip stake empty", signal["placements"] == [], signal["placements"])


def test_flat_stack_never_exceeds_3000():
    quiet = build_signal([17] * 8, {"starting": 30000, "remaining": 30000, "strategy": "auto"})
    check("high stays in 10 percent", quiet["total_stake"] <= 3000, quiet["total_stake"])
    check("high not all in", quiet["total_stake"] < 30000, quiet["total_stake"])
    signal = build_signal([17] * 20, {"starting": 30000, "remaining": 30000, "strategy": "auto", "cap_percent": 50})
    check("chosen cap can exceed 10 percent", signal["total_stake"] > 3000 and signal["total_stake"] <= 15000, signal["total_stake"])
    check("extreme not all in", signal["total_stake"] < 30000, signal["total_stake"])
    if signal["action"] == "PLACE":
        check("best and worst present", "best" in signal and "worst" in signal, signal["worst"])
        check("worst is not the whole stack", signal["worst"] > -30000, signal["worst"])


def test_balanced_history_skips():
    # Two spins cannot reach a medium lead (4 even-money, or 3 dozen). A weak read must skip.
    signal = build_signal([1, 2], {"starting": 30000, "remaining": 30000, "strategy": "auto"})
    check("low confidence skips", signal["action"] == "SKIP", f"{signal['action']} {signal.get('reason')}")
    check("no lone cold chip", signal["placements"] == [], signal["placements"])


def test_cold_reserve():
    gone = [17] * 40
    check("zero gets 5000 when cap allows", cold_reserve(gone, 7000) == (0, 5000), cold_reserve(gone, 7000))
    check("reserve omitted when main would starve", cold_reserve(gone, 1500) is None, cold_reserve(gone, 1500))
    signal = build_signal(gone, {"starting": 30000, "remaining": 30000, "strategy": "shield"})
    cold = [item for item in signal["placements"] if item.get("role") == "cold"]
    check("one cold chip", len(cold) <= 1, cold)
    if cold:
        check("cold is zero first", cold[0]["numbers"] == (0,), cold[0]["numbers"])
        check("cold chip fits the raised cap", cold[0]["stake"] in (1000, 5000) and cold[0]["stake"] < 30000, cold[0]["stake"])


def test_high_confidence_is_priority():
    picked = choose_auto(
        [
            {"name": "hedge", "band": "high", "drawdown": 5000, "net": -2000},
            {"name": "shield", "band": "medium", "drawdown": 1000, "net": 4000},
        ],
        sample=20,
    )
    check("high beats calmer medium", picked == "hedge", picked)
    calm = choose_auto(
        [
            {"name": "hedge", "band": "high", "drawdown": 8000, "net": 5000},
            {"name": "shield", "band": "high", "drawdown": 1000, "net": 100},
        ],
        sample=20,
    )
    check("shallower high wins", calm == "shield", calm)
    skipped = choose_auto(
        [
            {"name": "shield", "band": "medium", "drawdown": 1000, "net": -500},
            {"name": "hedge", "band": "medium", "drawdown": 2000, "net": -100},
        ],
        sample=20,
    )
    check("all-negative medium skips", skipped == "skip", skipped)
    low = choose_auto(
        [{"name": "shield", "band": "low", "drawdown": 0, "net": 10000}],
        sample=20,
    )
    check("low never places", low == "skip", low)


def test_even_money_table():
    reds = (1, 3, 5, 7, 9, 12, 14, 16, 18, 19, 21, 23, 25, 27, 30, 32, 34, 36)
    summary = outcome_summary([{"numbers": reds, "stake": 1000, "payout_multiple": 1}])
    check("red best", summary["best"] == 1000, summary["best"])
    check("red worst", summary["worst"] == -1000, summary["worst"])
    check("red wins", summary["win_count"] == 18, summary["win_count"])


def test_apply_does_not_replay():
    folder = tempfile.mkdtemp()
    path = os.path.join(folder, "feltpulse_bankroll.json")
    spins = [17] * 20
    first = apply_new_spins(spins, {"starting": 30000, "remaining": 30000, "applied_through": 20}, path)
    again = apply_new_spins(spins, first, path)
    check("cursor holds", again["applied_through"] == 20, again["applied_through"])
    check("remaining holds", again["remaining"] == first["remaining"], f"{again['remaining']} vs {first['remaining']}")
    longer = spins + [2]
    moved = apply_new_spins(longer, again, path)
    check("one new spin moves cursor", moved["applied_through"] == 21, moved["applied_through"])
    check("file not the live csv", not path.endswith("feltpulse_spins.csv"), path)


def test_report_does_not_write_the_live_bankroll():
    from suggestion_ledger import public_report

    live = os.path.join(os.path.dirname(__file__), "data", "feltpulse_bankroll.json")
    existed = os.path.isfile(live)
    report = public_report([17] * 12, bankroll={"starting": 30000, "remaining": 30000, "strategy": "auto"}, persist=False)
    check("report has action", report["suggestion"]["action"] in ("PLACE", "SKIP"), report["suggestion"]["action"])
    check("persist false leaves live file", os.path.isfile(live) == existed, live)


def test_extreme_cap_stays_short_of_all_in():
    lifted = round_cap(30000, 30000, cap_percent=50)
    check("player cap 50", lifted == 15000, lifted)
    check("50 still not all in", lifted < 30000, lifted)
    check("invalid percent stays at 10", round_cap(30000, 30000, cap_percent=80) == 3000, round_cap(30000, 30000, cap_percent=80))


def test_column_stack_includes_the_corners_between():
    from budget_signal import _dozen_carpet_spots, _fill_one_k

    spins = [26, 29, 32, 35] * 3
    signal = build_signal(spins, {"starting": 30000, "remaining": 30000, "strategy": "stack", "cap_percent": 50})
    check("stack places", signal["action"] == "PLACE", signal.get("reason"))
    numbers = [tuple(item["numbers"]) for item in signal["placements"]]
    check("straight 35", (35,) in numbers, numbers)
    check("only 1k chips", all(chip["value"] == 1000 for item in signal["placements"] for chip in item["chips"]), signal["total_stake"])
    check("stake inside 50 percent", signal["total_stake"] <= 15000 and signal["total_stake"] < 30000, signal["total_stake"])
    full = _fill_one_k(_dozen_carpet_spots(2), 40000)
    full_numbers = [tuple(item["numbers"]) for item in full]
    check("carpet corner 25/26/28/29", (25, 26, 28, 29) in full_numbers, full_numbers)
    check("carpet corner 31/32/34/35", (31, 32, 34, 35) in full_numbers, full_numbers)
    check("carpet has a split", any(item["kind"] == "split" for item in full), [item["kind"] for item in full])
    check("full carpet stays 1k", all(chip["value"] == 1000 for item in full for chip in item["chips"]), full[0]["chips"])
    from budget_signal import line_by_numbers

    corner = line_by_numbers((14, 15, 17, 18))
    split = line_by_numbers((0, 2))
    check("corner 14-18", corner is not None and corner["kind"] == "corner" and corner["multiple"] == 8, corner)
    check("split 0/2", split is not None and split["kind"] == "split" and split["multiple"] == 17, split)


def test_session_folder_does_not_touch_live_csv():
    from session_log import save_session

    live = os.path.join(os.path.dirname(__file__), "data", "feltpulse_spins.csv")
    before = os.path.getmtime(live) if os.path.isfile(live) else None
    folder = tempfile.mkdtemp()
    save_session(folder, [1, 2, 3], {"action": "SKIP"}, [])
    after = os.path.getmtime(live) if os.path.isfile(live) else None
    check("session leaves live csv", before == after, f"{before} {after}")
    check("session wrote its own spins", os.path.isfile(os.path.join(folder, "spins.csv")), folder)
    check("session wrote prediction", os.path.isfile(os.path.join(folder, "prediction.json")), folder)


def test_strategy_save_survives_a_busy_bankroll_file():
    import threading
    import time

    folder = tempfile.mkdtemp()
    path = os.path.join(folder, "feltpulse_bankroll.json")
    save_bankroll(path, {"starting": 30000, "remaining": 30000, "strategy": "auto", "applied_through": 3})

    def hold_open():
        handle = open(path, "rb")
        time.sleep(0.4)
        handle.close()

    threading.Thread(target=hold_open, daemon=True).start()
    time.sleep(0.05)
    save_bankroll(path, {"starting": 30000, "remaining": 28000, "strategy": "hedge", "applied_through": 3})
    with open(path, encoding="utf-8") as handle:
        saved = json.load(handle)
    check("strategy saved while file was busy", saved["strategy"] == "hedge", saved)


def test_three_color_streak_is_not_medium():
    signal = build_signal([1, 14, 36], {"starting": 30000, "remaining": 30000, "strategy": "shield"})
    check("3 red is not medium", signal["action"] == "SKIP", signal.get("reason"))


def test_short_sample_prefers_stack_over_shield():
    trend = [1, 3, 5, 7, 9, 11]
    picked = choose_auto(
        [
            {"name": "reversion", "band": "medium", "drawdown": 100, "net": 10},
            {"name": "stack", "band": "medium", "drawdown": 900, "net": -1},
        ],
        sample=5,
        spins=trend,
    )
    check("trending short sample prefers stack", picked == "stack", picked)
    choppy = [1, 20, 3, 22, 5, 24, 7, 26]
    cold = choose_auto(
        [
            {"name": "shield", "band": "medium", "drawdown": 100, "net": 10},
            {"name": "reversion", "band": "medium", "drawdown": 900, "net": -1},
        ],
        sample=5,
        spins=choppy,
    )
    check("choppy short sample prefers reversion", cold == "reversion", cold)


def test_reversion_stops_at_the_chase_cap():
    from budget_signal import build_cold_dozen_stack, resolve_auto_plan

    placed = build_cold_dozen_stack([13] * 12, 3000)
    check("cold dozen stack places", placed is not None and placed["band"] == "extreme", placed)
    check("cold dozen stays inside the passed budget", sum(item["stake"] for item in placed["placements"]) <= 3000, placed)
    check("drought past 16 is not chased", build_cold_dozen_stack([13] * 18, 9000) is None, "built")
    plan = resolve_auto_plan([13] * 12, {"starting": 30000, "remaining": 30000, "cap_percent": 50})
    check("healthy stack uses cold dozen stack", plan[0] == "stack" and plan[1] == 30, plan[:2])
    low = resolve_auto_plan([26, 29, 32, 35] * 3, {"starting": 30000, "remaining": 8000, "cap_percent": 50})
    check("low stack does not use a straight stack", low[0] != "stack", low[0])


def test_clear_uses_a_temp_path():
    from dashboard_server import reset_dashboard_storage

    folder = tempfile.mkdtemp()
    spins = os.path.join(folder, "spins.csv")
    bank = os.path.join(folder, "bank.json")
    save_bankroll(bank, {"starting": 30000, "remaining": 28000, "applied_through": 9, "recent": [{"result": "L"}]})
    with open(spins, "w", encoding="utf-8") as handle:
        handle.write("spin_index,number\n1,14\n")
    reset_dashboard_storage(spins, bank)
    with open(spins, encoding="utf-8") as handle:
        text = handle.read()
    with open(bank, encoding="utf-8") as handle:
        saved = json.load(handle)
    check("clear empties spins", "14" not in text, text)
    check("clear zeros cursor", saved["applied_through"] == 0 and saved["recent"] == [], saved)
    check("clear keeps the stack", saved["remaining"] == 28000, saved)


def main():
    test_caps()
    test_skip_when_cap_cannot_fund_a_chip()
    test_flat_stack_never_exceeds_3000()
    test_balanced_history_skips()
    test_cold_reserve()
    test_high_confidence_is_priority()
    test_even_money_table()
    test_apply_does_not_replay()
    test_session_folder_does_not_touch_live_csv()
    test_extreme_cap_stays_short_of_all_in()
    test_column_stack_includes_the_corners_between()
    test_report_does_not_write_the_live_bankroll()
    test_strategy_save_survives_a_busy_bankroll_file()
    test_three_color_streak_is_not_medium()
    test_short_sample_prefers_stack_over_shield()
    test_reversion_stops_at_the_chase_cap()
    test_clear_uses_a_temp_path()
    print("ALL PASS")


if __name__ == "__main__":
    main()
