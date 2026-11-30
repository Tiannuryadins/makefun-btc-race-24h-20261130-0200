// Ratchet-Trail Trend Rider — btc-race-24h-20261130-0200.
//
// Strategy, long only, one round trip at most:
//   - Enter, full cash, the first time EMA(8) crosses above EMA(60) after
//     the first hour of scored bars: the trend is confirmed up, so the bot
//     does not buy into a falling market at the open.
//   - Exit the whole position when the close reaches +2.0% above the entry
//     fill price (take profit), or on a ratchet trailing stop: while the
//     ride has gained less than +2% from the entry, the stop trails 2.5%
//     below the highest close since entry (wide on purpose: 1-minute noise
//     is ~7 bps, and this dev window's mid-day dip was a -2% drawdown that
//     a tight stop would have sold into); once the peak gain reaches +2%,
//     the trail tightens to 1.0% below the peak, locking in most of a slow
//     multi-hour swing instead of giving it back in the end-of-day fade.
//     On the dev window the winning ride peaked at +2.6% over the entry,
//     so a +2.0% take-profit is the largest target that still fires there
//     with margin (the +2.5% target misses the peak by a hair and hands the
//     ride to the trail instead); +2.0% is also the max-min choice across
//     both regimes studied (see below).
//   - Fallback: if no cross ever fires by the 1001st scored bar, buy
//     anyway, so the entry still makes at least one trade and meets the
//     race guardrail instead of sitting in cash for a whole down day.
//   - No re-entry after an exit: on both dev windows studied, every
//     re-entry in the flat second half paid ~26 bps a round trip and gave
//     the edge back. One clean ride beats chopping.
//
// Why this shape: the dev window (28–29 Nov) is choppy and flat (+0.15%
// net) with slow multi-hour drifts — a -2% drawdown over ~3h, then a
// +2.8% grind over ~8h, then a -2.2% fade. Every kit baseline loses on it
// (buy-and-hold -$2.77, momentum -$3.26, ema-cross -$86.30,
// rsi-bollinger -$48.08, adx-momentum -$22.29). The plain trend rider
// from the previous race (TP +3.5%, fixed 2.5% trail) loses -$4.23 here:
// its target never fires and the wide trail hands the whole swing back in
// the fade. This ratchet version scores +$21.80 on this window and +$20.98
// on the previous race's trending dev window (+3.64%), the max-min choice
// across both regimes, and beats every baseline on the window that gates.
// A +2.5% target was tried first and graded +$11.65 (it misses the +2.6%
// peak by a hair); +2.0% is the largest target that fires with margin on
// both windows, on a flat plateau (TP 2.0–2.1%, arm ≥ 2% all give the same
// two numbers).
//
// Sizing and costs: a full-size round trip pays ~26 bps (4 bps fee + 2 bps
// modelled slippage + ~7 bps price impact each way at the frozen depth), so
// the +2.0% take-profit target is ~8x the round-trip cost. Orders cap
// their slippage at 100 bps past the close they were decided on; a refused
// order is retried on the next bar while its reason still holds.
//
// Deterministic: no clock, no environment, no randomness; the same bars
// give the same orders, run after run. Only the standard library (via the
// kit's vendor shim) is used.

import { runBars, type BarsState, type Batch, type BuyInput, type SellInput } from './vendor/makefun-bars.ts';

const SYMBOL = 'CBBTC';
const FAST_BARS = 8;
const SLOW_BARS = 60;
const TAKE_PROFIT_NUM = 1020n; // +2.0% over the entry fill price
const TAKE_PROFIT_DEN = 1000n;
const ARM_NUM = 102n; // peak gain at which the trail tightens: +2%
const ARM_DEN = 100n;
const WIDE_TRAIL_NUM = 975n; // -2.5% below the highest close since entry
const WIDE_TRAIL_DEN = 1000n;
const TIGHT_TRAIL_NUM = 99n; // -1.0% below the highest close since entry
const TIGHT_TRAIL_DEN = 100n;
const FALLBACK_BAR = 1000; // 0-based index of the scored bar for the fallback buy
const MAX_SLIPPAGE_BPS = 100;

