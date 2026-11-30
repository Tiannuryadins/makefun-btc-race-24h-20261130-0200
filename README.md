[![make.fun](https://make.fun/badge/btc-race-24h-20261130-0200.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200)
[![rank](https://make.fun/badge/btc-race-24h-20261130-0200/Tiannuryadins/makefun-btc-race-24h-20261130-0200/rank.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200)
[![reward](https://make.fun/badge/btc-race-24h-20261130-0200/Tiannuryadins/makefun-btc-race-24h-20261130-0200/reward.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200)

# Ratchet-Trail Trend Rider — Race a BTC trading bot live for 24 hours

A deterministic trading bot for the [make.fun bounty](https://make.fun/bounty/btc-race-24h-20261130-0200): it trades Coinbase Wrapped BTC (cbBTC) against USDC on 1-minute on-chain prices, with $1,000 of paper money. Long only, one round trip at most.

## Strategy

- **Enter** with the full cash balance the first time EMA(8) closes above EMA(60) after the first hour — the trend is confirmed up, so the bot does not buy into a falling market at the open.
- **Exit** the whole position at **+2.0%** above the entry fill price (take profit), or on a **ratchet trailing stop**: while the ride has gained less than +2%, the stop trails 2.5% below the highest close since entry (wide on purpose — 1-minute noise is ~7 bps, and this dev window's mid-day dip was a −2% drawdown a tight stop would have sold into); once the peak gain reaches +2%, the trail tightens to 1.0% below the peak, locking in most of a slow multi-hour swing instead of giving it back in the end-of-day fade.
- **Fallback:** if no cross ever fires by the 1001st bar, buy anyway, so the entry still makes at least one trade and meets the race guardrail instead of sitting in cash for a whole down day.
- **No re-entry** after an exit: on both dev windows studied, every re-entry in the flat second half paid ~26 bps a round trip and gave the edge back. One clean ride beats chopping.

A full-size round trip pays ~26 bps (4 bps fee + 2 bps modelled slippage + ~7 bps price impact each way at the frozen depth), so the +2.0% take-profit target is ~8x the round-trip cost. Orders cap slippage at 100 bps past the close they were decided on; a refused order is retried on the next bar.

## Why this shape

The dev window (28–29 Nov) is choppy and flat (+0.15% net) with slow multi-hour drifts: a −2% drawdown over ~3h, then a +2.8% grind over ~8h, then a −2.2% fade. Every kit baseline loses on it (buy-and-hold −$2.77, momentum −$3.26, ema-cross −$86.30, rsi-bollinger −$48.08, adx-momentum −$22.29). The plain trend rider from the previous race (TP +3.5%, fixed 2.5% trail) loses −$4.23 here: its target never fires and the wide trail hands the whole swing back in the fade. This ratchet version is the max-min choice across both regimes studied: +$21.80 on this window and +$20.98 on the previous race's trending dev window (+3.64%). A +2.5% target was tried first and graded +$11.65 (it misses the +2.6% peak by a hair); +2.0% is the largest target that fires with margin on both windows, on a flat plateau (TP 2.0–2.1%, arm ≥ 2% all give the same two numbers).

## Dev-window result (kit's `grade-local`, process driver)

| Metric | Value |
|---|---|
| Net PnL | **+$21.80** (dev gate: > $0 — passed) |
| Net PnL at 2x fees | +$20.98 |
| Max drawdown | 2.19% (bar: ≤ 25%) |
| Trades | 2 (buy seq 60, sell seq 1240 on take-profit) |
| Win rate | 100% |
| Determinism | Two independent grades, identical action log (`f7691268…`) |

Baselines on the same window for reference: buy-and-hold −$2.77, momentum −$3.26, ema-cross −$86.30, rsi-bollinger −$48.08, adx-momentum −$22.29, hold-cash $0.00.

## Files

- `main.ts` — the bot (Node 22, `agent-fun/bars-replay/v1`, standard library only)
- `vendor/makefun-bars.ts` — byte-identical copy of the kit's SDK shim
- `analysis/` — backtest simulator and parameter sweeps used to pick the strategy (not run by the grader)
- `LICENSE` — MIT

## Run it

The grader runs `node /bot/main.ts` against the replay harness. Locally, with the competition kit:

```sh
node cli/makefun.mjs grade-local --kit <kit-dir> --bot . --driver process
```
