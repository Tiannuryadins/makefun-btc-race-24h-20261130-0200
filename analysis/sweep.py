"""Strategy sweep for btc-race-24h-20261130-0200.

Engine fill math replicates sim/bars/engine.ts (single-hop pool), validated in the
20261123 race: the simulator reproduced the grader's buy-and-hold PnL exactly.
Bars: o,c as ints at price_scale 5; qty_scale 8; quote_scale 6. Cash in micro-USDC.
Fill at next bar's open; buy: spend=notional*(10000-4)/10000;
price=open*(10000+2)*m/10000 with m = 1 + spend*1e6 / D, D = o_depth[0]*1e6.
qty = spend*10^(8+5)/(price*10^6).
Sell: price = open*(10000-2)/(10000*m) with m = 1 + v*1e6/D, v = value(qty, open);
gross=value(qty,price); proceeds = gross*(10000-4)/10000.
Final flatten at last close with the same math, no max_slippage.

Dev window this race (28 Nov 21:48 UTC -> 29 Nov 21:48 UTC, 1440 bars):
  +0.15% net, choppy: -1.68% dip (h8-12), +1.56% recovery (h12-16), +0.71%,
  then -0.97% into the close. 1-min return sd 6.8 bps.
Kit baselines graded locally on this window (all lose):
  buy-and-hold -$2.77, momentum -$3.26, ema-cross -$86.30 (58 trades),
  rsi-bollinger -$48.08, adx-momentum -$22.29, hold-cash $0.00.
So the trend baseline is negative here; the bar is hold-cash $0 plus the dev
gate (net PnL > $0). The race window is a fresh 24h, so a candidate must ALSO
be positive on the 20261123 dev window (trending +3.64%) and on block bootstrap.
"""
import gzip, json, math, random, statistics

NEW_KIT = "/home/hatch/workspace/make-fun/kits/btc-race-24h-20261130-0200/btc-race-24h-20261130-0200-kit"
OLD_KIT = "/home/hatch/workspace/make-fun/kits/btc-race-24h-20261123-0511/btc-race-24h-20261123-0511-kit"
FEE, SLIP = 4, 2
START_CASH = 1_000_000_000  # micro-USDC


def load_bars(kit):
    return [json.loads(l) for l in gzip.open(f"{kit}/dataset/bars/CBBTC.ndjson.gz", "rt")]


def value(qty, price):
    return (qty * price * 10**6) // 10**(8 + 5)


def buy_fill(notional, op, depth):
    spend = notional * (10000 - FEE) // 10000
    D = depth * 10**6
    price = (op * (10000 + SLIP) * (D + spend * 10**6)) // (10000 * D)
    qty = (spend * 10**(8 + 5)) // (price * 10**6)
    return qty, price, notional - spend


def sell_fill(qty, op, depth):
    D = depth * 10**6
    v = value(qty, op)
    price = (op * (10000 - SLIP) * D) // (10000 * (D + v * 10**6))
    if price < 1:
        price = 1
    gross = value(qty, price)
    proceeds = gross * (10000 - FEE) // 10000
    return proceeds, price, gross - proceeds


class Sim:
    """Replay one bar series under a decide(state)->'buy'/'sell'/None policy."""

    def __init__(self, bars):
        self.closes = [int(b["c"]) for b in bars]
        self.opens = [int(b["o"]) for b in bars]
        self.depths = [int(b["o_depth"][0]) for b in bars]
        self.n = len(bars)

    def run(self, decide):
        cash, qty, entry_price, entry_idx = START_CASH, 0, 0, -1
        peak_equity, max_dd, trades, fees = START_CASH, 0.0, 0, 0
        peak_since_entry = 0
        pending = None
        for i in range(self.n):
            if pending is not None:
                if pending[0] == "buy":
                    q, p, f = buy_fill(pending[1], self.opens[i], self.depths[i])
                    qty, entry_price, entry_idx = q, p, i
                    cash -= pending[1]
                    fees += f
                    trades += 1
                    peak_since_entry = self.closes[i]
                else:
                    proc, p, f = sell_fill(qty, self.opens[i], self.depths[i])
                    cash += proc
                    fees += f
                    trades += 1
                    qty = 0
                pending = None
            eq = cash + value(qty, self.closes[i])
            peak_equity = max(peak_equity, eq)
            max_dd = max(max_dd, (peak_equity - eq) / peak_equity)
            if qty:
                peak_since_entry = max(peak_since_entry, self.closes[i])
            if i < self.n - 1:
                st = {"i": i, "closes": self.closes, "cash": cash, "qty": qty,
                      "entry_price": entry_price, "peak": peak_since_entry,
                      "entry_idx": entry_idx, "equity": eq}
                act = decide(st)
                if act == "buy" and qty == 0 and cash >= 1_000_000:
                    pending = ("buy", cash)
                elif act == "sell" and qty > 0:
                    pending = ("sell",)
        if qty:
            proc, p, f = sell_fill(qty, self.closes[-1], self.depths[-1])
            cash += proc
            fees += f
            qty = 0
        eq = cash
        max_dd = max(max_dd, (peak_equity - eq) / peak_equity if peak_equity else 0)
        return {"pnl": (cash - START_CASH) / 1e6, "dd": max_dd * 100,
                "trades": trades, "fees": fees / 1e6}


