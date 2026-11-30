"""Corrected block bootstrap: shuffle 1h blocks of 1-min LOG RETURNS and rebuild a
continuous price path (the previous run's method). Shuffling price LEVELS, as
robust.py first did, creates artificial ~1% jumps at every block boundary and
punishes every trend strategy — that test was invalid and is discarded.
"""
import sys, math, random, statistics
sys.path.insert(0, "/home/hatch/workspace/make-fun-entries/btc-race-24h-20261130-0200/analysis")
from sweep import load_bars, Sim, NEW_KIT, OLD_KIT
from sweep3 import ratchet
from sweep import trend_single_ride


def make_window(bars, rng, block=60):
    closes = [int(b["c"]) for b in bars]
    depths = [int(b["o_depth"][0]) for b in bars]
    rets = [math.log(closes[i + 1] / closes[i]) for i in range(len(closes) - 1)]
    rblocks = [rets[i:i + block] for i in range(0, len(rets), block)]
    dblocks = [depths[i:i + block] for i in range(0, len(depths), block)]
    order = list(range(len(rblocks)))
    rng.shuffle(order)
    r, d = [], []
    for b in order:
        r.extend(rblocks[b])
        d.extend(dblocks[b])
    cs = [closes[0]]
    for x in r:
        cs.append(int(cs[-1] * math.exp(x)))
    os_ = [cs[0]] + cs[:-1]
    return [{"c": str(c), "o": str(o), "o_depth": [str(dd)]}
            for c, o, dd in zip(cs, os_, d[:len(cs)])]


def run_boot(bars, factory, n_win=200, seed=7):
    rng = random.Random(seed)
    pnls, dds = [], []
    for _ in range(n_win):
        w = make_window(bars, rng)
        r = Sim(w).run(factory([int(b["c"]) for b in w]))
        pnls.append(r["pnl"])
        dds.append(r["dd"])
    pnls.sort()
    return {"median": statistics.median(pnls), "p10": pnls[len(pnls) // 10],
            "p90": pnls[9 * len(pnls) // 10], "p_pos": sum(p > 0 for p in pnls) / len(pnls),
            "med_dd": statistics.median(dds)}


if __name__ == "__main__":
    new_bars, old_bars = load_bars(NEW_KIT), load_bars(OLD_KIT)
    cands = {
        "ratchet TP2.0 arm2 tight1 (FINAL)": lambda c: ratchet(c, tp=0.02, arm=0.02, tight=0.01),
        "trend1 TP3.5 trail2.5 (last winner)": lambda c: trend_single_ride(c, tp=0.035, trail=0.025, fallback=1000),
        "buy-and-hold": lambda c: (lambda s: "buy" if s["i"] == 0 and s["qty"] == 0 else None),
    }
    for name, fac in cands.items():
        for label, bars in [("NEW", new_bars), ("OLD", old_bars)]:
            b = run_boot(bars, fac)
            print(f"{name:36s} {label}: median ${b['median']:+6.2f} p10 ${b['p10']:+6.2f} "
                  f"p90 ${b['p90']:+6.2f} P(>0)={b['p_pos']:.2f} medDD {b['med_dd']:.2f}%")
