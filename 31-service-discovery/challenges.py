"""Challenges for Chapter 31: Service Discovery.

Run `python challenges.py` to test your solutions.
"""

from __future__ import annotations

import unittest

from discovery import Instance, ServiceRegistry


class ChallengeTest(unittest.TestCase):
    def test_graceful_drain(self) -> None:
        """Challenge 1: add a `draining` flag to Instance so draining instances are
        excluded from discover() before deregistering."""
        now = 0.0
        reg = ServiceRegistry(lambda: now)
        inst = reg.register("orders", "o1", "10.0.0.1", 8000)
        self.assertTrue(hasattr(inst, "draining"), "Instance needs a `draining` attribute")

    def test_zone_aware_routing(self) -> None:
        """Challenge 2: prefer instances in the caller's zone, falling back to other zones
        only when no healthy instances exist in the local zone."""
        inst = Instance("o1", "orders", "10.0.0.1", 8000)
        self.assertTrue(hasattr(inst, "zone"), "Instance needs a `zone` attribute")


if __name__ == "__main__":
    unittest.main()
