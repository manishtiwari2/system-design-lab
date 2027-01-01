# 33 · Transactional Outbox

> Persist domain state and its outgoing event in one local database transaction, then relay events asynchronously to avoid dual-write loss.

![Animated recording of the demo](../assets/demos/33-transactional-outbox.svg)

## The problem

An order service marks an order as `PAID` in its database and then publishes an `OrderPaid` event to a message broker so shipping can fulfill it. Because the database and the broker are two separate systems, a single atomic commit cannot span both. If the service crashes after committing to the database but before publishing to the broker—or if the broker times out—the order stays paid forever without ever being shipped.

## What the demo proves

`python demo.py` runs three deterministic experiments (`random.Random(42)`) across 1,000 orders:

1. **Dual-Write Without Outbox:** With a 5% crash rate between DB commit and broker publish, 41 of 1,000 orders (`4.1%`) are committed as `PAID` but never reach shipping (`orphaned=41`).
2. **Transactional Outbox + Relay:** Writing the order and an `OutboxEvent` in the same local commit lets the restarted relay drain every pending row, leaving `orphaned=0` and `pending=0`.
3. **Relay Crash & Idempotent Consumer:** When the relay crashes after publishing to the broker but before marking the row `PUBLISHED`, the next poll re-publishes it (`broker_deliveries=2`), and `ShippingService` deduplicates by `event_id` (`duplicates_ignored=1`).

<!-- demo-output:start -->
```text
== Part 1: Dual-Write Without Outbox (1,000 orders) ==
orders=1000, crashes=41, shipped=959, orphaned=41 (4.1%)

== Part 2: Transactional Outbox + Relay (1,000 orders) ==
orders=1000, crashes=41, shipped=1000, orphaned=0, pending=0

== Part 3: Relay Crash & Idempotent Consumer ==
relay error: relay crashed after broker publish, before ack
broker_deliveries=2, shipped=['ord-9001'], duplicates_ignored=1
```
<!-- demo-output:end -->

![Transactional Outbox architecture](../assets/33-transactional-outbox.svg)

## How it works

1. **Atomic local write:** `commit_order_with_outbox()` inserts the order into `orders` and appends an `OutboxEvent` (`status="PENDING"`) into `outbox` inside the same local ACID transaction. Either both commit or neither does.
2. **Asynchronous relay:** `OutboxRelay.drain()` reads `PENDING` rows, publishes them to `MessageBroker`, and marks them `PUBLISHED`. If the process crashes before `drain()` runs, the `PENDING` row survives in the database.
3. **At-least-once + idempotent consumer:** If the relay crashes *after* `broker.publish()` and *before* `mark_published()`, the next poll sends the event again. `ShippingService.handle()` tracks seen `event_id`s so duplicates are ignored safely.

## Trade-offs

- **Outbox vs. dual-write:** The outbox eliminates orphaned state without distributed locks or two-phase commit (2PC), at the cost of extra database writes, an outbox table to compact, and a small relay delay.
- **Polling vs. CDC (log tailing):** Polling `PENDING` rows is simple and works with any SQL database, while reading the database's write-ahead log (via Debezium) avoids polling load at the cost of operational complexity.

## The code

All in [outbox.py](outbox.py):

