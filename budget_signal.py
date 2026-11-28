"""Display-only stake sizing for FeltPulse.

Does not place bets, click, read memory, inject, or edit packets.
A fair European wheel still has a 2.70% house edge. Nothing here removes it.
"""

from __future__ import annotations

import json
import os
import threading
import time

REDS = {1, 3, 5, 7, 9, 12, 14, 16, 18, 19, 21, 23, 25, 27, 30, 32, 34, 36}
CHIP = 1000
SPOT_CAP = 200000

OUTSIDES = (
    {"key": "rd", "label": "RED", "kind": "colour", "group": "colour", "multiple": 1,
     "numbers": tuple(n for n in range(1, 37) if n in REDS)},
    {"key": "bk", "label": "BLACK", "kind": "colour", "group": "colour", "multiple": 1,
     "numbers": tuple(n for n in range(1, 37) if n not in REDS)},
    {"key": "od", "label": "ODD", "kind": "parity", "group": "parity", "multiple": 1,
     "numbers": tuple(n for n in range(1, 37) if n % 2 == 1)},
    {"key": "ev", "label": "EVEN", "kind": "parity", "group": "parity", "multiple": 1,
     "numbers": tuple(n for n in range(1, 37) if n % 2 == 0)},
    {"key": "lo", "label": "1-18", "kind": "half", "group": "half", "multiple": 1,
     "numbers": tuple(n for n in range(1, 19))},
    {"key": "hi", "label": "19-36", "kind": "half", "group": "half", "multiple": 1,
     "numbers": tuple(n for n in range(19, 37))},
    {"key": "d1", "label": "1st 12 (1-12)", "kind": "dozen", "group": "dozen", "multiple": 2,
     "numbers": tuple(n for n in range(1, 13))},
    {"key": "d2", "label": "2nd 12 (13-24)", "kind": "dozen", "group": "dozen", "multiple": 2,
     "numbers": tuple(n for n in range(13, 25))},
    {"key": "d3", "label": "3rd 12 (25-36)", "kind": "dozen", "group": "dozen", "multiple": 2,
     "numbers": tuple(n for n in range(25, 37))},
    {"key": "c1", "label": "column 1,4,7...", "kind": "column", "group": "column", "multiple": 2,
     "numbers": tuple(n for n in range(1, 37) if n % 3 == 1)},
    {"key": "c2", "label": "column 2,5,8...", "kind": "column", "group": "column", "multiple": 2,
     "numbers": tuple(n for n in range(1, 37) if n % 3 == 2)},
    {"key": "c3", "label": "column 3,6,9...", "kind": "column", "group": "column", "multiple": 2,
     "numbers": tuple(n for n in range(1, 37) if n % 3 == 0)},
)
BY_KEY = {item["key"]: item for item in OUTSIDES}
GROUPS = {
    "colour": ("rd", "bk"),
    "parity": ("od", "ev"),
    "half": ("lo", "hi"),
    "dozen": ("d1", "d2", "d3"),
    "column": ("c1", "c2", "c3"),
}


def round_cap(remaining: int, starting: int, band: str = "normal", cap_percent: int = 10) -> int:
    remaining = max(0, int(remaining))
    if remaining <= 1:
        return 0
    percent = int(cap_percent) if int(cap_percent) in (10, 20, 30, 50) else 10
    raw = int(remaining * percent / 100)
    return max(0, min(raw, remaining - 1))


def _clean(spins) -> list[int]:
    cleaned = []
    for item in spins or []:
        try:
            number = int(item)
        except (TypeError, ValueError):
            continue
        if 0 <= number <= 36:
            cleaned.append(number)
    return cleaned


def _gaps(spins: list[int]) -> list[int]:
    length = len(spins)
    gap = [length] * 37
    for index, number in enumerate(spins):
        gap[number] = length - 1 - index
    return gap


def cold_reserve(spins, cap: int):
    """One cold chip held back from the main bet, or None if it would starve that bet."""
    clean = _clean(spins)
    if not clean or cap < CHIP:
        return None
    gap = _gaps(clean)
    qualified = []
    if gap[0] >= 20:
        qualified.append(0)
    for number in range(1, 37):
        if gap[number] >= 25:
            qualified.append(number)
    if not qualified:
        return None
    if 0 in qualified:
        number = 0
    else:
        number = max(qualified, key=lambda item: (gap[item], -item))
    if gap[number] >= 40 and cap >= 6000:
        return (number, 5000)
    if cap - CHIP >= CHIP:
        return (number, CHIP)
    return None


def outcome_summary(placements) -> dict:
    if not placements:
        return {"best": 0, "worst": 0, "win_count": 0, "average": 0.0}
    profits = []
    for outcome in range(37):
        net = 0
        for item in placements:
            stake = int(item["stake"])
            if outcome in item["numbers"]:
                net += stake * int(item["payout_multiple"])
            else:
                net -= stake
        profits.append(net)
    return {
        "best": max(profits),
        "worst": min(profits),
        "win_count": sum(1 for profit in profits if profit > 0),
        "average": sum(profits) / 37.0,
    }


