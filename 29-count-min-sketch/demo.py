"""Demo: count a skewed stream exactly and approximately, compare memory.

SIMULATION: the stream is generated from a seeded distribution, so output is
the same on every run. Nothing is read from disk or the network.
"""

from __future__ import annotations

import random
from collections import Counter

from count_min_sketch import CountMinSketch

STREAM = 100_000
DISTINCT = 20_000
WIDTH = 2_000
DEPTH = 5


def make_stream() -> list[str]:
    # Skewed, like real traffic: a few items dominate, most are rare.
    rng = random.Random(42)
    items = [f"item:{n}" for n in range(DISTINCT)]
    weights = [1 / (n + 1) for n in range(DISTINCT)]
    return rng.choices(items, weights=weights, k=STREAM)


def main() -> None:
    stream = make_stream()
    exact = Counter(stream)
    sketch = CountMinSketch(WIDTH, DEPTH)
    for item in stream:
        sketch.update(item)

    print(f"SIMULATION: {STREAM:,} events over {DISTINCT:,} possible items, seeded")
    print()
    print(f"[1/3] Heavy hitters: exact count vs sketch estimate "
          f"({WIDTH:,} x {DEPTH} counters)")
    print(f"      {'item':<12}{'exact':>8}{'estimate':>10}{'error':>8}")
    for item, count in exact.most_common(5):
        estimate = sketch.estimate(item)
        print(f"      {item:<12}{count:>8,}{estimate:>10,}{estimate - count:>8,}")
    undercounted = sum(sketch.estimate(item) < count for item, count in exact.items())
    print(f"      items underestimated: {undercounted} of {len(exact):,} seen")
    print()
    print("[2/3] Memory: fixed counters vs one entry per distinct item")
    print(f"      sketch counters: {sketch.counter_count:,} "
          f"(never grows, however long the stream runs)")
    print(f"      exact counter entries: {len(exact):,} distinct items seen")
    print(f"      error bound: about {sketch.error_bound():.2%} of the "
          f"{STREAM:,} total, so roughly {sketch.error_bound() * STREAM:,.0f} events")
    print()
    print("[3/3] Wider table, smaller error: average overestimate per seen item")
    print(f"      {'width':>8}{'depth':>7}{'counters':>10}{'avg error':>11}{'max error':>11}")
    for width, depth in ((200, DEPTH), (WIDTH, DEPTH), (20_000, DEPTH)):
        sized = CountMinSketch(width, depth)
        for item in stream:
            sized.update(item)
        errors = [sized.estimate(item) - count for item, count in exact.items()]
        print(f"      {width:>8,}{depth:>7}{sized.counter_count:>10,}"
              f"{sum(errors) / len(errors):>11.1f}{max(errors):>11,}")
    print()
    top_item, top_count = exact.most_common(1)[0]
    print(f"RESULT: {sketch.counter_count:,} fixed counters tracked a "
          f"{STREAM:,}-event stream over {len(exact):,} distinct items,")
    print(f"        never undercounted any item, and put the top item "
          f"({top_item}) at {sketch.estimate(top_item):,} vs exact {top_count:,}.")
    print("        Rare items carry the error: collisions only ever inflate.")


if __name__ == "__main__":
    main()
