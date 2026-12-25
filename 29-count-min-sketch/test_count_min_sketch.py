"""Tests for the Count-Min Sketch: happy path, edges, and the core property."""

from __future__ import annotations

import random
import unittest
from collections import Counter

from count_min_sketch import CountMinSketch


class TestCountMinSketch(unittest.TestCase):
    def test_counts_a_single_item_exactly(self) -> None:
        sketch = CountMinSketch(100, 4)
        for _ in range(7):
            sketch.update("apple")
        self.assertEqual(sketch.estimate("apple"), 7)
        self.assertEqual(sketch.total, 7)

    def test_unseen_item_estimates_zero_in_an_empty_sketch(self) -> None:
        self.assertEqual(CountMinSketch(100, 4).estimate("ghost"), 0)

    def test_update_accepts_a_batch_count(self) -> None:
        sketch = CountMinSketch(100, 4)
        sketch.update("apple", 5)
        sketch.update("apple", 2)
        self.assertEqual(sketch.estimate("apple"), 7)

    def test_never_undercounts_on_a_skewed_stream(self) -> None:
        # Core property: collisions only inflate, so no estimate is low.
        rng = random.Random(42)
        items = [f"item:{n}" for n in range(2_000)]
        stream = rng.choices(items, weights=[1 / (n + 1) for n in range(2_000)], k=20_000)
        exact = Counter(stream)
        sketch = CountMinSketch(500, 5)
        for item in stream:
            sketch.update(item)
        for item, count in exact.items():
            self.assertGreaterEqual(sketch.estimate(item), count)

    def test_heavy_hitter_estimate_is_close(self) -> None:
        sketch = CountMinSketch(2_000, 5)
        for _ in range(5_000):
            sketch.update("hot")
        for n in range(5_000):
            sketch.update(f"cold:{n}")
        self.assertLessEqual(sketch.estimate("hot") - 5_000, 20)

    def test_wider_table_means_smaller_error(self) -> None:
        rng = random.Random(7)
        stream = [f"item:{rng.randrange(5_000)}" for _ in range(30_000)]
        exact = Counter(stream)
        averages = []
        for width in (100, 5_000):
            sketch = CountMinSketch(width, 5)
            for item in stream:
                sketch.update(item)
            errors = [sketch.estimate(i) - c for i, c in exact.items()]
            averages.append(sum(errors) / len(errors))
        self.assertLess(averages[1], averages[0])

    def test_merge_counts_both_streams(self) -> None:
        left, right = CountMinSketch(200, 4), CountMinSketch(200, 4)
        left.update("a", 3)
        right.update("a", 4)
        right.update("b", 1)
        merged = left.merge(right)
        self.assertEqual(merged.estimate("a"), 7)
        self.assertEqual(merged.total, 8)
        self.assertEqual(left.estimate("a"), 3)  # originals unchanged

    def test_merge_rejects_mismatched_shapes(self) -> None:
        with self.assertRaises(ValueError):
            CountMinSketch(100, 4).merge(CountMinSketch(200, 4))
        with self.assertRaises(ValueError):
            CountMinSketch(100, 4).merge(CountMinSketch(100, 5))

    def test_for_error_sizes_by_the_standard_formulas(self) -> None:
        sketch = CountMinSketch.for_error(0.001, 0.01)
        self.assertEqual(sketch.width, 2719)   # ceil(e / 0.001)
        self.assertEqual(sketch.depth, 5)      # ceil(ln(100))
        self.assertAlmostEqual(sketch.error_bound(), 0.001, delta=0.0001)

    def test_invalid_arguments_raise(self) -> None:
        for width, depth in ((0, 4), (100, 0), (-1, 4), (True, 4), (100, 2.5)):
            with self.assertRaises(ValueError):
                CountMinSketch(width, depth)
        sketch = CountMinSketch(100, 4)
        for count in (0, -1, True, 1.5):
            with self.assertRaises(ValueError):
                sketch.update("a", count)
        for epsilon, delta in ((0, 0.1), (1, 0.1), (0.1, 0), (0.1, 1)):
            with self.assertRaises(ValueError):
                CountMinSketch.for_error(epsilon, delta)

    def test_counter_count_is_fixed(self) -> None:
        sketch = CountMinSketch(300, 4)
        for n in range(10_000):
            sketch.update(f"item:{n}")
        self.assertEqual(sketch.counter_count, 1200)


if __name__ == "__main__":
    unittest.main()
