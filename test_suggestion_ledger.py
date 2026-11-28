"""Deterministic checks for the display-only suggestion ledger. No game required."""

from suggestion_ledger import (
    CHIP_VALUES,
    STAKE_CAP,
    evaluate,
    public_report,
    recycle_weights,
    score_suggestion,
    supported_tier,
)

MIXED = [
    7, 19, 32, 4, 15, 28, 11, 0, 22, 36, 8, 17, 3, 26, 14, 29, 5, 21, 10, 33,
    2, 18, 27, 6, 31, 9, 24, 13, 35, 1, 20, 16, 30, 12, 25, 34, 23, 8, 19, 4,
]


def _roles(primary_hit, area_hit, area_multiple=2):
    return {
        "primary": {"hit": primary_hit, "payout_multiple": 35},
        "secondary": {"hit": False, "payout_multiple": 35},
        "area": {"hit": area_hit, "payout_multiple": area_multiple},
    }


def _row(result, net, hits, primary_hit=False, area_hit=False):
    return {
        "result": result,
        "net": net,
        "roles": _roles(primary_hit, area_hit),
        "signal_hits": hits,
    }


def check(name, condition, detail):
    if not condition:
        raise SystemExit(f"FAIL {name}: {detail}")
    print(f"PASS {name}: {detail}")


def assert_legal(report, name):
    suggestion = report["suggestion"]
    check(f"{name} suggestion", suggestion is not None, "signal present")
    stake = suggestion["total_stake"]
    remaining = suggestion["remaining"]
    check(f"{name} not all in", stake < remaining, f"stake {stake} remaining {remaining}")
    check(f"{name} cap", stake <= suggestion["cap"], f"stake {stake} cap {suggestion['cap']}")
    if suggestion["action"] == "SKIP":
        check(f"{name} skip stake", stake == 0, stake)
        return
    check(f"{name} place", suggestion["action"] == "PLACE" and stake >= 1000, suggestion["action"])
    for placement in suggestion["placements"]:
        check(f"{name} count", bool(placement["count_label"]), placement["location"])
        for chip in placement["chips"]:
            check(
                f"{name} chip",
                chip["value"] in CHIP_VALUES and chip["count"] >= 1,
                f"{chip['count']} x {chip['value']}",
            )
    check(f"{name} best worst", "best" in suggestion and "worst" in suggestion, suggestion["worst"])


def _quiet(spins, **kwargs):
    kwargs.setdefault("bankroll", {"starting": 30000, "remaining": 30000, "strategy": "auto", "applied_through": 10**6})
    kwargs.setdefault("persist", False)
    return public_report(spins, **kwargs)


