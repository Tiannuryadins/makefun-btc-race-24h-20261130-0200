# BUILD-TRANSCRIPT.md — btc-race-24h-20261130-0200

Build session for the make.fun bounty "Race a BTC trading bot live for 24 hours"
(slug `btc-race-24h-20261130-0200`, $100 total, 1st $20, 50 places paid).
Built 30 Nov 2026, ~07:15–08:00 WIB, by the Muse agent under the user's standing
auto-submit mandate (free bounties only). Competition page verified live via
browser 30 Nov 07:13 WIB: $100 pool, status Open, ends Tue 1 Dec 2026 04:48 WIB
(Mon 30 Nov 21:48 UTC). No secrets, keys, seeds, or credentials were used or
recorded anywhere in this build. No money spent.

## 1. Kit (competition's own, never a sibling's)

- Downloaded `https://make.fun/c/btc-race-24h-20261130-0200/kit` → 18.3 MB tarball,
  `~/workspace/make-fun/kits/btc-race-24h-20261130-0200/` (bundle sha256
  `b637d819bd0a75c31edb854e1f8e413a7749849d8bff81e38912d25551b8e9ca`).
- Kit: `agent-fun/bars-replay/v1`, 1,440 one-minute bars of cbBTC/USDC (Orca
  Whirlpool), dev window 28 Nov 21:48 UTC → 29 Nov 21:48 UTC; fee 4 bps,
  slippage 2 bps, price impact vs open depth.

## 2. Dev-window analysis

- 1,440 bars: $59,200.13 → $59,291.05 (+0.15%), choppy with slow multi-hour
  drifts: −2% drawdown over ~3h (h09–h12, low $58,282), +2.8% grind over ~8h
  (h12–h20, high $60,859), then −2.2% fade into the close. 1-min return sd 6.8 bps.
- Baselines graded locally (`grade-local --driver process`):
  buy-and-hold −$2.77, momentum −$3.26, ema-cross −$86.30 (58 trades),
  rsi-bollinger −$48.08, adx-momentum −$22.29, hold-cash $0.00.
  Every baseline loses; the trend baseline is negative here, so the bar is the
  dev gate itself (net PnL > $0) plus robustness on a second regime.

## 3. Strategy search (analysis/ — Python simulator replicating the engine's integer fill math)

- Simulator validated against the grader TWICE: it reproduces this race's final
  grade exactly (+$21.797777, DD 2.1886%, fees $0.8089) and the previous race's
  winning grade (+$36.74 for trend1 TP 3.5% on the old window).
- **Correction found mid-build (worth recording):** the first sim version assumed
  a 60-bar warm-up and first signals at bar 120. The grader's first grade
  (+$11.65 for TP 2.5%, buy at seq 60) proved the harness has `warmup_bars = 0`
  (confirmed in the action-log hello) — scored bars count from bar 0, first
  signal at bar 60. The sim was fixed and then reproduced the grader exactly.
  All numbers below use the corrected sim.
- Families swept on BOTH windows (this choppy one + the previous race's trending
  +3.64% window): plain trend single-ride, dip-buy mean reversion, trend
  multi-ride, Bollinger band, slow-EMA cross, drawdown+bounce, recovery cross,
  two-ride, ratchet trail. Only the ratchet family is positive on both windows
  with margin; dip/band/multi-ride all lose on at least one window.
- Chosen: EMA(8)/EMA(60) cross entry after the first hour, full cash, one round
  trip, take-profit +2.0% over the entry fill, ratchet trailing stop (2.5% below
  peak while peak gain < +2%, tightening to 1.0% once peak gain ≥ +2%),
  fallback buy at bar 1000 if no cross ever fires.
- Why +2.0%: the winning ride peaks at +2.6% over the entry; a +2.5% target
  misses the peak by a hair (graded +$11.65) while +2.0% fires with margin.
  Sensitivity plateau is flat: TP 2.0–2.1%, arm ≥ 2% all give the same two
  numbers (NEW +$21.80, OLD +$20.98).
- Corrected block bootstrap (200 windows, 1h blocks of log returns, continuous
  rebuilt paths): ratchet TP 2.0% — NEW regime median −$4.55, P(>0) = 0.39,
  p90 +$19.72; OLD regime median +$18.96, P(>0) = 0.97. It dominates every
  alternative on the choppy regime (plain trend1: median −$8.45, P(>0) = 0.19;
  buy-and-hold: P(>0) = 0.00) and is near-always positive on the trending
  regime. Honest limit: on choppy-regime resamples it is a below-even bet —
  shuffled choppy returns often lack a clean swing — but it is the best
  available candidate on both regimes, and the real dev window is a p90-level
  outcome for it. (An earlier level-shuffle bootstrap in robust.py was invalid
  — it created artificial ~1% jumps at block boundaries — and is marked so in
  that file; use bootstrap.py only.)

## 4. Implementation and local grading

- `main.ts` written from scratch with the file-write tool (TypeScript, erasable
  syntax, Node 22 type stripping), using the kit SDK shim copied byte-identical
  to `vendor/makefun-bars.ts` (sha256 `9677370b0ab7e759c486a929afc95a11fb0fb32c7ec37053d3ebabd426aec5c8`,
  matches kit.json).
- Final grade (`makefun grade-local --kit <kit> --bot . --driver process`,
  run twice):
  **net PnL +$21.797777, max drawdown 2.19%, 2 trades, win rate 100%,
  net PnL at 2x fees +$20.98, constraints compliant (min 1 trade, DD ≤ 25%)**.
- Action log: buy seq 60 (fill bar 61 open $59,321.81), sell seq 1240
  (take-profit +2.0% at the h20 peak).
- Determinism: two independent grade runs produced the identical action log
  (`action_log_sha256 f7691268b20f5e6aaa70bcadf629a4ba157901b9b825217e2d6473c093e406a4`).
- No clock, no environment, no randomness, no network, no file access in
  `main.ts` (grep-verified); only the standard library via the kit's vendor shim.

## 5. Repo contents (NOT pushed — parent publishes + submits after independent re-check)

- `main.ts`, `vendor/makefun-bars.ts`, `LICENSE` (MIT), `README.md` (3 live
  make.fun badges + bounty link), `BUILD-TRANSCRIPT.md` (this file),
  `analysis/` (simulator + sweeps + corrected bootstrap).
- Local git repo initialized with two commits; no remote, no push by this session.

## 6. Pre-submit check

- `makefun check`, `makefun bundle`, `makefun submit` NOT run in this session —
  the kit/submit step needs one user approval tap and is handled separately.
- Expected-only failure at check time: `transcripts_present` (the parent bundles
  the transcripts at submit time).
