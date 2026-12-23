"""Trading strategies.

Each strategy is stateless: given the full price history for one symbol
(oldest -> newest, current price last) and the quantity currently held,
it returns one of "BUY", "SELL", "HOLD". Position sizing and execution
are handled by the caller (backtest.py or main.py's `auto` command), not
by the strategy itself — this keeps strategies simple to write and test.
"""


class Strategy:
    name = "base"
    description = ""
    warmup = 0  # bars of earlier prices needed before the first signal

    def __init__(self, **params):
        self.params = params

    def generate_signal(self, price_history, position_qty):
        """price_history: list of floats, oldest to newest, current price last.
        position_qty: shares currently held of this symbol (0 if none).
        Returns "BUY", "SELL", or "HOLD"."""
        raise NotImplementedError


class BuyAndHold(Strategy):
    name = "buy_and_hold"
    description = "Buy once, then hold. The benchmark every other strategy should beat."

    def generate_signal(self, price_history, position_qty):
        return "BUY" if position_qty == 0 else "HOLD"


class SmaCrossover(Strategy):
    name = "sma_crossover"
    description = "Buy on a golden cross (fast SMA over slow SMA), sell on a death cross. params: fast=10, slow=30"

    def __init__(self, fast=10, slow=30, **params):
        super().__init__(fast=fast, slow=slow, **params)
        self.fast = int(fast)
        self.slow = int(slow)
        self.warmup = self.slow

    def generate_signal(self, price_history, position_qty):
        if len(price_history) <= self.slow:
            return "HOLD"

        def sma(seq, n):
            return sum(seq[-n:]) / n

        fast_now, slow_now = sma(price_history, self.fast), sma(price_history, self.slow)
        fast_prev, slow_prev = sma(price_history[:-1], self.fast), sma(price_history[:-1], self.slow)

        if fast_prev <= slow_prev and fast_now > slow_now and position_qty == 0:
            return "BUY"
        if fast_prev >= slow_prev and fast_now < slow_now and position_qty > 0:
            return "SELL"
        return "HOLD"


class Momentum(Strategy):
    name = "momentum"
    description = "Buy after a strong recent gain, sell after a strong recent loss. params: lookback=10, threshold=0.02"

    def __init__(self, lookback=10, threshold=0.02, **params):
        super().__init__(lookback=lookback, threshold=threshold, **params)
        self.lookback = int(lookback)
        self.threshold = float(threshold)
        self.warmup = self.lookback

    def generate_signal(self, price_history, position_qty):
        if len(price_history) <= self.lookback:
            return "HOLD"
        past = price_history[-self.lookback - 1]
        now = price_history[-1]
        change = (now - past) / past if past else 0.0
        if change > self.threshold and position_qty == 0:
            return "BUY"
        if change < -self.threshold and position_qty > 0:
            return "SELL"
        return "HOLD"


class MeanReversion(Strategy):
    name = "mean_reversion"
    description = "Buy when price drops well below its moving average, sell once it recovers above it. params: window=20, band=0.03"

    def __init__(self, window=20, band=0.03, **params):
        super().__init__(window=window, band=band, **params)
        self.window = int(window)
        self.band = float(band)
        self.warmup = self.window

    def generate_signal(self, price_history, position_qty):
        if len(price_history) <= self.window:
            return "HOLD"
        sma = sum(price_history[-self.window:]) / self.window
        price = price_history[-1]
        if price < sma * (1 - self.band) and position_qty == 0:
            return "BUY"
        if price > sma * (1 + self.band) and position_qty > 0:
            return "SELL"
        return "HOLD"


STRATEGIES = {cls.name: cls for cls in [BuyAndHold, SmaCrossover, Momentum, MeanReversion]}
