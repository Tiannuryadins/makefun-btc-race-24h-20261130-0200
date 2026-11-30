"""CORRECTION (30 Nov): the block bootstrap in this file shuffles price LEVELS,
which creates artificial ~1% jumps at every block boundary and punishes every
trend strategy. Those bootstrap numbers are INVALID and discarded. The valid
returns-based bootstrap is in bootstrap.py. The sensitivity grid in this file
was also computed with the pre-correction sim (60-bar warm-up double-count);
the corrected grid is in the build transcript. Do not use this file's numbers.
"""
"""Robustness for the chosen ratchet strategy (TP 2.5%, arm 2%, tight 1%):
1. Sensitivity grid around the chosen point on both real windows.
2. Block bootstrap (200 x 1h-block-shuffled windows) on both windows.
3. Comparison vs the kit trend baseline (momentum) under the same bootstrap.
"""
import sys
sys.path.insert(0, "/home/hatch/workspace/make-fun-entries/btc-race-24h-20261130-0200/analysis")
from sweep import load_bars, Sim, NEW_KIT, OLD_KIT, bootstrap
from sweep3 import ratchet


def momentum_factory(closes):
    """Kit momentum baseline logic, approximated: buy on 60-min momentum cross.
    (Exact kit baseline is graded separately; here only for bootstrap contrast
    we reuse the sim's trend_single_ride as the trend proxy.)"""
    from sweep import trend_single_ride
    return trend_single_ride(closes, fast=8, slow=60, tp=0.035, trail=0.025, fallback=1000)


if __name__ == "__main__":
    new_bars, old_bars = load_bars(NEW_KIT), load_bars(OLD_KIT)
    ns, os_ = Sim(new_bars), Sim(old_bars)
    nc = [int(b["c"]) for b in new_bars]
    oc = [int(b["c"]) for b in old_bars]

    print("--- sensitivity around (tp=2.5%, arm=2%, tight=1%) ---")
    for tp in [0.02, 0.0225, 0.025, 0.0275, 0.03]:
        for arm in [0.018, 0.02, 0.022]:
            for tight in [0.008, 0.01, 0.012]:
                rn = ns.run(ratchet(nc, tp=tp, arm=arm, tight=tight))
                ro = os_.run(ratchet(oc, tp=tp, arm=arm, tight=tight))
                print(f"tp={tp:.4f} arm={arm:.3f} tight={tight:.3f}  NEW ${rn['pnl']:+6.2f} "
                      f"OLD ${ro['pnl']:+6.2f} min ${min(rn['pnl'], ro['pnl']):+6.2f}")

    print("\n--- block bootstrap, 200 windows, ratchet (2.5%, 2%, 1%) ---")
    for label, bars in [("NEW", new_bars), ("OLD", old_bars)]:
        b = bootstrap(bars, lambda c: ratchet(c, tp=0.025, arm=0.02, tight=0.01), n_win=200)
        print(f"{label}: median ${b['median']:+.2f} p10 ${b['p10']:+.2f} p90 ${b['p90']:+.2f} "
              f"P(>0)={b['p_pos']:.2f}")
    print("\n--- block bootstrap, 200 windows, trend1 (last race winner) for contrast ---")
    for label, bars in [("NEW", new_bars), ("OLD", old_bars)]:
        b = bootstrap(bars, momentum_factory, n_win=200)
        print(f"{label}: median ${b['median']:+.2f} p10 ${b['p10']:+.2f} p90 ${b['p90']:+.2f} "
              f"P(>0)={b['p_pos']:.2f}")