def choose_auto(candidates: list[dict], sample: int, spins: list[int] | None = None) -> str:
    chop = _regime_alternation(spins or [])
    cold_names = {"reversion", "cold_sector"}
    hot_names = {"stack", "shield", "hedge"}

    def _regime_bias(name: str) -> int:
        if chop >= 0.62:
            return 0 if name in cold_names else 1
        if chop <= 0.38:
            return 0 if name in hot_names else 1
        return 0

    for tier in ("extreme", "high"):
        group = [item for item in candidates if item.get("band") == tier]
        if group:
            group.sort(key=lambda item: (_regime_bias(item["name"]), item["drawdown"], -item["net"], item["name"]))
            return group[0]["name"]

    medium = [item for item in candidates if item.get("band") == "medium"]
    if not medium:
        return "skip"
    if int(sample) < 12:
        medium.sort(key=lambda item: (_regime_bias(item["name"]), item["name"]))
        return medium[0]["name"]
    if all(item["net"] < 0 for item in medium):
        return "skip"
    medium.sort(key=lambda item: (_regime_bias(item["name"]), item["drawdown"], -item["net"], item["name"]))
    return medium[0]["name"]


def _regime_alternation(spins: list[int], window: int = 15) -> float:
    """Flip rate from 0.0 (pure streak) to 1.0 (pure chop) on colour, parity, and half."""
    recent = [number for number in spins[-window:] if number > 0]
    if len(recent) < 6:
        return 0.5
    flips = 0
    total = 0
    for left, right in zip(recent[:-1], recent[1:]):
        flips += int((left in REDS) != (right in REDS))
        flips += int((left % 2) != (right % 2))
        flips += int((left <= 18) != (right <= 18))
        total += 3
    return flips / float(max(total, 1))


