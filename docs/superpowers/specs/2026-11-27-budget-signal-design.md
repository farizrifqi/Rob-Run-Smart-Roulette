# Budget-aware chip signal

## Intent

FeltPulse is a display-only overlay and dashboard for ROB RUN roulette. It watches the winning diamond. It does not read game memory, inject, click, or place chips. The user plays the chips by hand.

The signal today ignores the bankroll. Its smallest mix is about $40,000 and it always names three spots, up to a $200,000 cap. The user wants a bankroll they type, a round stake that shrinks or grows with the running win/loss, and a hard rule that a round never goes all-in. The signal should prefer a small loss over a long shot, hedge a miss when the cap allows, show stake / win chance / best case / worst case, and say SKIP when it is not confident. Cold numbers, especially a long-absent 0, may take a 1k or 5k chip only with money left over. Felt, outlook, backtest, and recent spins must be cards on one page, not toggles. If `feltpulse_preset.json` sits next to the app, load it and lock/start.

Why: one miss should not empty the session, and a weak read should put nothing on the felt.

## Goals

- One starting-bankroll field. Default $30,000. The user can change it.
- Remaining stack follows wins and losses after that start. The round cap is a fraction of remaining, never the whole stack.
- Chip counts use only 1000, 5000, 25000, 50000, and 100000. Total stake never exceeds the round cap. One spot never exceeds $200,000.
- The chip card shows action (PLACE or SKIP), strategy name, placements, stake, round cap, remaining, win chance (n of 37), best case, worst case, and average per spin.
- Flag a big win or a big loss when the 37-number table has one, in dollars, not as a promise.
- Auto picks among fixed spreads scored on the same history. The user can force a strategy.
- A long gap can add a small straight chip on that number, including 0, only inside leftover cap.
- Felt, outlook, backtest, and recent spins are always-visible cards. The page may scroll.
- Startup loads `feltpulse_preset.json` from the app folder when it is valid, then locks and starts. Load Preset does the same after a successful load.
- Overlay strip and dashboard use the same budget file so they do not disagree.

## Non-goals

- Placing chips, clicking, memory reads, injection, or packet edits.
- Martingale, Fibonacci, or any raise-after-loss progression.
- A claim that the wheel is predictable or that the house edge is gone.
- New chip denominations, a new wheel size, or a library upgrade.
- Rebuilding `FeltPulse.exe` in this change.
- Killing or restarting the Python process the user already has open.

## Constraints

- European wheel, 37 pockets, one zero. House edge 2.70%. Metaforge matches that, and a split pays 17 to 1. Profit odds stay the standard European set: straight 35, split 17, street 11, corner 8, six-line 5, dozen and column 2, even-money 1. A hit adds stake times that multiple. A miss subtracts the stake.
- Allowed chips and the $200,000 per-spot limit stay. The round cap is tighter than the old $200,000 suggestion cap whenever the bankroll requires it.
- The running app will not see this until the user restarts it. Do not stop that process.
- `data/feltpulse_spins.csv` on disk had 59 spins when this was checked (60 lines including the header). Live spins can sit in RAM until autosave is on. Score whatever list the dashboard and overlay actually have. A short list is not a pattern.
- README says the dashboard fits one screen with no scrollbar and those four panels start collapsed. This request overrides that layout. Do not treat the override as a rewrite of the "display only, fair wheel, no guaranteed edge" rule.
- Existing tests in `test_suggestion_ledger.py` encode the old three-spot mix. Update them. Do not keep the old mix just to keep those assertions.

## Approaches

1. **Fixed spreads, shrinking cap, skip when weak.** Chosen. A few named layouts are sized under the round cap and scored on the same spins. Auto keeps the one with the smallest recent loss that is still confident. Otherwise SKIP. No progression.
2. **Clamp the current mix to the bankroll.** Rejected. It still always bets, can still all-in a small stack, and does not skip or hedge.
3. **Raise the stake after losses to get back to even.** Rejected. That is how a finite stack goes broke. The user asked never to go all-in.

## What the user decided

- The typed number is a starting bankroll, not the stake for this spin.
- After that start, wins and losses move the stack. The cap follows the stack they have left.
- A round must not stake the whole remaining stack.
- About 10% is the right size when the session is flat. Losses bet smaller. Wins may bet a little larger. Never all-in.
- Cards, not toggles, for felt, outlook, backtest, and recent spins.
- SKIP when the next read is not confident.
- Cold 0 (and other long gaps) may take 1k or 5k only if the cap still has room.
- Several strategies, scored on history, so the signal can change. Profit is not guaranteed. The aim is to avoid a deep minus.
- Autoload a preset on the app path, and start after a load.