def main():
    empty = _quiet([17])
    check("need two", empty["suggestion"] is None and empty["weights"] == [1.0] * 6, empty["reason"])

    quiet = _quiet([17, 17])
    check("equal before score", quiet["scored"] == 0 and quiet["weights"] == [1.0] * 6, str(quiet["weights"]))

    repeat = _quiet([17] * 20)
    assert_legal(repeat, "repeat17")
    suggestion = repeat["suggestion"]
    check("prior index", suggestion["prior_spin"] == 17 and suggestion["prior_wheel_index"] == 8, suggestion["headline"])
    check("budget caps a normal stake", suggestion["total_stake"] <= 3000 or suggestion["confidence"] == "extreme", suggestion["total_stake"])
    check("extreme still under the stack", suggestion["total_stake"] < suggestion["remaining"], suggestion["total_stake"])
    check("no 100000 on a 30000 stack", all(chip["value"] != 100000 for item in suggestion["placements"] for chip in item["chips"]), suggestion["mix"])
    check("wins recorded", repeat["wins"] == repeat["scored"] and repeat["losses"] == 0, f"{repeat['wins']}W/{repeat['losses']}L scored {repeat['scored']}")
    check("weights moved", repeat["weights"][0] > repeat["weights"][2], str(repeat["weights"]))
    check("keeps a legal chip", suggestion["action"] in ("PLACE", "SKIP"), suggestion["action"])
    latest = repeat["latest"]
    check("payout recorded", latest["result"] == "W" and "35:1" in latest["payout"] and latest["stake"] > 0, f"{latest['result']} stake {latest['stake']} payout {latest['payout']} net {latest['net']}")

    losing = [_row("L", -40000, [0, 0, 0, 0, 0, 0]) for _ in range(40)]
    check("losing mix stays small", supported_tier(losing) == 0, "tier 0")

    winning = [_row("W", 392000, [1, 1, 0, 1, 1, 1], primary_hit=True) for _ in range(12)]
    check("twelve wins unlock 25000 tier", supported_tier(winning) == 1, "tier 1")
    not_yet = [_row("W", 392000, [1, 1, 0, 1, 1, 1], primary_hit=True) for _ in range(11)]
    check("eleven wins stay on small chips", supported_tier(not_yet) == 0, "tier 0")

    long_win = _quiet([17] * 50)
    long_values = [chip["value"] for item in long_win["suggestion"]["placements"] for chip in item["chips"]]
    check(
        "flat budget blocks 100000",
        100000 not in long_values and long_win["suggestion"]["total_stake"] < 30000,
        f"stake {long_win['suggestion']['total_stake']} chips {sorted(set(long_values))}",
    )

    hit_bits = [1, 0, 0, 0, 0, 0]
    ahead = [_row("W", 1, hit_bits, primary_hit=True) for _ in range(20)]
    behind = [_row("L", -1, hit_bits) for _ in range(20)]
    ahead_w = recycle_weights(ahead)
    behind_w = recycle_weights(behind)
    check(
        "win/loss feeds weights",
        (ahead_w[0] - ahead_w[2]) > (behind_w[0] - behind_w[2]),
        f"ahead {ahead_w} behind {behind_w}",
    )

    hand = {
        "total_stake": 22000,
        "signal_top": [[5]] * 6,
        "placements": [
            {
                "role": "primary",
                "location": "straight 5",
                "numbers": (5,),
                "stake": 2000,
                "payout": "35:1",
                "payout_multiple": 35,
            },
            {
                "role": "secondary",
                "location": "straight 8",
                "numbers": (8,),
                "stake": 0,
                "payout": "35:1",
                "payout_multiple": 35,
            },
            {
                "role": "area",
                "location": "EVEN",
                "numbers": tuple(n for n in range(1, 37) if n % 2 == 0),
                "stake": 20000,
                "payout": "1:1",
                "payout_multiple": 1,
            },
        ],
    }
    scored = score_suggestion(hand, 5)
    check("hand score", scored["result"] == "W" and scored["net"] == 50000 and scored["payout"] == "35:1, 35:1, 1:1", f"net {scored['net']} payout {scored['payout']}")

    mixed = _quiet(MIXED)
    assert_legal(mixed, "mixed")
    check("mixed ledger", mixed["wins"] + mixed["losses"] == mixed["scored"], f"{mixed['losses']} losses / {mixed['wins']} wins net {mixed['net']}")
    again = _quiet(MIXED)
    check("recycle stable", again["weights"] == mixed["weights"] and again["suggestion"] == mixed["suggestion"], "same list, same weights")
    shorter = _quiet(MIXED[:-1])
    check("drop last spin rescores", shorter["scored"] == mixed["scored"] - 1, f"{shorter['scored']} vs {mixed['scored']}")

    print("ALL PASS")
    print(f"repeat17 weights={repeat['weights']}")
    print(f"repeat17 {repeat['losses']} losses / {repeat['wins']} wins net={repeat['net']} stake={suggestion['total_stake']} mix={suggestion['mix']}")
    for item in suggestion["placements"]:
        print(f"  {item['count_label']} on {item['location']} stake={item['stake']} payout={item['payout']}")
    print(f"mixed weights={mixed['weights']}")
    print(f"mixed {mixed['losses']} losses / {mixed['wins']} wins net={mixed['net']} stake={mixed['suggestion']['total_stake']} mix={mixed['suggestion']['mix']}")
    for item in mixed["suggestion"]["placements"]:
        print(f"  {item['count_label']} on {item['location']} stake={item['stake']} payout={item['payout']}")


if __name__ == "__main__":
    main()
