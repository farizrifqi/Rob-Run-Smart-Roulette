# Rob Run Smart Roulette

Passive screen overlay and spin dashboard for ROB RUN roulette. It watches the winning diamond on screen. It does not read game memory, inject code, edit packets, click, or place bets. The wheel is fair RNG. Nothing here is a guaranteed edge. The house edge on a European wheel is 2.70%.

## Credit

The detector and overlay base is [FeltPulse v1](https://www.unknowncheats.me/forum/rob-run/784144-feltpulse-v1-rob-run-3d-roulette-heatmap-momentum-radar-synced-bet-timer-len.html), by [skyunwritten](https://www.unknowncheats.me/forum/members/3831524.html). That is the capture, the winning-diamond OCR, and almost all of the overlay in `feltpulse.py`. The on-screen line still says "made by Skyunwritten". That line is unchanged.

The web dashboard, strategy planner, and chip suggestion are added on top of that base. This repository does not claim FeltPulse as original work and does not relicense it. See `LICENSE`.

Spins stay in RAM (last 1,000) until you turn **Autosave spins** on, or you use **Save Spins**. Autosave is off every time the app starts. Disk writes for spins do not turn on by themselves.

## Run without building an exe

1. Install Python 3.10 or newer. During setup, check "Add python.exe to PATH".
2. Double-click `run_feltpulse.bat`.

That starts the overlay and opens the dashboard at http://127.0.0.1:3000/ (or the next free port up to 3009). If that port is already taken, the status line shows the port that was actually used. `run_feltpulse.bat` installs PyQt6, opencv-python, numpy, and rapidocr-onnxruntime only when they are missing. Versions already installed are not upgraded.

You can also run `py -3 feltpulse.py` from this folder.

## Build the exe

Double-click `build_exe.bat`.

When it finishes, run `dist\FeltPulse\FeltPulse.exe`. That one program starts the overlay and the dashboard. Zip the `dist\FeltPulse` folder if you want to move it. Do not zip only the exe. The dashboard page is stored beside it. Close any running FeltPulse.exe before you build. An exe built before the suggestion ledger does not include it.

The build log is `build_log.txt` in this folder. The console does not print your user folder.

## Autosave and the dashboard

- **Autosave spins** is the gold OFF/ON control on the overlay. Off means a recognized spin stays in RAM. On means each recognized spin is written to `data\feltpulse_spins.csv` next to the app.
- **Clear** on the overlay, **Clear data** on the page, and a fresh FeltPulse start empty that same file and set the bankroll cursor back to 0. The stack amount is kept.
- **Save Spins** still opens a file dialog. A successful save also updates the dashboard file, even if autosave is off.
- The dashboard polls `/api/spins` every 1 second (change that in the page if you want). A newer spin redraws the data. A change to the page itself, such as the strategy menu, needs a full browser reload.
- **Dashboard** on the overlay opens the page again if you closed it.
- `data\sample_feltpulse_spins.csv` is a sample log. Use **Load Spins** if you want it in the overlay. It is not the live file.

The dashboard fills the window. It does not scroll. Long notes sit on the ⓘ marks. Felt and the wheel sit beside the outlook. Backtest and recent spins sit under them. Recent spins list newer first. Hover a chip line to light those pockets on the felt and on the wheel order. Save session writes a folder under `log\sessions\` with the spins, the prediction, and the scored results. It does not replace the live spin file.

## Suggestion ledger

The overlay strip and the dashboard cards suggest where to put chips and how many. They do not place those chips. Nothing is clicked, and the game is not touched. The overlay line stays a short strip so it does not cover the capture guide.

Weights start equal. After each recognized spin, the previous suggestion is scored. A method that has been missing loses weight. One that has been hitting gains weight. The running loss/win total pulls the weights back toward equal when the suggestions are behind, and lets a hitting method keep more weight when they are ahead. Weights are rebuilt from that ledger. They are not a frozen slider.

The suggestion uses the bankroll on the dashboard. Starting bankroll defaults to 30000. The Cap control is 10%, 20%, 30%, or 50% of the current stack. 50% is the maximum. A round never stakes the whole stack. A short streak is SKIP. Confidence is the current streak, not a 30-spin lead. Dozen and column: three in a row is medium, four is high, six is extreme. Even-money needs four, five, and seven. A three-spin colour or even/odd run is a skip. Column stack is the dozen carpet from the felt photo: 1k chips on every number in that dozen, and on the splits and corners between them. A small cap funds the numbers first. A larger cap fills the lines and then stacks more 1k chips. It is not one fat chip. A split such as 0/2 or a corner such as 14/15/17/18 is used when those numbers are the current streak. Auto follows a fixed order: after a 5x win it stacks only on a strong column setup, otherwise it skips. Below 30% of the starting stack it uses shield or a cold wheel arc, never a straight stack. A cold dozen of 6 to 16 spins uses a column stack inside that dozen, at 10%, 20%, or 30%, and never above the cap you picked. A current streak uses stack or shield. Anything else skips. Recent spins on the page list newer first. The 43s round clock is not used to pick the number. Allowed chips are still 1000, 5000, 25000, 50000, and 100000. One spot still cannot exceed 200000.

Payout multiples are not defined in the app. Scores assume standard European profit odds: straight 35:1, dozen and column 2:1, and red/black, odd/even, and high/low 1:1. That matches the 2.70% house edge above. A hit counts the profit. A miss loses the stake. The ledger does not prove the next spin is predictable.

## Use

1. Run ROB RUN in windowed mode.
2. Align the 4 blue corner pins and the yellow diamond guide, or load a calibration preset. If `feltpulse_preset.json` is next to the app, it loads and locks on startup. Load Preset also locks after a successful load.
3. Press F2 to lock live mode. Press F1 to hide or show.
4. Turn **Autosave spins** on only if you want recognized spins written for the dashboard.

Optional environment variables are listed in `.env.example`. Leave them unset for the defaults above.
