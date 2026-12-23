#!/usr/bin/env python3
"""Paper trading terminal (CLI).

Two price sources, same portfolio mechanics:
  sim   - fictional tickers, random-walk prices, no internet needed
  real  - real tickers via Yahoo Finance (needs `pip install yfinance`)

Run:
    python main.py                          # simulated mode
    python main.py --mode real --symbols AAPL,MSFT

Then type `help` at the prompt.
"""

import argparse
import re
import time

import storage
import backtest
from portfolio import Portfolio, STARTING_CASH
from market import RandomWalkMarket, YFinanceMarket
from strategy import STRATEGIES


# --------------------------------------------------------------------------
# mode loading / persistence
# --------------------------------------------------------------------------

def load_mode(mode, full_state, cli_symbols=None):
    saved = full_state.get(mode, {})
    portfolio = Portfolio.from_dict(saved)

    if mode == "real":
        symbols = [s.upper() for s in cli_symbols] if cli_symbols else saved.get("symbols") or []
        try:
            market = YFinanceMarket(symbols=symbols)
        except RuntimeError as e:
            print(str(e))
            print("Falling back to simulated mode.\n")
            return load_mode("sim", full_state)
        if not symbols:
            print("Real mode has no watchlist yet. Add one: watch add AAPL")
    else:
        market = RandomWalkMarket(prices=saved.get("prices"))

    return mode, market, portfolio


def persist(full_state, mode, market, portfolio, path):
    mode_state = portfolio.to_dict()
    if hasattr(market, "state"):
        mode_state.update(market.state())
    full_state[mode] = mode_state
    full_state["active_mode"] = mode
    storage.save_state(full_state, path)


# --------------------------------------------------------------------------
# display helpers
# --------------------------------------------------------------------------

def show_prices(market, portfolio):
    prices = market.get_prices()
    if not prices:
        print("No prices yet. Try: tick")
        return
    print(f"{'SYMBOL':<8}{'PRICE':>12}")
    for sym in sorted(prices):
        label = sym
        if isinstance(market, RandomWalkMarket):
            label = f"{sym} ({market.name_of(sym)})"
        print(f"{label:<28}{prices[sym]:>10,.2f}")


def show_positions(portfolio, market):
    prices = market.get_prices()
    if not portfolio.positions:
        print("No open positions yet.")
        return
    print(f"{'SYM':<6}{'QTY':>8}{'AVG COST':>12}{'LAST':>12}{'VALUE':>14}{'P&L':>16}")
    for sym, pos in portfolio.positions.items():
        last = prices.get(sym, 0.0)
        value = pos["qty"] * last
        pnl = (last - pos["avg_cost"]) * pos["qty"]
        pnl_pct = ((last - pos["avg_cost"]) / pos["avg_cost"] * 100) if pos["avg_cost"] else 0
        print(
            f"{sym:<6}{pos['qty']:>8}{pos['avg_cost']:>12,.2f}{last:>12,.2f}"
            f"{value:>14,.2f}{pnl:>+11,.2f} ({pnl_pct:+.1f}%)"
        )


def show_summary(portfolio, market):
    prices = market.get_prices()
    equity = portfolio.equity(prices)
    pnl, pnl_pct = portfolio.pnl(prices)
    print(f"Cash:          {portfolio.cash:>14,.2f}")
    print(f"Market value:  {portfolio.market_value(prices):>14,.2f}")
    print(f"Total equity:  {equity:>14,.2f}")
    print(f"P&L vs start:  {pnl:>+14,.2f} ({pnl_pct:+.2f}%)")


def show_log(portfolio, args_):
    n = 10
    if args_:
        try:
            n = int(args_[0])
        except ValueError:
            pass
    if not portfolio.log:
        print("No trades yet.")
        return
    for entry in portfolio.log[:n]:
        print(
            f"{entry['time']}  {entry['side']:<4} {entry['qty']:>6} {entry['symbol']:<6}"
            f" @ {entry['price']:>10,.2f}  (total {entry['total']:>12,.2f})"
        )


