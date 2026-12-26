"""Design a job scheduler, end to end: every due run happens, and its result counts once.

SIMULATION: the tables are objects in memory, and time is a number the caller moves forward.
What's real is the logic, and three chapters are imported unchanged:

    schedule: one scheduler holds a lease (chapter 09) and looks for jobs that are due
              -> puts the run on a queue (chapter 06) -> only then saves the job's next run time
    work:     a worker takes the run -> does the job, once per run key (chapter 13)
              -> only then acknowledges it, which removes it from the queue

Reading order:
    1. Job              - what to run, and when.
    2. JobService       - the shared state (jobs, queue, run keys) and what a worker does.
    3. Scheduler        - one of several schedulers. Only the one with the lease does anything.

Terms used below:
    run           - one planned execution of a job: "backup" at 10:00 and at 11:00 are two runs.
    run key       - job ID plus planned time. It stays the same however often a run is repeated.
    fencing token - a number that rises each time the lease changes hands, so the job table can
                    refuse a scheduler that was replaced without noticing.

`Scheduler.scan` and `JobService.work` are generators that pause at every point where a crash or a
freeze matters. Stop asking for the next step and the process has crashed there. Ask much later
and it was frozen.
"""

from __future__ import annotations

import heapq
import json
import sys
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator

# Import the chapters, never copy them. parents[2] is the repo root.
REPO = Path(__file__).resolve().parents[2]
for chapter in ("06-message-queue", "09-distributed-lock", "13-idempotency-and-retries"):
    sys.path.insert(0, str(REPO / chapter))
from distributed_lock import FencedStorage, Lease, LockService  # noqa: E402
from idempotency import IdempotencyStore  # noqa: E402
from message_queue import Queue  # noqa: E402

Clock = Callable[[], float]
Handler = Callable[[str, int], None]  # the user's code: gets the job ID and the planned time

LEASE_S = 10.0  # a crashed scheduler is replaced after at most this long
KEEP_KEYS_S = 24 * 3600.0  # must be longer than a run can still come back
DONE = "done"  # stored instead of a next run time when a one-off job has been queued


@dataclass(frozen=True)
class Job:
    id: str
    first_run_at: int  # whole seconds, so adding `every` many times never drifts
    every: int | None = None  # None: run once

    def __post_init__(self) -> None:
        if not self.id:
            raise ValueError("a job needs an id")
        for name, value, lowest in (("first_run_at", self.first_run_at, 0),
                                    ("every", 1 if self.every is None else self.every, 1)):
            if isinstance(value, bool) or not isinstance(value, int) or value < lowest:
                raise ValueError(f"{name} must be a whole number >= {lowest}, got {value!r}")


def offset(job_id: str, spread: int) -> int:
    """A fixed delay from 0 to spread - 1 seconds, so jobs due at 10:00 don't all start at once.

    It comes from the job's ID, not from a random number, so it's the same on every run and on
    every scheduler. (Python's own hash() of a string changes each time Python starts.)
    """
    return zlib.crc32(job_id.encode()) % spread


