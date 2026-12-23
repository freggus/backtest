"""Tests for the backtester. Run with: python -m unittest"""

import unittest
from datetime import date

import backtest
from strategy import STRATEGIES, BuyAndHold, Momentum, Strategy


class FlipFlop(Strategy):
    """Trades on every bar, to exercise trade counting and costs."""

    def generate_signal(self, price_history, position_qty):
        return "BUY" if position_qty == 0 else "SELL"


class BacktestTests(unittest.TestCase):
    def test_benchmark_tracks_the_price(self):
        prices = [100.0, 100.0, 110.0, 121.0]
        m = backtest.run_backtest({"A": prices}, BuyAndHold(), cost=0)["metrics"]
        self.assertAlmostEqual(m["total_return_pct"], 21.0, places=6)

    def test_benchmark_weights_symbols_equally(self):
        paths = {s: [10.0, 10.0, 10.0] for s in "ABCDE"}
        pf = backtest.run_backtest(paths, BuyAndHold(), cost=0)["portfolio"]
        self.assertEqual({p["qty"] for p in pf.positions.values()}, {2000})

    def test_costs_are_charged_on_both_sides(self):
        m = backtest.run_backtest({"A": [100.0] * 3}, FlipFlop(), cost=0.01)["metrics"]
        self.assertEqual((m["buys"], m["sells"], m["losses"]), (1, 1, 1))
        self.assertAlmostEqual(m["total_return_pct"], (0.99 / 1.01 - 1) * 100, delta=0.01)

    def test_trade_count_is_not_capped(self):
        m = backtest.run_backtest({"A": [100.0] * 501}, FlipFlop(), cost=0)["metrics"]
        self.assertEqual(m["trades"], 500)

    def test_strategies_cannot_see_the_future(self):
        paths = backtest.simulate_history(200, seed=3)
        changed = {s: p[:120] + [x * 3 for x in p[120:]] for s, p in paths.items()}
        for name, cls in STRATEGIES.items():
            a = backtest.run_backtest(paths, cls())["equity_curve"][:120]
            b = backtest.run_backtest(changed, cls())["equity_curve"][:120]
            self.assertEqual(a, b, name)

    def test_symbols_are_matched_by_date(self):
        d = [date(2026, 1, n) for n in (5, 6, 7, 8)]
        series = {"A": {d[0]: 1.0, d[1]: 2.0, d[2]: 3.0, d[3]: 4.0}, "B": {d[0]: 10.0, d[2]: 30.0, d[3]: 40.0}}
        self.assertEqual(backtest.align_by_date(series), {"A": [1.0, 3.0, 4.0], "B": [10.0, 30.0, 40.0]})

    def test_warmup_lets_a_strategy_trade_from_the_first_bar(self):
        prices = [100.0 + i for i in range(40)]
        cold = backtest.run_backtest({"A": prices[20:]}, Momentum(lookback=10, threshold=0), cost=0)["metrics"]
        warm = backtest.run_backtest({"A": prices}, Momentum(lookback=10, threshold=0), cost=0, warmup=20)["metrics"]
        self.assertLess(cold["avg_invested_pct"], 55)
        self.assertGreater(warm["avg_invested_pct"], 99)

    def test_warmup_bars_are_not_scored(self):
        r = backtest.run_backtest({"A": [1.0, 50.0, 100.0, 110.0]}, BuyAndHold(), cost=0, warmup=2)
        self.assertEqual(len(r["equity_curve"]), 3)  # starting cash, then two traded bars
        self.assertAlmostEqual(r["metrics"]["total_return_pct"], 10.0, places=6)

    def test_holding_less_shrinks_the_result(self):
        m = backtest.hold_less([100.0, 80.0, 110.0], 0.5)
        self.assertAlmostEqual(m["total_return_pct"], 5.0)
        self.assertAlmostEqual(m["max_drawdown_pct"], -10.0)

    def test_period_start(self):
        self.assertEqual(backtest.period_start("1y", date(2026, 7, 1)), date(2025, 7, 1))
        self.assertIsNone(backtest.period_start("max"))


if __name__ == "__main__":
    unittest.main()
