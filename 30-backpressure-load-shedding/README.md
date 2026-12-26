# 30 · Backpressure and load shedding

> More requests arrive than you can finish. Decide what happens to the extra ones, before an endless queue decides for you.

![A service that finishes 100 requests a second gets 150 for 20 seconds. With no queue limit, 944 requests pile up and 6,195 of 9,426 answers come too late. Refusing when 30 are waiting refuses 914 and leaves none late. Holding callers refuses none and leaves none late, but blocks one caller for 9.1 seconds](../assets/30-backpressure-load-shedding.svg)

## The problem

Your service has 10 workers and each request takes 0.1 seconds, so it can finish 100 requests a second. Normally 80 arrive. Then a sale starts, and for 20 seconds you get 150.

Nothing crashes. The extra 50 a second wait in a queue, which seems harmless. But callers give up after 1 second, and within 2 seconds the wait is longer than that. From then on, every request waits its turn, gets processed in full, and is answered to someone who has already left. Your workers are 100% busy and useful to nobody.

The sale traffic ends after 20 seconds. The queue doesn't. In this chapter's demo, answers go on arriving too late for another 45 seconds, long after traffic is back to normal.

## How it works

**Capacity** is how many requests a service can finish per second: workers divided by the time each request takes. When more arrive than that, you're in **overload**, and the extra requests have to go somewhere. There are only three choices:

- **Let them queue without a limit.** It's what you get if you don't decide. Nobody is refused, but the wait grows for as long as the overload lasts.
- **Refuse some. This is load shedding.** When the queue is full, answer "no" straight away. The caller can try another server, show something simpler, or come back later. The requests you do accept are answered quickly.
- **Make callers wait before they send. This is backpressure.** When the queue is full, the caller is blocked until there's room. A slow service slows down whatever feeds it.

The number to watch is **goodput**: answers per second that arrive in time to be used. An overloaded service with an endless queue can have full throughput and zero goodput.

**How long should the queue be?** Long enough to smooth out small bumps, and short enough that the last request in it still gets an answer in time. The last in line waits roughly `queue length / capacity`. Here the limit is 30 and capacity is 100 a second, so that's 0.3 seconds, plus 0.1 of work. That fits well inside the 1-second timeout.

**Backpressure doesn't make the work go faster.** Every request finishes at the same moment as it would with an endless queue. What changes is *where* the wait happens: at the caller, instead of in your memory. That's a real gain if the caller is a program reading a file, because it simply reads more slowly. It's no gain if the caller is a person watching a spinner.

## The code

All in [overload.py](overload.py):

