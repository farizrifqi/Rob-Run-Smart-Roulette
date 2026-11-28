"""Display-only chip suggestions and a scored ledger for FeltPulse.

This module does not place bets, click, read memory, inject, or edit packets.
It rebuilds signal weights from the scored ledger on every call. Nothing here
is a guaranteed edge. The wheel is treated as fair RNG.
"""

from __future__ import annotations

import os
import sys

EU = [
    0, 32, 15, 19, 4, 21, 2, 25, 17, 34, 6, 27, 13, 36, 11, 30, 8, 23, 10,
    5, 24, 16, 33, 1, 20, 14, 31, 9, 22, 18, 29, 7, 28, 12, 35, 3, 26,
]
POS = {number: index for index, number in enumerate(EU)}
REDS = {1, 3, 5, 7, 9, 12, 14, 16, 18, 19, 21, 23, 25, 27, 30, 32, 34, 36}

SIGNAL_NAMES = [
    "Frequency (hot)",
    "Recent form",
    "Due (gap)",
    "Wheel neighbours",
    "Pocket jumps",
    "Transitions",
]
SIGNAL_SHORT = ["Hot", "Recent", "Due", "Neighbours", "Jumps", "Transitions"]

# The app states a European wheel and a 2.70% house edge. It does not define
# payout multiples. These are the standard European single-zero profit odds
# for the bet types the dashboard already models. Profit only: a hit adds
# stake * multiple, a miss subtracts the stake.
PAYOUT_MULTIPLE = {
    "straight": 35,
    "dozen": 2,
    "column": 2,
    "half": 1,
    "parity": 1,
    "colour": 1,
}
PAYOUT_ASSUMPTION = (
    "Payout multiples are not defined in the app. Scores use standard "
    "European single-zero profit odds, matching the stated 2.70% house edge: "
    "straight 35:1, dozen and column 2:1, red/black, odd/even, and high/low 1:1. "
    "A hit adds that profit. A miss loses the stake."
)
DISCLAIMER = (
    "Display only. The ledger scores suggestions. It does not predict the next spin. "
    "The game is 100% RNG and no real money is used. Nothing here is a guaranteed edge."
)

CHIP_VALUES = (1000, 5000, 25000, 50000, 100000)
STAKE_CAP = 200000
SUGGEST_MIN = 2
HISTORY = 300
WALK = 80
WEIGHT_WINDOW = 40
TOP_K = 6

# Many 1000 chips stay in every mix. Higher values are listed only so a
# later tier can use them after the ledger supports that mix.
CHIP_MIXES = (
    {
        "name": "1000 and 5000",
        "primary": ((1000, 12),),
        "secondary": ((1000, 8),),
        "area": ((5000, 4),),
    },
    {
        "name": "1000, 5000, and 25000",
        "primary": ((1000, 16), (5000, 2)),
        "secondary": ((1000, 10),),
        "area": ((25000, 1), (5000, 2), (1000, 4)),
    },
    {
        "name": "1000, 5000, and 50000",
        "primary": ((1000, 20), (5000, 2)),
        "secondary": ((1000, 12), (5000, 1)),
        "area": ((50000, 1), (5000, 2), (1000, 6)),
    },
    {
        "name": "1000, 5000, and 100000",
        "primary": ((1000, 24), (5000, 4)),
        "secondary": ((1000, 12), (5000, 2)),
        "area": ((100000, 1), (5000, 4), (1000, 8)),
    },
)


def _numbers(pred) -> tuple[int, ...]:
    return tuple(number for number in range(37) if pred(number))


