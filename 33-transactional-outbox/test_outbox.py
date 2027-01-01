"""Unit tests for Chapter 33: Transactional Outbox."""

from __future__ import annotations

import random
import unittest

from outbox import (
    CrashError,
    MessageBroker,
    OrderDatabase,
    OutboxRelay,
    ShippingService,
)


class TransactionalOutboxTest(unittest.TestCase):
    def test_atomic_commit_writes_order_and_pending_outbox_event(self) -> None:
        db = OrderDatabase()
        order, event = db.commit_order_with_outbox("ord-1", amount=75)
        self.assertEqual(order.status, "PAID")
        self.assertIn("ord-1", db.orders)
        self.assertEqual(len(db.pending_events()), 1)
        self.assertEqual(event.aggregate_id, "ord-1")
        self.assertEqual(event.status, "PENDING")

    def test_aborted_commit_writes_neither_order_nor_outbox_event(self) -> None:
        db = OrderDatabase()
        with self.assertRaises(CrashError):
            db.commit_order_with_outbox("ord-2", amount=50, fail_before_commit=True)
        self.assertEqual(db.orders, {})
        self.assertEqual(db.outbox, [])

    def test_relay_drain_marks_events_published_and_skips_them_next_poll(self) -> None:
        db = OrderDatabase()
        broker = MessageBroker()
        relay = OutboxRelay(db, broker)
        db.commit_order_with_outbox("ord-3", amount=20)

        self.assertEqual(relay.drain(), (1, 1))
        self.assertEqual(db.pending_events(), [])
        self.assertEqual(relay.drain(), (0, 0))
        self.assertEqual(len(broker.deliveries), 1)

    def test_relay_crash_before_ack_is_recovered_with_idempotent_consumer(self) -> None:
        db = OrderDatabase()
        broker = MessageBroker()
        relay = OutboxRelay(db, broker)
        shipping = ShippingService()
        db.commit_order_with_outbox("ord-4", amount=90)

        with self.assertRaises(CrashError):
            relay.drain(crash_before_ack=True)
        self.assertEqual(len(db.pending_events()), 1)

        relay.drain()
        for ev in broker.deliveries:
            shipping.handle(ev)

        self.assertEqual(len(broker.deliveries), 2)
        self.assertEqual(shipping.shipped_orders, ["ord-4"])
        self.assertEqual(shipping.duplicates_ignored, 1)

    def test_seeded_1000_orders_have_zero_orphans_with_outbox(self) -> None:
        rng = random.Random(42)
        db = OrderDatabase()
        broker = MessageBroker()
        relay = OutboxRelay(db, broker)
        shipping = ShippingService()

        for i in range(1, 1001):
            db.commit_order_with_outbox(f"ord-{i}", amount=10)
            if rng.random() >= 0.05:
                relay.drain()

        relay.drain()
        for ev in broker.deliveries:
            shipping.handle(ev)

        self.assertEqual(len(db.orders), 1000)
        self.assertEqual(len(shipping.shipped_orders), 1000)
        self.assertEqual(db.pending_events(), [])
        self.assertEqual(shipping.duplicates_ignored, 0)


if __name__ == "__main__":
    unittest.main()
