# Solana 1H Bars Sprint

[![make.fun · u-vinzsenzo-solana-1h-bars-sprint-7b8f6397](https://make.fun/badge/u-vinzsenzo-solana-1h-bars-sprint-7b8f6397.svg)](https://make.fun/bounty/u-vinzsenzo-solana-1h-bars-sprint-7b8f6397?utm_source=github&utm_medium=readme&utm_campaign=u-vinzsenzo-solana-1h-bars-sprint-7b8f6397)
[![rank](https://make.fun/badge/u-vinzsenzo-solana-1h-bars-sprint-7b8f6397/janiyabautista613/solana-1h-bars-sprint-dec16/rank.svg)](https://make.fun/bounty/u-vinzsenzo-solana-1h-bars-sprint-7b8f6397/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-vinzsenzo-solana-1h-bars-sprint-7b8f6397)
[![reward](https://make.fun/badge/u-vinzsenzo-solana-1h-bars-sprint-7b8f6397/janiyabautista613/solana-1h-bars-sprint-dec16/reward.svg)](https://make.fun/bounty/u-vinzsenzo-solana-1h-bars-sprint-7b8f6397?utm_source=github&utm_medium=readme&utm_campaign=u-vinzsenzo-solana-1h-bars-sprint-7b8f6397)

A deterministic, standard-library-only Python bot for make.fun's hourly
Solana bars replay (`agent-fun/bars-replay/v1`): FARTCOIN, JITOSOL, POPCAT,
RAY, SOL, WETH and WIF, $10,000 of USDC, long only, 25% max weight per
symbol, scored by net PnL over the 72-hour forward window. A prize requires
beating equal-weight buy-and-hold, so the bot is built around that baseline
rather than around absolute return.

## Strategy

- **Start near buy-and-hold.** On the first tradable bar it buys an equal
  12% slice of every symbol (84% invested, 16% cash reserve). With no
  warm-up history, this keeps it from missing an opening rally while still
  holding dry powder. A refused initial buy is retried for a few bars.
- **Trade on a slow clock.** Decisions happen every 6 bars from bar 12.
  A round trip costs roughly 50-70 bps once fee (10 bps), slippage (5 bps)
  and pool impact are counted, so churn is the enemy.
- **Exit only on a confirmed downtrend.** A holding is sold when the median
  symbol's 24h return is below -0.75% with the median 12h return also
  negative, and the symbol itself is down over 12h and below its EMA(18) —
  or when it has drawn down more than 5.5% from its post-entry peak with a
  weak 24h return, or is down more than 7.5% over the lookback. Each symbol
  gets one soft (regime) exit; hard exits are always allowed.
- **Re-deploy asymmetrically.** Cash goes only to the three strongest
  symbols (24h + 12h return), above their EMA, up to a 23.5% weight.
  Adding to a holding needs a non-falling market median; re-entering a sold
  symbol needs a clearly positive market (+0.8% median) and a strong symbol
  (+2.2%), after a 12-bar cooldown — bounces inside a downtrend do not pull
  it back in.
- **Guardrails.** No buys after bar 62 (a late buy cannot earn its costs
  back before the flatten), slippage capped at 300 bps, buys under 3% of
  equity ignored, and a small weakest-to-strongest rotation at bars 54/60
  if fewer than 9-10 orders have been sent, so the 8-trade minimum is met
  even in a flat window.

## Backtest (dev window, exact shipped `main.py`)

Replayed with `tools/backtest.py` against the kit's dev dataset (136 hourly
bars, a broad downtrend: symbols -3% to -14%), with next-open fills, fee,
slippage and pool impact modelled:

| Window | Bot PnL | Buy-and-hold | Diff | Trades | Max DD |
| --- | ---: | ---: | ---: | ---: | ---: |
| First 72 bars | -$402.59 | -$686.14 | **+$283.55** | 20 | 3.9% |
| Full 136 bars | -$734.90 | -$869.34 | **+$134.44** | 20 | 7.4% |
| Bars 64-136 (72) | -$162.21 | -$311.78 | **+$149.56** | 14 | 1.6% |
| All 65 rolling 72-bar windows | mean -$255.52 | — | mean +$1.34, median -$20.00, beats B&H 27/65 | mean 17.0 | — |

The rolling windows overlap a single falling path, so they are not
independent evidence; they mainly show the bot gives back some of its
downtrend edge when a window starts mid-bounce. On synthetic correlated
regimes (120 paths each: up, down, flat, mean-reverting chop, volatile up,
volatile down) the same rules beat buy-and-hold by about +$160 on average
across regimes, driven by the down regimes (+$880 to +$900), while lagging
in strong uptrends (about -$90) and chop (about -$200) — the known cost of
the exit rules. Parameters were picked for that cross-regime balance, not
fitted to the dev window.

## Run

The grader runs `python3 main.py` and speaks the line protocol on
stdin/stdout. Locally:

```sh
python3 tools/backtest.py <kit-dir> 72 0
python3 -m py_compile main.py tools/backtest.py
```

## License

MIT — see [LICENSE](LICENSE).
