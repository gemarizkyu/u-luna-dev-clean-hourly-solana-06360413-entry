#!/usr/bin/env python3
"""Clean hourly Solana paper bot for the make.fun bars-replay protocol.

Strategy: regime-scaled relative-strength rotation across the hourly
SOL/USDC universe. Each bar the bot scores every symbol on longer and
shorter momentum, an EMA trend spread, and a volatility penalty, then
holds the three strongest names. Position size scales with the median
market momentum, so exposure shrinks in a broad downtrend instead of
riding it fully invested, while still trading enough to clear the
minimum-trade guardrail. Exits come from a hard stop, a trailing stop
once a position has run, a maximum holding period, and rotation out
of names that fall from the top of the ranking. Paper money only:
orders are replies to the harness, never real transactions.
"""

import json
import math
import sys

TOP_K = 3
REBALANCE_EVERY = 12
MIN_HISTORY = 6
STOP_LOSS = 0.06
TRAIL_ARM = 0.04
TRAIL_DROP = 0.045
MAX_HOLD_BARS = 36
COOLDOWN_BARS = 6
MAX_SLIPPAGE_BPS = 100


def ema_series(values, span):
    """Exponential moving average of the whole series, last value only."""
    if not values:
        return 0.0
    k = 2.0 / (span + 1.0)
    acc = values[0]
    for value in values[1:]:
        acc = value * k + acc * (1.0 - k)
    return acc


def momentum(closes, lookback):
    """Simple return over the lookback, shortened when history is short."""
    span = min(lookback, len(closes) - 1)
    if span <= 0 or closes[-1 - span] <= 0:
        return 0.0
    return closes[-1] / closes[-1 - span] - 1.0


def hourly_volatility(closes, lookback=24):
    """Root-mean-square hourly log return over the recent window."""
    span = min(lookback, len(closes) - 1)
    if span <= 1:
        return 0.0
    total = 0.0
    for idx in range(len(closes) - span, len(closes)):
        if closes[idx] > 0 and closes[idx - 1] > 0:
            step = math.log(closes[idx] / closes[idx - 1])
            total += step * step
    return math.sqrt(total / span)


def median(values):
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[mid]
    return 0.5 * (ordered[mid - 1] + ordered[mid])


