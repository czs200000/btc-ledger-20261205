# BTC Ledger bot: slow-trend breakout with a drawdown-aware exit and an
# eligibility probe. Python 3.13, standard library only, no network,
# fully deterministic (no randomness anywhere).
#
# Protocol (agent-fun/btc-ledger/v1): one JSON candle per line on stdin,
#   {"asset":"ETH"|"SOL"|"RAY","t":<close ms>,"open":"...","high":"...","low":"...","close":"...","volume":"0"}
# prices are decimal integer strings in pBTC (10^-12 BTC) per whole unit.
# Answer each line with exactly one JSON line before reading the next:
#   {"action":"hold"} | {"action":"buy","pct":N} | {"action":"sell","pct":N}
# with N a whole number 20..100 (percent of total holdings E).
#
# Market facts the strategy is built on (from the kit's practice window,
# 2026-12-01..04, 288 steps of 15 minutes):
#   - A 15-minute candle moves ~0.3-0.46% (1 sd), while a round trip costs
#     0.6% in fees and fills at the NEXT candle's open. Trading every
#     candle, as the momentum baseline does, pays ~23% of capital in fees
#     and scores 0.62. Frequent trading is hopeless here.
#   - Alt/BTC ratios drift in multi-day regimes: the practice window was
#     flat for two days, then +9% in the last 18 hours. Short-term returns
#     are slightly negatively autocorrelated (mean-reverting at 15m).
#   - Score = final BTC x (1 - worst drawdown), so a late exit from a
#     reversal costs twice: once in final BTC, once in the drawdown factor.
#
# Strategy (per asset, independent):
#   - Trend: 64-candle (16h) simple moving average of closes.
#   - Enter: buy 33% of total holdings when the close breaks 2% ABOVE the
#     16h average. The wide 2% band is the whole point: it keeps the bot
#     out of the flat chop (where the baseline whipsaws) and only commits
#     on a genuine regime break. One position per asset; no pyramiding.
#   - Exit: sell 100% when the close falls 1.5% BELOW the 16h average.
#     The exit is deliberately slower than the entry: in a real rally the
#     price rides well above its 16h average, so the exit only fires on a
#     genuine breakdown, while the 1.5% cushion absorbs chop.
#   - Endgame: no new entries in the last 12 steps (3h). A buy that late
#     pays a 0.6% round trip for almost no time to earn it, and the final
#     forced sale charges the same 0.3% as a voluntary one.
#   - Eligibility probe: an entry with no filled trade ranks below every
#     traded entry and takes no prize, whatever its score. If nothing has
#     filled by step 192 (two thirds of the window), buy 20% of the asset
#     whose close is furthest above its 16h average. In every tested
#     scenario the normal rule trades on its own and the probe never fires;
#     in a dead-flat window it guarantees the entry counts, at a bounded
#     cost (a 20% stake exited on the normal 1.5% breakdown rule).
#
# Bookkeeping: the bot replays the ledger's exact integer arithmetic
# internally (same floors, same 0.3% fee) so it always knows its BTC
# balance, positions, pending orders and total holdings E. A pending order
# fills at the next candle's open, so when a line arrives exactly one step
# after an order was decided, that order has filled at this candle's open;
# a later line means the order was rejected (no candle) and nothing changed.

import json
import sys

STEP_MS = 15 * 60 * 1000
PBTC = 10 ** 12
FEE_NUM = 9970
FEE_DEN = 10000
UNIVERSE = ("ETH", "SOL", "RAY")

SLOW = 64            # candles in the trend average (16 hours)
EPS_IN = 0.02        # enter when close > MA * (1 + EPS_IN)
EPS_OUT = 0.015      # exit when close < MA * (1 - EPS_OUT)
ENTRY_PCT = 33       # percent of total holdings per entry
LAST_ENTRY_STEP = 276  # no new entries in the last 12 steps
PROBE_STEP = 192     # eligibility probe from this step on
PROBE_PCT = 20

HOLD = {"action": "hold"}


def after_fee(x):
    return (x * FEE_NUM) // FEE_DEN