- [`CrashError`](outbox.py#L8-L9) and [`Order` / `OutboxEvent`](outbox.py#L12-L24): core records and simulated crash exception.
- [`OrderDatabase`](outbox.py#L27-L69): models both unsafe dual-write (`commit_order_only`) and atomic outbox commits (`commit_order_with_outbox`).
- [`MessageBroker`](outbox.py#L72-L78): records every delivered event, including retries.
- [`ShippingService`](outbox.py#L81-L94): idempotent consumer that deduplicates by `event_id`.
- [`OutboxRelay`](outbox.py#L97-L114): polls `PENDING` outbox events, publishes them, and marks them `PUBLISHED`.

## Run it

```bash
python demo.py
python -m unittest
```

## How it's done in production

- **Debezium (Change Data Capture)** tails PostgreSQL's WAL or MySQL's binlog and streams new `outbox` table inserts directly into Kafka with millisecond latency and zero polling queries.
- **Stripe & payment-order pipelines** pair local outbox rows with idempotent consumers (and saga compensations from [32 Saga Pattern](../32-saga-pattern/)) so a crash between database commit and event delivery never drops a charge or triggers a duplicate fulfillment.
- **Temporal & Kafka Connect** treat outbox publishing as at-least-once delivery and require downstream consumers to deduplicate on a unique `event_id`.

## Interview angle

1. "What is the dual-write problem?" When a service updates its local database and then publishes to a message broker, a crash or timeout between the two leaves the database updated without an event—or an event published for a rolled-back transaction. *Likely follow-up:* why not wrap both in a two-phase commit (2PC)? Many modern brokers (like Kafka) and databases don't share XA transactions, and 2PC hurts availability and latency.
2. "How does the Transactional Outbox pattern solve dual-writes?" You write the domain entity and an outbox event row in the same local ACID database transaction, then a separate relay reads the outbox table and publishes to the broker. *Likely follow-up:* what guarantees that both rows appear together? Local database atomicity—if the transaction rolls back, neither row exists.
3. "Polling publisher vs. transaction log tailing (CDC)?" Polling queries the outbox table on an interval, which is easy to build but adds read load and polling latency. Log tailing (e.g., Debezium) reads the database WAL asynchronously with lower latency and no polling queries, but adds CDC infrastructure. *Likely follow-up:* when do you pick polling? Early on or on low-volume services where operating Kafka Connect/Debezium isn't justified.
4. "What delivery guarantee does an outbox relay provide?" At-least-once delivery, because the relay can crash after publishing to the broker but before marking the outbox row as published. *Likely follow-up:* how do you prevent duplicate side effects? Make every downstream consumer idempotent using the event's unique ID.
5. "How do you keep the outbox table from growing forever?" Delete or archive `PUBLISHED` rows in batches (or partition by time and drop old partitions), or with CDC delete the outbox row immediately after inserting it since the WAL already captured the insert. *Likely follow-up:* why does immediate delete still work with CDC? Because the WAL records the `INSERT` event before the `DELETE` runs.
6. "How do you preserve event ordering per aggregate?" Include an `aggregate_id` (such as `order_id`) and a monotonic sequence number on each outbox row, and partition the broker topic by `aggregate_id`. *Likely follow-up:* what if the relay uses multiple concurrent workers? Workers must shard by `aggregate_id` so one order's events aren't reordered.
7. "How do Transactional Outbox and the Saga Pattern fit together?" A saga orchestrator or choreographed service uses the outbox to reliably emit step commands or domain events whenever a local saga step commits, preventing a saga from stalling mid-workflow after a crash. *Likely follow-up:* does the outbox replace compensating actions? No—the outbox ensures events aren't lost, while compensations undo earlier committed steps on business failures.
8. "What happens if an outbox event is malformed and the broker keeps rejecting it?" Without a retry cap, a poison event blocks or wastes relay capacity forever; route it to a dead-letter status after max attempts and alert an operator. *Likely follow-up:* should you drop it silently? Never—silently dropping an outbox event reintroduces lost state.

## Red flags

- Publishing to the broker *inside* an open database transaction (holding DB locks across network calls, and still risking a DB rollback after publish).
- Assuming at-most-once or exact-once delivery from an outbox relay without consumer idempotency.
- Letting the outbox table grow unbounded without a purge/partitioning strategy.
- Retrying a poison outbox row forever without a max-attempts limit or dead-letter queue.

## Challenges

Build these yourself in `outbox.py`, then run `python challenges.py`.

1. **Outbox compaction:** add `purge_published(keep_last=0)` to `OrderDatabase` to delete old `PUBLISHED` rows while keeping `PENDING` rows intact.
2. **Poison-event dead-lettering:** add `max_attempts` to `OutboxRelay` so an event whose broker publish keeps failing transitions to `DEAD_LETTER`.

## Go further

- Chris Richardson, [Pattern: Transactional outbox](https://microservices.io/patterns/data/transactional-outbox.html): atomic local writes, polling publisher, and transaction log tailing.
- Debezium Docs, [Outbox Event Router](https://debezium.io/documentation/reference/stable/transformations/outbox-event-router.html): streaming outbox inserts from the database WAL to Kafka.
- Kamil Grzybek, [The Outbox Pattern](https://www.kamilgrzybek.com/blog/posts/the-outbox-pattern): practical implementation notes, idempotent receivers, and cleanup.