class PaperBot:
    def __init__(self):
        self.symbols = []
        self.price_scale = {}
        self.qty_scale = {}
        self.quote_scale = 6
        self.warmup_bars = 0
        self.closes = {}
        self.bar_count = 0
        self.entry_bar = {}
        self.entry_price = {}
        self.peak_price = {}
        self.cooldown_until = {}
        self.orders_sent = 0
        self.counter = 0

    def on_hello(self, msg):
        self.quote_scale = int(msg["capital"]["quote_scale"])
        self.warmup_bars = int(msg.get("warmup_bars") or 0)
        for info in msg["symbols"]:
            name = info["symbol"]
            self.symbols.append(name)
            self.price_scale[name] = int(info["price_scale"])
            self.qty_scale[name] = int(info["qty_scale"])
            self.closes[name] = []

    def price(self, symbol, raw):
        return int(raw) / (10 ** self.price_scale.get(symbol, 0))

    def record_batch(self, msg):
        for bar in msg.get("bars", []):
            name = bar["symbol"]
            if name not in self.closes:
                self.closes[name] = []
                self.symbols.append(name)
            self.closes[name].append(self.price(name, bar["c"]))
        for fill in msg.get("fills", []):
            if fill.get("status") != "filled":
                continue
            name = fill["symbol"]
            if fill["side"] == "buy":
                self.entry_bar[name] = self.bar_count
                self.entry_price[name] = self.price(name, fill["price"])
                self.peak_price[name] = self.entry_price[name]
            else:
                self.entry_bar.pop(name, None)
                self.entry_price.pop(name, None)
                self.peak_price.pop(name, None)
                self.cooldown_until[name] = self.bar_count + COOLDOWN_BARS
        for name in list(self.peak_price):
            if self.closes.get(name):
                self.peak_price[name] = max(
                    self.peak_price[name], self.closes[name][-1]
                )
        self.bar_count += 1

    def score(self, symbol):
        closes = self.closes[symbol]
        long_mom = momentum(closes, 24)
        short_mom = momentum(closes, 6)
        fast = ema_series(closes, 8)
        slow = ema_series(closes, 32)
        trend = fast / slow - 1.0 if slow > 0 else 0.0
        vol = hourly_volatility(closes)
        return long_mom + 0.6 * short_mom + 1.5 * trend - 0.8 * vol * math.sqrt(24)

    def regime_alloc(self):
        med = median([momentum(self.closes[s], 24) for s in self.symbols])
        if med > 0.005:
            return 0.24
        if med > -0.01:
            return 0.16
        return 0.08

    def next_id(self, symbol):
        self.counter += 1
        return "rot-%s-%d" % (symbol.lower(), self.counter)

    def decide(self, msg):
        orders = []
        account = msg.get("account", {})
        positions = {p["symbol"]: p for p in account.get("positions", [])}
        history = min((len(self.closes[s]) for s in self.symbols), default=0)
        if history < MIN_HISTORY or self.bar_count <= self.warmup_bars:
            return orders
        ranked = sorted(self.symbols, key=self.score, reverse=True)
        rank_of = {name: idx for idx, name in enumerate(ranked)}
        rebalance = (self.bar_count - self.warmup_bars) % REBALANCE_EVERY == 0
        selling = set()
        for name in list(positions):
            closes = self.closes[name]
            held = self.bar_count - self.entry_bar.get(name, self.bar_count)
            entry = self.entry_price.get(name, 0.0)
            peak = self.peak_price.get(name, 0.0)
            reason = False
            if entry > 0 and closes[-1] / entry - 1.0 <= -STOP_LOSS:
                reason = True
            if entry > 0 and peak / entry - 1.0 >= TRAIL_ARM:
                if peak > 0 and closes[-1] / peak - 1.0 <= -TRAIL_DROP:
                    reason = True
            if held >= MAX_HOLD_BARS:
                reason = True
            if rebalance and rank_of[name] >= TOP_K + 1 and held >= REBALANCE_EVERY:
                reason = True
            if held >= 12 and closes[-1] < ema_series(closes, 32) * 0.97:
                reason = True
            if reason:
                selling.add(name)
        # Late-window guardrail: make sure enough trades happen even if
        # the same three names led the whole window.
        if self.bar_count >= 54 and self.orders_sent < 6 and positions:
            weakest = max(positions, key=lambda s: rank_of[s])
            selling.add(weakest)
        for name in ranked:
            if name in selling:
                orders.append(
                    {
                        "side": "sell",
                        "client_id": self.next_id(name),
                        "symbol": name,
                        "qty": str(positions[name]["qty"]),
                        "max_slippage_bps": MAX_SLIPPAGE_BPS,
                    }
                )
        if rebalance or not positions:
            equity = int(account.get("equity_quote_units", "0"))
            cash = int(account.get("cash_quote_units", "0"))
            alloc = self.regime_alloc()
            held_after = [s for s in positions if s not in selling]
            slots = TOP_K - len(held_after)
            for name in ranked:
                if slots <= 0:
                    break
                if name in positions or name in selling:
                    continue
                if self.bar_count < self.cooldown_until.get(name, 0):
                    continue
                notional = int(equity * alloc)
                notional = min(notional, int(cash * 0.95))
                if notional < 2 * (10 ** self.quote_scale):
                    continue
                orders.append(
                    {
                        "side": "buy",
                        "client_id": self.next_id(name),
                        "symbol": name,
                        "notional_quote_units": str(notional),
                        "max_slippage_bps": MAX_SLIPPAGE_BPS,
                    }
                )
                cash -= notional
                slots -= 1
        self.orders_sent += len(orders)
        return orders[:16]


def main():
    bot = PaperBot()
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        kind = msg.get("type")
        if kind == "hello":
            bot.on_hello(msg)
        elif kind == "batch":
            bot.record_batch(msg)
            reply = {"type": "reply", "seq": msg["seq"], "orders": bot.decide(msg)}
            out.write(json.dumps(reply, separators=(",", ":")) + "\n")
            out.flush()
        elif kind == "done":
            break


if __name__ == "__main__":
    main()