AREAS = (
    {
        "key": "d1",
        "kind": "dozen",
        "label": "1st 12 (1-12)",
        "payout_multiple": 2,
        "fair": 12,
        "numbers": _numbers(lambda n: 1 <= n <= 12),
    },
    {
        "key": "d2",
        "kind": "dozen",
        "label": "2nd 12 (13-24)",
        "payout_multiple": 2,
        "fair": 12,
        "numbers": _numbers(lambda n: 13 <= n <= 24),
    },
    {
        "key": "d3",
        "kind": "dozen",
        "label": "3rd 12 (25-36)",
        "payout_multiple": 2,
        "fair": 12,
        "numbers": _numbers(lambda n: 25 <= n <= 36),
    },
    {
        "key": "c3",
        "kind": "column",
        "label": "column 3,6,9...",
        "payout_multiple": 2,
        "fair": 12,
        "numbers": _numbers(lambda n: n > 0 and n % 3 == 0),
    },
    {
        "key": "c2",
        "kind": "column",
        "label": "column 2,5,8...",
        "payout_multiple": 2,
        "fair": 12,
        "numbers": _numbers(lambda n: n > 0 and n % 3 == 2),
    },
    {
        "key": "c1",
        "kind": "column",
        "label": "column 1,4,7...",
        "payout_multiple": 2,
        "fair": 12,
        "numbers": _numbers(lambda n: n > 0 and n % 3 == 1),
    },
    {
        "key": "lo",
        "kind": "half",
        "label": "1-18",
        "payout_multiple": 1,
        "fair": 18,
        "numbers": _numbers(lambda n: 1 <= n <= 18),
    },
    {
        "key": "ev",
        "kind": "parity",
        "label": "EVEN",
        "payout_multiple": 1,
        "fair": 18,
        "numbers": _numbers(lambda n: n > 0 and n % 2 == 0),
    },
    {
        "key": "rd",
        "kind": "colour",
        "label": "RED",
        "payout_multiple": 1,
        "fair": 18,
        "numbers": _numbers(lambda n: n in REDS),
    },
    {
        "key": "bk",
        "kind": "colour",
        "label": "BLACK",
        "payout_multiple": 1,
        "fair": 18,
        "numbers": _numbers(lambda n: n > 0 and n not in REDS),
    },
    {
        "key": "od",
        "kind": "parity",
        "label": "ODD",
        "payout_multiple": 1,
        "fair": 18,
        "numbers": _numbers(lambda n: n % 2 == 1),
    },
    {
        "key": "hi",
        "kind": "half",
        "label": "19-36",
        "payout_multiple": 1,
        "fair": 18,
        "numbers": _numbers(lambda n: n >= 19),
    },
)


def allowed_for_tier(tier: int) -> tuple[int, ...]:
    if tier <= 0:
        return (1000, 5000)
    if tier == 1:
        return (1000, 5000, 25000)
    if tier == 2:
        return (1000, 5000, 25000, 50000)
    return CHIP_VALUES


def _stake(chips: tuple[tuple[int, int], ...] | list[tuple[int, int]]) -> int:
    return sum(value * count for value, count in chips)


def _validate_mixes() -> None:
    for tier, mix in enumerate(CHIP_MIXES):
        allowed = set(allowed_for_tier(tier))
        total = 0
        saw_thousand = False
        for role in ("primary", "secondary", "area"):
            for value, count in mix[role]:
                if value not in CHIP_VALUES or value not in allowed or count < 1:
                    raise RuntimeError("chip mix uses a value the ledger does not allow")
                if value == 1000:
                    saw_thousand = True
                total += value * count
        if not saw_thousand or total > STAKE_CAP or total <= 0:
            raise RuntimeError("chip mix breaks the 200000 cap or drops the 1000-chip preference")


_validate_mixes()


def clean_spins(spins) -> list[int]:
    cleaned = []
    for item in spins or []:
        try:
            number = int(item)
        except (TypeError, ValueError):
            continue
        if 0 <= number <= 36:
            cleaned.append(number)
    return cleaned


def _norm(values: list[float]) -> list[float]:
    total = float(sum(values))
    if total <= 0:
        share = 1.0 / len(values)
        return [share] * len(values)
    return [value / total for value in values]