def save_chart(history, path="equity_chart.png"):
    if not history:
        print("No history yet — buy/sell or tick a few times first.")
        return
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("Charting needs matplotlib. Install it with:  pip install matplotlib")
        return
    values = [h["equity"] for h in history]
    color = "#2fbf71" if values[-1] >= values[0] else "#e5484d"
    plt.figure(figsize=(8, 4))
    plt.plot(values, color=color, linewidth=1.8)
    plt.axhline(y=STARTING_CASH, color="#7c8794", linestyle="--", linewidth=1)
    plt.title("Portfolio Equity")
    plt.ylabel("USD")
    plt.xlabel("Snapshot")
    plt.tight_layout()
    plt.savefig(path, dpi=150)
    plt.close()
    print(f"Saved chart to {path}")


def print_strategies():
    print("Available strategies:")
    for name, cls in STRATEGIES.items():
        print(f"  {name:<15} {cls.description}")


def parse_value(v):
    try:
        return float(v) if "." in v else int(v)
    except ValueError:
        return v


def print_metrics_row(label, m):
    wr = f"{m['win_rate_pct']:.0f}%" if m.get("win_rate_pct") is not None else "n/a"
    print(
        f"  {label:<12} return {m['total_return_pct']:>+8.2f}%   "
        f"annualised {m['annualized_return_pct']:>+8.2f}%   "
        f"sharpe {m['sharpe']:>6.2f}   "
        f"max dd {m['max_drawdown_pct']:>7.2f}%   "
        f"invested {m['avg_invested_pct']:>3.0f}%   "
        f"trades {m['trades']:>4} ({m.get('buys', '?')} buy / {m.get('sells', '?')} sell)   win rate {wr}"
    )
    for p in m.get("open_positions", []):
        print(
            f"    still holding {p['qty']} {p['symbol']} @ {p['avg_cost']:.2f}"
            f" (last {p['last']:.2f}, unrealized {p['unrealized_pnl']:+.2f})"
        )


def print_help():
    print("""
Commands:
  prices, quote          show the current watchlist prices
  buy SYM QTY             buy shares at the current price
  sell SYM QTY             sell shares at the current price
  positions                show open positions and unrealised P&L
  summary, portfolio       show cash, equity, total P&L
  log [N]                  show last N trades (default 10)
  tick                     advance prices by one step (sim) / refetch quotes (real)
  run N [interval_sec]     tick N times, sleeping between each (Ctrl+C to stop early)
  watch add SYM            add a ticker to the watchlist (real mode)
  watch remove SYM         remove a ticker from the watchlist (real mode)
  chart [file.png]         save a portfolio equity chart
  mode [sim|real] [SYMS]   show or switch data source (comma-separated symbols for real)
  reset                    reset the current mode's portfolio to $100,000
  strategies               list available strategies
  backtest STRAT [SYMS] [k=v ...]
                           run a strategy against history, instantly, vs a buy & hold benchmark
                           sim params:  periods=252 seed=42
                           real params: period=1y interval=1d, OR start=YYYY-MM-DD end=YYYY-MM-DD
                                        (start/end override period when given; dates must be YYYY-MM-DD)
                           shared:      alloc=0.2 (fraction of equity per buy; default: equal share per symbol)
                                        cost=0.001 (lost on each buy and sell) ppy=252 chart=file.png
                           strategy params appended the same way, e.g. fast=10 slow=30
  auto STRAT [SYMS] [k=v ...]
                           run a strategy live against this paper portfolio
                           params: n=10 interval=2 alloc=0.2, plus strategy params
  help                     show this message
  quit, exit               save and exit
""")


# --------------------------------------------------------------------------
# command handlers that mutate state
# --------------------------------------------------------------------------

