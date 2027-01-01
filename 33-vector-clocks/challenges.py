"""Challenges for Chapter 33: Vector Clocks.

Run `python challenges.py` to test your solutions.
"""

from __future__ import annotations

import unittest

from vector_clock import VectorClock


class ChallengeTest(unittest.TestCase):
    def test_clock_pruning(self) -> None:
        """Challenge 1: add prune(max_entries) to VectorClock so clocks stay bounded."""
        clk = VectorClock({"A": 1, "B": 2, "C": 3})
        self.assertTrue(hasattr(clk, "prune"), "VectorClock needs a `prune` method")
        pruned = clk.prune(2)
        self.assertLessEqual(len(pruned.counts), 2)

    def test_dotted_version_vector(self) -> None:
        """Challenge 2: implement a DottedVersionVector class that tracks a (node, counter)
        dot separately from the base context."""
        import vector_clock
        self.assertTrue(
            hasattr(vector_clock, "DottedVersionVector"),
            "vector_clock needs a `DottedVersionVector` class",
        )


if __name__ == "__main__":
    unittest.main()
