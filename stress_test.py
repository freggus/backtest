"""Stress test: run every strategy on many random price histories.

    python stress_test.py                     # 1000 histories, with and without trading costs
    python stress_test.py --seeds 200 --periods 500

The simulated prices are a random walk, so past prices say nothing about future ones and no
strategy can have a real edge. That makes this a check on the backtester (an apparent edge
here would mean a bug, such as seeing future prices) and a measure of how good a strategy
can look through luck alone.
"""

import argparse
import math
import statistics

import backtest
from strategy import STRATEGIES

BENCHMARK = "buy_and_hold"


def mean_ci(values, z=1.96):
    """Mean and the half-width of its 95% confidence interval."""
    return statistics.mean(values), z * statistics.stdev(values) / math.sqrt(len(values))


def run(seeds, periods, cost):
    """Return {strategy name: [total return % for each seed]}. All strategies see the same prices."""
    returns = {name: [] for name in STRATEGIES}
    # Long enough for every strategy to have its signal ready on the first traded bar.
    warmup = max(cls().warmup for cls in STRATEGIES.values())
    for seed in range(seeds):
        paths = backtest.simulate_history(periods=periods + warmup, seed=seed)
        for name, cls in STRATEGIES.items():
            result = backtest.run_backtest(paths, cls(), cost=cost, warmup=warmup)
            returns[name].append(result["metrics"]["total_return_pct"])
    return returns


def report(returns, cost):
    print(f"\nTrading cost {cost:.2%} per trade")
    print(f"  {'strategy':<16}{'mean return':>12}{'vs benchmark (95% CI)':>28}{'beats it':>10}{'best run':>10}")
    bench = returns[BENCHMARK]
    for name, vals in returns.items():
        if name == BENCHMARK:
            gap = beats = "-"
        else:
            # Paired: each strategy is compared with the benchmark on the same prices.
            m, h = mean_ci([v - b for v, b in zip(vals, bench)])
            gap = f"{m:+.2f} ({m - h:+.2f} to {m + h:+.2f})"
            beats = f"{sum(v > b for v, b in zip(vals, bench)) / len(vals):.0%}"
        print(f"  {name:<16}{statistics.mean(vals):>+11.2f}%{gap:>28}{beats:>10}{max(vals):>+9.1f}%")


def main():
    p = argparse.ArgumentParser(description="Run every strategy on many random price histories.")
    p.add_argument("--seeds", type=int, default=1000)
    p.add_argument("--periods", type=int, default=252)
    args = p.parse_args()
    print(f"{args.seeds} random histories, {args.periods} bars, {len(backtest.simulate_history(2))} symbols")
    for cost in (0.0, backtest.DEFAULT_COST):
        report(run(args.seeds, args.periods, cost), cost)


if __name__ == "__main__":
    main()