def signals(spins: list[int]) -> list[list[float]]:
    """Same six history signals the dashboard already blends. Needs 1+ spins."""
    length = len(spins)
    counts = [0] * 37
    recent = [0.0] * 37
    gap = [length] * 37
    decay = 0.5 ** (1.0 / 20.0)
    weight = 1.0
    for index in range(length - 1, -1, -1):
        number = spins[index]
        counts[number] += 1
        recent[number] += weight
        weight *= decay
        if gap[number] == length:
            gap[number] = length - 1 - index
    tail = spins[-8:]
    burst = [0] * 37
    for number in tail:
        burst[number] += 1
    for number, hits in enumerate(burst):
        if hits < 3:
            continue
        recent[number] *= 0.35
    last = spins[-1]
    neighbours = [0.2] * 37
    kernel = (1.0, 0.7, 0.45, 0.25)
    for age in range(min(8, length)):
        origin = POS[spins[length - 1 - age]]
        aged = 0.8 ** age
        for step in range(-3, 4):
            neighbours[EU[(origin + step) % 37]] += aged * kernel[abs(step)]
    for number, hits in enumerate(burst):
        if hits < 3:
            continue
        origin = POS[number]
        for step in range(-2, 3):
            neighbours[EU[(origin + step) % 37]] *= 0.55
    jumps = [1] * 37
    for index in range(1, length):
        jumps[(POS[spins[index]] - POS[spins[index - 1]]) % 37] += 1
    jump_to = [jumps[(POS[number] - POS[last]) % 37] for number in range(37)]
    transitions = [0.5] * 37
    for index in range(length - 1):
        if spins[index] == last:
            transitions[spins[index + 1]] += 1
    return [
        _norm([count + 1 for count in counts]),
        _norm([value + 0.3 for value in recent]),
        _norm([1.0 + (min(item, 111) / 37.0) ** 1.35 for item in gap]),
        _norm(neighbours),
        _norm(jump_to),
        _norm(transitions),
    ]


def blend(parts: list[list[float]], weights: list[float]) -> list[float]:
    total_weight = float(sum(weights))
    if total_weight <= 0:
        return [1.0 / 37.0] * 37
    mixed = [0.0] * 37
    for part, weight in zip(parts, weights):
        for number in range(37):
            mixed[number] += weight * part[number]
    return _norm(mixed)


def ranked_numbers(probs: list[float]) -> list[int]:
    return sorted(range(37), key=lambda number: (-probs[number], number))


def best_area(probs: list[float]) -> dict:
    ranked = []
    for area in AREAS:
        probability = sum(probs[number] for number in area["numbers"])
        fair = area["fair"] / 37.0
        ratio = probability / fair if fair else 0.0
        ranked.append((-ratio, -probability, area["key"], area))
    ranked.sort()
    return ranked[0][3]


def equal_weights() -> list[float]:
    return [1.0] * len(SIGNAL_NAMES)


def _window(scores: list[dict]) -> list[dict]:
    if not scores:
        return []
    return scores[-WEIGHT_WINDOW:]


def _trust(wins: int, losses: int) -> float:
    total = wins + losses
    if total <= 0:
        return 0.2
    win_rate = wins / total
    return min(1.0, max(0.2, (win_rate - 0.25) / 0.5))


def _performance(hits: int, trials: int) -> float:
    fair = TOP_K / 37.0
    smoothed = (hits + fair * 8.0) / (trials + 8.0)
    excess = smoothed - fair
    return max(0.35, 1.0 + excess * 6.0)


def recycle_weights(scores: list[dict]) -> list[float]:
    """Rebuild weights from the ledger. A cold method can recover as old losses leave the window."""
    window = _window(scores)
    if not window:
        return equal_weights()
    wins = sum(1 for row in window if row["result"] == "W")
    losses = len(window) - wins
    trust = _trust(wins, losses)
    short = window[-12:]
    weights = []
    for index in range(len(SIGNAL_NAMES)):
        long_hits = sum(row["signal_hits"][index] for row in window)
        short_hits = sum(row["signal_hits"][index] for row in short)
        performance = 0.55 * _performance(long_hits, len(window)) + 0.45 * _performance(short_hits, len(short))
        weights.append(round((1.0 - trust) * 1.0 + trust * performance, 3))
    return weights


def _role_stake(tier: int, role: str) -> int:
    return _stake(CHIP_MIXES[tier][role])


def shadow_net(scores: list[dict], tier: int) -> int:
    total = 0
    for row in scores:
        for role, info in row["roles"].items():
            stake = _role_stake(tier, role)
            if info["hit"]:
                total += stake * info["payout_multiple"]
            else:
                total -= stake
    return total


def supported_tier(scores: list[dict]) -> int:
    """Higher chips only after the scored window is ahead and the shadow mix is better."""
    window = _window(scores)
    if len(window) < 12:
        return 0
    wins = sum(1 for row in window if row["result"] == "W")
    losses = len(window) - wins
    if wins <= losses:
        return 0
    tier = 0
    gates = {1: 12, 2: 24, 3: 40}
    for candidate in (1, 2, 3):
        need = gates[candidate]
        if len(scores) < need:
            break
        sample = scores[-need:]
        if candidate == 3 and wins < losses + 4:
            break
        current = shadow_net(sample, tier)
        nxt = shadow_net(sample, candidate)
        if nxt > 0 and nxt > current:
            tier = candidate
        else:
            break
    return tier


