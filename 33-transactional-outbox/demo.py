"""Run three Transactional Outbox experiments:
1. Dual-write without outbox across 1,000 orders with random crashes.
2. Transactional outbox + relay across 1,000 orders with the same crash rate.
3. Relay crash after broker publish, showing at-least-once delivery + deduplication.
"""

from __future__ import annotations

import random

from outbox import (
    CrashError,
    MessageBroker,
    OrderDatabase,
    OutboxEvent,
    OutboxRelay,
    ShippingService,
)

TOTAL_ORDERS = 1_000
CRASH_RATE = 0.05


def part_1_dual_write_without_outbox() -> None:
    print("== Part 1: Dual-Write Without Outbox (1,000 orders) ==")
    rng = random.Random(42)
    db = OrderDatabase()
    broker = MessageBroker()
    shipping = ShippingService()
    crashes = 0

    for i in range(1, TOTAL_ORDERS + 1):
        order_id = f"ord-{i:04d}"
        db.commit_order_only(order_id, amount=50)
        if rng.random() < CRASH_RATE:
            crashes += 1
            continue
        ev = OutboxEvent(f"evt-{i}", order_id, "OrderPaid", {"order_id": order_id})
        broker.publish(ev)
        shipping.handle(ev)

    orphaned = len(db.orders) - len(shipping.shipped_orders)
    pct = orphaned / len(db.orders) * 100
    print(
        f"orders={len(db.orders)}, crashes={crashes}, "
        f"shipped={len(shipping.shipped_orders)}, orphaned={orphaned} ({pct:.1f}%)"
    )


def part_2_transactional_outbox() -> None:
    print("\n== Part 2: Transactional Outbox + Relay (1,000 orders) ==")
    rng = random.Random(42)
    db = OrderDatabase()
    broker = MessageBroker()
    relay = OutboxRelay(db, broker)
    shipping = ShippingService()
    crashes = 0

    for i in range(1, TOTAL_ORDERS + 1):
        order_id = f"ord-{i:04d}"
        db.commit_order_with_outbox(order_id, amount=50)
        if rng.random() < CRASH_RATE:
            crashes += 1
            continue
        relay.drain()

    # After any crash, a restarted relay drains remaining PENDING outbox rows.
    relay.drain()
    for ev in broker.deliveries:
        shipping.handle(ev)

    orphaned = len(db.orders) - len(shipping.shipped_orders)
    print(
        f"orders={len(db.orders)}, crashes={crashes}, "
        f"shipped={len(shipping.shipped_orders)}, orphaned={orphaned}, "
        f"pending={len(db.pending_events())}"
    )


def part_3_relay_crash_and_idempotent_consumer() -> None:
    print("\n== Part 3: Relay Crash & Idempotent Consumer ==")
    db = OrderDatabase()
    broker = MessageBroker()
    relay = OutboxRelay(db, broker)
    shipping = ShippingService()

    db.commit_order_with_outbox("ord-9001", amount=120)
    try:
        relay.drain(crash_before_ack=True)
    except CrashError as exc:
        print(f"relay error: {exc}")

    # Restarted relay re-publishes the still-PENDING row; consumer deduplicates.
    relay.drain()
    for ev in broker.deliveries:
        shipping.handle(ev)

    print(
        f"broker_deliveries={len(broker.deliveries)}, "
        f"shipped={shipping.shipped_orders}, "
        f"duplicates_ignored={shipping.duplicates_ignored}"
    )


if __name__ == "__main__":
    part_1_dual_write_without_outbox()
    part_2_transactional_outbox()
    part_3_relay_crash_and_idempotent_consumer()
