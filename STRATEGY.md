# STRATEGY.md — BTC Ledger bot

## How the bot decides

One JSON candle per line on stdin (`{"asset","t","open","high","low","close","volume"}`,
prices in pBTC per whole unit). The bot answers each line with exactly one JSON
line: `{"action":"hold"}`, `{"action":"buy","pct":N}` or `{"action":"sell","pct":N}`.

The bot keeps its own exact ledger (same integer arithmetic and 0.3% fee as the
replay): BTC balance, per-asset positions, pending orders, and total holdings E.
An order decided on a line fills at the next candle's open, so when the next line
for that asset arrives exactly one step later, the order has filled at this
candle's open; a later line means it was rejected and nothing changed.

Per asset, independently:

- **Trend:** the 64-candle (16-hour) simple moving average of closes.
- **Enter:** buy **33% of total holdings** when the close breaks **2% above** the
  16h average. The wide 2% band is the whole point: 15-minute candles move
  ~0.3–0.46% (1 sd) while a round trip costs 0.6% in fees, so trading every
  candle (the momentum baseline: 440 trades, ~23% of capital in fees, score
  0.62) is hopeless. The band keeps the bot out of flat chop and only commits
  on a genuine regime break. One position per asset; no pyramiding.
- **Exit:** sell **100%** when the close falls **1.5% below** the 16h average.
  The exit is deliberately slower than the entry: in a real rally the price
  rides well above its 16h average, so the exit only fires on a genuine
  breakdown, while the 1.5% cushion absorbs chop. Score = final BTC ×
  (1 − worst drawdown), so a late exit from a reversal costs twice.
- **Endgame:** no new entries in the last 12 steps (3h). A buy that late pays a
  0.6% round trip for almost no time to earn it; the final forced sale charges
  the same 0.3% as a voluntary one.
- **Eligibility probe:** an entry with no filled trade ranks below every traded
  entry and takes no prize, whatever its score. If nothing has filled by step
  192 (two thirds of the window), the bot buys **20%** of the asset whose close
  is furthest above its 16h average — a single stake only: while a probe buy
  is outstanding, or one has filled, no second probe is decided (the three
  lines of one step all see zero fills before the first probe fills, so
  without this guard the probe would buy all three assets at once). If the
  probe's fill is rejected (no candle), probing may resume. In every tested
  scenario the normal rule trades on its own and the probe never fires; in a
  dead-flat window it guarantees the entry counts, at a bounded cost (a 20%
  stake exited on the normal 1.5% breakdown rule).

## Why this shape

The practice window (2026-12-01..04) was flat for two days, then +9% in the
last 18 hours; short-term returns are slightly negatively autocorrelated
(mean-reverting at 15 minutes). A slow 16h filter with a wide entry band is
the honest fit: it cannot predict the burst, but it is invested when the burst
is confirmed and flat when the regime turns. Nothing is fitted to the final
window (recorded after entries close); parameters were chosen for robustness
across the practice window, its halves, and log-mirrored (rally → sell-off)
and volatility-damped copies of it.

## Practice-window results (kit's `grade-local`, process driver)

| strategy | score (BTC) | final (BTC) | worst drawdown | trades |
|---|---|---|---|---|
| hold baseline | 1.0000 | 1.0000 | 0.00% | 0 (ineligible) |
| momentum baseline | 0.6209 | 0.7880 | 21.20% | 440 |
| this bot | **1.0317** | 1.0525 | 1.98% | 5 |

Robustness (same bot, no retuning): mirrored sell-off window 0.9472
(4 trades), first half 0.9861, second half 1.0412, volatility-damped flat
window 1.0109 — it trades in every scenario, so it stays prize-eligible.

## Determinism

No randomness, no network, no wall-clock or environment input. Two runs on
the same candles give identical decisions (verified: the grader runs the bot
twice and the action logs match byte for byte).