def mix_reason(tier: int, scores: list[dict]) -> str:
    if tier <= 0:
        if len(scores) < 12:
            return (
                "Starting mix is many 1000 and 5000 chips. "
                "Higher chips stay off until at least 12 scored suggestions are ahead."
            )
        return (
            "The scored win/loss total does not support higher chips. "
            "The mix stays on many 1000 and 5000 chips."
        )
    unlocked = (25000, 50000, 100000)[tier - 1]
    return (
        f"The ledger moved the mix to include {unlocked} because that mix's shadow score "
        "was positive and ahead of the smaller mix. 1000 chips stay in the suggestion."
    )


def weight_note(wins: int, losses: int) -> str:
    total = wins + losses
    if total <= 0:
        return "No scored suggestions yet. Weights start equal and recycle from the ledger after the next spin."
    trust = _trust(wins, losses)
    if wins <= losses:
        return (
            f"Running total {losses} losses / {wins} wins pulled weights toward equal "
            f"(trust {trust:.2f}). A method that starts hitting can gain weight again. Not a frozen formula."
        )
    return (
        f"Running total {losses} losses / {wins} wins let hitting methods keep more weight "
        f"(trust {trust:.2f}). Weights are rebuilt from the ledger. Not a frozen formula."
    )


def _count_label(chips) -> str:
    return " + ".join(f"{count} x {value}" for value, count in chips)


def _placement(role: str, location: str, kind: str, numbers: tuple[int, ...], chips, payout_multiple: int) -> dict:
    stake = _stake(chips)
    return {
        "role": role,
        "location": location,
        "kind": kind,
        "numbers": numbers,
        "chips": [{"value": value, "count": count} for value, count in chips],
        "count_label": _count_label(chips),
        "stake": stake,
        "payout": f"{payout_multiple}:1",
        "payout_multiple": payout_multiple,
    }


def _neighbour(prior: int, probs: list[float], avoid: int) -> int | None:
    origin = POS[prior]
    picks = []
    for step in (1, 2, 3):
        for sign in (-1, 1):
            number = EU[(origin + sign * step) % 37]
            if number == avoid:
                continue
            picks.append((-probs[number], step, number))
    if not picks:
        return None
    picks.sort()
    return picks[0][2]


def build_suggestion(history: list[int], weights: list[float], tier: int, seq_index: int | None = None) -> dict | None:
    if len(history) < SUGGEST_MIN:
        return None
    tier = max(0, min(int(tier), len(CHIP_MIXES) - 1))
    parts = signals(history)
    mixed = blend(parts, weights)
    order = ranked_numbers(mixed)
    prior = history[-1]
    primary = order[0]
    neighbour = _neighbour(prior, mixed, primary)
    used_neighbour = neighbour is not None
    secondary = neighbour if used_neighbour else next(number for number in order if number != primary)
    area = best_area(mixed)
    wheel_index = POS[prior]
    mix = CHIP_MIXES[tier]
    if used_neighbour:
        secondary_location = f"neighbour {secondary} of prior {prior} (wheel index {wheel_index})"
    else:
        secondary_location = f"straight {secondary} (2nd pick; prior {prior}, wheel index {wheel_index})"
    placements = [
        _placement("primary", f"straight {primary}", "straight", (primary,), mix["primary"], 35),
        _placement("secondary", secondary_location, "straight", (secondary,), mix["secondary"], 35),
        _placement("area", area["label"], area["kind"], area["numbers"], mix["area"], area["payout_multiple"]),
    ]
    total = sum(item["stake"] for item in placements)
    if total > STAKE_CAP:
        raise RuntimeError("suggestion stake exceeded 200000")
    allowed = set(allowed_for_tier(tier))
    for item in placements:
        for chip in item["chips"]:
            if chip["value"] not in CHIP_VALUES or chip["value"] not in allowed or chip["count"] < 1:
                raise RuntimeError("suggestion used a chip outside the allowed list")
    return {
        "prior_spin": prior,
        "prior_seq": int(seq_index if seq_index is not None else len(history)),
        "prior_wheel_index": wheel_index,
        "headline": f"After spin {prior} (seq {seq_index if seq_index is not None else len(history)}, wheel index {wheel_index})",
        "placements": placements,
        "total_stake": total,
        "cap": STAKE_CAP,
        "mix": mix["name"],
        "tier": tier,
        "signal_top": [ranked_numbers(part)[:TOP_K] for part in parts],
    }


