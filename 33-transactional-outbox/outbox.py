"""Transactional Outbox: atomic DB + event write with an at-least-once relay."""

from __future__ import annotations

from dataclasses import dataclass


class CrashError(RuntimeError):
    """Simulated crash between a database commit and message publication."""


@dataclass
class Order:
    order_id: str
    amount: int
    status: str = "PAID"


@dataclass
class OutboxEvent:
    event_id: str
    aggregate_id: str
    event_type: str
    payload: dict[str, int | str]
    status: str = "PENDING"


class OrderDatabase:
    """In-memory order store with a co-located transactional outbox table."""

    def __init__(self) -> None:
        self.orders: dict[str, Order] = {}
        self.outbox: list[OutboxEvent] = []
        self._seq = 0

    def commit_order_only(self, order_id: str, amount: int) -> Order:
        """Dual-write path: commit only the order row, leaving publishing separate."""
        order = Order(order_id=order_id, amount=amount)
        self.orders[order_id] = order
        return order

    def commit_order_with_outbox(
        self,
        order_id: str,
        amount: int,
        *,
        fail_before_commit: bool = False,
    ) -> tuple[Order, OutboxEvent]:
        """Outbox path: persist the order and its event in one atomic commit."""
        if fail_before_commit:
            raise CrashError("local transaction aborted before commit")
        self._seq += 1
        order = Order(order_id=order_id, amount=amount)
        event = OutboxEvent(
            event_id=f"evt-{self._seq}",
            aggregate_id=order_id,
            event_type="OrderPaid",
            payload={"order_id": order_id, "amount": amount},
        )
        self.orders[order_id] = order
        self.outbox.append(event)
        return order, event

    def pending_events(self) -> list[OutboxEvent]:
        return [ev for ev in self.outbox if ev.status == "PENDING"]

    def mark_published(self, event_id: str) -> None:
        for ev in self.outbox:
            if ev.event_id == event_id:
                ev.status = "PUBLISHED"
                return


class MessageBroker:
    """Message broker recording every published event (including duplicates)."""

    def __init__(self) -> None:
        self.deliveries: list[OutboxEvent] = []

    def publish(self, event: OutboxEvent) -> None:
        self.deliveries.append(event)


class ShippingService:
    """Downstream consumer that deduplicates deliveries by event_id."""

    def __init__(self) -> None:
        self.shipped_orders: list[str] = []
        self._seen_events: set[str] = set()
        self.duplicates_ignored = 0

    def handle(self, event: OutboxEvent) -> bool:
        if event.event_id in self._seen_events:
            self.duplicates_ignored += 1
            return False
        self._seen_events.add(event.event_id)
        self.shipped_orders.append(event.aggregate_id)
        return True


class OutboxRelay:
    """Polls pending outbox rows, publishes to the broker, and marks them sent."""

    def __init__(self, db: OrderDatabase, broker: MessageBroker) -> None:
        self.db = db
        self.broker = broker

    def drain(self, *, crash_before_ack: bool = False) -> tuple[int, int]:
        """Publish all pending events; return (broker_publishes, marked_published)."""
        published = 0
        acked = 0
        for event in self.db.pending_events():
            self.broker.publish(event)
            published += 1
            # A crash here leaves the row PENDING so the next poll retries it.
            if crash_before_ack:
                raise CrashError("relay crashed after broker publish, before ack")
            self.db.mark_published(event.event_id)
            acked += 1
        return published, acked
