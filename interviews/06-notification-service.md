# Mock Interview 6 · Design a Notification Service

> "Design a service that sends email, SMS and push notifications for all our products."

Want to see the core of this design run? [Design 06: notification service](../designs/06-notification-service/) takes down the SMS provider for 20 seconds and shows why email still goes out behind a circuit breaker, why retries must wait, and why the notification ID must reach the provider as its idempotency key.

## 1. Clarify (5 min)

- **Channels?** *Email, SMS, mobile push, each through an external provider.*
- **Volume?** *Assume 100 million notifications a day, with 5x peaks (a marketing blast).*
- **Priorities?** *Password resets and 2FA codes must go out within seconds; marketing can wait.*
- **Guarantees?** *Don't lose notifications, avoid duplicates, respect user opt-outs.*

## 2. Estimate (5 min)

- **Average:** 100 million / 86,400 s is about **1,160 per second**. **Peak:** about **5,800 per second**.
- **Providers have rate limits** and fail independently: the design must absorb bursts and outages.

## 3. API and data (5 min)

- `POST /notifications {user_id, template, channel, priority, idempotency_key}`
- `preferences(user_id, channel, opted_in)`, `deliveries(notification_id, status, attempts)`

## 4. High-level design (10 min)

```
producers --> notification API --> topic --> queue: email-urgent / email-bulk / sms / push
                                               |
                                               v
                                      channel workers --(breaker)--> provider APIs
                                               |
                                               +--> dead-letter queue (after N failures)
```

## 5. Deep dives (15 min)

**Queues, fan-out and priorities.** ([chapter 06](../06-message-queue/))
Separate queues per channel *and* priority, so a 50-million-email blast never delays a 2FA code. Use a topic to fan one event out to several channels. A worker crash is safe because unacknowledged messages reappear, but that means duplicates, so dedupe by notification ID. Poison messages (a malformed template) go to a dead-letter queue instead of looping forever.

**Retries without making it worse.** ([chapter 13](../13-idempotency-and-retries/))
When a provider blips, retry with exponential backoff and jitter. Without jitter, every worker retries at the same instant: 1,000 requests in the same 10 ms in the chapter 13 demo.

**A provider goes down.** ([chapter 07](../07-circuit-breaker/))
Put a circuit breaker on each provider. When it opens, fail fast and switch to a backup provider, or park messages until it recovers, instead of tying up every worker on 2-second timeouts. In the chapter 07 demo, a breaker turned 73 slow timeouts into instant failures.

**Respecting provider limits.** ([chapter 01](../01-rate-limiter/))
Token buckets per provider keep you under their rate limits, and per user so a bug can't text one person 500 times.

**"The user never got the code. Where did it go?"** ([chapter 24](../24-distributed-tracing/))
Put the trace context in every queue message, so the API call, the queue hop, the worker and the provider call form one trace. One component that drops it breaks the picture: in the chapter 24 demo, a single service not forwarding `traceparent` split one request into two unrelated traces. Keep every trace with an error (tail sampling), since those are exactly the ones support will ask about.

## 6. Follow-ups you'll get

1. **"How do you avoid sending the same email twice?"** An idempotency key per logical notification, checked before sending, plus at-least-once delivery from the queue.
2. **"A user opts out mid-blast."** Check preferences at send time, not at enqueue time.
3. **"How do you know delivery worked?"** Store provider message IDs and process delivery and bounce webhooks back into `deliveries`. Webhooks arrive late and out of order, so build delivery-rate dashboards by when the delivery happened, not when the webhook arrived ([chapter 23](../23-stream-windowing/)): in the chapter 23 demo, counting by arrival time put 3,148 of 31,920 events in the wrong minute. Wait a little before publishing each minute, and accept late events as corrections.
4. **"Scheduled notifications?"** A scheduler enqueues them when due ([mock interview 8](08-job-scheduler.md)).

## 7. Red flags interviewers notice

- One shared queue, so marketing blasts delay security codes.
- Synchronous sending inside the producer's request.
- Retries with no backoff, no jitter and no dead-letter queue.
- No mention of user preferences or opt-outs.