def score_suggestion(suggestion: dict, outcome: int) -> dict:
    """Score one already-built suggestion against the next spin. Does not place it."""
    net = 0
    lines = []
    roles = {}
    for placement in suggestion["placements"]:
        hit = outcome in placement["numbers"]
        stake = placement["stake"]
        multiple = placement["payout_multiple"]
        profit = stake * multiple if hit else -stake
        net += profit
        roles[placement["role"]] = {"hit": hit, "payout_multiple": multiple}
        lines.append({
            "location": placement["location"],
            "stake": stake,
            "payout": placement["payout"],
            "hit": hit,
            "net": profit,
        })
    return {
        "result": "W" if net > 0 else "L",
        "stake": suggestion["total_stake"],
        "net": net,
        "outcome": int(outcome),
        "payout": ", ".join(line["payout"] for line in lines),
        "lines": lines,
        "roles": roles,
        "signal_hits": [1 if outcome in top else 0 for top in suggestion["signal_top"]],
    }


def _history_at(spins: list[int], end: int) -> list[int]:
    return spins[max(0, end - HISTORY):end]


def evaluate(spins) -> dict:
    """Walk the list. Each suggestion is scored only against the spin that follows it."""
    clean = clean_spins(spins)
    scores: list[dict] = []
    max_stake = 0
    chip_values: set[int] = set()
    if len(clean) > SUGGEST_MIN:
        start = max(SUGGEST_MIN, len(clean) - WALK)
        for index in range(start, len(clean)):
            weights = recycle_weights(scores)
            tier = supported_tier(scores)
            suggestion = build_suggestion(clean[max(0, index - HISTORY):index], weights, tier, seq_index=index)
            if suggestion is None:
                continue
            max_stake = max(max_stake, suggestion["total_stake"])
            for placement in suggestion["placements"]:
                for chip in placement["chips"]:
                    chip_values.add(chip["value"])
            scores.append(score_suggestion(suggestion, clean[index]))
    weights = recycle_weights(scores)
    tier = supported_tier(scores)
    current = None
    if len(clean) >= SUGGEST_MIN:
        current = build_suggestion(clean[-HISTORY:], weights, tier, seq_index=len(clean))
        if current is not None:
            max_stake = max(max_stake, current["total_stake"])
            for placement in current["placements"]:
                for chip in placement["chips"]:
                    chip_values.add(chip["value"])
    return {
        "spins": clean,
        "scores": scores,
        "weights": weights,
        "tier": tier,
        "suggestion": current,
        "max_stake": max_stake,
        "chip_values": sorted(chip_values),
    }


def _public_placement(placement: dict) -> dict:
    return {
        "location": placement["location"],
        "count_label": placement["count_label"],
        "chips": placement["chips"],
        "stake": placement["stake"],
        "payout": placement["payout"],
    }


def _public_score(row: dict) -> dict:
    return {
        "result": row["result"],
        "stake": row["stake"],
        "net": row["net"],
        "payout": row["payout"],
        "outcome": row["outcome"],
    }


