# Paper Trading Terminal and Backtester

A command-line paper trading program with a backtester, and a stress test showing how easily luck can look
like a good strategy. Built in August 2026, with the backtester fixed and stress-tested in December 2026.

Built with AI for writing and reviewing the code, test design my own.

## Can the backtester be trusted?

`stress_test.py` runs each strategy on 1,000 random price histories (252 bars, 8 symbols). Past prices say
nothing about future ones in this data, so no strategy can have a real edge. If one appeared to, that would
point to a bug, such as the backtester letting it see future prices.

| Strategy | Return vs buy and hold, no costs (95% CI) | With 0.1% cost per trade (95% CI) | Best single run, no costs |
|---|---|---|---|
| `sma_crossover` | +0.06 (-0.17 to +0.29) | -0.76 (-0.99 to -0.54) | +13.1% |
| `momentum` | +0.04 (-0.17 to +0.25) | -0.87 (-1.08 to -0.65) | +17.9% |
| `mean_reversion` | -0.08 (-0.32 to +0.17) | -0.32 (-0.57 to -0.08) | +10.0% |

Differences are in percentage points.

- **No false edge.** Without costs, every interval includes zero.
- **Costs matter.** At 0.1% per trade, all three do worse than buy and hold, because they trade more often.
- **One backtest proves very little.** The luckiest runs made 10-18% with no edge at all.

This checks the backtester. It doesn't show whether these strategies work on real markets.

```bash
python stress_test.py      # about a minute
python -m unittest         # tests for the fixes below
```

## A good result that didn't hold up

The first version made a momentum strategy look very good at limiting losses in the 2022 bear market, on 20
large US stocks. Its worst fall was 6.7%, against 28.8% for buy and hold. Most of that came from two mistakes:

- **The strategy sat out half the year.** It looks back 120 trading days, and the data started in January, so it
  couldn't trade until late June. By then much of the fall had already happened.
- **The benchmark was badly weighted.** The first stocks in the list got most of the money.

With earlier prices to look back on, equal shares and a 0.1% trading cost:

| 2022 | Return | Worst fall |
|---|---|---|
| Buy and hold | -8.3% | -19.6% |
| Momentum, 46% invested on average | -7.2% | -10.2% |
| 46% in buy and hold, the rest in cash | -3.8% | -9.1% |

The strategy fell less than buy and hold because it held less stock. Simply holding less did slightly better.
In 2023-25 it returned 62%, against 149% for buy and hold, or 120% for buy and hold with the same average
amount invested (81%).

The stocks were picked with hindsight, as large companies today, which flatters every row. This is also one
strategy setting in two periods.

To repeat it, start `python main.py --mode real` and enter this as one line:

```
backtest momentum AAPL,MSFT,NVDA,JPM,BAC,V,JNJ,UNH,XOM,CVX,AMZN,HD,WMT,PG,CAT,HON,LIN,NEE,GOOGL,META start=2022-01-01 end=2022-12-31 lookback=120 threshold=0.03
```

Yahoo revises its past prices, so results may differ slightly.

### What the first version got wrong

- **Strategies started with no price history**, so they sat in cash until they had enough. Backtests now load
  earlier prices first. Those bars aren't traded or scored.

- **The benchmark was mostly cash.** Buy and hold put 20% of its remaining cash into each symbol, so with one
  symbol 80% was never invested. Strategies were limited in the same way, so gaps between them and the benchmark
  looked much smaller than they were. With several symbols, the first listed also got the most money. The
  benchmark now invests fully, in equal shares.
- **Trade counts stopped at 200**, because they were read from a log that keeps only the latest 200 trades.
- **Real prices were lined up by position, not date**, so symbols with different trading days could be mismatched.
- **Trading was free.** Each buy and sell now costs 0.1% by default.

## Price sources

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
  of total equity put into each BUY, default an equal share per symbol), `cost=`
  (fraction of trade value lost on each buy and sell, default 0.001), `ppy=` (periods per year for
  annualising/Sharpe, default 252), `chart=file.png` (saves an equity-curve
  comparison). Sim-only: `periods=`, `seed=`. Real-only: `period=`, `interval=`
  (same syntax as `yfinance`, e.g. `period=2y interval=1d`), or `start=` and `end=`
  dates instead of `period=`. Anything else is
  passed straight to the strategy (e.g. `fast=`, `slow=`).
- Every backtest also runs `buy_and_hold` on the same data for comparison —
  a strategy that doesn't beat it isn't adding value. The benchmark is always fully
  invested, whatever `alloc=` is. Strategies often hold cash, so compare the
  `invested` figure, Sharpe ratio and drawdown as well as the return. The last line
  of the output shows buy and hold with the same average amount invested, which
  tells you whether the strategy's timing helped or it just held less.
- Strategies get earlier prices to look back on, so they can trade from the first
  bar. In real mode this works for daily bars with `start=` or a period in days,
  months or years. Otherwise the strategy starts in cash, and a note says so.
- **Limitations to keep in mind**: no shorting or leverage, a flat trading cost
  rather than realistic spread and slippage, and orders fill at the same closing
  price that triggered them. Prices in different currencies aren't converted. A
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
- Outside backtests, orders fill at the last fetched price with no trading cost,
  spread or partial fills. `auto` also still puts 20% of remaining cash into each
  buy by default, so its results won't match a backtest.