- [`WaitingLine.offer`](overload.py#L64-L71) holds all three choices: accept if there's room or no limit, otherwise hold the caller or refuse.
- [`WaitingLine.take`](overload.py#L73-L82) hands a worker the oldest request. That frees a place, and the caller held longest gets it immediately ([lines 80 to 81](overload.py#L80-L81)), so a new arrival can't push in front.
- [`simulate`](overload.py#L90-L115) runs a list of arrival times through a line and a fixed number of workers. A worker can't tell that a caller has left, so it does the work anyway ([lines 104 to 105](overload.py#L104-L105)). That's the wasted work.
- [`report`](overload.py#L126-L143) sorts every request into in time, too late or refused. `hold_counts` decides whether the time a caller spends blocked uses up its patience.

The demo also imports the token bucket from [chapter 01](../01-rate-limiter/), to compare a rate limit with a queue limit.

## Run it

```bash
python demo.py
python -m unittest
```

Time is simulated and arrivals come from a seeded generator, so all three services get exactly the same requests. Real output:

![Animated recording of python demo.py](../assets/demos/30-backpressure-load-shedding.svg)

The same output as text:

<!-- demo-output:start -->
```text
SIMULATION: a service that can finish 100 requests a second. Callers give up after 1 s

[1/3] 80 requests a second, but 150 for 20 seconds. 9,426 requests in all
      when the queue is full    in time  too late  refused  longest queue  slowest answer  longest hold
      (no limit, never full)      3,231     6,195        0            944           9.5 s         0.0 s
      refuse                      8,512         0      914             30           0.4 s         0.0 s
      hold callers                9,426         0        0             30           0.4 s         9.1 s

[2/3] Answered in time, for the requests created in each 10 seconds
      created        requests      no limit        refuse  hold callers  longest hold
      0 to 10 s           835          100%          100%          100%         0.0 s
      10 to 20 s        1,452           19%           71%          100%         4.2 s  <- burst
      20 to 30 s        1,485            0%           67%          100%         9.1 s  <- burst
      30 to 40 s          811            0%           99%          100%         9.1 s
      40 to 50 s          801            0%          100%          100%         7.2 s
      50 to 60 s          816            0%          100%          100%         5.2 s
      60 to 70 s          794            0%          100%          100%         3.4 s
      70 to 80 s          804           61%          100%          100%         1.3 s
      80 to 90 s          839          100%          100%          100%         0.0 s
      90 to 100 s         789          100%          100%          100%         0.0 s

[3/3] The same traffic: a fixed rate limit in front, against a limit on the queue
                                               in time  too late  refused
      each request takes 0.1 s (capacity 100 a second)
        rate limit of 100 a second               8,449         0      977
        queue limit of 30                        8,512         0      914
      each request takes 0.2 s (capacity 50 a second)
        rate limit of 100 a second                 120     8,329      977
        queue limit of 30                        5,030         0    4,396

RESULT: with no limit, 6,195 of 9,426 answers came too late to be used.
        Refusing 914 requests left 0 late ones. Holding callers refused 0
        and left 0 late, but blocked one caller for 9.1 s.
```
<!-- demo-output:end -->

What to notice:

- **Part 1: accepting everything answered the fewest people in time.** With no limit, 3,231 requests got a useful answer. Refusing 914 raised that to 8,512.
- **"Hold callers: 0 late" depends on when the timeout starts.** Here it starts when the request is accepted (`HOLD_COUNTS = False`), so time spent blocked doesn't count. Experiment 2 below counts it, and 6,195 answers are late.
- **Part 2: a 20-second burst became a minute of failure.** The burst ends at 30 s, but with no limit not one request created between 30 and 70 s was answered in time. The queue drains only as fast as the spare capacity: 100 a second minus the 80 still arriving. The service that refuses is back to normal almost at once.
- **Shedding hurts only the extra traffic.** During the burst it still answered about 7 in 10 requests in time, which is close to the best possible: 100 out of every 150.
- **Holding callers lost nothing, and the wait didn't disappear.** One caller was blocked for 9.1 s, and callers were still being held at 70 s. The service's own queue never passed 30, so its memory was safe.
- **Part 3: a rate limit isn't load shedding.** At full speed the two look alike. When each request took twice as long, the limit of 100 a second went on letting in twice what the service could do, and 120 requests were answered in time. The queue limit didn't need to be told: a slower service fills its queue sooner, so it refuses more.

## Predict, then run

Change one line in [demo.py](demo.py), write down what you expect, then run it. Each answer quotes the real output, and CI re-runs every experiment, so the answers can't go stale.

1. **`QUEUE_LIMIT = 200`**: a longer queue, so fewer requests are refused. Is that better?
   <details><summary>Answer</summary>

   <!-- predict: QUEUE_LIMIT = 30 => QUEUE_LIMIT = 200 -->
   ```text
   refuse                      6,270     2,412      744            200           2.1 s         0.0 s
   ```
   No. It refuses 170 fewer, but 2,412 answers now come too late, where none did before. With 200 in line the wait is about 2 seconds, and callers leave after 1. A limit that's too long gives you both problems at once: you refuse people *and* disappoint the ones you accept.
   </details>

2. **`HOLD_COUNTS = True`**: the callers are now people, so time spent blocked uses up their 1 second. What happens to "hold callers"?
   <details><summary>Answer</summary>

   <!-- predict: HOLD_COUNTS = False => HOLD_COUNTS = True -->
   ```text
   (no limit, never full)      3,231     6,195        0            944           9.5 s         0.0 s
   hold callers                3,231     6,195        0             30           9.5 s         9.1 s
   ```
   It becomes exactly as bad as no limit. The endless queue is still there, but now it's made of blocked callers. Backpressure works only if the caller can slow down. A person clicking a button can't, so refuse them quickly instead.
   </details>

3. **`NORMAL_RATE = 90`**: the burst is the same, but normal traffic is a little higher. How long does the endless queue take to recover?
   <details><summary>Answer</summary>

   <!-- predict: NORMAL_RATE = 80 => NORMAL_RATE = 90 -->
   ```text
   (no limit, never full)      1,197     9,038        0            950           9.6 s         0.0 s
   90 to 100 s         901            0%          100%          100%         3.8 s
   ```
   It doesn't recover before the run ends. The queue is about as long as before, but spare capacity fell from 20 requests a second to 10, so it drains at half the speed. The room you leave above normal load decides how fast you recover, which is one more reason to [plan for about 70% busy](../26-capacity-estimation/).
   </details>

## Trade-offs

| | No limit | Refuse (load shedding) | Hold callers (backpressure) |
|---|---|---|---|
| **Who pays for the overload** | Everybody, for a long time | The requests over the limit | The callers, by waiting |
| **Work lost** | None refused, but most of it wasted | Some, on purpose | None |
| **Memory in the service** | Grows until it runs out | Fixed | Fixed |
| **Needs from the caller** | Endless patience | Handling a "no": a fallback, or a polite retry | The ability to slow down |
| **Good fit** | Work that can never be refused and has no deadline | User requests and public APIs | Pipelines, imports, stream processing, workers inside one program |

Real systems use both: backpressure between their own parts, and load shedding at the edge, where the callers are strangers.

**Count or time?** This chapter limits how *many* requests wait, which is simple. But 30 waiting requests mean 0.3 s today and 0.6 s when the service is twice as slow. Limiting how *long* a request may wait keeps its meaning when the speed changes (challenge 1 builds it).

**What this chapter leaves out:**

- **Refusing isn't free.** Reading a request and writing a "no" takes some work. With enough traffic, even that uses up the service, so refuse as early and as cheaply as you can.
- **Refused callers often retry.** If they all retry at once, the overload feeds itself. Tell them when to come back, and use [backoff and jitter](../13-idempotency-and-retries/) in clients you control.
- **Not all requests matter equally.** Here every request is the same. Challenge 2 keeps room for the important ones.
- **Held callers would send less.** Here a held caller waits, but new requests keep arriving at the same rate, as if each came from a different caller. A real program that is blocked can't send its next request, so the traffic itself slows down and the holds are shorter.

## How it's done in production

- **Google's SRE book** recommends short queues for steady traffic, at most half the size of the thread pool, so a server refuses early when it can't keep up. It says Gmail often runs servers with no queue at all. Requests also carry one of four **criticality** levels, and an overloaded server refuses the least critical first.
- **AWS** limits both the length of its internal queues and the time a request may sit in one, and throws away requests that are too old. Its older Classic Load Balancer queued excess requests. The newer Application Load Balancer rejects them.
- **Stripe** runs load shedders next to its rate limiters. One reserves part of the servers for critical calls, such as creating a charge, and answers less important calls with a 503 once they use more than their share.
- **Kubernetes** splits its API server's capacity into priority levels, so one kind of request can't starve another. Each level either queues its excess requests or rejects them with a 429.
- **Java** makes the default easy to miss: `Executors.newFixedThreadPool` uses a queue with no limit. If you build a `ThreadPoolExecutor` with a bounded queue, its default policy throws an exception when full, which is load shedding. `CallerRunsPolicy` makes the submitting thread run the task itself, which slows it down: backpressure.
- **Python's `queue.Queue`** has no limit unless you pass `maxsize`. With one, `put` blocks when the queue is full, and `put_nowait` raises `queue.Full`. Those are this chapter's two choices.
- **TCP** has backpressure built in: the receiver keeps telling the sender how much more it can take, and zero means stop. **Node.js streams** do the same inside a program: `write()` returns `false` when the buffer is full, and a `drain` event says when to continue.
- **HTTP** has a status code for this. A server that's overloaded can answer **503 Service Unavailable**, with a `Retry-After` header that suggests when to try again.

## Interview angle

1. "Traffic is 50% above what your service can handle. What happens, and what do you do?" With an endless queue, the wait grows until every answer is too late, although the servers are fully busy. Put a limit on the queue, refuse the extra requests quickly, then add capacity. *Likely follow-up:* why not only autoscale? New servers take time to start, and you have to survive until they're ready.
2. "What's the difference between backpressure and load shedding?" Backpressure slows the caller down and loses nothing. Load shedding drops work so the rest is on time. *Likely follow-up:* when does backpressure fail? When the caller can't slow down. In the demo, with people as callers, it did no better than an endless queue.
3. "How long should a queue be?" Work backwards from the timeout: the last in line waits about queue length divided by capacity, and that plus the work must fit. 30 requests at 100 a second is 0.3 s. *Likely follow-up:* what if it's too long? With 200 the demo refused 744 requests and still answered 2,412 too late.
4. "We already have a rate limiter. Why do we need load shedding?" A rate limiter counts what a client sends. It doesn't know how the service is doing. When requests took twice as long, a limit of 100 a second let in twice the capacity, and 120 of 9,426 requests were answered in time. *Likely follow-up:* so drop the rate limiter? No, it stops one client from using everybody's share. They solve different problems.
5. "The traffic spike ended 10 minutes ago and the service is still slow. Why?" It's working through old requests whose callers have left. The queue drains only at the speed of the spare capacity. *Likely follow-up:* how do you fix it right now? Throw away what has waited too long, or serve the newest first. Then limit the queue so it can't happen again.
6. "Which requests would you refuse first?" The ones that matter least: background jobs and prefetching before page views, and page views before payments. Mark the importance where the request starts, and pass it along. *Likely follow-up:* what about health checks? Don't shed them, or the load balancer will remove a busy but working server and push its traffic onto the others.
7. "What should a client do when it's refused?" Show something simpler if it can. Otherwise wait before retrying, for as long as `Retry-After` says, plus a random delay, and only a few times. *Likely follow-up:* what if every client retries at once? The retries keep the service overloaded, so limit retries to a small share of normal traffic.
8. "What would you put on the dashboard?" Goodput, the age of the oldest waiting request, and the number of refusals. Throughput and CPU look healthy even when every answer is late. *Likely follow-up:* why age and not queue length? 1,000 waiting requests are fine if you finish 10,000 a second, and a disaster if you finish 10.

## Red flags

- **"I'd put a queue in front of it"** as the whole answer to overload. A queue absorbs a short bump. If more keeps arriving than leaves, it only delays the failure and makes it last longer.
- **A thread pool or queue with no limit**, often because that's the library's default. In the demo, 944 requests piled up in 20 seconds.
- **Raising the timeout because requests are timing out.** Callers wait longer, more requests are open at once, and the service still can't finish them any faster.
- **Slowing down people with backpressure.** They don't slow down. They press reload, and now there are two requests.

## Challenges

Build these yourself in the chapter's code, then run `python challenges.py`. Its tests fail until each challenge works, and pass when you've got it.

1. **Throw away stale requests:** add `max_wait` to `WaitingLine`, so a worker skips every request that has waited too long. *Hint:* put a loop in `take`, and remember that each request you skip also frees a place for a held caller.
2. **Keep places for the requests that matter:** add `important` to `Request` and `reserved` to `WaitingLine`, so unimportant requests are refused while a few places are still free. *Hint:* only one line in `offer` decides whether there's room. Make the limit depend on the request.

## Go further

- Google, Site Reliability Engineering: [Handling Overload](https://sre.google/sre-book/handling-overload/) on criticality and clients that hold back, and [Addressing Cascading Failures](https://sre.google/sre-book/addressing-cascading-failures/) on queue length, load shedding and deadlines.
- Amazon Builders' Library: [Using load shedding to avoid overload](https://aws.amazon.com/builders-library/using-load-shedding-to-avoid-overload/) on goodput and queue limits, and [Avoiding insurmountable queue backlogs](https://aws.amazon.com/builders-library/avoiding-insurmountable-queue-backlogs/) on what to do when the backlog already exists.
- Stripe, [Scaling your API with rate limiters](https://stripe.com/blog/rate-limiters): two rate limiters and two load shedders, and when each one fires.
- Kubernetes, [API Priority and Fairness](https://kubernetes.io/docs/concepts/cluster-administration/flow-control/).
- Java 21, [`Executors`](https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/util/concurrent/Executors.html) and [`ThreadPoolExecutor`](https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/util/concurrent/ThreadPoolExecutor.html). Python, [`queue`](https://docs.python.org/3/library/queue.html). Node.js, [Backpressuring in Streams](https://nodejs.org/en/learn/modules/backpressuring-in-streams).
- [RFC 9293](https://www.rfc-editor.org/rfc/rfc9293.html#section-3.8.6) on TCP's window, and [RFC 9110](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.6.4) on status 503.
- [RFC 8289](https://www.rfc-editor.org/rfc/rfc8289.html), CoDel: judging a network queue by how long packets wait in it, not by how many there are.
