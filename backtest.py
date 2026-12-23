"""Historical backtesting.

Runs a strategy against a full price history in one pass (no real-time
waiting) and reports standard performance stats, alongside a buy-and-hold
benchmark run on the same data.

This is a simplified engine: fixed-fraction position sizing, no shorting,
no leverage, no slippage or spread, one fill per bar at the bar's price.
Good for comparing strategy *logic*, not a substitute for a real backtester.
"""

import math
import random
import statistics

from portfolio import Portfolio, STARTING_CASH
from market import RandomWalkMarket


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


def fetch_history(symbols, period="1y", interval="1d", start=None, end=None):
    """Pull real historical closes via yfinance. Needs internet + yfinance installed.
    If start and/or end are given, they take priority over period (matches
    yfinance's own history() convention: period and start/end are mutually exclusive)."""
    try:
        import yfinance as yf
    except ImportError as e:
        raise RuntimeError(
            "Historical real data needs the 'yfinance' package.\n"
            "Install it with:  pip install yfinance"
        ) from e
    paths = {}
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
            paths[sym] = [round(float(c), 2) for c in hist["Close"].tolist()]
        except Exception as e:
            print(f"  [warn] couldn't fetch history for {sym}: {e}")
    if paths:
        min_len = min(len(v) for v in paths.values())
        paths = {k: v[-min_len:] for k, v in paths.items()}
    return paths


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


def run_backtest(price_paths, strategy, alloc=0.2, periods_per_year=252):
    """price_paths: {symbol: [prices...]} aligned, equal length per symbol.
    strategy: a Strategy instance.
    alloc: fraction of current cash to spend on each BUY signal.
    Returns {"portfolio", "equity_curve", "metrics"}."""
    symbols = list(price_paths.keys())
    n_periods = min((len(v) for v in price_paths.values()), default=0)
    portfolio = Portfolio()
    wins = losses = 0
    equity_curve = []

    for t in range(n_periods):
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
                spend = portfolio.cash * alloc
                qty = int(spend // price) if price > 0 else 0
                if qty > 0:
                    portfolio.buy(sym, qty, price)
            elif signal == "SELL" and qty_held > 0:
                entry_cost = pos["avg_cost"]
                ok, _ = portfolio.sell(sym, qty_held, price)
                if ok:
                    wins += 1 if price > entry_cost else 0
                    losses += 1 if price <= entry_cost else 0

        equity_curve.append(portfolio.equity(prices_t))

    buys = sum(1 for e in portfolio.log if e["side"] == "BUY")
    sells = sum(1 for e in portfolio.log if e["side"] == "SELL")

    open_positions = []
    if n_periods > 0:
        for sym, pos in portfolio.positions.items():
            last = prices_t.get(sym, 0.0)
            unrealized = (last - pos["avg_cost"]) * pos["qty"]
            open_positions.append(
                {"symbol": sym, "qty": pos["qty"], "avg_cost": pos["avg_cost"], "last": last, "unrealized_pnl": unrealized}
            )

    metrics = compute_metrics(equity_curve, periods_per_year)
    metrics["trades"] = len(portfolio.log)
    metrics["buys"] = buys
    metrics["sells"] = sells
    metrics["wins"] = wins
    metrics["losses"] = losses
    metrics["win_rate_pct"] = (wins / (wins + losses) * 100) if (wins + losses) else None
    metrics["open_positions"] = open_positions

    return {"portfolio": portfolio, "equity_curve": equity_curve, "metrics": metrics}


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