def public_report(spins, bankroll=None, persist=False) -> dict:
    from budget_signal import apply_new_spins, build_signal, comparison, load_bankroll

    full = evaluate(spins)
    clean = full["spins"]
    path = _bankroll_path()
    if bankroll is None:
        state = load_bankroll(path, spin_count=len(clean))
    else:
        state = {
            "starting": int(bankroll.get("starting", 30000)),
            "remaining": int(bankroll.get("remaining", bankroll.get("starting", 30000))),
            "applied_through": int(bankroll.get("applied_through", len(clean))),
            "strategy": bankroll.get("strategy") or "auto",
            "cap_percent": int(bankroll.get("cap_percent") or 10),
            "recent": list(bankroll.get("recent") or []),
        }
    if persist:
        state = apply_new_spins(clean, state, path)
    elif bankroll is None and not os.path.isfile(path):
        state["applied_through"] = len(clean)
    signal = None
    reason = "Need at least 2 spins before a chip suggestion."
    if len(clean) >= SUGGEST_MIN:
        signal = build_signal(clean, state)
        reason = None if signal.get("action") == "PLACE" else signal.get("reason")
    window = _window(full["scores"])
    wins = sum(1 for row in window if row["result"] == "W")
    losses = len(window) - wins
    net = sum(row["net"] for row in window)
    public_suggestion = None
    if signal is not None:
        public_suggestion = {
            "action": signal["action"],
            "strategy": signal["strategy"],
            "confidence": signal["confidence"],
            "prior_spin": clean[-1],
            "prior_seq": len(clean),
            "prior_wheel_index": POS[clean[-1]],
            "headline": signal["headline"],
            "placements": [_public_placement(item) for item in signal["placements"]],
            "total_stake": signal["total_stake"],
            "cap": signal["cap"],
            "mix": signal["mix"],
            "mix_reason": signal["mix_reason"],
            "reason": signal["reason"],
            "best": signal["best"],
            "worst": signal["worst"],
            "win_count": signal["win_count"],
            "win_chance": signal["win_chance"],
            "average": signal["average"],
            "big_win": signal["big_win"],
            "big_loss": signal["big_loss"],
            "starting": signal["starting"],
            "remaining": signal["remaining"],
            "fraction": round(signal["cap"] / signal["remaining"], 4) if signal["remaining"] else 0,
        }
        for source, public in zip(signal["placements"], public_suggestion["placements"]):
            public["key"] = source.get("key")
            public["kind"] = source.get("kind")
            public["numbers"] = list(source.get("numbers") or [])
            public["role"] = source.get("role")
    span = f"last {len(window)}" if len(full["scores"]) > WEIGHT_WINDOW else f"all {len(full['scores'])}"
    latest = _public_score(full["scores"][-1]) if full["scores"] else None
    session_net = state["remaining"] - state["starting"]
    return {
        "ready": public_suggestion is not None and public_suggestion["action"] == "PLACE",
        "reason": reason,
        "weights": full["weights"],
        "weight_names": list(SIGNAL_NAMES),
        "weight_note": weight_note(wins, losses),
        "wins": wins,
        "losses": losses,
        "net": net,
        "session_net": session_net,
        "span": span,
        "scored": len(full["scores"]),
        "recent": [_public_score(row) for row in full["scores"][-8:]],
        "latest": latest,
        "suggestion": public_suggestion,
        "comparison": comparison(clean, state["starting"]) if len(clean) >= SUGGEST_MIN else [],
        "sample_note": None if len(clean) >= 40 else "Fewer than 40 spins. The strategy ranking is noise, not a forecast.",
        "bankroll": {
            "starting": state["starting"],
            "remaining": state["remaining"],
            "applied_through": state["applied_through"],
            "strategy": state.get("strategy") or "auto",
            "cap_percent": int(state.get("cap_percent") or 10),
        },
        "disclaimer": DISCLAIMER,
        "payout_assumption": PAYOUT_ASSUMPTION,
        "max_stake": full["max_stake"],
        "chip_values": full["chip_values"],
        "trust": _trust(wins, losses),
    }


def _bankroll_path() -> str:
    if getattr(sys, "frozen", False):
        root = os.path.dirname(os.path.abspath(sys.executable))
    else:
        root = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(root, "data", "feltpulse_bankroll.json")


def format_overlay_html(report: dict) -> str:
    """One compact HUD line. The dashboard page holds the full cards."""
    losses = int(report.get("losses", 0))
    wins = int(report.get("wins", 0))
    ledger = f"{losses}L/{wins}W"
    suggestion = report.get("suggestion")
    if not suggestion or suggestion.get("action") == "SKIP":
        reason = (suggestion or {}).get("reason") or "need 2 spins"
        return (
            "<b style='color:#fde68a;'>CHIPS:</b> "
            f"<span style='color:#64748b;'>SKIP · {reason} · {ledger} · display only, no bet</span>"
        )
    places = " · ".join(
        f"{item['count_label']} on {item['location']}" for item in suggestion["placements"]
    )
    best = suggestion.get("best")
    worst = suggestion.get("worst")
    return (
        f"<b style='color:#fde68a;'>CHIPS:</b> {places}"
        f" · {suggestion['total_stake']}/{suggestion['cap']}"
        f" · best {best} · worst {worst} · {ledger} · display only"
    )
