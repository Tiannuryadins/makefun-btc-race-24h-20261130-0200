"""Round 2 sweep: slow-swing capture. Mechanism: on this dev window the moves are
slow multi-hour drifts (a -2% drawdown over ~3h, then a +2.8% grind over ~8h,
then a -2.2% fade); 1-min noise is ~7 bps and a round trip costs ~26 bps, so
scalping 1% targets dies to whipsaw and fees. The edge is catching ONE slow
swing per day: enter on a confirmed turn, hold for hours, exit on a wide trail
or a 2-3% TP. Families:
  E: long-EMA cross (30/120, 20/90, 15/60), single ride, TP/trail.
  F: drawdown + bounce: after a >=D% drop from the 240-min high, buy when the
     close rises R% above the 60-min low; TP/trail exit.
  G: recovery cross: EMA cross-up that only counts if the preceding 240-min
     drawdown was >=D% (filters chop crosses); TP/trail exit, single ride.
  H: slow trend ride with trail-only exit (no TP, ride the whole swing).
All evaluated on NEW (this race, choppy) and OLD (20261123, trending +3.64%)
dev windows; a candidate must be > $0 on both, then survive block bootstrap.
"""
import sys
sys.path.insert(0, "/home/hatch/workspace/make-fun-entries/btc-race-24h-20261130-0200/analysis")
from sweep import (load_bars, Sim, ema_series, NEW_KIT, OLD_KIT, bootstrap,
                   trend_single_ride)


def slow_cross(closes, fast=30, slow=120, tp=0.025, trail=0.012, fallback=1000):
    return trend_single_ride(closes, fast=fast, slow=slow, tp=tp, trail=trail, fallback=fallback)


def drawdown_bounce(closes, drop=0.012, rise=0.004, tp=0.02, trail=0.012,
                    lookback=240, lowwin=60):
    """Buy when close rises `rise` above the lowwin-min low after a >=drop fall
    from the lookback-max high. Single ride; TP/trail exit."""
    st = {"entered": False, "decided": False}

    def decide(s):
        i = s["i"]
        if i < lookback:
            return None
        if s["qty"] == 0:
            if st["decided"]:
                return "buy"
            hi = max(s["closes"][i - lookback:i + 1])
            lo = min(s["closes"][i - lowwin:i + 1])
            if s["closes"][i] <= hi * (1 - drop) and s["closes"][i] >= lo * (1 + rise):
                st["decided"] = True
                return "buy"
            return None
        entry, c = s["entry_price"], s["closes"][i]
        if c >= entry * (1 + tp) or c <= s["peak"] * (1 - trail):
            st["entered"] = True
            return "sell"
        return None

    return decide


def recovery_cross(closes, fast=8, slow=60, drop=0.010, tp=0.02, trail=0.012,
                   fallback=1000, lookback=240):
    """EMA cross-up entry, but the cross only counts if price fell >=drop from
    the lookback-max high beforehand (or it is the first-hour trend, handled
    by the fallback-free early entry when the cross fires before any drawdown
    and the market is already above its open). Single ride."""
    ef, es = ema_series(closes, fast), ema_series(closes, slow)
    st = {"prev": False, "decided": False, "entered": False, "armed": False}

    def decide(s):
        i = s["i"]
        if s["qty"] == 0:
            if st["entered"]:
                return None
            if i < slow:
                return None
            if not st["decided"]:
                if i >= lookback:
                    hi = max(s["closes"][i - lookback:i + 1])
                    if s["closes"][i] <= hi * (1 - drop):
                        st["armed"] = True
                above = ef[i] > es[i]
                crossed = (not st["prev"]) and above
                st["prev"] = above
                if crossed and st["armed"]:
                    st["decided"] = True
                elif i >= fallback:
                    st["decided"] = True
            return "buy" if st["decided"] else None
        entry, c = s["entry_price"], s["closes"][i]
        if c >= entry * (1 + tp) or c <= s["peak"] * (1 - trail):
            st["entered"] = True
            return "sell"
        return None

    return decide


if __name__ == "__main__":
    new_bars, old_bars = load_bars(NEW_KIT), load_bars(OLD_KIT)
    ns, os_ = Sim(new_bars), Sim(old_bars)
    nc = [int(b["c"]) for b in new_bars]
    oc = [int(b["c"]) for b in old_bars]
    cands = []
    for fast, slow in [(30, 120), (20, 90), (15, 60), (30, 90), (12, 60)]:
        for tp, trail in [(0.025, 0.012), (0.02, 0.01), (0.03, 0.015), (0.02, 0.015)]:
            cands.append((f"slowX f={fast} s={slow} tp={tp} tr={trail}",
                          lambda c, f=fast, s=slow, tp=tp, tr=trail: slow_cross(c, fast=f, slow=s, tp=tp, trail=tr)))
    for drop, rise in [(0.012, 0.004), (0.015, 0.004), (0.010, 0.003), (0.012, 0.006), (0.02, 0.005)]:
        for tp, trail in [(0.02, 0.012), (0.025, 0.015), (0.015, 0.01)]:
            cands.append((f"ddBounce drop={drop} rise={rise} tp={tp} tr={trail}",
                          lambda c, d=drop, r=rise, tp=tp, tr=trail: drawdown_bounce(c, drop=d, rise=r, tp=tp, trail=tr)))
    for drop in [0.008, 0.012, 0.015]:
        for tp, trail in [(0.02, 0.012), (0.025, 0.015), (0.03, 0.015)]:
            cands.append((f"recX drop={drop} tp={tp} tr={trail}",
                          lambda c, d=drop, tp=tp, tr=trail: recovery_cross(c, drop=d, tp=tp, trail=tr)))
    rows = []
    for name, fac in cands:
        rn = ns.run(fac(nc))
        ro = os_.run(fac(oc))
        rows.append((name, rn, ro))
        print(f"{name:42s} NEW ${rn['pnl']:+7.2f} dd {rn['dd']:4.2f}% tr {rn['trades']:2d} | "
              f"OLD ${ro['pnl']:+7.2f} dd {ro['dd']:4.2f}% tr {ro['trades']:2d}")
    print("\n--- positive on BOTH, ranked by min ---")
    both = [r for r in rows if r[1]["pnl"] > 0 and r[2]["pnl"] > 0]
    both.sort(key=lambda r: min(r[1]["pnl"], r[2]["pnl"]), reverse=True)
    for name, rn, ro in both:
        print(f"{name:42s} NEW ${rn['pnl']:+7.2f} OLD ${ro['pnl']:+7.2f} min ${min(rn['pnl'], ro['pnl']):+.2f}")
    if not both:
        print("NONE positive on both")
