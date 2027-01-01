"""Run three vector clock experiments:
1. Physical clock drift (LWW drops a write) vs. vector clocks.
2. Causal overwrite (happened-before replaces cleanly).
3. Concurrent writes and sibling reconciliation.
"""

from __future__ import annotations

from vector_clock import ReplicaStore


def part_1_clock_drift_vs_causality() -> None:
    print("== Part 1: Physical Clock Drift vs. Causality ==")
    # Node A's wall clock is at 100.0; Node B's clock drifted behind to 95.0.
    lww_writes = [("A", 100.0, "cart=[book]"), ("B", 95.0, "cart=[book, pen]")]
    lww_winner = max(lww_writes, key=lambda w: w[1])
    print(f"LWW winner (by wall clock): {lww_winner[2]} (dropped B's write)")

    store = ReplicaStore("A")
    store.put("cart", ["book"])
    v_b = ReplicaStore("B").put("cart", ["pen"])
    store._apply("cart", v_b)
    siblings = [(s.value, str(s.clock)) for s in store.get("cart")]
    print(f"Vector clock siblings: {siblings}")


def part_2_causal_overwrite() -> None:
    print("\n== Part 2: Causal Overwrite ==")
    a = ReplicaStore("A")
    b = ReplicaStore("B")

    v1 = a.put("profile", "alice-v1")
    b._apply("profile", v1)
    v2 = b.put("profile", "alice-v2", context_clock=v1.clock)
    a._apply("profile", v2)
    result = [(s.value, str(s.clock)) for s in a.get("profile")]
    print(f"After causal update A -> B: {result}")


def part_3_concurrent_and_reconcile() -> None:
    print("\n== Part 3: Concurrent Writes & Sibling Reconciliation ==")
    a = ReplicaStore("A")
    b = ReplicaStore("B")

    a.put("tags", {"python"})
    v_b = b.put("tags", {"distributed"})
    a._apply("tags", v_b)
    siblings = a.get("tags")
    print(f"Concurrent siblings on A: {[(s.value, str(s.clock)) for s in siblings]}")

    merged_tags = set().union(*(s.value for s in siblings))
    reconciled = a.reconcile("tags", merged_tags, [s.clock for s in siblings])
    print(f"After reconcile on A: {[(sorted(reconciled.value), str(reconciled.clock))]}")


if __name__ == "__main__":
    part_1_clock_drift_vs_causality()
    part_2_causal_overwrite()
    part_3_concurrent_and_reconcile()
