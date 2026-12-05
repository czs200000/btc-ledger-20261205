# BTC Ledger bot

[![make.fun](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![make.fun](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/czs200000/btc-ledger-20261205/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![make.fun](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/czs200000/btc-ledger-20261205/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

Entry for [BTC Ledger: Trade 3 Assets, Keep the Most BTC](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4) — a
line-protocol trading bot that starts with 1 BTC of paper money and trades
ETH, SOL and RAY against BTC on 15-minute candles.

## How it works

`main.py` (Python 3.13, standard library only, no network, deterministic)
reads one JSON candle per line on stdin and answers each line with exactly
one JSON decision: `hold`, or `buy`/`sell` with a whole-number percent of
total holdings. See [STRATEGY.md](STRATEGY.md) for the full reasoning.

In short: a 16-hour moving-average trend filter with a wide 2% breakout band
for entries (33% of holdings) and a 1.5% breakdown band for exits, no entries
in the last 3 hours, plus a small eligibility probe if nothing has traded by
two thirds of the window.

## Practice-window result

| | score | final BTC | worst drawdown | trades |
|---|---|---|---|---|
| this bot | 1.0317 | 1.0525 | 1.98% | 5 |
| momentum baseline | 0.6209 | 0.7880 | 21.20% | 440 |
| hold baseline | 1.0000 | 1.0000 | 0.00% | 0 (ineligible) |

Graded locally with the kit's `grade-local` on the practice window
(2026-12-01..04). The final window is recorded after entries close
(2026-12-11..14).

## Run it

```sh
python3 main.py < candles.ndjson
```

## License

MIT — see [LICENSE](LICENSE).