class JobService:
    """The job table, the queue of runs and the finished run keys, shared by every process."""

    def __init__(self, handler: Handler, clock: Clock, visibility_timeout: float = 30.0,
                 max_attempts: int = 10, *, save_first: bool = False, ack_first: bool = False,
                 run_keys: bool = True, check_tokens: bool = True) -> None:
        """The last four arguments switch on the mistakes that the demo compares."""
        self.handler, self.clock = handler, clock
        self.save_first, self.ack_first, self.run_keys = save_first, ack_first, run_keys
        self.jobs: dict[str, Job] = {}
        self.next_runs = FencedStorage(check_tokens)  # job ID -> next run time, as text
        self._index: list[tuple[int, str]] = []  # (next run time, job ID), the earliest first
        self.locks = LockService(clock)
        self.failed = Queue("failed-runs", visibility_timeout, clock=clock)
        self.queue = Queue("runs", visibility_timeout, max_attempts, self.failed, clock)
        self.finished = IdempotencyStore(KEEP_KEYS_S, clock)

    def add(self, job: Job) -> None:
        """Adding the same job twice is safe, so a client that got no answer can just retry."""
        if job.id not in self.jobs:
            self.jobs[job.id] = job
            self.save_next_run(job.id, job.first_run_at, token=0)
        elif self.jobs[job.id] != job:
            raise ValueError(f"job {job.id!r} already exists with a different schedule")

    def next_run(self, job_id: str) -> int | None:
        saved = self.next_runs.data[job_id]
        return None if saved == DONE else int(saved)

    def save_next_run(self, job_id: str, at: int | None, token: int) -> bool:
        """False if a scheduler with a newer token has saved this job since: nothing changes."""
        saved = self.next_runs.write(job_id, DONE if at is None else str(at), token)
        if saved and at is not None:
            heapq.heappush(self._index, (at, job_id))
        return saved

    def due(self) -> list[str]:
        """The IDs of all jobs that are due, oldest first, without looking at the others."""
        found = set()
        while self._index and self._index[0][0] <= self.clock():
            at, job_id = heapq.heappop(self._index)
            if self.next_run(job_id) == at:  # else it has been saved again: an old entry
                found.add((at, job_id))
        for entry in found:  # still due until a scheduler saves a later time
            heapq.heappush(self._index, entry)
        return [job_id for _, job_id in sorted(found)]

    def work(self) -> Iterator[str]:
        """One worker, one run. Yields "started" when it has a run, then "applied" or "failed"."""
        message = self.queue.receive()
        if message is None:
            return
        if self.ack_first:  # THE BUG, for the demo: a crash from here on loses the run
            self.queue.delete(message.receipt)
        yield "started"
        run = json.loads(message.body)
        try:
            if self.run_keys:
                # A repeated run finds its key and changes nothing. This works because the key and
                # the job's result are saved together. If the job calls another system, that
                # system must get the key too (design 03 does this for card payments).
                self.finished.handle(f"{run['job']}@{run['at']}", run, lambda: self._do(run))
            else:
                self._do(run)
        except Exception:  # the user's code failed. No ack: it comes back, max_attempts times
            yield "failed"
            return
        yield "applied"
        # False if the run took so long that it was given to another worker. That's fine: the
        # other worker will find the key.
        self.queue.delete(message.receipt)

    def _do(self, run: dict[str, object]) -> None:
        self.handler(run["job"], run["at"])


class Scheduler:
    """One scheduler process. Run several: the others take over when the leader stops."""

    def __init__(self, name: str, service: JobService) -> None:
        self.name, self.service = name, service
        self.lease: Lease | None = None

    def _leads(self) -> bool:
        locks = self.service.locks
        if self.lease is not None:
            self.lease = locks.renew(self.lease, LEASE_S)
        if self.lease is None:
            self.lease = locks.acquire("scheduler", self.name, LEASE_S)
        return self.lease is not None

    def scan(self) -> Iterator[str]:
        """Queue everything that is due. Yields after each step: "queued", then "saved"."""
        service = self.service
        for job_id in service.due() if self._leads() else []:
            # After an outage a job may have missed several runs. Queue them all, one by one.
            while self._leads():  # checked for each run, because we may have been frozen
                at = service.next_run(job_id)
                if at is None or at > service.clock():
                    break
                every, token = service.jobs[job_id].every, self.lease.token
                following = None if every is None else at + every
                # The order decides what a crash between the two steps does. Queue first: the run
                # is queued again, and its key makes that harmless. Save first: nobody will ever
                # look at that run again.
                for step in ("saved", "queued") if service.save_first else ("queued", "saved"):
                    if step == "queued":
                        service.queue.send(json.dumps({"job": job_id, "at": at}))
                    else:
                        # Refused if a newer scheduler has saved this job since. No check before
                        # the write can replace this: we could freeze between the two.
                        service.save_next_run(job_id, following, token)
                    yield step