def do_trade(portfolio, market, side, args_):
    if len(args_) != 2:
        print(f"Usage: {side} SYMBOL QTY")
        return
    symbol, qty_str = args_[0].upper(), args_[1]
    try:
        qty = int(qty_str)
    except ValueError:
        print("Quantity must be a whole number.")
        return

    prices = market.get_prices()
    if symbol not in prices:
        if isinstance(market, YFinanceMarket):
            print(f"No price for {symbol} yet — fetching...")
            market.add_symbol(symbol)
            prices = market.tick()
        if symbol not in prices:
            avail = ", ".join(sorted(market.symbols())) or "none"
            print(f"No price available for {symbol}. Watchlist: {avail}")
            return

    price = prices[symbol]
    fn = portfolio.buy if side == "buy" else portfolio.sell
    ok, msg = fn(symbol, qty, price)
    print(("OK  " if ok else "ERR ") + msg)


def do_tick(market, portfolio):
    prices = market.tick()
    portfolio.record_snapshot(prices)
    show_prices(market, portfolio)


def do_run(market, portfolio, args_):
    n = int(args_[0]) if args_ and args_[0].isdigit() else 5
    default_interval = 2 if isinstance(market, RandomWalkMarket) else 15
    interval = float(args_[1]) if len(args_) > 1 else default_interval
    print(f"Running {n} ticks, {interval}s apart. Ctrl+C to stop early.")
    try:
        for i in range(n):
            prices = market.tick()
            portfolio.record_snapshot(prices)
            eq = portfolio.equity(prices)
            print(f"[{i + 1}/{n}] equity: {eq:,.2f}")
            if i < n - 1:
                time.sleep(interval)
    except KeyboardInterrupt:
        print("\nStopped.")


def do_watch(market, args_):
    if not isinstance(market, YFinanceMarket):
        print("Watchlist editing is only for real mode. Switch with: mode real")
        return
    if len(args_) < 1:
        print("Watchlist:", ", ".join(market.symbols()) or "(empty)")
        return
    action = args_[0].lower()
    if action == "add" and len(args_) > 1:
        market.add_symbol(args_[1])
        print(f"Added {args_[1].upper()} to watchlist.")
    elif action == "remove" and len(args_) > 1:
        market.remove_symbol(args_[1])
        print(f"Removed {args_[1].upper()} from watchlist.")
    else:
        print("Usage: watch add SYM | watch remove SYM")


DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _split_symbols_and_kv(args_):
    symbols_arg = None
    kv = {}
    for tok in args_:
        if "=" in tok:
            k, v = tok.split("=", 1)
            kv[k] = parse_value(v)
        elif symbols_arg is None:
            symbols_arg = [s.upper() for s in tok.split(",")]
    return symbols_arg, kv


