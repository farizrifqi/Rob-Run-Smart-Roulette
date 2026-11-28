# Budget-aware chip signal Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Size each display-only chip signal from the stack the user has left, place a high-confidence spread first, and skip a weak read.

**Architecture:** Pure stake math and strategy choice live in `budget_signal.py`. `suggestion_ledger.public_report` keeps the weight card and returns the new signal. The dashboard reads and writes `data/feltpulse_bankroll.json`. The page shows every analyzer card at once. Preset load locks and starts. The overlay is the only writer that applies a new spin's net.

**Tech Stack:** Python 3.10+, existing stdlib HTTP server, one static `public/index.html`. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-11-27-budget-signal-design.md`

## Global Constraints

- Display only. Do not click, read game memory, inject, or place chips.
- European 37-pocket wheel. House edge stays 2.70%. Do not claim an edge.
- Chips: 1000, 5000, 25000, 50000, 100000. One spot max 200000. Round stake is stricter.
- Flat session: 10% of remaining. Down: 5%. Up: 12%. Hard ceiling 15%. Stake must be strictly less than remaining.
- Cap under 1000 is SKIP. Do not stretch to a 1000 chip.
- Do not replay spins already on disk into a new bankroll file.
- High confidence is placed even when the recent simulation is negative. Low confidence is SKIP.
- Do not stop the user's running `feltpulse.py`. Do not write `data/feltpulse_spins.csv` from tests.
- Do not bump library versions. Do not rebuild the exe.
- Do not git commit unless the user asks.

## Review Focus

- A corrected stack must not apply the same spin twice. Test in Task 2: same `applied_through` applied twice does not change remaining.
- Stake on a $30,000 flat stack never exceeds $3,000 and is never equal to remaining. Test in Task 1.
- A lead below the medium bar skips even if a hot number is obvious. Test in Task 1.
- A high-confidence candidate beats a calmer medium candidate, including when the high candidate's shadow net is negative. Test in Task 1.
- Cold speck is one number, 0 first, and is omitted when the reserve would leave the main bet under 1000. Test in Task 1.

---

### Task 1: Stake math, confidence, and strategies

**Files:**
- Create: `budget_signal.py`
- Test: `test_budget_signal.py`

**Interfaces:**
- Consumes: `suggestion_ledger.signals`, `suggestion_ledger.clean_spins`
- Produces: `round_cap(remaining: int, starting: int) -> int`, `choose_auto(candidates: list[dict]) -> str`, `build_signal(spins: list[int], bankroll: dict) -> dict`

- [ ] **Step 1: Write the failing tests** for cap fractions, skip under 1000, $30,000 ceiling, cold reserve, low-confidence skip, and high-confidence priority.
- [ ] **Step 2: Run** `python test_budget_signal.py` and confirm the new names fail.
- [ ] **Step 3: Implement** the functions in `budget_signal.py`.
- [ ] **Step 4: Run** the same command and confirm PASS.

### Task 2: Wire the report and the bankroll file

**Files:**
- Modify: `suggestion_ledger.py` (`public_report`, `format_overlay_html`)
- Modify: `dashboard_server.py` (POST `/api/bankroll`, read bankroll into GET `/api/spins`)
- Modify: `test_suggestion_ledger.py` (drop assertions that require the old three-spot mix)
- Test: `test_budget_signal.py` (file apply-once)

**Interfaces:**
- Consumes: `build_signal`
- Produces: `public_report(spins, bankroll=None, persist=False) -> dict` with `suggestion.action`, `suggestion.total_stake`, `suggestion.best`, `suggestion.worst`, `suggestion.win_count`. `load_bankroll(path) -> dict`, `save_bankroll(path, data) -> None`.

- [ ] **Step 1: Extend tests** so a second apply with the same cursor does not move remaining, and `public_report(..., persist=False)` does not create `data/feltpulse_bankroll.json`.
- [ ] **Step 2: Implement** the wire-up. Overlay calls `persist=True`. Dashboard calls `persist=False`.
- [ ] **Step 3: Run** `python test_budget_signal.py` and `python test_suggestion_ledger.py`. Expected: both print ALL PASS.

### Task 3: Dashboard cards and preset autostart

**Files:**
- Modify: `public/index.html`
- Modify: `feltpulse.py` (`_load_calibration_preset`, new `autoload_preset`, call from `main`)

- [ ] **Step 1: Make** felt, outlook, backtest, and recent spins always-visible cards. Remove the toggle row. Page may scroll.
- [ ] **Step 2: Show** starting bankroll, current stack, strategy, PLACE/SKIP, stake, cap, win chance, best case, worst case. POST edits to `/api/bankroll` only on user input.
- [ ] **Step 3: Autoload** `feltpulse_preset.json` from the app folder and lock/start. Manual Load Preset does the same after a successful load. A bad file does not lock.
- [ ] **Step 4: Run** both test modules again. Do not launch `feltpulse.py`.
