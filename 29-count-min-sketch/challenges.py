"""Challenges for chapter 29. Run with:  python challenges.py

These tests fail until you build the features they describe.
Edit count_min_sketch.py. Hints are in the README's "Challenges" section.

Challenge 1 - Conservative update.
    Add CountMinSketch.update_conservative(item, count=1): increment only
    the counters that currently hold the item's minimum estimate, instead
    of every row. Heavy hitters then pollute rare items' counters less,
    so rare-item estimates get tighter. Estimates must still never
    undercount, and total must still grow by count.

Challenge 2 - Heavy hitters above a threshold.
    Add CountMinSketch.heavy_hitters(candidates, fraction) -> list of the
    candidate items whose estimate is at least fraction * total, sorted by
    estimate descending. It only checks candidates you pass in: a sketch
    cannot list items it never stored.
"""

from __future__ import annotations

import unittest

import count_min_sketch as cms


class Challenge1ConservativeUpdate(unittest.TestCase):
    def test_never_undercounts_and_counts_total(self) -> None:
        sketch = cms.CountMinSketch(50, 4)
        for _ in range(100):
            sketch.update_conservative("hot")
        for n in range(100):
            sketch.update_conservative(f"cold:{n}")
        self.assertGreaterEqual(sketch.estimate("hot"), 100)
        self.assertEqual(sketch.total, 200)

    def test_rare_items_get_tighter_estimates(self) -> None:
        plain, careful = cms.CountMinSketch(20, 4), cms.CountMinSketch(20, 4)
        for _ in range(1_000):
            plain.update("hot")
            careful.update_conservative("hot")
        for n in range(20):
            plain.update(f"cold:{n}")
            careful.update_conservative(f"cold:{n}")
        plain_error = sum(plain.estimate(f"cold:{n}") - 1 for n in range(20))
        careful_error = sum(careful.estimate(f"cold:{n}") - 1 for n in range(20))
        self.assertLess(careful_error, plain_error)


class Challenge2HeavyHitters(unittest.TestCase):
    def test_finds_items_above_the_fraction(self) -> None:
        sketch = cms.CountMinSketch(2_000, 5)
        sketch.update("a", 600)
        sketch.update("b", 300)
        sketch.update("c", 100)
        self.assertEqual(sketch.heavy_hitters(["a", "b", "c"], 0.25), ["a", "b"])
        self.assertEqual(sketch.heavy_hitters(["a", "b", "c"], 0.7), [])

    def test_sorted_by_estimate_descending(self) -> None:
        sketch = cms.CountMinSketch(2_000, 5)
        sketch.update("small", 200)
        sketch.update("big", 800)
        self.assertEqual(sketch.heavy_hitters(["small", "big"], 0.1), ["big", "small"])


if __name__ == "__main__":
    unittest.main()