def do_backtest(mode, market, args_):
    if not args_:
        print("Usage: backtest STRATEGY [SYMBOLS] [key=value ...]  (try: strategies)")
        return
    strat_name, rest = args_[0], args_[1:]
    strategy_cls = STRATEGIES.get(strat_name)
    if not strategy_cls:
        print(f"Unknown strategy '{strat_name}'. Try: strategies")
        return

    symbols_arg, kv = _split_symbols_and_kv(rest)
    alloc = kv.pop("alloc", None)
    alloc = float(alloc) if alloc is not None else None
    cost = float(kv.pop("cost", backtest.DEFAULT_COST))
    periods_per_year = int(kv.pop("ppy", 252))
    chart_path = kv.pop("chart", None)

    sim_args = {k: kv.pop(k) for k in ("periods", "seed") if k in kv} if mode == "sim" else {}
    real_args = {k: kv.pop(k) for k in ("period", "interval", "start", "end") if k in kv} if mode == "real" else {}
    strategy = strategy_cls(**kv)  # what's left are strategy settings
    warmup = strategy.warmup

    if mode == "sim":
        periods = int(sim_args.get("periods", 252))
        price_paths = backtest.simulate_history(
            periods=periods + warmup, symbols=symbols_arg, seed=sim_args.get("seed")
        )
    else:
        period = real_args.get("period", "1y")
        interval = real_args.get("interval", "1d")
        start = real_args.get("start")
        end = real_args.get("end")
        for label, value in (("start", start), ("end", end)):
            if value is not None and not DATE_RE.match(str(value)):
                print(f"'{label}' should be YYYY-MM-DD (got '{value}') — ignoring it, using period={period} instead.")
                if label == "start":
                    start = None
                else:
                    end = None
        symbols = symbols_arg or market.symbols()
        if not symbols:
            print("No symbols to backtest. e.g.: backtest sma_crossover AAPL,MSFT")
            return
        try:
            price_paths, warmup = backtest.fetch_history(
                symbols, period=period, interval=interval, start=start, end=end, warmup=warmup
            )
        except RuntimeError as e:
            print(str(e))
            return

    if not price_paths:
        print("No price history available to backtest.")
        return

    result = backtest.run_backtest(
        price_paths, strategy, alloc=alloc, periods_per_year=periods_per_year, cost=cost, warmup=warmup
    )
    # The benchmark ignores alloc: it is always fully invested, in equal shares.
    benchmark = backtest.run_backtest(
        price_paths, STRATEGIES["buy_and_hold"](), periods_per_year=periods_per_year, cost=cost, warmup=warmup
    )

    n_bars = min(len(v) for v in price_paths.values()) - warmup
    print(f"\nBacktest: {strategy.name} on {', '.join(sorted(price_paths))} over {n_bars} bars, {cost:.2%} cost per trade")
    print_metrics_row(strategy.name, result["metrics"])
    print_metrics_row("buy_and_hold", benchmark["metrics"])
    share = result["metrics"]["avg_invested_pct"]
    less = backtest.hold_less(benchmark["equity_curve"], share / 100, periods_per_year)
    print(
        f"  Buy and hold with only {share:.0f}% invested, like the strategy: return {less['total_return_pct']:+.2f}%   "
        f"sharpe {less['sharpe']:.2f}   max dd {less['max_drawdown_pct']:.2f}%"
    )

    if chart_path:
        backtest.save_comparison_chart(
            {strategy.name: result["equity_curve"], "buy_and_hold": benchmark["equity_curve"]},
            chart_path,
        )


