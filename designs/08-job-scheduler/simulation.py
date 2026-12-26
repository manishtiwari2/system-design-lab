"""Schedulers and workers that crash and freeze, on a simulated clock. Used by demo and tests."""

from __future__ import annotations

import random
from collections import Counter
from dataclasses import dataclass
from typing import Iterator

from job_scheduler import Job, JobService, Scheduler


class SimulatedClock:
    """Time only moves when the simulation says so, so every run prints the same numbers."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


@dataclass(frozen=True)
class Faults:
    scheduler_crash: float = 0.0  # chance per step: after queueing a run, after saving a time
    crash_during: float = 0.0  # chance a worker dies in the middle of a job
    crash_after: float = 0.0  # chance it dies when the job is done, before the acknowledgement
    slow: float = 0.0  # chance a job takes so long that its run is given to another worker


VISIBILITY_S = 30  # an unacknowledged run comes back after this long
RESTART_S = 20  # a crashed scheduler is back after this long
SLOW_S = VISIBILITY_S + 15


class Simulation:
    """Some schedulers, some workers, one JobService. Every tick is one second."""

    def __init__(self, seed: int = 0, workers: int = 20, schedulers: int = 3,
                 job_seconds: tuple[int, int] = (1, 5), **mistakes: bool) -> None:
        self.rng = random.Random(seed)
        self.clock = SimulatedClock()
        self.applied: Counter[tuple[str, int]] = Counter()  # run -> how often it took effect
        self.service = JobService(self.handle, self.clock, VISIBILITY_S, **mistakes)
        self.job_seconds = job_seconds
        self.applied_at: dict[tuple[str, int], float] = {}  # run -> when it first took effect
        self.queued = 0  # runs put on the queue, repeats included
        self.schedulers = [Scheduler(f"s{n}", self.service) for n in range(schedulers)]
        self.back_at = [0.0] * schedulers
        self.busy: list[tuple[float, Iterator[str]] | None] = [None] * workers
        self.crashes = 0
        self.longest_queue = 0

    def handle(self, job_id: str, at: int) -> None:
        self.applied[job_id, at] += 1
        self.applied_at.setdefault((job_id, at), self.clock.now)

    def run(self, seconds: int, faults: Faults = Faults()) -> None:
        for _ in range(seconds):
            for n in range(len(self.schedulers)):
                self._schedule(n, faults)
            self.longest_queue = max(self.longest_queue, len(self.service.queue))
            self._work(faults)
            self.clock.now += 1

    def _happens(self, chance: float) -> bool:
        return chance > 0 and self.rng.random() < chance

    def _schedule(self, n: int, faults: Faults) -> None:
        if self.clock.now < self.back_at[n]:
            return
        for step in self.schedulers[n].scan():
            self.queued += step == "queued"
            if self._happens(faults.scheduler_crash):
                # A new process: it remembers nothing, not even that it had the lease.
                self.schedulers[n] = Scheduler(f"s{n}", self.service)
                self.back_at[n] = self.clock.now + RESTART_S
                self.crashes += 1
                return

    def _work(self, faults: Faults) -> None:
        for n, task in enumerate(self.busy):
            if task is not None and task[0] <= self.clock.now:
                self.busy[n] = None
                next(task[1])  # "applied" or "failed"
                if self._happens(faults.crash_after):
                    self.crashes += 1
                else:
                    next(task[1], None)  # goes on to the acknowledgement
        for n, task in enumerate(self.busy):
            if task is None:
                run = self.service.work()
                if next(run, None) is None:
                    return  # the queue is empty, so the other workers needn't look
                if self._happens(faults.crash_during):
                    self.crashes += 1
                    continue
                seconds = SLOW_S if self._happens(faults.slow) else \
                    self.rng.randint(*self.job_seconds)
                self.busy[n] = (self.clock.now + seconds, run)

    def lost_and_repeated(self, end: int) -> tuple[int, int, int]:
        """Of all runs planned before `end`: how many there are, never applied, applied twice+."""
        planned = [run for job in self.service.jobs.values() for run in runs_before(job, end)]
        counts = [self.applied[run] for run in planned]
        return len(planned), counts.count(0), sum(count > 1 for count in counts)


def runs_before(job: Job, end: int) -> list[tuple[str, int]]:
    times = range(job.first_run_at, end, job.every) if job.every else \
        [job.first_run_at] if job.first_run_at < end else []
    return [(job.id, at) for at in times]
