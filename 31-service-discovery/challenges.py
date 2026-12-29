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
        i1 = reg.register("orders", "o1", "10.0.0.1", 8000)
        i2 = reg.register("orders", "o2", "10.0.0.2", 8000)
        self.assertTrue(hasattr(i1, "draining"), "Instance needs a `draining` attribute")
        i1.draining = True
        found = [inst.instance_id for inst in reg.discover("orders")]
        self.assertEqual(found, ["o2"])
        self.assertEqual(i2.draining, False)

    def test_zone_aware_routing(self) -> None:
        """Challenge 2: prefer instances in the caller's zone, falling back to other zones
        only when no healthy instances exist in the local zone."""
        now = 0.0
        reg = ServiceRegistry(lambda: now)
        local = reg.register("orders", "o1", "10.0.0.1", 8000)
        remote = reg.register("orders", "o2", "10.0.1.1", 8000)
        self.assertTrue(hasattr(local, "zone"), "Instance needs a `zone` attribute")
        local.zone = "us-east-1a"
        remote.zone = "us-east-1b"

        local_only = reg.discover("orders", zone="us-east-1a")
        self.assertEqual([i.instance_id for i in local_only], ["o1"])

        reg.set_healthy("orders", "o1", False)
        fallback = reg.discover("orders", zone="us-east-1a")
        self.assertEqual([i.instance_id for i in fallback], ["o2"])


if __name__ == "__main__":
    unittest.main()
