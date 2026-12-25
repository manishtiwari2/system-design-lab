# Design 06 · Notification Service

A notification service sends the message and stays out of the way: a password-reset code must arrive, a receipt must arrive once, and when one provider has a bad afternoon, nothing else should notice. The trouble is that a provider that is down doesn't fail quickly. It makes every call wait for a timeout, and the workers waiting are the same workers that send everything else. This design runs that outage and shows the three things that contain it: a circuit breaker per provider, retries that wait, and an idempotency key that makes every retry the same message.

It's the runnable companion to the [notification service mock interview](../../interviews/06-notification-service.md). Read that for the full 45-minute answer (priorities, preferences, delivery webhooks, follow-ups); run this to see the core of it work.

## The design

![A producer sends a notification with an idempotency key to the notifications API, which drops retries it has already seen and puts the notification ID on a queue. Workers take IDs from the queue and call the provider for the notification's channel through that provider's circuit breaker. A call that times out waits on a retry list with backoff and jitter and then goes back on the queue; after six failures it goes to the dead letters, where a person looks at it. When a provider is down its breaker opens, so workers fail fast and park its jobs instead of waiting, and the other channel keeps flowing. The notification ID is the provider's idempotency key on every attempt.](../../assets/designs/06-notification-service.svg)

Two ideas carry the whole design: **never wait on a provider you already know is down**, and **every retry of a notification, at every hop, must be recognisable as the same notification.**

- **Notify:** the producer sends an **idempotency key** (one per order) and reuses it when a reply is lost. The API stores the first answer for each key and returns it for every repeat, so a retry never creates a second notification. It puts the notification's ID on the queue and returns at once: sending happens off the request path.
- **Send:** a worker takes an ID, asks that channel's **circuit breaker** for permission, and calls the **provider** (the company that really sends the SMS or email), passing the *notification's own ID* as the provider's idempotency key. A provider that has already seen that key sends nothing new. The worker acks the job only after that.
- **Fail:** a call that gets no answer costs the worker the whole 2-second timeout. The notification then waits on a **retry list** for a backoff-and-jitter delay and goes back on the queue. After six attempts it goes to the **dead letters**: notifications we gave up on, kept for a person to look at, not thrown away.
- **Protect:** once a provider's calls keep failing, its breaker opens. Workers that pick up one of its jobs don't call the provider, don't use up an attempt, and don't wait: they park the job for the breaker's open time and take the next one.

## Built from three chapters

Nothing here is re-implemented. Each part is imported, unchanged, from the chapter that teaches it:

| Part | Chapter | Its job in this design |
|---|---|---|
| Retry deduplication and backoff | [13](../../13-idempotency-and-retries/) | The API runs each request once per idempotency key, and refuses the same key with a different channel. Each notification's retry delays come from `backoff_delays` (exponential, capped, with full jitter) |
| The queue and the dead letters | [06](../../06-message-queue/) | At-least-once delivery: a job that isn't acked within 30 seconds is handed out again. The dead letters are a second queue |
| One breaker per provider | [07](../../07-circuit-breaker/) | Counts failures over the last 10 calls, opens at 50%, and lets trial calls through after 5 seconds |

The provider simulation, the worker and the retry list are this design's own code, because they are the design.

## The code

All in [notification_service.py](notification_service.py), 150 lines:

- [Lines 29 to 34](notification_service.py#L29-L34) put the three chapter folders on the import path and import them. If a chapter fixes a bug, this design gets the fix too.
- [`Provider.send`](notification_service.py#L57-L66): the simulated provider. A call during the outage window is lost and sends nothing. Otherwise it sends, unless it has already seen this key, and then 10% of the time the reply is lost: the message went out and the caller never hears. The caller can't tell those two timeouts apart.
- [`notify`](notification_service.py#L89-L94) and [`_create`](notification_service.py#L96-L104): the API runs `_create` through chapter 13's store, so a retry gets the same notification ID. `_create` also plans the notification's retry delays up front, then queues it.
- [`work`](notification_service.py#L112-L150): the worker. When the breaker is open, [lines 126 to 128](notification_service.py#L126-L128) are the point of the design: no call, no attempt spent, the job parked, the worker free at once. The key decision for retries is [line 133](notification_service.py#L133): the provider key is the notification ID, the same on every attempt. A timeout sends the job to the retry list ([line 143](notification_service.py#L143)) or, on the sixth failure, to the dead letters ([line 141](notification_service.py#L141)). A worker that dies after sending, before [the ack](notification_service.py#L148), leaves the job to come back, and the key stops the second send.

## Run it

```bash
python demo.py
python -m unittest
```

The demo is a simulation: the providers are objects, the network is method calls that may fail, time is a simulated clock, and every outage, loss and crash comes from a fixed seed. Real output:

![Animated recording of python demo.py](../../assets/demos/designs/06-notification-service.svg)

The same output as text:

<!-- demo-output:start -->
```text
SIMULATION: an in-memory notification service built from chapters 06, 07 and 13

[1/3] 1,200 notifications in 60 s, half SMS and half email, 8 workers shared by both.
      The SMS provider is down from second 20 to 40: every call waits 2 s, then times out.
      retry policy                   email p95  SMS p95  calls to the  worker s    dead
                                         delay    delay dead provider   waiting letters
      retry at once                      12.8s    18.1s            80      160s       1
      backoff and jitter                 12.5s    18.3s            80      160s       0
      backoff, jitter and breaker         0.0s    20.0s             8       16s       0

[2/3] What the SMS breaker did in the last run:
      second  20.4: closed -> open (5 of last 10 calls failed)
      second  25.4: open -> half-open (5 s passed)
      second  25.4: half-open -> open (trial call failed)
      second  30.4: open -> half-open (5 s passed)
      second  30.4: half-open -> open (trial call failed)
      second  35.4: open -> half-open (5 s passed)
      second  35.4: half-open -> open (trial call failed)
      second  40.4: open -> half-open (5 s passed)
      second  40.4: half-open -> closed (2 trial calls succeeded)

[3/3] No outage, but 10% of the provider's replies and 15% of the API's replies are lost,
      and 5% of the time a worker dies after sending, before it acks.
      idempotency keys            messages sent  orders messaged 2+ times
      none                                1,635                       310
      producer to API only                1,404                       176
      producer to API to provider          1,200                         0

RESULT: with the SMS provider down, email p95 delay was 12.8 s with retries alone and
        0.0 s behind a breaker, which spent 16 s of worker time waiting instead of 160 s.
        Orders messaged twice: 310 without keys, 176 with keys at the API alone,
        0 with the key passed on to the provider.
```
<!-- demo-output:end -->

What to notice:

- **Part 1: a dead provider slows the other channel too.** Email is healthy, but with retries alone the slowest 5% of emails waited 12.8 s or more (the p95 delay): 160 seconds of worker time went on SMS timeouts, and the workers doing the waiting are shared by both channels. Behind a breaker email's p95 delay is 0.0 s, and the workers spent 16 seconds waiting, not 160. Calls to the dead provider fell from 80 to 8.
- **Part 1: a retry that doesn't wait isn't a retry.** The one dead letter in the first row is a notification whose six attempts all failed at second 20.05, on six different workers, before the provider could possibly recover. Waiting between attempts spread them out, and nothing was dead-lettered. This simulation's provider can't be overloaded by retries, so it can't show the other reason for jitter: a recovering provider shouldn't be hit by every client at the same instant.
- **Part 1: the breaker isn't free.** Notifications for the dead provider wait for the breaker too: the SMS p95 delay is 20.0 s, against 18.3 s with backoff alone. A breaker moves the cost from the healthy channel to the broken one, and from wasted worker time to a deliberate delay.
- **Part 2: it probes, then recovers by itself.** The breaker opened at second 20.4, after 5 of the last 10 calls failed. Every 5 seconds it let one trial call through, and each failed, which re-opened it. At 40.4, 0.4 s after the outage ended, two trial calls succeeded and it closed. Those 3 trial calls and the first 5 failures are the 8 calls to the dead provider.
- **Part 3: a key that stops at the API is half a fix.** With no keys, the producer's retries and the workers' retries both made messages: 1,635 for 1,200 orders, 310 orders messaged twice or more. Keys at the API stop the producer's duplicates, but 176 orders were still messaged twice, because the *worker's* retries reached the provider as new requests. Only when the notification ID went all the way to the provider did it reach 0. Every hop that can retry needs the key.
- **Why one queue and one worker pool?** The mock interview recommends a queue per channel and priority, and that is the better production design: it isolates channels from each other. This design uses a single pool on purpose, so one provider's outage can reach everything and the demo can measure it. Separate queues would protect email, but SMS workers would still sit through 2-second timeouts and the dead provider would still be hammered. The breaker is the fix for that, with or without separate queues.

## Predict, then run

Change one line in [demo.py](demo.py), write down what you expect, then run it. Each answer quotes the real output, and CI re-runs every experiment, so the answers can't go stale.

1. **`OUTAGE = 20.0, 22.0`**: the provider is down for 2 seconds instead of 20. Does the breaker still win?
   <details><summary>Answer</summary>

   <!-- predict: OUTAGE = 20.0, 40.0 => OUTAGE = 20.0, 22.0 -->
   ```text
   retry at once                       0.0s     0.0s             8       16s       1
   backoff and jitter                  0.0s     0.0s             8       16s       0
   backoff, jitter and breaker         0.0s     5.0s             5       10s       0
   ```
   It saves 6 seconds of worker waiting, but SMS is now *slower* with the breaker: its p95 delay is 5.0 s against 0.0 s. A breaker stays open for its full open time, even if the provider recovered a moment after it tripped, so a short blip costs the broken channel one open period. Also look at the first row: even a 2-second blip dead-letters a notification when retries don't wait.
   </details>

2. **`open_seconds=0.5`**: the breaker re-checks the provider ten times as often. Better?
   <details><summary>Answer</summary>

   <!-- predict: open_seconds=5.0 => open_seconds=0.5 -->
   ```text
   backoff, jitter and breaker         0.0s    18.2s            44       88s       0
   ```
   Faster recovery, less protection: SMS p95 falls from 20.0 s to 18.2 s, but calls to the dead provider rise from 8 to 44 and worker waiting from 16 s to 88 s. The open time is a dial between "protect the workers" and "notice the recovery quickly". Email is unaffected either way.
   </details>

3. **`WORKERS = 2`**: a much smaller pool. Does the breaker still protect email?
   <details><summary>Answer</summary>

   <!-- predict: WORKERS = 8 => WORKERS = 2 -->
   ```text
   retry at once                      17.2s    18.2s            20       40s       0
   backoff, jitter and breaker         3.2s    23.9s             8       16s       0
   ```
   Mostly: email's p95 delay falls from 17.2 s to 3.2 s, but not to 0. A breaker only opens after five failed calls, and with two workers those timeouts hold up most of the pool while email waits behind them. The smaller the pool, the more a single dead provider costs before the breaker reacts.
   </details>

4. **`LOST_REPLIES = 0.0`**: the provider never loses a reply. Are keys at the API enough now?
   <details><summary>Answer</summary>

   <!-- predict: LOST_REPLIES = 0.1 => LOST_REPLIES = 0.0 -->
   ```text
   producer to API only                1,264                        60
   ```
   No: 60 orders are still messaged twice. Workers still die after sending and before the ack, and when the job comes back, a new key asks the provider for a new message. Any failure between "sent" and "acked" needs the provider key, not just a reliable network.
   </details>

## How it's done in production

- **Retries make overload worse, so retry in one place.** Marc Brooker's [Timeouts, retries and backoff with jitter](https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/) (Amazon Builders' Library) explains that when failures come from overload, retries add load and delay recovery, and that retrying at every layer of a stack multiplies attempts. Backoff with a cap and jitter spreads retries out, and limiting the total number of retries matters too.
- **A breaker isn't the only answer.** The same article prefers a local token bucket that limits retries over a circuit breaker, because breakers make a system's behaviour harder to test and can slow recovery. Chapter 07 and this design use the breaker; a retry budget is the main alternative, and the open-time experiment above is the slow-recovery cost it mentions.
- **Why a breaker helps workers.** Martin Fowler's [CircuitBreaker](https://martinfowler.com/bliki/CircuitBreaker.html) describes the failure this demo measures: calls that hang until a timeout tie up the callers' resources, and a tripped breaker returns an error at once instead and keeps load off the struggling server.
- **Giving up is a setting.** Amazon SQS's [dead-letter queues](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-dead-letter-queues.html) move a message to a separate queue once it has been received `maxReceiveCount` times without being deleted, and let you examine those messages and move them back (redrive) once the cause is fixed. This design's six attempts are that number.

## What this design leaves out

Each of these is a good interview follow-up, and most have a chapter:

- **Queues per channel and priority.** Covered above: a real service isolates a 2FA code from a marketing blast. The [mock interview](../../interviews/06-notification-service.md) has the layout.
- **A backup provider.** When a breaker opens, this design parks the job. A second SMS provider could take it instead, which is the interview's first answer to "a provider goes down".
- **A durable retry list.** The retry list lives in memory here, so a crashed process loses its waiting retries. A real one is a delay queue or a table with a "send at" column.
- **A breaker per worker process.** The simulation shares one breaker per provider between all workers. Real workers each run their own and learn about an outage separately, or share health through a common store.
- **Providers without idempotency keys.** Not every provider accepts one. Without it the safe options are a lookup before each resend or accepting the occasional duplicate; check what yours offers.
- **Delivery, not acceptance.** Here "sent" means the provider accepted the message. Whether it reached the phone arrives later by webhook, out of order ([chapter 23](../../23-stream-windowing/)).
- **Opt-outs and rate limits.** Check preferences at send time, and keep to each provider's rate limit with a token bucket ([chapter 01](../../01-rate-limiter/)).

## Go further

- [Amazon Builders' Library: Timeouts, retries and backoff with jitter](https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/): why retries need a cap, jitter and a limit, and the case for a retry budget.
- [Martin Fowler: CircuitBreaker](https://martinfowler.com/bliki/CircuitBreaker.html): the pattern, and the thread-pool exhaustion it prevents.
- [Amazon SQS: dead-letter queues](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-dead-letter-queues.html): `maxReceiveCount` and redrive.
- [Chapter 06](../../06-message-queue/), [chapter 07](../../07-circuit-breaker/) and [chapter 13](../../13-idempotency-and-retries/): the three parts this design imports.
