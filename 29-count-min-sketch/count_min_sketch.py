"""A Count-Min Sketch: approximate frequencies in fixed memory.

Counting how often every item appears in a stream normally needs one counter
per distinct item, which grows without bound. A *Count-Min Sketch* keeps a
fixed table of counters instead. Each item hashes to one counter in every
row; updating increments all of them, and estimating reads the smallest.
Collisions with other items can only inflate a counter, never deflate it, so
the estimate is never below the true count. The price is one-sided error:
rare items can look more frequent than they are.

Reading order:
    1. CountMinSketch - update, estimate, merge, and the error bound.
"""

from __future__ import annotations

import hashlib
import math


class CountMinSketch:
    """Width x depth counters. Width controls error size, depth confidence."""

    def __init__(self, width: int, depth: int) -> None:
        for name, value in (("width", width), ("depth", depth)):
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{name} must be an integer >= 1, got {value!r}")
        self.width = width
        self.depth = depth
        self.total = 0
        # One flat list of counters: the memory never grows with the stream,
        # which is the whole point, however many distinct items arrive.
        self._table = [0] * (width * depth)

    @classmethod
    def for_error(cls, epsilon: float, delta: float) -> CountMinSketch:
        """Size for error at most epsilon * total, with probability 1 - delta.

        The standard sizing: width = ceil(e / epsilon) and
        depth = ceil(ln(1 / delta)).
        """
        if not 0 < epsilon < 1:
            raise ValueError(f"epsilon must be between 0 and 1, got {epsilon!r}")
        if not 0 < delta < 1:
            raise ValueError(f"delta must be between 0 and 1, got {delta!r}")
        width = math.ceil(math.e / epsilon)
        depth = math.ceil(math.log(1 / delta))
        return cls(width, depth)

    def _columns(self, item: str) -> list[int]:
        # One column per row, from one strong hash split into two halves:
        # column = h1 + row * h2. Deterministic across runs and machines,
        # unlike Python's salted hash(), so demos and merges agree.
        digest = hashlib.blake2b(item.encode("utf-8"), digest_size=16).digest()
        h1 = int.from_bytes(digest[:8], "big")
        h2 = int.from_bytes(digest[8:], "big")
        return [(h1 + row * h2) % self.width for row in range(self.depth)]

    def update(self, item: str, count: int = 1) -> None:
        """Record `count` more occurrences of `item`."""
        if isinstance(count, bool) or not isinstance(count, int) or count < 1:
            raise ValueError(f"count must be an integer >= 1, got {count!r}")
        for row, column in enumerate(self._columns(item)):
            self._table[row * self.width + column] += count
        self.total += count

    def estimate(self, item: str) -> int:
        """Estimated count: the smallest of the item's counters.

        Every counter holds the item's true count plus whatever collided
        into it, so the minimum is the closest to the truth and can never
        be below it. An item never seen can still estimate above zero.
        """
        return min(
            self._table[row * self.width + column]
            for row, column in enumerate(self._columns(item))
        )

    def merge(self, other: CountMinSketch) -> CountMinSketch:
        """A new sketch counting both streams, by adding counters cell-wise.

        Only sketches with the same width, depth and hashing can merge;
        that is what lets many machines count locally and combine later.
        """
        if (self.width, self.depth) != (other.width, other.depth):
            raise ValueError("only sketches with equal width and depth can merge")
        merged = CountMinSketch(self.width, self.depth)
        merged._table = [a + b for a, b in zip(self._table, other._table)]
        merged.total = self.total + other.total
        return merged

    @property
    def counter_count(self) -> int:
        return self.width * self.depth

    def error_bound(self) -> float:
        """The epsilon this width buys: e / width, as a share of total."""
        return math.e / self.width
