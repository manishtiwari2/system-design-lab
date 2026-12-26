# Design 08 · Job Scheduler

"Run this backup every night." "Send this report at 9:00." A scheduler has one promise to keep: every run happens, and its result counts once. That's easy until something crashes. If a scheduler dies halfway through its work, the run is either forgotten or started again. If a worker dies, nobody knows how far the job got. This design crashes and freezes schedulers and workers on purpose, and counts how many runs are lost or done twice.

It's the runnable companion to the [job scheduler mock interview](../../interviews/08-job-scheduler.md). Read that for the full 45-minute answer (requirements, estimates, API, follow-ups). Run this to see the core of it work.

## The design

![A scheduler that holds a lease (chapter 09) first puts a due run on the queue (chapter 06), and second saves the job's next run time in the job table. A worker takes the run, does the job, saves the result together with the run key (chapter 13), and last confirms the run so that it leaves the queue. The run key is the job and its planned time, the same for every repeat. Below, 2,400 runs with crashes. Saving the next time before queueing loses 57 runs. Acknowledging before the job loses 125. Without run keys, 185 are applied twice. This design, with all faults at once, loses 0 and applies 0 twice.](../../assets/designs/08-job-scheduler.svg)

One idea carries the whole design: **do the step that can be repeated first, and the step that forgets last.** A crash in between then repeats something. It never loses anything. And a repeat is easy to make harmless.

- **Schedule:** one of several **schedulers** holds a lease. It looks for jobs that are due, puts each **run** on a queue, and only then saves the job's next run time. If it crashes in between, the next scheduler finds the job still due and queues the same run again.
- **Work:** a **worker** takes a run from the queue, does the job, and only then **acknowledges** it, which removes it from the queue. If the worker dies, the run becomes visible again after 30 seconds and another worker gets it.
- **Count once:** each run has a **run key**: the job's ID plus the planned time, such as `backup@36000`. However often a run is repeated, the key is the same, so its result is saved once.

### Two kinds of protection

A scheduler can also freeze and wake up minutes later, without knowing that it was replaced. The lease alone can't stop its next write. Two things limit the damage, and they do different jobs:

- The **run key** makes the result right. Even if the same run is queued ten times, it counts once.
- The **fencing token** protects the job table. It's a number that rises each time the lease changes hands, and the table refuses a write with an older number. Without it, the old scheduler sets the next run time back, and everything since then is queued again.

## Built from three chapters

Nothing here is re-implemented. Each part is imported, unchanged, from the chapter that teaches it:

| Part | Chapter | Its job in this design |
|---|---|---|
| The queue of runs | [06](../../06-message-queue/) | Gives a run back if it isn't acknowledged in time, and sets it aside after 10 attempts |
| The scheduler's lease, and the job table's token check | [09](../../09-distributed-lock/) | `LockService` picks one scheduler. `FencedStorage` holds the next run times |
| Run keys | [13](../../13-idempotency-and-retries/) | `IdempotencyStore` runs the job once per key, and forgets the key if the job fails |

The order of the steps, the run key and the index of due jobs are this design's own code, because they are the design.

## The code

- [job_scheduler.py](job_scheduler.py), 189 lines, is the design.
  - [`scan`](job_scheduler.py#L168-L189) is what a scheduler does. [This loop](job_scheduler.py#L182-L189) holds the most important decision: queue first, save second.
  - [`work`](job_scheduler.py#L124-L147) is what a worker does. The acknowledgement is the [last line](job_scheduler.py#L147).
  - Both are generators that stop at every point where a crash matters. To crash a process, the tests stop asking for the next step. To freeze it, they ask much later.
  - [`due`](job_scheduler.py#L113-L122) finds the due jobs in a small index, without reading the others.
  - [`offset`](job_scheduler.py#L68-L74) spreads jobs that are planned for the same moment.
- [simulation.py](simulation.py), 112 lines, runs schedulers and workers on a simulated clock and makes them crash. [`lost_and_repeated`](simulation.py#L102-L106) compares what happened with what was planned.

## Run it

```bash
python demo.py
python -m unittest
```

The demo is a simulation: the job table, the queue and the lock service are objects that never fail, time moves forward one second at a time, and every crash comes from a fixed seed. Real output:

![Animated recording of python demo.py](../../assets/demos/designs/08-job-scheduler.svg)

The same output as text:

<!-- demo-output:start -->
```text
SIMULATION: 3 schedulers and 20 workers, built from chapters 06, 09 and 13

[1/4] 200 jobs, every 5 minutes for an hour. The scheduler crashes with a 2% chance
      after each step
                                               runs  crashes  lost  applied twice
      save the next time, then queue the run  2,400      105    57              0
      queue, then save, without run keys      2,400       86     0             46
      queue, then save, with run keys         2,400       86     0              0

[2/4] The same jobs. Now workers crash: 5% during a job, 5% right after it.
      3% of the jobs are so slow that a second worker gets them too
                                               runs  crashes  lost  applied twice
      acknowledge before the job              2,400      240   125              0
      acknowledge after it, without run keys  2,400      248     0            185
      acknowledge after it, with run keys     2,400      248     0              0

[3/4] A scheduler queues a run and freezes for 10 minutes. Another takes over. The first
      one wakes up and saves its old next run time
      fencing token  run keys   time jumps back  queued needlessly  applied twice
      ignored        no                   540 s                 10             10
      checked        no                     0 s                  1              1
      ignored        yes                  540 s                 10              0
      checked        yes                    0 s                  1              0

[4/4] 2,000 hourly jobs of 2 s each are due at 10:00:00. An urgent job is due at 10:00:10
                                       longest queue  last hourly start  urgent job waits
      all at 10:00:00                          2,000             +200 s             190 s
      spread over 10 minutes by ID                20             +599 s               0 s

RESULT: with all these faults at once, 368 crashes in 2,400 runs: 0 lost and 0 applied twice.
```
<!-- demo-output:end -->

What to notice:

- **Part 1: one swapped line loses 57 runs.** Both versions do the same two steps. Saving first and then crashing leaves a job table that says "all done", so nobody ever looks at that run again.
- **Part 2: the same rule, one step later.** Acknowledging before the job loses 125 runs. Acknowledging after it loses none, but 185 are applied twice, because the worker died after the job or was too slow. The run key brings that to 0.
- **Part 3: the token and the key stop different things.** With the token alone, one run is still applied twice: the frozen scheduler had already put it on the queue. With the key alone, the results are right, but the table jumped back 540 seconds and 10 runs were queued for nothing. You want both.
- **Part 4: spreading helps the jobs that can't wait.** When 2,000 jobs start at once, an urgent job waits 190 seconds behind them. When they're spread out, it starts at once. The price is that some hourly jobs start up to 10 minutes after the hour, so let users choose an exact time if they need one.

## Predict, then run

Change one line in [demo.py](demo.py), write down what you expect, then run it. Each answer quotes the real output, and CI re-runs every experiment, so the answers can't go stale.

1. **`SCHEDULER_CRASH = 0.2`**: the scheduler crashes ten times as often. What happens to the three versions in part 1?
   <details><summary>Answer</summary>

   <!-- predict: SCHEDULER_CRASH = 0.02 => SCHEDULER_CRASH = 0.2 -->
   ```text
   save the next time, then queue the run  2,400      358   210              0
   queue, then save, without run keys      2,400      360     0            190
   queue, then save, with run keys         2,400      360     0              0
   ```
   The two wrong versions get worse, the right one doesn't change. That's the difference between making a problem rare and making it impossible.
   </details>

2. **`WORKER_CRASH = 0.5`**: a worker now dies in half of all jobs, and right after half of the others. Is every run still applied?
   <details><summary>Answer</summary>

   <!-- predict: WORKER_CRASH = 0.05 => WORKER_CRASH = 0.5 -->
   ```text
   acknowledge after it, with run keys     2,400     6829     2              0
   ```
   Two never were. The queue gives up on a run after 10 attempts and sets it aside in the failed queue. It can't tell a job that always kills its worker from ten unlucky crashes in a row. The two runs aren't gone, but a person has to look at them, so a failed queue needs an alert.
   </details>

3. **`SPREAD = 120`**: spread the 2,000 jobs over 2 minutes instead of 10. Is there still a queue?
   <details><summary>Answer</summary>

   <!-- predict: SPREAD = 600 => SPREAD = 120 -->
   ```text
   spread over 2 minutes by ID                831             +200 s               7 s
   ```
   Yes. The jobs need 4,000 seconds of work, and 20 workers need 200 seconds for that. Spreading them over less time than that shortens the queue, but can't remove it.
   </details>

## Trade-offs

| | Forget first | This design: repeat first |
|---|---|---|
| **A crash** | Loses the run | Repeats the run |
| **What each job needs** | Nothing | A run key, saved together with its result |
| **Good fit** | Jobs that must not repeat and can't check a key, or that run again soon anyway | Jobs that must happen, such as backups, bills and reports |

If the job changes another system, saving the key on our side isn't enough: a worker can die after the other system did its part. Pass the run key on, so that system can recognise the repeat. [Design 03](../03-payment-system/) does this with card payments.

## How it's done in production

- **Google's cron service** makes the opposite choice. Its SRE book says it generally prefers skipping a launch to risking two, because a skipped run is easier to repair than, for example, a newsletter sent twice. It also explains why the planned time should be part of a launched job's name: after a failover, a new leader can see that this run already happened. That's the run key.
- **Google Cloud Scheduler** promises at-least-once delivery, like this design. Each request carries the job's name and planned time in its headers, so your code can recognise repeats.
- **Kubernetes CronJobs** make no firm promise: the docs say that two Jobs might be created, or none, so jobs should be safe to repeat.
- **Celery**, a Python task queue, acknowledges a task just *before* running it by default, because it can't know whether your task is safe to repeat. If it is, you can turn on `acks_late`.
- **Apache Airflow** has no single leader. Several schedulers work at once, and row locks in the shared database make sure that only one of them at a time puts tasks on the queue.
- **Spreading the load:** Google's crontab format accepts a `?`, which lets the system pick the minute or hour from a hash. Amazon's EventBridge Scheduler has a flexible time window, for example "within 15 minutes after the planned time".

## What this design leaves out

Each of these is a good interview follow-up:

- **Shared parts that fail.** The job table, the queue and the lock service never crash here. Real ones are replicated. [Design 09](../09-coordination-service/) builds a lock service that survives crashes.
- **Skipping missed runs.** After an outage, every missed run is queued. For "refresh the cache every minute", only the newest one matters.
- **Overlapping runs.** If a job takes longer than its interval, two of its runs can be active at once.
- **Smarter retries.** A failed run comes back after a fixed 30 seconds. Use [backoff and jitter](../../13-idempotency-and-retries/) if the job depends on something that is down.
- **Real calendars.** `every` is a number of seconds. "Every day at 9:00" needs a time zone, and a rule for the days when the clocks change.

## Go further

- [Distributed Periodic Scheduling with Cron](https://sre.google/sre-book/distributed-periodic-scheduling/), Google SRE book: skipped or double launches, job names, and spikes at midnight.
- [Cloud Scheduler overview](https://cloud.google.com/scheduler/docs/overview): at-least-once delivery, and how to recognise repeated requests.
- [Kubernetes: CronJob](https://kubernetes.io/docs/concepts/workloads/controllers/cron-jobs/): overlapping runs, missed runs and time zones.
- [Celery: Tasks](https://docs.celeryq.dev/en/stable/userguide/tasks.html): when a task is acknowledged, and `acks_late`.
- [Airflow: running more than one scheduler](https://airflow.apache.org/docs/apache-airflow/stable/administration-and-deployment/scheduler.html): sharing work through database locks.
- [EventBridge Scheduler: flexible time windows](https://docs.aws.amazon.com/scheduler/latest/UserGuide/managing-schedule-flexible-time-windows.html).
- [Chapter 06](../../06-message-queue/), [chapter 09](../../09-distributed-lock/) and [chapter 13](../../13-idempotency-and-retries/): the three parts this design imports.
