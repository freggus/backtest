"""Portfolio bookkeeping: cash, positions, trade log, equity."""

from datetime import datetime

STARTING_CASH = 100_000.0


class Portfolio:
    def __init__(self, cash=STARTING_CASH, positions=None, log=None, history=None):
        self.cash = cash
        self.positions = positions or {}   # symbol -> {"qty": int, "avg_cost": float}
        self.log = log or []               # list of trade dicts, newest first
        self.history = history or []       # list of {"t": str, "equity": float}

    # -- valuation ---------------------------------------------------
    def market_value(self, prices):
        return sum(p["qty"] * prices.get(sym, 0.0) for sym, p in self.positions.items())

    def equity(self, prices):
        return self.cash + self.market_value(prices)

    def pnl(self, prices):
        eq = self.equity(prices)
        return eq - STARTING_CASH, (eq - STARTING_CASH) / STARTING_CASH * 100

    # -- trading -------------------------------------------------------
    def buy(self, symbol, qty, price):
        if qty <= 0:
            return False, "Quantity must be greater than 0."
        cost = qty * price
        if cost > self.cash:
            return False, f"Not enough cash: need {cost:,.2f}, have {self.cash:,.2f}."
        pos = self.positions.get(symbol, {"qty": 0, "avg_cost": 0.0})
        new_qty = pos["qty"] + qty
        new_avg = (pos["avg_cost"] * pos["qty"] + cost) / new_qty
        self.positions[symbol] = {"qty": new_qty, "avg_cost": new_avg}
        self.cash -= cost
        self._log_trade(symbol, "BUY", qty, price, cost)
        return True, f"Bought {qty} {symbol} @ {price:,.2f} (total {cost:,.2f})"

    def sell(self, symbol, qty, price):
        if qty <= 0:
            return False, "Quantity must be greater than 0."
        pos = self.positions.get(symbol)
        held = pos["qty"] if pos else 0
        if held < qty:
            return False, f"You only hold {held} shares of {symbol}."
        proceeds = qty * price
        remaining = held - qty
        if remaining == 0:
            del self.positions[symbol]
        else:
            self.positions[symbol] = {"qty": remaining, "avg_cost": pos["avg_cost"]}
        self.cash += proceeds
        self._log_trade(symbol, "SELL", qty, price, proceeds)
        return True, f"Sold {qty} {symbol} @ {price:,.2f} (total {proceeds:,.2f})"

    def _log_trade(self, symbol, side, qty, price, total):
        entry = {
            "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "symbol": symbol,
            "side": side,
            "qty": qty,
            "price": price,
            "total": total,
        }
        self.log.insert(0, entry)
        self.log = self.log[:200]

    def record_snapshot(self, prices):
        eq = self.equity(prices)
        self.history.append({"t": datetime.now().strftime("%H:%M:%S"), "equity": round(eq, 2)})
        self.history = self.history[-300:]

    # -- persistence ---------------------------------------------------
    def to_dict(self):
        return {
            "cash": self.cash,
            "positions": self.positions,
            "log": self.log,
            "history": self.history,
        }

    @classmethod
    def from_dict(cls, d):
        if not d:
            return cls()
        return cls(
            cash=d.get("cash", STARTING_CASH),
            positions=d.get("positions", {}),
            log=d.get("log", []),
            history=d.get("history", []),
        )