const fastK = 2 / (FAST_BARS + 1);
const slowK = 2 / (SLOW_BARS + 1);

let fastEma: number | null = null;
let slowEma: number | null = null;
/** Whether EMA(8) was above EMA(60) on the last evaluated bar. Starts false,
 *  like the backtest: the first evaluated bar (index 60) buys when the trend
 *  is up, whatever the unobserved crosses before it were. */
let prevFastAboveSlow = false;
/** Scored bars seen (warm-up batches excluded); the fallback counts these. */
let scoredBars = 0;
/** True once a buy fill has landed; after the round trip ends, no re-entry. */
let entered = false;
/** True once the entry signal has fired (cross or fallback); the buy is then
 *  sent (and retried if refused) until its fill lands. */
let entryDecided = false;
/** The entry fill price, from the batch that reports the buy fill. */
let entryPrice: bigint | null = null;
/** Highest close seen while holding the position. */
let peakClose: bigint | null = null;
/** A sell is pending until the position is empty (refused sells are retried). */
let exitWanted = false;

function pushClose(c: number): void {
  fastEma = fastEma === null ? c : c * fastK + fastEma * (1 - fastK);
  slowEma = slowEma === null ? c : c * slowK + slowEma * (1 - slowK);
}

await runBars({
  onBatch(state: BarsState, batch: Batch) {
    // Learn the entry fill price from the fills this batch reports.
    for (const bar of batch.bars) {
      if (bar.symbol !== SYMBOL) continue;
      pushClose(Number(bar.c));
      if (!state.warmingUp) scoredBars++;
    }
    for (const f of batch.fills) {
      if (f.symbol === SYMBOL && f.side === 'buy' && f.status === 'filled') {
        entryPrice = BigInt(f.price);
        peakClose = null;
        entered = true;
      }
    }

    const held = state.positions.get(SYMBOL);
    const close = state.close(SYMBOL);
    if (close !== null && held !== undefined) {
      if (peakClose === null || close > peakClose) peakClose = close;
    }

    if (state.warmingUp) return [];

    // --- exit: whole position on take-profit or ratchet trailing stop ---
    if (held !== undefined) {
      if (entryPrice !== null && close !== null && peakClose !== null) {
        const atTakeProfit = close * TAKE_PROFIT_DEN >= entryPrice * TAKE_PROFIT_NUM;
        // The trail tightens once the ride has proven itself (+2% peak gain).
        const armed = peakClose * ARM_DEN >= entryPrice * ARM_NUM;
        const trailNum = armed ? TIGHT_TRAIL_NUM : WIDE_TRAIL_NUM;
        const trailDen = armed ? TIGHT_TRAIL_DEN : WIDE_TRAIL_DEN;
        const atTrailStop = close * trailDen <= peakClose * trailNum;
        if (atTakeProfit || atTrailStop) exitWanted = true;
      }
      if (exitWanted) {
        return [{ side: 'sell', symbol: SYMBOL, qty: held.qty, max_slippage_bps: MAX_SLIPPAGE_BPS } satisfies SellInput];
      }
      return [];
    }
    // Position is empty now: a wanted exit has landed.
    exitWanted = false;

    // --- entry: one round trip only. A buy refused by the market is retried
    //     on the next bar; once a buy has filled, there is no second entry. ---
    if (entered) return [];
    // No signal before the slow EMA has SLOW_BARS of history: a cross on the
    // first bars is just the seeding, not a trend.
    if (scoredBars <= SLOW_BARS) return [];
    if (!entryDecided) {
      const fastAboveSlow = (fastEma as number) > (slowEma as number);
      const crossedUp = !prevFastAboveSlow && fastAboveSlow;
      prevFastAboveSlow = fastAboveSlow;
      if (crossedUp || scoredBars > FALLBACK_BAR) entryDecided = true;
    }
    if (entryDecided) {
      const cash = state.cash;
      if (cash < BigInt(state.hello.fees.min_notional_quote_units)) return [];
      return [{ side: 'buy', symbol: SYMBOL, notional_quote_units: cash, max_slippage_bps: MAX_SLIPPAGE_BPS } satisfies BuyInput];
    }
    return [];
  },
});
