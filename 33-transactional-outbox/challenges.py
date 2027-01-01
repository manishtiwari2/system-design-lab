"""Challenges for Chapter 33: Transactional Outbox.

Run `python challenges.py` to test your solutions.
"""

from __future__ import annotations

import unittest

from outbox import MessageBroker, OrderDatabase, OutboxEvent, OutboxRelay


class ChallengeTest(unittest.TestCase):
    def test_purge_published_compacts_outbox_without_touching_pending(self) -> None:
        """Challenge 1: add `purge_published(keep_last=0)` to OrderDatabase to
        delete old PUBLISHED rows while keeping PENDING rows intact."""
        db = OrderDatabase()
        self.assertTrue(
            hasattr(db, "purge_published"),
            "OrderDatabase needs a `purge_published` method",
        )
        for i in range(1, 5):
            _, ev = db.commit_order_with_outbox(f"ord-{i}", amount=10)
            if i <= 3:
                db.mark_published(ev.event_id)

        removed = db.purge_published(keep_last=1)
        self.assertEqual(removed, 2)
        statuses = [ev.status for ev in db.outbox]
        self.assertEqual(statuses, ["PUBLISHED", "PENDING"])

    def test_relay_dead_letters_poison_events_after_max_attempts(self) -> None:
        """Challenge 2: add `max_attempts` to OutboxRelay so an event whose
        broker publish keeps failing transitions to status 'DEAD_LETTER'."""

        class FailingBroker(MessageBroker):
            def publish(self, event: OutboxEvent) -> None:
                raise RuntimeError("broker rejected poison payload")

        db = OrderDatabase()
        db.commit_order_with_outbox("ord-poison", amount=10)
        relay = OutboxRelay(db, FailingBroker(), max_attempts=2)

        relay.drain()
        self.assertEqual(db.outbox[0].status, "PENDING")
        relay.drain()
        self.assertEqual(db.outbox[0].status, "DEAD_LETTER")


if __name__ == "__main__":
    unittest.main()
