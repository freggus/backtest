"""Price sources for the paper trading program.

Two implementations, sharing the same interface:
  - RandomWalkMarket: fictional tickers, prices move by a random walk.
  - YFinanceMarket: real tickers, prices pulled from Yahoo Finance via yfinance.
"""

import random


class Market:
    """Common interface for a price source."""

    name = "base"

    def symbols(self):
        raise NotImplementedError

    def get_prices(self):
        """Return {symbol: price} for whatever has been fetched/generated so far."""
        raise NotImplementedError

    def tick(self):
        """Advance prices by one step and return the new {symbol: price} map."""
        raise NotImplementedError


class RandomWalkMarket(Market):
    name = "simulated"

    # symbol, company name, starting price, per-tick volatility
    DEFAULT_TICKERS = [
        ("NOVA", "Nova Dynamics", 128.40, 0.010),
        ("HELX", "Helix Biotics", 64.10, 0.022),
        ("QZEN", "Quartz Energy", 41.75, 0.016),
        ("APXI", "Apex Industrials", 89.30, 0.009),
        ("FUSN", "Fusion Materials", 22.60, 0.019),
        ("ORBT", "Orbit Logistics", 156.90, 0.008),
        ("LUME", "Lumen Semiconductor", 310.25, 0.024),
        ("TIDE", "Tidewater Capital", 73.15, 0.007),
    ]

    def __init__(self, prices=None):
        self._names = {sym: name for sym, name, _, _ in self.DEFAULT_TICKERS}
        self._vol = {sym: vol for sym, _, _, vol in self.DEFAULT_TICKERS}
        self._prices = dict(prices) if prices else {
            sym: base for sym, _, base, _ in self.DEFAULT_TICKERS
        }

    def symbols(self):
        return list(self._prices.keys())

    def name_of(self, symbol):
        return self._names.get(symbol, symbol)

    def get_prices(self):
        return dict(self._prices)

    def tick(self):
        for sym, vol in self._vol.items():
            old = self._prices.get(sym, 100.0)
            change = (random.random() - 0.5) * 2 * vol
            new = max(0.5, old * (1 + change))
            self._prices[sym] = round(new, 2)
        return dict(self._prices)

    def state(self):
        """Extra state to persist alongside the portfolio (current prices)."""
        return {"prices": self._prices}


class YFinanceMarket(Market):
    name = "real"

    def __init__(self, symbols=None):
        try:
            import yfinance  # noqa: F401
        except ImportError as e:
            raise RuntimeError(
                "Real market data needs the 'yfinance' package.\n"
                "Install it with:  pip install yfinance"
            ) from e
        self._symbols = [s.upper() for s in (symbols or [])]
        self._last_prices = {}

    def symbols(self):
        return list(self._symbols)

    def add_symbol(self, symbol):
        symbol = symbol.upper()
        if symbol not in self._symbols:
            self._symbols.append(symbol)

    def remove_symbol(self, symbol):
        symbol = symbol.upper()
        if symbol in self._symbols:
            self._symbols.remove(symbol)
        self._last_prices.pop(symbol, None)

    def get_prices(self):
        return dict(self._last_prices)

    def tick(self):
        import yfinance as yf

        for sym in self._symbols:
            price = None
            try:
                t = yf.Ticker(sym)
                try:
                    price = t.fast_info["last_price"]
                except Exception:
                    hist = t.history(period="1d")
                    if not hist.empty:
                        price = float(hist["Close"].iloc[-1])
            except Exception as e:
                print(f"  [warn] couldn't fetch {sym}: {e}")
                continue
            if price is not None:
                self._last_prices[sym] = round(float(price), 2)
            else:
                print(f"  [warn] no price returned for {sym}")
        return dict(self._last_prices)

    def state(self):
        return {"symbols": self._symbols, "prices": self._last_prices}