## Bankroll

File: `data/feltpulse_bankroll.json` next to the app (same folder rule as the spin CSV).

```json
{"starting": 30000, "remaining": 30000, "applied_through": 59}
```

- A missing file is created with starting 30000, remaining 30000, and `applied_through` set to the current spin count. It does not walk the log. Replaying spins already on disk would treat old results as losses against the new stack and could SKIP before anyone plays. The live stack moves only on spins that arrive after the file exists, after a starting-bankroll edit, or after a current-stack correction.
- The dashboard field edits `starting`. Changing starting resets remaining to that value and sets applied_through to the current spin count, so old spins are not replayed into the new stack.
- A second field, current stack, edits `remaining` only. That is the correction when the user did not follow the signal. applied_through jumps to the current spin count so the same scores are not applied twice.
- Going forward, each newly scored suggestion adds its net to remaining. Remaining never goes below 0. Historical spins before applied_through do not move the live stack.
- The backtest is a separate simulation from `starting`. It does not write `remaining`.

Round cap, from remaining and session net (`remaining - starting` after the latest correction):

- Session flat (net == 0): 10% of remaining.
- Session down (net < 0): 5% of remaining.
- Session up (net > 0): 12% of remaining.
- Hard ceiling: 15% of remaining, and strictly less than remaining. Stake >= remaining is illegal.
- Snap the cap down to a whole dollar. The main bet does not fill that cap. Before sizing Shield or Hedge, reserve one cold chip when any number qualifies: 5000 if that number's gap is at least 40 and the cap can still fund a 1000 main bet plus 5000, otherwise 1000. The reserved amount stays out of the main bet so the speck can actually be placed. If nothing qualifies, do not reserve, and the main bet may use the cap. One speck only. Prefer 0 when 0 qualifies. Otherwise use the longest gap. Do not put a chip on every cold number.
- If the cap is under 1000, action is SKIP. Do not stretch to a 1000 chip that breaks the fraction.
- One spot still cannot exceed 200000, and cannot exceed the round cap.

Worked examples:

- Start $30,000, flat. Cap $3,000. A miss of $1,000 or $3,000 leaves most of the stack.
- After losses, remaining $27,000. Cap 5% = $1,350, so one 1000 chip at most.
- Remaining $8,000 and down. Cap $400. SKIP. A 1000 chip would be more than 5% and too close to all-in.
- Ahead, remaining $36,000. Cap 12% = $4,320, still far from all-in. A 5000 chip does not fit. Use 1000 chips only.

## Strategies

All of these are display-only. Auto is the default. The user can force Shield, Hedge, Cold speck, or Skip.

**Shield.** One outside bet (even-money or a dozen/column), built from 1000 chips up to the cap minus any reserved cold chip. Confident only when that side leads its opposite on the last 30 spins by at least 4 hits, or a dozen/column leads the other dozens or columns by at least 3 hits. Otherwise this strategy is not available. Worst case is minus the stake. Best case is +1x or +2x the stake. This is the small-win, small-loss shape.

**Hedge.** A 1000 straight on the number that leads at least 3 of the 6 existing signals, plus an outside bet on numbers that do not include that straight, sized with what remains of the cap after that straight and after any reserved cold chip. Both legs must fit. A miss on the number can still win the outside. Both miss is the worst case (minus the total stake) and must be labeled a big loss. The straight hitting is the big win and must be labeled with the dollar profit. If both legs do not fit, Hedge is not available. Do not leave an unhedged straight in its place.

**Cold speck.** Not a reason to bet by itself. If Shield or Hedge is placing, add the one reserved chip: 0 if its gap is at least 20, otherwise the longest gap of at least 25. The chip is 1000, or 5000 when that gap is at least 40 and the reserve is 5000. Show the true chance, 1 of 37. If the main bet already used the reserve, omit the speck rather than exceeding the cap. Skip does not grow a speck.

**Skip.** Stake 0. No chips. This is a normal signal, not an error.

**Auto.** Build every strategy that fits the cap and whose band is medium or high. Shadow-score those on up to the last 40 spins as a simulation from `starting`. This simulation does not change the live stack. Ranking and the high-confidence override are the bands above. Cold speck rides along only when the chosen action is PLACE and the reserve still fits.