class LedgerBot:
    def __init__(self):
        self.hist = {a: [] for a in UNIVERSE}  # closes, int pBTC
        self.qty = {a: 0 for a in UNIVERSE}    # position, 10^-12 units
        self.btc = PBTC                        # BTC balance, pBTC
        self.latest = {}                       # asset -> latest close
        self.pending = {}                      # asset -> (side, amount, t, is_probe)
        self.fills = 0                         # filled orders of our own
        # Probe state: None (no probe outstanding), "outstanding" (a probe
        # buy is waiting to fill), "done" (a probe buy filled). A probe is
        # a single 20% stake: while one is outstanding no second probe is
        # decided, and once one has filled the probe never fires again. If
        # the probe's fill is rejected (no candle), probing may resume.
        self.probe_state = None

    def equity(self):
        e = self.btc
        for a, q in self.qty.items():
            if q > 0:
                e += (q * self.latest[a]) // PBTC
        return e

    @staticmethod
    def _ma(hist, n):
        if len(hist) < n:
            return None
        return sum(hist[-n:]) / n

    def _resolve_pending(self, asset, cd):
        """Apply the fill of the order decided on this asset's previous line:
        it filled at this candle's open iff this is the very next step."""
        p = self.pending.get(asset)
        if p is None:
            return
        side, amount, t, is_probe = p
        if cd["t"] == t + STEP_MS:
            if side == "buy":
                q = (after_fee(amount) * PBTC) // cd["o"]
                if q > 0:
                    self.btc -= amount
                    self.qty[asset] += q
                    self.fills += 1
                    if is_probe:
                        self.probe_state = "done"
            else:
                gross = (amount * cd["o"]) // PBTC
                self.btc += after_fee(gross)
                self.qty[asset] -= amount
                self.fills += 1
        elif is_probe:
            # Rejected (no candle at the next step): probing may resume.
            self.probe_state = None
        # else: rejected (no candle at the next step); nothing changed.
        del self.pending[asset]

    def decide(self, k, cd):
        asset = cd["asset"]
        self._resolve_pending(asset, cd)
        self.latest[asset] = cd["c"]
        self.hist[asset].append(cd["c"])
        close = cd["c"]
        slow_ma = self._ma(self.hist[asset], SLOW)
        if slow_ma is None:
            return HOLD
        up = close > slow_ma * (1 + EPS_IN)
        down = close < slow_ma * (1 - EPS_OUT)
        if self.qty[asset] > 0:
            if down and asset not in self.pending:
                self.pending[asset] = ("sell", self.qty[asset], cd["t"], False)
                return {"action": "sell", "pct": 100}
            return HOLD
        # Not holding this asset.
        if k >= LAST_ENTRY_STEP or asset in self.pending:
            return HOLD
        if up:
            return self._buy(asset, cd, ENTRY_PCT)
        # Eligibility probe: nothing has ever filled and we are two thirds
        # through the window; take a small stake in the relatively
        # strongest asset so the entry counts as traded. A single stake
        # only: while a probe buy is outstanding, or one has filled, no
        # second probe is decided (the three lines of one step all see
        # fills == 0 before the first probe fills, so without this guard
        # the probe would buy all three assets at once).
        if self.fills == 0 and k >= PROBE_STEP and self.probe_state is None:
            best, best_ratio = None, 0.0
            for a in UNIVERSE:
                h = self.hist[a]
                m = self._ma(h, SLOW)
                if m is None or self.qty[a] > 0 or a in self.pending:
                    continue
                r = h[-1] / m
                if r > best_ratio:
                    best, best_ratio = a, r
            if best == asset:
                bought = self._buy(asset, cd, PROBE_PCT, is_probe=True)
                if bought["action"] == "buy":
                    self.probe_state = "outstanding"
                return bought
        return HOLD

    def _buy(self, asset, cd, pct, is_probe=False):
        """Buy pct% of total holdings, if the BTC balance covers it.
        Returns the decision dict (a hold when it cannot buy)."""
        e = self.equity()
        want = (e * pct) // 100
        waiting = sum(a for s, a, _, _ in self.pending.values() if s == "buy")
        if want <= 0 or want > self.btc - waiting:
            return HOLD
        self.pending[asset] = ("buy", want, cd["t"], is_probe)
        return {"action": "buy", "pct": pct}


def parse_line(line):
    try:
        c = json.loads(line)
    except (ValueError, RecursionError):
        return None
    if not isinstance(c, dict):
        return None
    asset, t = c.get("asset"), c.get("t")
    open_, close = c.get("open"), c.get("close")
    if asset not in UNIVERSE or type(t) is not int:
        return None
    if not (isinstance(open_, str) and open_.isascii() and open_.isdigit()
            and isinstance(close, str) and close.isascii() and close.isdigit()):
        return None
    if len(open_) > 20 or len(close) > 20:
        return None
    return (asset, t, int(open_), int(close))


def main():
    bot = LedgerBot()
    out = sys.stdout
    # Steps are counted from the timestamps: steps advance every 15 minutes.
    t0 = None
    for raw in sys.stdin.buffer:
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        parsed = parse_line(line)
        if parsed is None:
            out.write('{"action":"hold"}\n')
            out.flush()
            continue
        asset, t, o, c = parsed
        if t0 is None:
            t0 = t
        k = (t - t0) // STEP_MS
        cd = {"asset": asset, "t": t, "o": o, "c": c}
        out.write(json.dumps(bot.decide(k, cd), separators=(",", ":")) + "\n")
        out.flush()


main()