def do_auto(market, portfolio, args_):
    if not args_:
        print("Usage: auto STRATEGY [SYMBOLS] [key=value ...]  (try: strategies)")
        return
    strat_name, rest = args_[0], args_[1:]
    strategy_cls = STRATEGIES.get(strat_name)
    if not strategy_cls:
        print(f"Unknown strategy '{strat_name}'. Try: strategies")
        return

    symbols_arg, kv = _split_symbols_and_kv(rest)
    n = int(kv.pop("n", 10))
    default_interval = 2 if isinstance(market, RandomWalkMarket) else 15
    interval = float(kv.pop("interval", default_interval))
    alloc = float(kv.pop("alloc", 0.2))

    strategy = strategy_cls(**kv)
    symbols = symbols_arg or market.symbols()
    if not symbols:
        print("No symbols to trade. Add some first (watch add SYM for real mode).")
        return

    history_buf = {s: [] for s in symbols}
    print(f"Auto-trading {strategy.name} on {', '.join(symbols)} for {n} ticks, {interval}s apart. Ctrl+C to stop.")
    try:
        for i in range(n):
            prices = market.tick()
            portfolio.record_snapshot(prices)
            for sym in symbols:
                if sym not in prices:
                    continue
                history_buf[sym].append(prices[sym])
                if len(history_buf[sym]) < 2:
                    continue
                pos = portfolio.positions.get(sym)
                qty_held = pos["qty"] if pos else 0
                signal = strategy.generate_signal(history_buf[sym], qty_held)
                price = prices[sym]
                if signal == "BUY" and qty_held == 0:
                    spend = portfolio.cash * alloc
                    qty = int(spend // price) if price > 0 else 0
                    if qty > 0:
                        ok, msg = portfolio.buy(sym, qty, price)
                        print(f"  [{i + 1}] {msg}")
                elif signal == "SELL" and qty_held > 0:
                    ok, msg = portfolio.sell(sym, qty_held, price)
                    print(f"  [{i + 1}] {msg}")
            eq = portfolio.equity(prices)
            print(f"[{i + 1}/{n}] equity: {eq:,.2f}")
            if i < n - 1:
                time.sleep(interval)
    except KeyboardInterrupt:
        print("\nStopped.")


def do_reset(portfolio):
    confirm = input("Reset this portfolio to $100,000 cash? [y/N] ").strip().lower()
    if confirm == "y":
        portfolio.cash = STARTING_CASH
        portfolio.positions = {}
        portfolio.log = []
        portfolio.history = []
        print("Portfolio reset.")
    else:
        print("Cancelled.")


# --------------------------------------------------------------------------
# main loop
# --------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Paper trading terminal")
    parser.add_argument("--mode", choices=["sim", "real"], default=None)
    parser.add_argument("--symbols", default=None, help="comma-separated, real mode only")
    parser.add_argument("--state-file", default=storage.DEFAULT_FILE)
    args = parser.parse_args()

    full_state = storage.load_state(args.state_file)
    start_mode = args.mode or full_state.get("active_mode", "sim")
    cli_symbols = args.symbols.split(",") if args.symbols else None

    mode, market, portfolio = load_mode(start_mode, full_state, cli_symbols)

    print(f"Paper trading terminal — mode: {mode} — cash: {portfolio.cash:,.2f}")
    print("Type 'help' for commands.\n")

    while True:
        try:
            raw = input(f"[{mode}]> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break

        if not raw:
            continue
        parts = raw.split()
        cmd, cmd_args = parts[0].lower(), parts[1:]

        if cmd in ("quit", "exit"):
            break
        elif cmd == "help":
            print_help()
        elif cmd in ("prices", "quote"):
            show_prices(market, portfolio)
        elif cmd == "buy":
            do_trade(portfolio, market, "buy", cmd_args)
        elif cmd == "sell":
            do_trade(portfolio, market, "sell", cmd_args)
        elif cmd == "positions":
            show_positions(portfolio, market)
        elif cmd in ("summary", "portfolio"):
            show_summary(portfolio, market)
        elif cmd == "log":
            show_log(portfolio, cmd_args)
        elif cmd == "tick":
            do_tick(market, portfolio)
        elif cmd == "run":
            do_run(market, portfolio, cmd_args)
        elif cmd == "watch":
            do_watch(market, cmd_args)
        elif cmd == "chart":
            path = cmd_args[0] if cmd_args else "equity_chart.png"
            save_chart(portfolio.history, path)
        elif cmd == "mode":
            if not cmd_args:
                print(f"Current mode: {mode}")
            else:
                new_mode = cmd_args[0].lower()
                if new_mode not in ("sim", "real"):
                    print("Mode must be 'sim' or 'real'.")
                elif new_mode == mode:
                    print(f"Already in {mode} mode.")
                else:
                    persist(full_state, mode, market, portfolio, args.state_file)
                    new_symbols = cmd_args[1].split(",") if len(cmd_args) > 1 else None
                    mode, market, portfolio = load_mode(new_mode, full_state, new_symbols)
        elif cmd == "strategies":
            print_strategies()
        elif cmd == "backtest":
            do_backtest(mode, market, cmd_args)
        elif cmd == "auto":
            do_auto(market, portfolio, cmd_args)
        elif cmd == "reset":
            do_reset(portfolio)
        else:
            print(f"Unknown command: {cmd}. Type 'help'.")

        persist(full_state, mode, market, portfolio, args.state_file)

    persist(full_state, mode, market, portfolio, args.state_file)
    print("Saved. Bye.")


if __name__ == "__main__":
    main()