Confidence bands, fixed so a weak read cannot be talked into a bet:

- Even-money high: that side leads its opposite by at least 8 hits in the last 30 spins. Medium: lead at least 4. Below that is low.
- Dozen or column high: it leads the others in its group by at least 6 hits. Medium: lead at least 3. Below that is low.
- Hedge high: the straight is the sole leader of at least 5 of the 6 signals, and the outside leg is itself a medium or high Shield side. Hedge medium: the straight leads at least 3 of 6 and both legs fit under the cap. Otherwise low.
- Very high confidence is placed first. If any legal strategy is high, Auto picks among those high ones by shallowest shadow drawdown, then by shadow net, and it places even when that simulation is negative.
- Very small confidence is SKIP. Low is never placed. If nothing is medium or high, SKIP. If the sample has at least 12 spins and every medium strategy's shadow net is negative, SKIP, unless a high-confidence strategy is available.
- A sample under 12 does not use the shadow ranking. A high-confidence strategy still places. Otherwise Shield places only when it is medium or high. Otherwise SKIP.

## What the chip card shows

- PLACE or SKIP, and the strategy name.
- Lines like `3 x 1000 on RED`, or `SKIP — no confident side inside the cap`.
- Stake, round cap, remaining, starting.
- Win chance as `18 of 37 (48.6%)` or `0 of 37` on a skip.
- Best case and worst case in dollars, from the profit of all 37 pockets. Skip is `+$0` and `+$0`.
- Average per spin, which will be about −2.7% of stake on a placing round, and $0 on a skip. Show it. Do not hide the house edge.
- A short reason: why this fraction, why this side, or why skip.
- Big-win line when the best pocket pays at least 5 times the stake. Big-loss line when the worst pocket loses the whole stake.

The felt card draws those chips on the table. Badges stay badges. They are not stakes.

The backtest card adds a strategy table: spins bet, skips, simulated net, worst drawdown. Label it a simulation, not a forecast. If the scored list has fewer than 40 spins, say the sample is too small to trust a ranking.

## Layout

Drop the Felt / Outlook / Backtest / Recent toggles. The page scrolls. Cards, in order:

1. Bankroll and chip signal, full width.
2. Signal weights and lose/win, side by side when the window is wide.
3. Felt.
4. Next-spin outlook.
5. Backtest, including the strategy table.
6. Recent spins.

Keep the existing colors, type, and card border. Follow `reference/index.html` for the stacked cards, not for a new visual language. The reality-check line stays: fair wheel, no model beats 2.70%, display only, no real money.

The overlay strip stays one line: SKIP, or the placements, plus stake, cap, and the loss/win counts. Still display only.

## Preset

On startup, if `feltpulse_preset.json` is in the app folder and parses as a calibration preset, load it through the existing parser, then take the same lock-and-start path as F2. If the file is missing or invalid, stay in calibrate mode and do not lock. Load Preset, after a successful load, also locks and starts. A failed load does not lock. Do not lock twice.

## API

- `GET /api/spins` keeps its current payload and adds the budget fields the signal used: starting, remaining, round cap, fraction, action.
- `POST /api/bankroll` writes `data/feltpulse_bankroll.json`. Body is starting and optional remaining. The overlay's next `public_report` reads that file so the strip matches the page.
- `public_report(spins)` reads the bankroll file when the caller does not pass a bankroll. Tests may pass a bankroll in memory and must not need the file.

## Tests

Update `test_suggestion_ledger.py` so it no longer requires the old three-spot 35:1 mix. Add checks for:

- Stake is strictly less than remaining, and at most 15% of remaining.
- Cap under 1000 yields SKIP and stake 0.
- A $30,000 flat stack never signals more than $3,000.
- A down stack uses 5%, not 10%.
- Cold speck is omitted when it does not fit, is a single number (0 first when it qualifies), and is never the only chip on a Skip.
- Best and worst case match a hand-computed 37-pocket table for one fixed spread.
- Scoring still does not place a bet. No new import may click, capture, or open a socket to the game.

## Left to the builder

- Exact wording of the reason lines, as long as SKIP, stake, cap, win chance, best case, and worst case are visible.
- How the felt draws a chip stack, as long as the amounts match the signal.
- CSS breakpoints for the two-column weight/ledger row.
- `applied_through` is the spin count already applied. Creating the file, editing starting, and correcting the current stack all set it to the current count. Old spins are not replayed.
