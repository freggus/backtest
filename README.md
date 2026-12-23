# Paper Trading Terminal (CLI)

A terminal paper trading program with two interchangeable price sources:

- **sim** — 8 fictional tickers, prices move by a random walk. No dependencies, no internet.
- **real** — real tickers, quotes pulled from Yahoo Finance via `yfinance`. Needs internet
  and `pip install yfinance`.

Each mode keeps its own portfolio (starting cash $100,000), saved to
`~/.paper_trading/state.json`, so you can switch back and forth without losing progress.

## Setup

```bash
pip install -r requirements.txt   # only needed for real mode / chart export
```

## Run

```bash
python main.py                                 # simulated mode
python main.py --mode real --symbols AAPL,MSFT  # real mode with a starting watchlist
```

Then type `help` at the `[sim]>` / `[real]>` prompt.

## Commands

| Command | Description |
|---|---|
| `prices` / `quote` | show current watchlist prices |
| `buy SYM QTY` | buy shares at the current price |
| `sell SYM QTY` | sell shares at the current price |
| `positions` | open positions and unrealised P&L |
| `summary` / `portfolio` | cash, equity, total P&L |
| `log [N]` | last N trades (default 10) |
| `tick` | advance prices one step (sim) / refetch quotes (real) |
| `run N [interval_sec]` | tick N times, sleeping between (Ctrl+C to stop early) |
| `watch add SYM` / `watch remove SYM` | edit the watchlist (real mode) |
| `chart [file.png]` | save a portfolio equity chart (needs matplotlib) |
| `mode [sim\|real] [SYMS]` | show or switch data source |
| `reset` | reset the current mode's portfolio to $100,000 |
| `strategies` | list available strategies |
| `backtest STRAT [SYMS] [k=v...]` | run a strategy against history instantly, vs a buy & hold benchmark |
| `auto STRAT [SYMS] [k=v...]` | run a strategy live against this paper portfolio |
| `quit` / `exit` | save and exit |

## Strategies

Four rule-based strategies, all stateless (they look only at price history, no
hidden state carried between calls): `buy_and_hold`, `sma_crossover`,
`momentum`, `mean_reversion`. Run `strategies` in the app for parameters and
descriptions.

## Backtesting

```
backtest sma_crossover                              # sim mode, all 8 tickers, defaults
backtest sma_crossover NOVA,LUME periods=500 seed=7 fast=10 slow=30 chart=sma.png
backtest momentum AAPL,MSFT period=2y interval=1d lookback=10 threshold=0.03   # real mode
```

- `k=v` pairs after the symbol list configure the run. Shared: `alloc=` (fraction
  of cash spent per BUY, default 0.2), `ppy=` (periods per year for
  annualising/Sharpe, default 252), `chart=file.png` (saves an equity-curve
  comparison). Sim-only: `periods=`, `seed=`. Real-only: `period=`, `interval=`
  (same syntax as `yfinance`, e.g. `period=2y interval=1d`). Anything else is
  passed straight to the strategy (e.g. `fast=`, `slow=`).
- Every backtest also runs `buy_and_hold` on the same data for comparison —
  a strategy that doesn't beat it isn't adding value.
- **Limitations to keep in mind**: fixed-fraction sizing, no shorting or
  leverage, no slippage or spread, one fill per bar at that bar's close. A
  good backtest result here shows the *logic* has merit on this data — it
  isn't a guarantee of future performance, and past performance on one price
  path (especially a short simulated one) can easily be noise or overfitting.
  Test across multiple seeds / symbols / periods before trusting a result.

## Live auto-trading

```
auto sma_crossover NOVA,LUME n=50 interval=2 fast=10 slow=30
auto momentum AAPL,MSFT n=20 interval=15 alloc=0.15   # real mode
```

Runs the same strategies against the live paper portfolio in real time —
shares cash and positions with whatever you've traded manually. Price history
for the strategy is built up fresh each time you run `auto` (it doesn't reuse
`backtest`'s history), so crossover/momentum strategies need a few ticks
before they have enough data to signal.

## Notes

- Real mode uses `yfinance`, an unofficial wrapper around Yahoo Finance's public
  endpoints. It's free but unsupported by Yahoo — it can rate-limit or break without
  notice, so don't build anything you depend on around it. It's a fine data source for
  practice, not for anything that needs guaranteed uptime.
- Prices only update when you call `tick` or `run` — nothing polls in the background.
- Orders fill at the last fetched price (a simple market order model); there's no
  slippage, spread, or partial fills.