def ema_series(closes, n):
    k = 2 / (n + 1)
    out, e = [], None
    for c in closes:
        e = c if e is None else c * k + e * (1 - k)
        out.append(e)
    return out


def sma_series(closes, n):
    out = []
    s = 0.0
    for i, c in enumerate(closes):
        s += c
        if i >= n:
            s -= closes[i - n]
        out.append(s / min(i + 1, n))
    return out


def sd_series(closes, n):
    out = []
    for i in range(len(closes)):
        w = closes[max(0, i - n + 1):i + 1]
        m = sum(w) / len(w)
        out.append(math.sqrt(sum((x - m) ** 2 for x in w) / len(w)) if len(w) > 1 else 0.0)
    return out


# ---------- strategy factories (each closes over precomputed series) ----------

def trend_single_ride(closes, fast=8, slow=60, tp=0.035, trail=0.025, fallback=1000):
    """Last race's winner: EMA cross entry, one round trip, TP + trail, fallback buy.
    CORRECTED 30 Nov: the harness has warmup_bars=0 (see action-log hello), so
    scored bars count from bar 0 and the first signal is at bar 60, NOT bar
    120. The earlier version double-counted a 60-bar warm-up that does not
    exist; the grader's buy at seq 60 proves the corrected counting."""
    ef, es = ema_series(closes, fast), ema_series(closes, slow)
    st = {"prev": False, "decided": False, "entered": False}

    def decide(s):
        i = s["i"]
        if s["qty"] == 0:
            if st["entered"]:
                return None
            if i < slow:
                return None
            if not st["decided"]:
                above = ef[i] > es[i]
                crossed = (not st["prev"]) and above
                st["prev"] = above
                if crossed or i >= fallback:
                    st["decided"] = True
            return "buy" if st["decided"] else None
        entry, c = s["entry_price"], s["closes"][i]
        if c >= entry * (1 + tp) or c <= s["peak"] * (1 - trail):
            st["entered"] = True
            return "sell"
        return None

    return decide


def dip_buy(closes, slow=60, dip=0.010, tp=0.012, stop=0.010, cooldown=0, max_rides=99):
    """Mean reversion: buy when close dips `dip` below EMA(slow); sell at TP over
    entry, at stop below entry, or when close recovers above EMA(slow)."""
    es = ema_series(closes, slow)
    st = {"last_exit": -10**9, "rides": 0}

    def decide(s):
        i = s["i"]
        if i < slow:
            return None
        if s["qty"] == 0:
            if st["rides"] >= max_rides or i - st["last_exit"] < cooldown:
                return None
            if s["closes"][i] <= es[i] * (1 - dip):
                st["rides"] += 1
                return "buy"
            return None
        entry, c = s["entry_price"], s["closes"][i]
        if c >= entry * (1 + tp) or c <= entry * (1 - stop) or c >= es[i]:
            st["last_exit"] = i
            return "sell"
        return None

    return decide


def trend_multi(closes, fast=8, slow=60, tp=0.02, trail=0.015, cooldown=30):
    """EMA cross entries, re-entry allowed after exit, TP + trail on each ride."""
    ef, es = ema_series(closes, fast), ema_series(closes, slow)
    st = {"prev": False, "last_exit": -10**9}

    def decide(s):
        i = s["i"]
        if i < slow:
            return None
        above = ef[i] > es[i]
        crossed_up = (not st["prev"]) and above
        st["prev"] = above
        if s["qty"] == 0:
            if crossed_up and i - st["last_exit"] >= cooldown:
                return "buy"
            return None
        entry, c = s["entry_price"], s["closes"][i]
        if c >= entry * (1 + tp) or c <= s["peak"] * (1 - trail):
            st["last_exit"] = i
            return "sell"
        return None

    return decide


def band_buy(closes, n=60, k=1.5, tp=0.012, stop=0.010, cooldown=0):
    """Buy at lower Bollinger band (SMA - k*sd); sell at SMA, TP, or stop."""
    sm, sd = sma_series(closes, n), sd_series(closes, n)
    st = {"last_exit": -10**9}

    def decide(s):
        i = s["i"]
        if i < n:
            return None
        if s["qty"] == 0:
            if i - st["last_exit"] < cooldown:
                return None
            if s["closes"][i] <= sm[i] - k * sd[i]:
                return "buy"
            return None
        entry, c = s["entry_price"], s["closes"][i]
        if c >= entry * (1 + tp) or c <= entry * (1 - stop) or c >= sm[i]:
            st["last_exit"] = i
            return "sell"
        return None

    return decide


