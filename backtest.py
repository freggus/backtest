"""Historical backtesting.

Runs a strategy against a full price history in one pass (no real-time
waiting) and reports standard performance stats, alongside a buy-and-hold
benchmark run on the same data.

This is a simplified engine: equal-weight position sizing, no shorting, no
leverage, a flat trading cost, one fill per bar at the bar's closing price.
Good for comparing strategy *logic*, not a substitute for a real backtester.
"""

import math
import random
import re
import statistics
from datetime import date, timedelta

from portfolio import Portfolio, STARTING_CASH
from market import RandomWalkMarket


DEFAULT_COST = 0.001  # 0.1% of trade value, charged on every buy and every sell


def simulate_history(periods=252, symbols=None, seed=None):
    """Generate a synthetic price path per symbol using the same random-walk
    parameters as the live sim market, computed instantly (no sleeping)."""
    rng = random.Random(seed)
    wanted = {s.upper() for s in symbols} if symbols else None
    paths = {}
    for sym, _name, base, vol in RandomWalkMarket.DEFAULT_TICKERS:
        if wanted and sym not in wanted:
            continue
        prices = [base]
        for _ in range(periods - 1):
            change = (rng.random() - 0.5) * 2 * vol
            new = max(0.5, prices[-1] * (1 + change))
            prices.append(round(new, 2))
        paths[sym] = prices
    return paths


def period_start(period, today=None):
    """First day of a yfinance period such as "6mo" or "2y". None for others ("max", "ytd")."""
    m = re.fullmatch(r"(\d+)(d|mo|y)", str(period))
    if not m:
        return None
    days = {"d": 1, "mo": 30.44, "y": 365.25}[m.group(2)]
    return (today or date.today()) - timedelta(days=round(int(m.group(1)) * days))


def fetch_history(symbols, period="1y", interval="1d", start=None, end=None, warmup=0):
    """Pull real historical closes via yfinance. Needs internet + yfinance installed.
    If start and/or end are given, they take priority over period (matches
    yfinance's own history() convention: period and start/end are mutually exclusive).

    warmup: also fetch this many bars from before the period (daily bars only), so a
    strategy that needs past prices can trade from the first day.
    Returns (paths, number of warm-up bars at the start of each path)."""
    try:
        import yfinance as yf
    except ImportError as e:
        raise RuntimeError(
            "Historical real data needs the 'yfinance' package.\n"
            "Install it with:  pip install yfinance"
        ) from e
    intraday = interval[-1] in "mh"  # 1m, 90m, 1h... but not 1mo
    first_day = None
    if warmup and interval == "1d":
        first_day = date.fromisoformat(str(start)) if start else (None if end else period_start(period))
    if first_day:
        # About 1.45 calendar days per trading day, plus a margin for holidays.
        start = (first_day - timedelta(days=int(warmup * 1.6) + 15)).isoformat()
    series = {}
    for sym in symbols:
        sym = sym.upper()
        try:
            if start or end:
                hist = yf.Ticker(sym).history(start=start, end=end, interval=interval)
            else:
                hist = yf.Ticker(sym).history(period=period, interval=interval)
            if hist.empty:
                print(f"  [warn] no historical data for {sym}")
                continue
            # Exchanges sit in different time zones, so daily bars are matched on the
            # calendar date and intraday bars on the exact moment.
            closes = hist["Close"].dropna()
            series[sym] = {
                (ts.timestamp() if intraday else ts.date()): round(float(c), 2) for ts, c in closes.items()
            }
        except Exception as e:
            print(f"  [warn] couldn't fetch history for {sym}: {e}")
    n_warm = 0
    if first_day and series:
        shared = sorted(set.intersection(*(set(s) for s in series.values())))
        before = [d for d in shared if d < first_day]
        n_warm = min(warmup, len(before))
        drop = set(before[: len(before) - n_warm])
        series = {sym: {d: c for d, c in s.items() if d not in drop} for sym, s in series.items()}
    if n_warm < warmup:
        print(f"  [note] only {n_warm} of {warmup} warm-up bars available: the strategy sits in cash until it has enough")
    paths = align_by_date(series)
    if series:
        kept = len(next(iter(paths.values()), []))
        longest = max(len(s) for s in series.values())
        if kept < longest:
            print(f"  [note] using the {kept} bars all symbols share (longest history: {longest})")
    return paths, n_warm


def align_by_date(series):
    """series: {symbol: {date: close}}. Keep only the dates every symbol has, in order,
    so bar t is the same day for all of them."""
    if not series:
        return {}
    common = sorted(set.intersection(*(set(s) for s in series.values())))
    return {sym: [s[d] for d in common] for sym, s in series.items()} if common else {}


