"""Round 3 sweep: fix the exit, not the entry. Diagnostics showed:
  - trend1 (EMA8/60 cross, TP 3.5%, trail 2.5%) on NEW entered bar 240 at
    59,287, rode to 60,859 (+2.65% peak) but TP 3.5% never hit and the wide
    trail gave it all back in the final fade -> -$1.90.
  - Same bot on OLD entered bar 121, TP hit -> +$36.97.
  - recX (recovery cross) on NEW entered the h13 bounce at 58,751, TP 2.5%
    hit -> +$24.33; on OLD it armed late, bought the top at 60,875 -> -$11.08.
Candidates:
  R: ratchet trail — trail 2.5% while peak gain < ARM, then tightens to TIGHT
     once the ride has proven itself (locks in most of a slow swing).
  T: two-ride — cross entry with stop -1% + TP + trail; one re-entry allowed,
     but only on an armed recovery cross (drawdown >=0.8% from 240-min high);
     fallback buy at bar 1000.
"""
import sys
sys.path.insert(0, "/home/hatch/workspace/make-fun-entries/btc-race-24h-20261130-0200/analysis")
from sweep import load_bars, Sim, ema_series, NEW_KIT, OLD_KIT, bootstrap


def ratchet(closes, tp=0.025, wide=0.025, arm=0.02, tight=0.01, fallback=1000):
    ef, es = ema_series(closes, 8), ema_series(closes, 60)
    st = {"prev": False, "decided": False, "entered": False}

    def decide(s):
        i = s["i"]
        if s["qty"] == 0:
            if st["entered"]:
                return None
            if i < 60:
                return None
            if not st["decided"]:
                above = ef[i] > es[i]
                crossed = (not st["prev"]) and above
                st["prev"] = above
                if crossed or i >= fallback:
                    st["decided"] = True
            return "buy" if st["decided"] else None
        entry, c, peak = s["entry_price"], s["closes"][i], s["peak"]
        if c >= entry * (1 + tp):
            st["entered"] = True
            return "sell"
        trail = tight if peak >= entry * (1 + arm) else wide
        if c <= peak * (1 - trail):
            st["entered"] = True
            return "sell"
        return None

    return decide


def two_ride(closes, tp=0.025, trail=0.015, stop=0.010, arm_drop=0.008,
             fallback=1000, lookback=240):
    ef, es = ema_series(closes, 8), ema_series(closes, 60)
    st = {"prev": False, "decided": False, "rides": 0, "armed": False}

    def decide(s):
        i = s["i"]
        if i >= lookback and s["qty"] == 0:
            hi = max(s["closes"][i - lookback:i + 1])
            if s["closes"][i] <= hi * (1 - arm_drop):
                st["armed"] = True
        if s["qty"] == 0:
            if st["rides"] >= 2:
                return None
            if i < 60:
                return None
            if not st["decided"]:
                above = ef[i] > es[i]
                crossed = (not st["prev"]) and above
                st["prev"] = above
                first = st["rides"] == 0
                if crossed and (first or st["armed"]):
                    st["decided"] = True
                elif first and i >= fallback:
                    st["decided"] = True
            if st["decided"]:
                st["rides"] += 1
                st["decided"] = False
                st["armed"] = False
                return "buy"
            return None
        entry, c, peak = s["entry_price"], s["closes"][i], s["peak"]
        if c >= entry * (1 + tp) or c <= peak * (1 - trail) or c <= entry * (1 - stop):
            return "sell"
        return None

    return decide


if __name__ == "__main__":
    new_bars, old_bars = load_bars(NEW_KIT), load_bars(OLD_KIT)
    ns, os_ = Sim(new_bars), Sim(old_bars)
    nc = [int(b["c"]) for b in new_bars]
    oc = [int(b["c"]) for b in old_bars]
    cands = []
    for tp in [0.02, 0.025, 0.03]:
        for arm, tight in [(0.015, 0.01), (0.02, 0.01), (0.02, 0.008), (0.015, 0.012)]:
            cands.append((f"ratchet tp={tp} arm={arm} tight={tight}",
                          lambda c, tp=tp, arm=arm, tight=tight: ratchet(c, tp=tp, arm=arm, tight=tight)))
    for tp, trail, stop in [(0.025, 0.015, 0.01), (0.02, 0.012, 0.008), (0.03, 0.015, 0.012),
                            (0.025, 0.01, 0.01), (0.02, 0.015, 0.01)]:
        cands.append((f"twoRide tp={tp} tr={trail} stop={stop}",
                      lambda c, tp=tp, tr=trail, st=stop: two_ride(c, tp=tp, trail=tr, stop=st)))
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