def bootstrap(sim_bars, factory, n_win=200, seed=7, block=60):
    """Block-bootstrap: shuffle 1h blocks of closes/opens/depths, rebuild bars."""
    rng = random.Random(seed)
    closes = [int(b["c"]) for b in sim_bars]
    opens = [int(b["o"]) for b in sim_bars]
    depths = [int(b["o_depth"][0]) for b in sim_bars]
    nblocks = len(closes) // block
    pnls = []
    for _ in range(n_win):
        order = list(range(nblocks))
        rng.shuffle(order)
        idx = [j for b in order for j in range(b * block, (b + 1) * block)]
        bars = [{"c": str(closes[j]), "o": str(opens[j]), "o_depth": [str(depths[j])]}
                for j in idx]
        pnls.append(Sim(bars).run(factory([int(b["c"]) for b in bars]))["pnl"])
    pnls.sort()
    return {"median": statistics.median(pnls), "p10": pnls[len(pnls) // 10],
            "p90": pnls[9 * len(pnls) // 10], "p_pos": sum(p > 0 for p in pnls) / len(pnls)}


if __name__ == "__main__":
    new_bars, old_bars = load_bars(NEW_KIT), load_bars(OLD_KIT)
    new_sim, old_sim = Sim(new_bars), Sim(old_bars)
    new_closes = [int(b["c"]) for b in new_bars]
    old_closes = [int(b["c"]) for b in old_bars]

    cands = []
    # A: last race's winner, as-is and variants
    for tp, trail, fb in [(0.035, 0.025, 1000), (0.02, 0.015, 1000), (0.015, 0.01, 1000),
                          (0.02, 0.01, 600), (0.015, 0.015, 1000), (0.03, 0.02, 1000)]:
        cands.append((f"trend1 tp={tp} trail={trail} fb={fb}",
                      lambda c, tp=tp, trail=trail, fb=fb: trend_single_ride(c, tp=tp, trail=trail, fallback=fb)))
    # B: dip-buy mean reversion
    for dip, tp, stop in [(0.008, 0.01, 0.008), (0.010, 0.012, 0.010), (0.012, 0.015, 0.010),
                          (0.010, 0.015, 0.012), (0.015, 0.015, 0.012), (0.008, 0.015, 0.010),
                          (0.012, 0.010, 0.008), (0.010, 0.01, 0.008)]:
        cands.append((f"dip dip={dip} tp={tp} stop={stop}",
                      lambda c, dip=dip, tp=tp, stop=stop: dip_buy(c, dip=dip, tp=tp, stop=stop)))
    # C: trend multi-ride
    for tp, trail in [(0.02, 0.015), (0.015, 0.01), (0.025, 0.02), (0.01, 0.008)]:
        cands.append((f"trendM tp={tp} trail={trail}",
                      lambda c, tp=tp, trail=trail: trend_multi(c, tp=tp, trail=trail)))
    # D: Bollinger band
    for k, tp, stop in [(1.5, 0.012, 0.010), (2.0, 0.015, 0.012), (1.0, 0.01, 0.008), (1.5, 0.02, 0.012)]:
        cands.append((f"band k={k} tp={tp} stop={stop}",
                      lambda c, k=k, tp=tp, stop=stop: band_buy(c, k=k, tp=tp, stop=stop)))

    rows = []
    for name, fac in cands:
        r_new = new_sim.run(fac(new_closes))
        r_old = old_sim.run(fac(old_closes))
        rows.append((name, r_new, r_old))
        print(f"{name:38s} NEW pnl ${r_new['pnl']:+7.2f} dd {r_new['dd']:4.2f}% tr {r_new['trades']:2d} | "
              f"OLD pnl ${r_old['pnl']:+7.2f} dd {r_old['dd']:4.2f}% tr {r_old['trades']:2d}")
    print("\n--- candidates positive on BOTH windows, ranked by min(new, old) ---")
    both = [r for r in rows if r[1]["pnl"] > 0 and r[2]["pnl"] > 0]
    both.sort(key=lambda r: min(r[1]["pnl"], r[2]["pnl"]), reverse=True)
    for name, rn, ro in both:
        print(f"{name:38s} NEW ${rn['pnl']:+7.2f} OLD ${ro['pnl']:+7.2f} min ${min(rn['pnl'], ro['pnl']):+.2f}")
    if not both:
        print("NONE positive on both windows")
