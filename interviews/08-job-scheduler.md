# Mock Interview 8 · Design a Job Scheduler

> "Design a distributed job scheduler: users schedule jobs to run at a time or on a cron schedule."

Want to see the core of this design run? [Design 08: job scheduler](../designs/08-job-scheduler/) crashes schedulers and workers 368 times without losing a run or applying one twice. It also shows what happens if you swap two steps, or leave out the run key or the fencing token.

## 1. Clarify (5 min)

- **Job types?** *One-off ("send this report at 9:00") and recurring ("every hour").*
- **Volume?** *Assume 10 million job runs a day.*
- **Guarantee?** *Every job runs; ideally exactly once, and never twice for jobs with side effects.*
- **Timeliness?** *Within a few seconds of the scheduled time.*

## 2. Estimate (5 min)

- **Average:** 10 million / 86,400 s is about **116 job runs per second**. Expect spikes at the top of each hour, when cron jobs pile up.
- **Storage:** job definitions plus run history, mostly small rows. The hard part is coordination, not volume.

## 3. API and data (5 min)

- `POST /jobs {schedule, payload, idempotency_key}`
- `jobs(id, next_run_at, schedule, payload)`, indexed by `next_run_at`
- `runs(job_id, scheduled_for, status, lease_token)`

## 4. High-level design (10 min)

```
API --> jobs table (indexed by next_run_at)
         ^
scheduler (one elected leader) -- finds due jobs --> queue --> workers --> job code
                                                         |
                                                     runs table (with fencing token)
```

## 5. Deep dives (15 min)

**Exactly one scheduler.** ([chapter 10](../10-leader-election/))
If two schedulers scan for due jobs, every job is enqueued twice. Elect one scheduler leader. Know the trap: during a partition, two nodes can *believe* they're leader. In the chapter 10 demo, nodes 2 and 4 both did, in different terms.

**A job must not run twice.** ([chapter 09](../09-distributed-lock/))
A worker takes a lease on a run. If it pauses past its lease, another worker takes over, and when the first wakes up it will still write its results. Use fencing tokens: in the chapter 09 demo, without them the stale worker's write won. Use the term number from the election as the fencing token for the scheduler's own writes.

**Not losing jobs.** ([chapter 06](../06-message-queue/))
The scheduler enqueues due runs and workers acknowledge only after finishing, so a crashed worker's job reappears. That's at-least-once delivery, so make the run idempotent by `(job_id, scheduled_for)` ([chapter 13](../13-idempotency-and-retries/)).

**The top-of-the-hour spike.**
Thousands of "every hour" jobs come due at 10:00:00. Spread them with a small per-job offset, or let the queue absorb the burst while workers scale up.

## 6. Follow-ups you'll get

1. **"The scheduler leader dies at 9:59:59."** A new leader is elected (190 ms in chapter 10's simulation) and picks up every job whose `next_run_at` has passed, so jobs run slightly late, not never.
2. **"A job takes longer than its interval."** Decide per job: skip overlapping runs, queue them, or allow concurrency.
3. **"How do you retry failed jobs?"** Backoff with jitter, a max attempt count, then a dead-letter queue and an alert.
4. **"Time zones and daylight saving?"** Store schedules with an explicit time zone and compute `next_run_at` in UTC.

## 7. Red flags interviewers notice

- Several schedulers scanning the same table with no coordination.
- "Use a lock" without discussing lease expiry and paused workers.
- Promising exactly-once execution without idempotency.
- No handling of the top-of-the-hour spike.