def build_reversion(spins: list[int], budget: int):
    """Target the most overdue outside group, and stop chasing a drought that is already extreme."""
    if budget < CHIP or len(spins) < 12:
        return None
    window = spins[-30:]
    count = len(window)
    best = None
    for item in OUTSIDES:
        wanted = set(item["numbers"])
        chance = len(wanted) / 37.0
        observed = sum(1 for number in window if number in wanted)
        expected = count * chance
        std = (count * chance * (1.0 - chance)) ** 0.5
        score_z = (observed - expected) / std if std > 0 else 0.0
        drought = 0
        for number in reversed(spins):
            if number in wanted:
                break
            drought += 1
        if item["group"] in ("dozen", "column"):
            if drought > 16:
                continue
            if drought >= 11 or score_z <= -2.3:
                band = "high"
            elif drought >= 8 or score_z <= -1.8:
                band = "medium"
            else:
                band = "low"
        else:
            if drought > 11:
                continue
            if drought >= 7 or score_z <= -2.4:
                band = "high"
            elif drought >= 5 or score_z <= -1.9:
                band = "medium"
            else:
                band = "low"
        if band == "low":
            continue
        rank = ({"high": 2, "medium": 1}[band], -score_z, drought, item["key"])
        if best is None or rank > best[0]:
            best = (rank, item, band, score_z, drought)
    if best is None:
        return None
    _rank, item, band, score_z, drought = best
    stake = min((budget // CHIP) * CHIP, SPOT_CAP)
    return {
        "band": band,
        "reason": (
            f"Cold reversion on {item['label']}: absent {drought} spins (Z={score_z:+.2f} over {count} spins). "
            f"{band.capitalize()} mean-reversion signal. A longer drought than the chase cap is a skip."
        ),
        "placements": [_area_placement("reversion", item, stake)],
    }


def build_cold_sector(spins: list[int], budget: int):
    """Five 1000 chips on a cold wheel arc. Not one straight on a single cold number."""
    from suggestion_ledger import EU

    if budget < CHIP * 5 or len(spins) < 35:
        return None
    gap = _gaps(spins)
    best_arc = None
    for index in range(37):
        arc = tuple(EU[(index + offset) % 37] for offset in range(-2, 3))
        average = sum(gap[number] for number in arc) / 5.0
        shortest = min(gap[number] for number in arc)
        if 45.0 <= average <= 75.0 and shortest >= 22:
            if best_arc is None or average > best_arc[0]:
                best_arc = (average, arc)
    if best_arc is None:
        return None
    average, arc = best_arc
    band = "high" if average >= 55.0 else "medium"
    return {
        "band": band,
        "reason": (
            f"Cold wheel arc {', '.join(str(number) for number in arc)}: avg gap {average:.1f} spins. "
            "Covers 5 adjacent pockets (13.5%)."
        ),
        "placements": [_straight_placement("cold_sector", number, CHIP) for number in arc],
    }


def _hits(spins: list[int], numbers) -> int:
    wanted = set(numbers)
    return sum(1 for number in spins[-30:] if number in wanted)


def _trailing(spins: list[int], numbers) -> int:
    wanted = set(numbers)
    streak = 0
    for number in reversed(spins):
        if number not in wanted:
            break
        streak += 1
    return streak


def _band_from_streak(streak: int, group: str) -> str:
    if group in ("dozen", "column"):
        if streak >= 6:
            return "extreme"
        if streak >= 4:
            return "high"
        if streak >= 3:
            return "medium"
        return "low"
    if streak >= 7:
        return "extreme"
    if streak >= 5:
        return "high"
    if streak >= 4:
        return "medium"
    return "low"


def _best_outside(spins: list[int], exclude: int | None = None):
    hits = {item["key"]: _hits(spins, item["numbers"]) for item in OUTSIDES}
    best = None
    for group, keys in GROUPS.items():
        family = 0 if group in ("dozen", "column") else 1
        for key in keys:
            item = BY_KEY[key]
            if exclude is not None and exclude in item["numbers"]:
                continue
            streak = _trailing(spins, item["numbers"])
            band = _band_from_streak(streak, group)
            rank = ({"extreme": 3, "high": 2, "medium": 1, "low": 0}[band], family, streak, key)
            if best is None or rank > best[0]:
                best = (rank, item, streak, band)
    return best


def _area_placement(role: str, item: dict, stake: int) -> dict:
    count = stake // CHIP
    return {
        "role": role,
        "key": item["key"],
        "location": item["label"],
        "kind": item["kind"],
        "numbers": item["numbers"],
        "chips": [{"value": CHIP, "count": count}],
        "count_label": f"{count} x {CHIP}",
        "stake": stake,
        "payout": f"{item['multiple']}:1",
        "payout_multiple": item["multiple"],
    }


def _straight_placement(role: str, number: int, stake: int, multiple: int = 35) -> dict:
    count = stake // CHIP if stake == CHIP else stake // stake
    value = stake if stake in (1000, 5000, 25000, 50000, 100000) else CHIP
    count = stake // value
    return {
        "role": role,
        "key": f"n{number}",
        "location": f"straight {number}",
        "kind": "straight",
        "numbers": (number,),
        "chips": [{"value": value, "count": count}],
        "count_label": f"{count} x {value}",
        "stake": value * count,
        "payout": f"{multiple}:1",
        "payout_multiple": multiple,
    }


def _columns() -> list[tuple[int, int, int]]:
    return [(1 + 3 * index, 2 + 3 * index, 3 + 3 * index) for index in range(12)]


def _line_catalog() -> tuple[dict, ...]:
    lines = []
    for number in (1, 2, 3):
        lines.append({"kind": "split", "label": f"split 0/{number}", "multiple": 17, "numbers": (0, number)})
    lines.append({"kind": "basket", "label": "basket 0/1/2", "multiple": 11, "numbers": (0, 1, 2)})
    lines.append({"kind": "basket", "label": "basket 0/2/3", "multiple": 11, "numbers": (0, 2, 3)})
    columns = _columns()
    for index, (bottom, mid, top) in enumerate(columns):
        lines.append({"kind": "street", "label": f"street {bottom}-{top}", "multiple": 11, "numbers": (bottom, mid, top)})
        lines.append({"kind": "split", "label": f"split {bottom}/{mid}", "multiple": 17, "numbers": (bottom, mid)})
        lines.append({"kind": "split", "label": f"split {mid}/{top}", "multiple": 17, "numbers": (mid, top)})
        if index + 1 >= len(columns):
            continue
        next_bottom, next_mid, next_top = columns[index + 1]
        lines.append({"kind": "split", "label": f"split {bottom}/{next_bottom}", "multiple": 17, "numbers": (bottom, next_bottom)})
        lines.append({"kind": "split", "label": f"split {mid}/{next_mid}", "multiple": 17, "numbers": (mid, next_mid)})
        lines.append({"kind": "split", "label": f"split {top}/{next_top}", "multiple": 17, "numbers": (top, next_top)})
        lines.append({
            "kind": "corner",
            "label": f"corner {bottom}/{mid}/{next_bottom}/{next_mid}",
            "multiple": 8,
            "numbers": tuple(sorted((bottom, mid, next_bottom, next_mid))),
        })
        lines.append({
            "kind": "corner",
            "label": f"corner {mid}/{top}/{next_mid}/{next_top}",
            "multiple": 8,
            "numbers": tuple(sorted((mid, top, next_mid, next_top))),
        })
        lines.append({
            "kind": "six",
            "label": f"six {bottom}-{next_top}",
            "multiple": 5,
            "numbers": tuple(sorted((bottom, mid, top, next_bottom, next_mid, next_top))),
        })
    return tuple(lines)


LINES = _line_catalog()
_LINE_NEED = {
    "split": {"medium": 4, "high": 6, "extreme": 8},
    "street": {"medium": 5, "high": 7, "extreme": 9},
    "basket": {"medium": 5, "high": 7, "extreme": 9},
    "corner": {"medium": 6, "high": 8, "extreme": 10},
    "six": {"medium": 8, "high": 10, "extreme": 12},
}


def line_by_numbers(numbers) -> dict | None:
    wanted = tuple(sorted(int(number) for number in numbers))
    for item in LINES:
        if tuple(sorted(item["numbers"])) == wanted:
            return item
    return None


def _line_band(kind: str, hits: int) -> str:
    need = _LINE_NEED[kind]
    if hits >= need["extreme"]:
        return "extreme"
    if hits >= need["high"]:
        return "high"
    if hits >= need["medium"]:
        return "medium"
    return "low"


def best_line(spins: list[int]):
    if len(spins) < 12:
        return None
    window = spins[-30:]
    best = None
    for item in LINES:
        wanted = set(item["numbers"])
        seen = [number for number in window if number in wanted]
        if len(set(seen)) < 2:
            continue
        streak = _trailing(spins, item["numbers"])
        distinct = len(set(seen))
        if distinct < 2 or streak < 2:
            continue
        band = _band_from_streak(streak, "line")
        if band == "low":
            continue
        rank = ({"extreme": 3, "high": 2, "medium": 1}[band], streak, -len(item["numbers"]))
        if best is None or rank > best[0]:
            best = (rank, item, streak, band)
    return best


COLUMN_RUNS = (
    ((1, 4, 7, 10, 13, 16, 19, 22, 25, 28, 31, 34), (2, 5, 8, 11, 14, 17, 20, 23, 26, 29, 32, 35)),
    ((2, 5, 8, 11, 14, 17, 20, 23, 26, 29, 32, 35), (1, 4, 7, 10, 13, 16, 19, 22, 25, 28, 31, 34)),
    ((3, 6, 9, 12, 15, 18, 21, 24, 27, 30, 33, 36), (2, 5, 8, 11, 14, 17, 20, 23, 26, 29, 32, 35)),
)


def _dozen_index(number: int) -> int:
    return (int(number) - 1) // 12


def _spot_from_line(kind: str, numbers) -> tuple | None:
    line = line_by_numbers(numbers)
    if line is None:
        return None
    return (kind, line["label"], line["numbers"], line["multiple"])


def _dozen_carpet_spots(dozen_index: int) -> list[tuple]:
    """Straights, then corners, then splits, for one 3 by 4 dozen block."""
    columns = _columns()[dozen_index * 4:(dozen_index + 1) * 4]
    spots = []
    for row in (2, 1, 0):
        for column in columns:
            number = column[row]
            spots.append(("straight", number, (number,), 35))
    for left, right in zip(columns, columns[1:]):
        for pair in ((0, 1), (1, 2)):
            spot = _spot_from_line("corner", (left[pair[0]], left[pair[1]], right[pair[0]], right[pair[1]]))
            if spot:
                spots.append(spot)
    for column in columns:
        for pair in ((0, 1), (1, 2)):
            spot = _spot_from_line("split", (column[pair[0]], column[pair[1]]))
            if spot:
                spots.append(spot)
    for left, right in zip(columns, columns[1:]):
        for row in (0, 1, 2):
            spot = _spot_from_line("split", (left[row], right[row]))
            if spot:
                spots.append(spot)
    return spots


def _fill_one_k(spots: list[tuple], budget: int) -> list[dict]:
    """Stack 1000 chips across the carpet. Never one fat chip, never past the budget."""
    if budget < CHIP or not spots:
        return []
    chips_left = budget // CHIP
    counts = [0] * len(spots)
    while chips_left > 0 and any(count < 200 for count in counts):
        progressed = False
        for index, count in enumerate(counts):
            if chips_left <= 0:
                break
            if count >= 200:
                continue
            counts[index] += 1
            chips_left -= 1
            progressed = True
        if not progressed:
            break
    placements = []
    for (kind, label, numbers, multiple), count in zip(spots, counts):
        if count < 1:
            continue
        if kind == "straight":
            placements.append(_straight_placement("stack", label, CHIP * count))
        else:
            item = {"key": kind, "label": label, "kind": kind, "numbers": numbers, "multiple": multiple}
            placements.append(_area_placement("stack", item, CHIP * count))
    return placements


def build_stack(spins: list[int], budget: int):
    """Many 1k chips on a column slice and the corners between that slice and the next column."""
    if budget < CHIP or not spins:
        return None
    best = None
    for run, neighbor in COLUMN_RUNS:
        streak = _trailing(spins, run)
        if streak < 2:
            continue
        band = _band_from_streak(streak, "column")
        if best is None or streak > best[0]:
            best = (streak, band, run, neighbor, spins[-1] if spins[-1] in run else run[-1])
    if best is None:
        return None
    streak, band, run, _neighbor, latest = best
    if latest not in run:
        latest = next(number for number in reversed(spins) if number in run)
    dozen = _dozen_index(latest)
    spots = _dozen_carpet_spots(dozen)
    placements = _fill_one_k(spots, budget)
    if not placements:
        return None
    funded = len(placements)
    return {
        "band": band,
        "reason": (
            f"Column streak {streak}. Dozen carpet {dozen + 1}: 1k chips on the numbers and on the lines between them. "
            f"{funded} of {len(spots)} spots fit this cap. Not one fat chip."
        ),
        "placements": placements,
    }


def build_line(spins: list[int], budget: int):
    if budget < CHIP:
        return None
    found = best_line(spins)
    if found is None:
        return None
    _rank, item, hits, band = found
    stake = min((budget // CHIP) * CHIP, SPOT_CAP)
    placement = _area_placement("line", {**item, "key": "line", "multiple": item["multiple"]}, stake)
    placement["numbers"] = item["numbers"]
    placement["location"] = item["label"]
    placement["kind"] = item["kind"]
    return {
        "band": band,
        "reason": (
            f"{item['label']} covers {len(item['numbers'])} numbers between the chips "
            f"({hits} in a row on those numbers). {band.capitalize()} confidence."
        ),
        "placements": [placement],
    }


def build_shield(spins: list[int], budget: int):
    if budget < CHIP:
        return None
    found = _best_outside(spins)
    if found is None:
        return None
    _rank, item, lead, band = found
    if band == "low":
        return None
    stake = min((budget // CHIP) * CHIP, SPOT_CAP)
    return {
        "band": band,
        "reason": f"{item['label']} streak {lead}. {band.capitalize()} confidence. A count without a current streak is not high.",
        "placements": [_area_placement("shield", item, stake)],
    }


def _signal_leader(spins: list[int]):
    from suggestion_ledger import signals

    counts: dict[int, int] = {}
    for part in signals(spins):
        best = max(part)
        winners = [number for number, value in enumerate(part) if value == best]
        if len(winners) == 1:
            counts[winners[0]] = counts.get(winners[0], 0) + 1
    if not counts:
        return None, 0
    number = max(counts, key=lambda item: (counts[item], -item))
    return number, counts[number]


def build_hedge(spins: list[int], budget: int):
    if budget < CHIP * 2 or len(spins) < 2:
        return None
    number, count = _signal_leader(spins)
    if number is None or count < 3:
        return None
    found = _best_outside(spins, exclude=number)
    if found is None:
        return None
    _rank, item, lead, outside_band = found
    outside_stake = min(((budget - CHIP) // CHIP) * CHIP, SPOT_CAP)
    if outside_stake < CHIP:
        return None
    if count >= 6 and outside_band in ("high", "extreme"):
        band = "extreme"
    elif count >= 5 and outside_band in ("medium", "high", "extreme"):
        band = "high"
    else:
        band = "medium"
    return {
        "band": band,
        "reason": (
            f"Straight {number} leads {count} of 6 signals. "
            f"Hedge {item['label']} covers a miss. {band.capitalize()} confidence."
        ),
        "placements": [
            _straight_placement("hedge_straight", number, CHIP),
            _area_placement("hedge_outside", item, outside_stake),
        ],
    }


def _named_spread(name: str, spins: list[int], budget: int):
    if name == "shield":
        return build_shield(spins, budget)
    if name == "line":
        return build_line(spins, budget)
    if name == "stack":
        return build_stack(spins, budget)
    if name == "hedge":
        return build_hedge(spins, budget)
    if name == "reversion":
        return build_reversion(spins, budget)
    if name == "cold_sector":
        return build_cold_sector(spins, budget)
    return None


def _placeable(built) -> bool:
    return bool(built) and built["band"] in ("medium", "high", "extreme")


def _settle(placements, outcome: int) -> int:
    net = 0
    for item in placements:
        stake = int(item["stake"])
        if outcome in item["numbers"]:
            net += stake * int(item["payout_multiple"])
        else:
            net -= stake
    return net


def _shadow(spins: list[int], name: str, starting: int) -> dict:
    begin = max(2, len(spins) - 40)
    total = 0
    cumulative = 0
    peak = 0
    drawdown = 0
    flat_cap = round_cap(starting, starting)
    for index in range(begin, len(spins)):
        history = spins[:index]
        reserve = cold_reserve(history, flat_cap)
        reserved = reserve[1] if reserve else 0
        built = _named_spread(name, history, flat_cap - reserved)
        if not built or built["band"] == "low":
            continue
        placements = list(built["placements"])
        if reserve:
            placements.append(_straight_placement("cold", reserve[0], reserve[1]))
        profit = _settle(placements, spins[index])
        total += profit
        cumulative += profit
        peak = max(peak, cumulative)
        drawdown = max(drawdown, peak - cumulative)
    return {"drawdown": drawdown, "net": total}


def _cold_only(spins: list[int], cap: int, starting: int, remaining: int):
    target = cold_reserve(spins, max(cap, 2000))
    if target is None or cap < CHIP:
        return None
    number, _chip = target
    gap = _gaps(spins)[number]
    if gap < (30 if number == 0 else 37):
        return None
    stake = CHIP if cap < 5000 else min(5000 if gap >= 40 else CHIP, (cap // CHIP) * CHIP)
    placement = _straight_placement("cold", number, stake)
    summary = outcome_summary([placement])
    reason = f"Cold streak on {number}: {gap} spins since it hit. 1 of 37. Not a hot lean."
    return {
        "action": "PLACE",
        "strategy": "cold",
        "confidence": "cold",
        "headline": "PLACE · cold",
        "placements": [placement],
        "total_stake": placement["stake"],
        "cap": cap,
        "starting": starting,
        "remaining": remaining,
        "best": summary["best"],
        "worst": summary["worst"],
        "win_count": summary["win_count"],
        "win_chance": summary["win_count"] / 37.0,
        "average": summary["average"],
        "reason": reason,
        "big_win": f"Big win {summary['best']:+}" if summary["best"] >= 5 * stake else None,
        "big_loss": f"Big loss {summary['worst']:+}",
        "mix": "cold",
        "mix_reason": reason,
    }


def _skip(cap: int, starting: int, remaining: int, reason: str) -> dict:
    return {
        "action": "SKIP",
        "strategy": "skip",
        "confidence": "low",
        "headline": "SKIP",
        "placements": [],
        "total_stake": 0,
        "cap": cap,
        "starting": starting,
        "remaining": remaining,
        "best": 0,
        "worst": 0,
        "win_count": 0,
        "win_chance": 0.0,
        "average": 0.0,
        "reason": reason,
        "big_win": None,
        "big_loss": None,
        "mix": "Skip",
        "mix_reason": reason,
        "effective_cap_percent": 10,
    }


DOZEN_SLICES = (
    ("1st 12 (1-12)", tuple(range(1, 13)), (1, 4, 7, 10), (2, 5, 8, 11)),
    ("2nd 12 (13-24)", tuple(range(13, 25)), (14, 17, 20, 23), (15, 18, 21, 24)),
    ("3rd 12 (25-36)", tuple(range(25, 37)), (26, 29, 32, 35), (25, 28, 31, 34)),
)


def build_cold_dozen_stack(spins: list[int], budget: int):
    """Many 1k chips on a 4-number slice inside a cold dozen, plus the corners beside it."""
    if budget < CHIP or len(spins) < 6:
        return None
    best = None
    for label, dozen_nums, straights, neighbor in DOZEN_SLICES:
        wanted = set(dozen_nums)
        drought = 0
        for number in reversed(spins):
            if number in wanted:
                break
            drought += 1
        if drought < 6 or drought > 16:
            continue
        band = "extreme" if drought >= 12 else ("high" if drought >= 9 else "medium")
        if best is None or drought > best[0]:
            best = (drought, band, label, straights, neighbor)
    if best is None:
        return None
    drought, band, label, _straights, _neighbor = best
    dozen = 0 if label.startswith("1st") else (1 if label.startswith("2nd") else 2)
    spots = _dozen_carpet_spots(dozen)
    placements = _fill_one_k(spots, budget)
    if not placements:
        return None
    return {
        "band": band,
        "reason": (
            f"Cold {label} absent {drought} spins. Dozen carpet: 1k on the numbers and on the lines between them. "
            f"{len(placements)} of {len(spots)} spots fit this cap."
        ),
        "placements": placements,
    }


def _last_was_jackpot(bankroll: dict) -> bool:
    recent = bankroll.get("recent") or []
    if not recent:
        return False
    last = recent[-1]
    stake = int(last.get("stake") or 0)
    net = int(last.get("net") or 0)
    return stake > 0 and net >= stake * 5


def _auto_cap_percent(user_pct: int, band: str, ceiling: int) -> int:
    """Auto may use 10, 20, or 30, and never more than the cap the player picked."""
    user = int(user_pct) if int(user_pct) in (10, 20, 30, 50) else 10
    if band == "extreme":
        target = ceiling
    elif band == "high":
        target = min(20, ceiling)
    else:
        target = 10
    capped = min(int(target), user)
    legal = [percent for percent in (10, 20, 30, 50) if percent <= capped]
    return legal[-1] if legal else 10


def resolve_auto_plan(spins: list[int], bankroll: dict) -> tuple[str, int, dict | None]:
    """First matching rule wins: jackpot cool-down, low stack, cold dozen, streak, else skip."""
    starting = max(1, int(bankroll.get("starting", 30000)))
    remaining = max(0, int(bankroll.get("remaining", starting)))
    user_pct = int(bankroll.get("cap_percent") or 10)

    if _last_was_jackpot(bankroll):
        probe = round_cap(remaining, starting, cap_percent=_auto_cap_percent(user_pct, "high", 20))
        spread = build_stack(spins, probe) or build_cold_dozen_stack(spins, probe)
        if spread and spread["band"] in ("high", "extreme"):
            percent = _auto_cap_percent(user_pct, spread["band"], 20)
            final = round_cap(remaining, starting, cap_percent=percent)
            rebuilt = build_stack(spins, final) or build_cold_dozen_stack(spins, final)
            return "stack", percent, rebuilt
        return "skip", 10, None

    if remaining < int(starting * 0.30):
        probe = round_cap(remaining, starting, cap_percent=_auto_cap_percent(user_pct, "high", 20))
        spread = build_shield(spins, probe) or build_cold_sector(spins, probe)
        if spread and spread.get("band") != "low":
            percent = _auto_cap_percent(user_pct, spread["band"], 20)
            final = round_cap(remaining, starting, cap_percent=percent)
            role = spread["placements"][0].get("role")
            if role == "shield":
                return "shield", percent, build_shield(spins, final)
            return "cold_sector", percent, build_cold_sector(spins, final)
        return "skip", 10, None

    cold_dozen = build_cold_dozen_stack(spins, round_cap(remaining, starting, cap_percent=30))
    if cold_dozen and cold_dozen["band"] in ("medium", "high", "extreme"):
        percent = _auto_cap_percent(user_pct, cold_dozen["band"], 30)
        final = round_cap(remaining, starting, cap_percent=percent)
        return "stack", percent, build_cold_dozen_stack(spins, final)

    probe = round_cap(remaining, starting, cap_percent=min(user_pct if user_pct in (10, 20, 30, 50) else 10, 50))
    hot_stack = build_stack(spins, probe)
    if hot_stack and hot_stack["band"] in ("medium", "high", "extreme"):
        ceiling = user_pct if hot_stack["band"] == "extreme" else 20
        percent = _auto_cap_percent(user_pct, hot_stack["band"], ceiling)
        final = round_cap(remaining, starting, cap_percent=percent)
        return "stack", percent, build_stack(spins, final)

    hot_shield = build_shield(spins, probe)
    if hot_shield and hot_shield["band"] in ("medium", "high", "extreme"):
        ceiling = user_pct if hot_shield["band"] == "extreme" else 20
        percent = _auto_cap_percent(user_pct, hot_shield["band"], ceiling)
        final = round_cap(remaining, starting, cap_percent=percent)
        return "shield", percent, build_shield(spins, final)

    return "skip", 10, None


def build_signal(spins, bankroll: dict) -> dict:
    starting = int(bankroll.get("starting", 30000))
    remaining = int(bankroll.get("remaining", starting))
    percent = int(bankroll.get("cap_percent") or 10)
    forced = str(bankroll.get("strategy") or "auto")
    if forced not in ("auto", "shield", "stack", "skip"):
        forced = "auto"
    clean = _clean(spins)
    if forced == "auto" and len(clean) >= 2 and remaining > CHIP:
        chosen, percent, prebuilt = resolve_auto_plan(clean, bankroll)
        cap = round_cap(remaining, starting, cap_percent=percent)
        if chosen == "skip" or not _placeable(prebuilt):
            skipped = _skip(cap, starting, remaining, "No priority rule matched. Skip.")
            skipped["effective_cap_percent"] = percent
            return skipped
        built = prebuilt
        placements = list(built["placements"])
        total = sum(int(item["stake"]) for item in placements)
        if total < CHIP or total > cap or total >= remaining:
            skipped = _skip(cap, starting, remaining, "Stake would break the cap.")
            skipped["effective_cap_percent"] = percent
            return skipped
        summary = outcome_summary(placements)
        return {
            "action": "PLACE",
            "strategy": chosen,
            "confidence": built["band"],
            "headline": f"PLACE · {chosen}",
            "placements": placements,
            "total_stake": total,
            "cap": cap,
            "effective_cap_percent": percent,
            "starting": starting,
            "remaining": remaining,
            "best": summary["best"],
            "worst": summary["worst"],
            "win_count": summary["win_count"],
            "win_chance": summary["win_count"] / 37.0,
            "average": summary["average"],
            "reason": built["reason"],
            "big_win": f"Big win {summary['best']:+}" if summary["best"] >= 5 * total else None,
            "big_loss": f"Big loss {summary['worst']:+}" if summary["worst"] == -total else None,
            "mix": chosen,
            "mix_reason": built["reason"],
        }
    cap = round_cap(remaining, starting, cap_percent=percent)
    if cap < CHIP or remaining <= CHIP:
        return _skip(cap, starting, remaining, "Round cap cannot fund a 1000 chip without going all-in.")
    clean = _clean(spins)
    if len(clean) < 2:
        return _skip(cap, starting, remaining, "Need at least 2 spins.")
    if forced == "skip":
        return _skip(cap, starting, remaining, "Skip selected.")

    reserve = cold_reserve(clean, cap)
    budget = cap - (reserve[1] if reserve else 0)
    spreads = {
        "shield": build_shield(clean, budget),
        "hedge": build_hedge(clean, budget),
        "line": build_line(clean, budget),
        "stack": build_stack(clean, budget),
        "reversion": build_reversion(clean, budget),
        "cold_sector": build_cold_sector(clean, budget),
    }
    sample = max(0, len(clean) - 1)
    if forced == "auto":
        candidates = []
        for name, built in spreads.items():
            if _placeable(built):
                candidates.append({"name": name, "band": built["band"], **_shadow(clean, name, starting)})
        chosen = choose_auto(candidates, sample, clean)
    else:
        chosen = forced if _placeable(spreads.get(forced)) else "skip"
    built = spreads.get(chosen)
    if not _placeable(built):
        cold = _cold_only(clean, cap, starting, remaining)
        if cold is not None:
            return cold
        gap = _gaps(clean)
        coldest = max(range(37), key=lambda number: gap[number])
        return _skip(
            cap,
            starting,
            remaining,
            f"No current streak. Coldest is {coldest}, {gap[coldest]} spins since it hit. Not a high-confidence lean.",
        )
    reserve = cold_reserve(clean, cap)
    placements = list(built["placements"])
    used = sum(int(item["stake"]) for item in placements)
    if reserve and used + reserve[1] <= cap and used + reserve[1] < remaining:
        placements.append(_straight_placement("cold", reserve[0], reserve[1]))
    total = sum(int(item["stake"]) for item in placements)
    if total < CHIP or total > cap or total >= remaining or any(item["stake"] > SPOT_CAP for item in placements):
        return _skip(cap, starting, remaining, "Stake would break the cap.")
    summary = outcome_summary(placements)
    big_win = f"Big win {summary['best']:+}" if summary["best"] >= 5 * total else None
    big_loss = f"Big loss {summary['worst']:+}" if summary["worst"] == -total else None
    reason = built["reason"]
    if reserve and any(item.get("role") == "cold" for item in placements):
        reason = f"Cold streak included. {reason}"
    if built["band"] == "high":
        reason = "High confidence, placed first. " + reason
    return {
        "action": "PLACE",
        "strategy": chosen,
        "confidence": built["band"],
        "headline": f"PLACE · {chosen}",
        "placements": placements,
        "total_stake": total,
        "cap": cap,
        "starting": starting,
        "remaining": remaining,
        "best": summary["best"],
        "worst": summary["worst"],
        "win_count": summary["win_count"],
        "win_chance": summary["win_count"] / 37.0,
        "average": summary["average"],
        "reason": reason,
        "big_win": big_win,
        "big_loss": big_loss,
        "mix": chosen,
        "mix_reason": reason,
        "effective_cap_percent": percent,
    }


def comparison(spins, starting: int) -> list[dict]:
    clean = _clean(spins)
    rows = []
    for name in ("stack", "shield"):
        shadow = _shadow(clean, name, starting)
        rows.append({"name": name, "net": shadow["net"], "drawdown": shadow["drawdown"]})
    rows.append({"name": "skip", "net": 0, "drawdown": 0})
    return rows


def apply_new_spins(spins, bankroll: dict, path: str | None = None) -> dict:
    data = {
        "starting": int(bankroll.get("starting", 30000)),
        "remaining": int(bankroll.get("remaining", bankroll.get("starting", 30000))),
        "applied_through": int(bankroll.get("applied_through", 0)),
        "strategy": bankroll.get("strategy", "auto"),
        "cap_percent": int(bankroll.get("cap_percent") or 10) if int(bankroll.get("cap_percent") or 10) in (10, 20, 30, 50) else 10,
        "recent": list(bankroll.get("recent") or []),
    }
    clean = _clean(spins)
    cursor = data["applied_through"]
    if cursor < 0:
        cursor = 0
    if cursor > len(clean):
        cursor = len(clean)
    while cursor < len(clean):
        history = clean[:cursor]
        outcome = clean[cursor]
        cursor += 1
        data["applied_through"] = cursor
        if len(history) < 2:
            continue
        signal = build_signal(history, data)
        if signal["action"] != "PLACE":
            continue
        profit = _settle(signal["placements"], outcome)
        data["remaining"] = max(0, data["remaining"] + profit)
        data["recent"].append({
            "result": "W" if profit > 0 else "L",
            "net": profit,
            "stake": signal["total_stake"],
            "outcome": outcome,
        })
        data["recent"] = data["recent"][-8:]
    if path:
        with _BANKROLL_LOCK:
            if os.path.isfile(path):
                disk = _read_bankroll(path, data["applied_through"])
                if disk.get("strategy"):
                    data["strategy"] = disk["strategy"]
                if disk.get("cap_percent"):
                    data["cap_percent"] = disk["cap_percent"]
            save_payload = {
                "starting": data["starting"],
                "remaining": data["remaining"],
                "applied_through": data["applied_through"],
                "strategy": data.get("strategy") or "auto",
                "cap_percent": int(data.get("cap_percent") or 10),
                "recent": list(data.get("recent") or []),
            }
            _atomic_replace(path, save_payload)
    return data


def load_bankroll(path: str, spin_count: int = 0) -> dict:
    with _BANKROLL_LOCK:
        return _read_bankroll(path, spin_count)


_BANKROLL_LOCK = threading.RLock()


def _read_bankroll(path: str, spin_count: int = 0) -> dict:
    if not path or not os.path.isfile(path):
        count = max(0, int(spin_count))
        return {
            "starting": 30000,
            "remaining": 30000,
            "applied_through": count,
            "strategy": "auto",
            "cap_percent": 10,
            "recent": [],
        }
    with open(path, encoding="utf-8") as handle:
        raw = json.load(handle)
    if not isinstance(raw, dict):
        raw = {}
    starting = int(raw.get("starting", 30000))
    return {
        "starting": starting,
        "remaining": int(raw.get("remaining", starting)),
        "applied_through": int(raw.get("applied_through", spin_count)),
        "strategy": raw.get("strategy") or "auto",
        "cap_percent": int(raw.get("cap_percent") or 10) if int(raw.get("cap_percent") or 10) in (10, 20, 30, 50) else 10,
        "recent": list(raw.get("recent") or []),
    }


def _atomic_replace(path: str, payload: dict) -> None:
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    last_error = None
    for attempt in range(25):
        temporary = f"{path}.{os.getpid()}.{threading.get_ident()}.{attempt}.tmp"
        try:
            with open(temporary, "w", encoding="utf-8") as handle:
                json.dump(payload, handle)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, path)
            return
        except PermissionError as exc:
            last_error = exc
            time.sleep(0.05)
        finally:
            if os.path.exists(temporary):
                try:
                    os.remove(temporary)
                except OSError:
                    pass
    if last_error is not None:
        raise last_error


def save_bankroll(path: str, data: dict) -> None:
    payload = {
        "starting": int(data.get("starting", 30000)),
        "remaining": int(data.get("remaining", data.get("starting", 30000))),
        "applied_through": int(data.get("applied_through", 0)),
        "strategy": data.get("strategy") or "auto",
        "cap_percent": int(data.get("cap_percent") or 10) if int(data.get("cap_percent") or 10) in (10, 20, 30, 50) else 10,
        "recent": list(data.get("recent") or []),
    }
    with _BANKROLL_LOCK:
        _atomic_replace(path, payload)