def compute_metrics(equity_curve, periods_per_year=252):
    if len(equity_curve) < 2 or equity_curve[0] == 0:
        return {"total_return_pct": 0.0, "annualized_return_pct": 0.0, "sharpe": 0.0, "max_drawdown_pct": 0.0}

    returns = [
        (equity_curve[i] / equity_curve[i - 1] - 1) if equity_curve[i - 1] else 0.0
        for i in range(1, len(equity_curve))
    ]
    total_return = equity_curve[-1] / equity_curve[0] - 1
    n = len(equity_curve) - 1
    ann_return = (1 + total_return) ** (periods_per_year / n) - 1 if n > 0 else 0.0

    mean_r = statistics.mean(returns) if returns else 0.0
    std_r = statistics.pstdev(returns) if len(returns) > 1 else 0.0
    sharpe = (mean_r / std_r * math.sqrt(periods_per_year)) if std_r > 0 else 0.0

    peak = equity_curve[0]
    max_dd = 0.0
    for v in equity_curve:
        peak = max(peak, v)
        if peak:
            max_dd = min(max_dd, (v - peak) / peak)

    return {
        "total_return_pct": total_return * 100,
        "annualized_return_pct": ann_return * 100,
        "sharpe": sharpe,
        "max_drawdown_pct": max_dd * 100,
    }


def run_backtest(price_paths, strategy, alloc=None, periods_per_year=252, cost=DEFAULT_COST, warmup=0):
    """price_paths: {symbol: [prices...]} aligned, equal length per symbol.
    strategy: a Strategy instance.
    alloc: fraction of total equity to put into each BUY, limited by the cash available.
        Default: an equal share per symbol, so buy-and-hold ends up fully invested.
    cost: fraction of trade value lost on each buy and each sell (0.001 = 0.1%).
    warmup: leading bars that strategies can look back on but that aren't traded or scored.
    Returns {"portfolio", "equity_curve", "metrics"}."""
    symbols = list(price_paths.keys())
    n_periods = min((len(v) for v in price_paths.values()), default=0)
    if alloc is None:
        alloc = 1 / len(symbols) if symbols else 0.0
    portfolio = Portfolio()
    wins = losses = buys = sells = 0
    # With a warm-up, the curve starts from the cash held just before the first traded bar.
    equity_curve = [portfolio.cash] if warmup else []
    invested = []  # fraction of equity held in shares at each bar

    for t in range(warmup, n_periods):
        prices_t = {sym: price_paths[sym][t] for sym in symbols}
        for sym in symbols:
            history_so_far = price_paths[sym][: t + 1]
            if len(history_so_far) < 2:
                continue
            pos = portfolio.positions.get(sym)
            qty_held = pos["qty"] if pos else 0
            signal = strategy.generate_signal(history_so_far, qty_held)
            price = history_so_far[-1]

            if signal == "BUY" and qty_held == 0:
                # The cost is included in the fill price, so it also counts in avg_cost.
                fill = price * (1 + cost)
                spend = min(portfolio.equity(prices_t) * alloc, portfolio.cash)
                qty = int(spend // fill) if fill > 0 else 0
                if qty > 0:
                    ok, _ = portfolio.buy(sym, qty, fill)
                    buys += ok
            elif signal == "SELL" and qty_held > 0:
                entry_cost = pos["avg_cost"]
                fill = price * (1 - cost)
                ok, _ = portfolio.sell(sym, qty_held, fill)
                if ok:
                    sells += 1
                    wins += 1 if fill > entry_cost else 0
                    losses += 1 if fill <= entry_cost else 0

        equity = portfolio.equity(prices_t)
        equity_curve.append(equity)
        invested.append(portfolio.market_value(prices_t) / equity if equity else 0.0)

    open_positions = []
    if n_periods > warmup:
        for sym, pos in portfolio.positions.items():
            last = prices_t.get(sym, 0.0)
            unrealized = (last - pos["avg_cost"]) * pos["qty"]
            open_positions.append(
                {"symbol": sym, "qty": pos["qty"], "avg_cost": pos["avg_cost"], "last": last, "unrealized_pnl": unrealized}
            )

    metrics = compute_metrics(equity_curve, periods_per_year)
    # Counted in the loop above: portfolio.log only keeps the latest 200 trades.
    metrics["trades"] = buys + sells
    metrics["avg_invested_pct"] = statistics.mean(invested) * 100 if invested else 0.0
    metrics["buys"] = buys
    metrics["sells"] = sells
    metrics["wins"] = wins
    metrics["losses"] = losses
    metrics["win_rate_pct"] = (wins / (wins + losses) * 100) if (wins + losses) else None
    metrics["open_positions"] = open_positions

    return {"portfolio": portfolio, "equity_curve": equity_curve, "metrics": metrics}


def hold_less(benchmark_curve, fraction, periods_per_year=252):
    """Metrics for putting only `fraction` of the money into buy and hold and leaving the
    rest in cash. If a strategy is on average 46% invested, comparing it with fraction=0.46
    shows whether its timing helped or it simply held less."""
    base = benchmark_curve[0]
    return compute_metrics([base * (1 - fraction) + v * fraction for v in benchmark_curve], periods_per_year)


def save_comparison_chart(curves, path="backtest_chart.png"):
    if not curves:
        print("Nothing to chart.")
        return
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("Charting needs matplotlib. Install it with:  pip install matplotlib")
        return
    plt.figure(figsize=(8, 4))
    for label, values in curves.items():
        plt.plot(values, linewidth=1.6, label=label)
    plt.axhline(y=STARTING_CASH, color="#7c8794", linestyle="--", linewidth=1)
    plt.title("Backtest Equity Curves")
    plt.ylabel("USD")
    plt.xlabel("Bar")
    plt.legend()
    plt.tight_layout()
    plt.savefig(path, dpi=150)
    plt.close()
    print(f"Saved chart to {path}")
