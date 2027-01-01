from __future__ import annotations

import unittest

from vector_clock import ReplicaStore, VectorClock, VersionedValue


class VectorClockTest(unittest.TestCase):
    def test_increment_and_immutability(self) -> None:
        c0 = VectorClock()
        c1 = c0.increment("A")
        self.assertEqual(c0.counts, {})
        self.assertEqual(c1.counts, {"A": 1})

    def test_merge_takes_elementwise_max(self) -> None:
        a = VectorClock({"A": 2, "B": 1})
        b = VectorClock({"A": 1, "B": 3, "C": 1})
        self.assertEqual(a.merge(b).counts, {"A": 2, "B": 3, "C": 1})

    def test_compare_relations(self) -> None:
        a = VectorClock({"A": 1})
        b = VectorClock({"A": 1, "B": 1})
        c = VectorClock({"B": 1})
        self.assertEqual(a.compare(VectorClock({"A": 1})), "equal")
        self.assertEqual(a.compare(b), "before")
        self.assertEqual(b.compare(a), "after")
        self.assertEqual(a.compare(c), "concurrent")


class ReplicaStoreTest(unittest.TestCase):
    def test_causal_overwrite_replaces_old_version(self) -> None:
        store = ReplicaStore("A")
        v1 = store.put("k", "v1")
        v2 = store.put("k", "v2", context_clock=v1.clock)
        self.assertEqual(store.get("k"), [v2])

    def test_put_without_context_does_not_drop_new_write(self) -> None:
        store = ReplicaStore("A")
        store.put("k", "v1")
        v2 = store.put("k", "v2")
        self.assertEqual(store.get("k"), [v2])
        self.assertEqual(v2.clock.counts, {"A": 2})

    def test_concurrent_writes_preserve_siblings(self) -> None:
        a = ReplicaStore("A")
        b = ReplicaStore("B")
        v_a = a.put("k", "from-a")
        v_b = b.put("k", "from-b")
        a._apply("k", v_b)
        self.assertEqual(len(a.get("k")), 2)
        self.assertIn(v_a, a.get("k"))
        self.assertIn(v_b, a.get("k"))

    def test_stale_write_is_ignored(self) -> None:
        store = ReplicaStore("A")
        v1 = store.put("k", "v1")
        v2 = store.put("k", "v2", context_clock=v1.clock)
        store._apply("k", VersionedValue("stale", v1.clock))
        self.assertEqual(store.get("k"), [v2])

    def test_reconcile_collapses_siblings(self) -> None:
        a = ReplicaStore("A")
        b = ReplicaStore("B")
        v_a = a.put("k", {"x"})
        v_b = b.put("k", {"y"})
        a._apply("k", v_b)
        merged = a.reconcile("k", {"x", "y"}, [v_a.clock, v_b.clock])
        self.assertEqual(store_vals := a.get("k"), [merged])
        self.assertEqual(store_vals[0].clock.counts, {"A": 2, "B": 1})


if __name__ == "__main__":
    unittest.main()
