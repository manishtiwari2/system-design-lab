# Runnable designs

The chapters each teach one building block. A design wires several of them together into one service and runs it under traffic, so you can watch a whole interview answer work, not just its parts.

Every design imports its chapters unchanged: nothing is copied or re-implemented. Like the chapters, each one has a demo whose real output is in its README, and tests.

| # | Design | Built from | What the demo shows |
|---|---|---|---|
| 01 | [URL shortener](01-url-shortener/) | 01, 02, 03, 05 | 85% of 100,000 redirects never reach the database; a new cache server raises database reads 51% with a hash ring and 179% with `hash % N`; a scraper's 10,000 guesses find 0 links |
| 02 | [Chat app](02-chat-app/) | 06, 13 | Clocks 80 ms apart misorder 11.6% of replies, sequence numbers 0; lost replies make 495 duplicate messages without a `client_message_id`, 0 with one; 100 crash-prone phones all show every message once, in order |
| 03 | [Payment system](03-payment-system/) | 06, 13, 14 | 525 of 2,000 orders charged more than once without idempotency keys, 188 with keys at the API only, 0 with the same key passed to the card provider; calling a timeout a failure charges 93 customers for failed orders; reconciliation refunds all 732 extra charges |
| 04 | [News feed](04-news-feed/) | 02, 06 | Pushing to every follower falls 158 s behind because of a few celebrities; pulling reads 25.5 post lists per timeline; the hybrid has no lag with 10% of push's writes and 49% of pull's reads, and all three show 10,000 of 10,000 users the same timeline |
| 05 | [Key-value store you can't break](05-kv-store/) | 03, 13, 18 | 50 seeded runs of crashes and partitions, and a linearizability checker finds 50 of 50 runs correct; reads from a leader's own copy fail 29 runs and skipping retry dedupe fails 9, each with a proof of at most 3 requests |
| 06 | [Notification service](06-notification-service/) | 06, 07, 13 | With the SMS provider down for 20 s, email's p95 delay is 12.8 s with retries alone and 0.0 s behind a circuit breaker, which cuts worker time lost to timeouts from 160 s to 16 s; 310 of 1,200 orders get a duplicate message without idempotency keys, 176 with keys at the API only, 0 with the notification ID passed to the provider |
| 07 | [Nearby drivers](07-nearby-drivers/) | 12, 16 | Searching 9 geohash cells checks 244 of 4,735 drivers and gives 500 of 500 riders the right list; asking only the rider's own shard gets 17 wrong; trusting arrival order leaves 276 drivers in an old place and shows 19 who had left; splitting by geohash prefix asks 1.08 shards per search, by hash 4.36 |
| 08 | [Job scheduler](08-job-scheduler/) | 06, 09, 13 | 368 crashes in 2,400 runs: 0 lost and 0 applied twice; saving the next run time before queueing loses 57 runs, acknowledging before the job loses 125, and leaving out run keys applies 185 twice; spreading 2,000 hourly jobs over 10 minutes cuts an urgent job's wait from 190 s to 0 |
| 09 | [Coordination service](09-coordination-service/) | 09, 18 | With asynchronous replication, 57 of 200 failovers give one lock to two clients, with Raft 0; nodes that end leases by their own clocks disagree in 200 of 200 runs, by the time in the log in 0; a client frozen past its lease overwrites a file unless the storage checks its token |

Each design pairs with a [mock interview](../interviews/): the interview gives the full 45-minute answer, and the design runs its core.
