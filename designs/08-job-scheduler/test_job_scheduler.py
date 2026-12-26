"""Tests for the job scheduler. Run with:  python -m unittest"""

from __future__ import annotations

import math
import random
import unittest

import demo
from job_scheduler import LEASE_S, Job, JobService, Scheduler, offset
from simulation import VISIBILITY_S, Faults, Simulation, SimulatedClock, runs_before


class ServiceTest(unittest.TestCase):
    """One step at a time, with the test deciding who crashes and when."""

    def start(self, **options: object) -> None:
        self.clock, self.done = SimulatedClock(), []
        self.service = JobService(lambda job, at: self.done.append((job, at)), self.clock,
                                  VISIBILITY_S, **options)
        self.a, self.b = (Scheduler(name, self.service) for name in "ab")

    def setUp(self) -> None:
        self.start()

    def work_all(self) -> None:
        while list(self.service.work()):
            pass

    def test_jobs_run_when_due_and_not_before(self) -> None:
        self.service.add(Job("once", 10))
        self.service.add(Job("often", 5, every=10))
        for self.clock.now in range(30):
            list(self.a.scan())
            self.work_all()
        self.assertEqual(self.done, [("often", 5), ("once", 10), ("often", 15), ("often", 25)])
        self.assertIsNone(self.service.next_run("once"))
        self.assertEqual(self.service.next_run("often"), 35)

    def test_nothing_starts_one_second_early(self) -> None:
        self.service.add(Job("j", 10))
        self.clock.now = 9
        self.assertEqual(list(self.a.scan()), [])
        self.clock.now = 10
        self.assertEqual(list(self.a.scan()), ["queued", "saved"])

    def test_after_an_outage_every_missed_run_is_queued(self) -> None:
        self.service.add(Job("j", 0, every=60))
        self.clock.now = 185
        list(self.a.scan())
        self.work_all()
        self.assertEqual(self.done, [("j", 0), ("j", 60), ("j", 120), ("j", 180)])

    def test_due_lists_the_oldest_first(self) -> None:
        for name, at in (("late", 9), ("early", 1), ("middle", 5), ("future", 99)):
            self.service.add(Job(name, at))
        self.clock.now = 10
        for _ in range(2):  # looking doesn't change anything
            self.assertEqual(self.service.due(), ["early", "middle", "late"])
        list(self.a.scan())
        self.assertEqual(self.service.due(), [])

    def test_only_the_lease_holder_schedules(self) -> None:
        self.service.add(Job("j", 0, every=1))
        self.assertEqual(list(self.a.scan()), ["queued", "saved"])
        self.clock.now = 1
        self.assertEqual(list(self.b.scan()), [])
        self.assertEqual(list(self.a.scan()), ["queued", "saved"])  # a renewed its lease at 1 s
        self.clock.now = LEASE_S
        self.assertEqual(list(self.b.scan()), [])
        self.clock.now = 1 + LEASE_S  # a stopped renewing: b takes over and catches up
        self.assertEqual(len(list(self.b.scan())), 2 * LEASE_S)

    def crash_after_first_step(self) -> None:
        self.service.add(Job("j", 0, every=60))
        next(self.a.scan())
        self.clock.now = LEASE_S
        list(self.b.scan())
        self.work_all()

    def test_a_crash_between_queueing_and_saving_repeats_a_run_that_is_applied_once(self) -> None:
        self.crash_after_first_step()
        self.assertEqual(self.done, [("j", 0)])
        self.assertEqual(self.service.finished.replays, 1)

    def test_saving_first_loses_the_run(self) -> None:
        self.start(save_first=True)
        self.crash_after_first_step()
        self.assertEqual(self.done, [])

    def test_a_crashed_worker_gives_its_run_back(self) -> None:
        for steps, replays in ((1, 0), (2, 1)):  # crash during the job, or just after it
            with self.subTest(steps=steps):
                self.start()
                self.service.add(Job("j", 0))
                list(self.a.scan())
                crashed = self.service.work()
                for _ in range(steps):
                    next(crashed)
                self.assertEqual(list(self.service.work()), [])  # hidden for now
                self.clock.now = VISIBILITY_S
                self.assertEqual(list(self.service.work()), ["started", "applied"])
                self.assertEqual(self.done, [("j", 0)])
                self.assertEqual(self.service.finished.replays, replays)
                self.assertEqual(len(self.service.queue), 0)

    def test_acknowledging_first_loses_the_run(self) -> None:
        self.start(ack_first=True)
        self.service.add(Job("j", 0))
        list(self.a.scan())
        next(self.service.work())
        self.clock.now = VISIBILITY_S
        self.work_all()
        self.assertEqual(self.done, [])

    def test_two_workers_with_the_same_run_apply_it_once(self) -> None:
        self.service.add(Job("j", 0))
        list(self.a.scan())
        slow = self.service.work()
        next(slow)
        self.clock.now = VISIBILITY_S
        second = self.service.work()
        next(second)
        self.assertEqual(list(slow), ["applied"])
        self.assertEqual(len(self.service.queue), 1)  # the slow one can't remove it any more
        self.assertEqual(list(second), ["applied"])
        self.assertEqual((self.done, len(self.service.queue)), ([("j", 0)], 0))

    def test_a_paused_old_scheduler_cannot_move_time_back(self) -> None:
        for check_tokens, expected in ((True, 180), (False, 60)):
            with self.subTest(check_tokens=check_tokens):
                self.start(check_tokens=check_tokens)
                self.service.add(Job("j", 0, every=60))
                self.service.add(Job("k", 0, every=60))
                paused = self.a.scan()
                next(paused)
                self.clock.now = 120
                list(self.b.scan())
                self.assertEqual(next(paused), "saved")
                self.assertEqual(self.service.next_run("j"), expected)
                self.assertEqual(list(paused), [])  # it sees that its lease is gone, and stops
                self.work_all()
                self.assertEqual(sorted(self.done), [(j, at) for j in "jk" for at in (0, 60, 120)])

    def test_a_job_that_always_fails_is_set_aside(self) -> None:
        def handler(job: str, at: int) -> None:
            if job == "bad":
                raise RuntimeError("no such file")
            self.done.append((job, at))

        self.start(max_attempts=3)
        self.service.handler = handler
        self.service.add(Job("bad", 0))
        self.service.add(Job("good", 1))
        steps = []
        for self.clock.now in range(0, 6 * VISIBILITY_S):
            list(self.a.scan())
            steps += self.service.work()
        self.assertEqual((steps.count("failed"), self.done), (3, [("good", 1)]))
        self.assertEqual((len(self.service.queue), len(self.service.failed)), (0, 1))

    def test_a_job_that_fails_once_is_tried_again(self) -> None:
        def handler(job: str, at: int) -> None:
            self.done.append((job, at))
            if len(self.done) == 1:
                raise RuntimeError("try later")

        self.service.handler = handler
        self.service.add(Job("j", 0))
        list(self.a.scan())
        self.assertEqual(list(self.service.work()), ["started", "failed"])
        self.clock.now = VISIBILITY_S
        self.assertEqual(list(self.service.work()), ["started", "applied"])

    def test_adding_a_job_twice(self) -> None:
        self.service.add(Job("j", 0, every=60))
        list(self.a.scan())
        self.service.add(Job("j", 0, every=60))  # a client's retry
        self.assertEqual(self.service.next_run("j"), 60)
        with self.assertRaises(ValueError):
            self.service.add(Job("j", 0, every=30))

    def test_bad_jobs_are_refused(self) -> None:
        for args in (("", 0), ("j", -1), ("j", 1.5), ("j", True), ("j", math.nan), ("j", 0, 0),
                     ("j", 0, -5), ("j", 0, 0.5), ("j", 0, True)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                Job(*args)


class OffsetTest(unittest.TestCase):
    def test_it_is_stable_and_spreads_evenly(self) -> None:
        self.assertEqual(offset("hourly-1", 600), 359)  # the same in every process, forever
        per_minute = [0] * 10
        for n in range(2_000):
            per_minute[offset(f"hourly-{n}", 600) // 60] += 1
        self.assertEqual(sum(per_minute), 2_000)
        self.assertGreater(min(per_minute), 140)
        self.assertLess(max(per_minute), 260)


class CrashTest(unittest.TestCase):
    def test_every_due_run_is_applied_exactly_once_whatever_crashes(self) -> None:
        crashes = 0
        for seed in range(25):
            with self.subTest(seed=seed):
                rng = random.Random(seed)
                faults = Faults(*(rng.uniform(0, 0.1) for _ in range(4)))
                sim = Simulation(seed, workers=rng.randint(5, 20), schedulers=rng.randint(1, 4))
                for n in range(40):
                    every = rng.choice([None, 45, 60, 300])
                    sim.service.add(Job(f"job-{n}", rng.randrange(200), every))
                sim.run(900, faults)
                sim.run(400)
                self.assertEqual(sim.lost_and_repeated(900)[1:], (0, 0))
                # And nothing ran that nobody planned.
                planned = {run for job in sim.service.jobs.values()
                           for run in runs_before(job, 1300)}
                self.assertLessEqual(set(sim.applied), planned)
                self.assertEqual(len(sim.service.failed), 0)
                crashes += sim.crashes
        self.assertGreater(crashes, 500)

    def test_random_freezes_never_move_time_back(self) -> None:
        """Three schedulers stop and continue between any two steps, in any order."""
        for seed in range(200):
            with self.subTest(seed=seed):
                rng, clock, done = random.Random(seed), SimulatedClock(), []
                service = JobService(lambda job, at: done.append((job, at)), clock, VISIBILITY_S)
                jobs = [Job("j", 0, 7), Job("k", 3, 11), Job("once", 5)]
                for job in jobs:
                    service.add(job)
                schedulers = [Scheduler(name, service) for name in "abc"]
                scans = [scheduler.scan() for scheduler in schedulers]
                latest = {job.id: 0 for job in jobs}
                for _ in range(300):
                    n = rng.randrange(3)
                    if next(scans[n], None) is None:
                        scans[n] = schedulers[n].scan()
                    for job in jobs:
                        at = service.next_run(job.id)
                        self.assertGreaterEqual(math.inf if at is None else at, latest[job.id])
                        latest[job.id] = math.inf if at is None else at
                    clock.now += rng.choice([0, 0, 0, 1, 4])
                clock.now += LEASE_S
                list(Scheduler("last", service).scan())
                while list(service.work()):
                    pass
                planned = [run for job in jobs for run in runs_before(job, int(clock.now) + 1)]
                self.assertEqual(sorted(done), sorted(planned))

    def test_each_mistake_shows_up(self) -> None:
        faults = Faults(0.05, 0.05, 0.05, 0.05)
        for mistake, column in (({"save_first": True}, 1), ({"ack_first": True}, 1),
                                ({"run_keys": False}, 2)):
            with self.subTest(mistake=mistake):
                sim = Simulation(1, **mistake)
                for n in range(40):
                    sim.service.add(Job(f"job-{n}", n, 60))
                sim.run(600, faults)
                sim.run(400)
                self.assertGreater(sim.lost_and_repeated(600)[column], 0)


class DemoTest(unittest.TestCase):
    def test_a_token_and_a_run_key_stop_different_things(self) -> None:
        self.assertEqual(demo.frozen_scheduler(check_tokens=False, run_keys=False), (540, 10, 10))
        self.assertEqual(demo.frozen_scheduler(run_keys=False), (0, 1, 1))
        self.assertEqual(demo.frozen_scheduler(check_tokens=False), (540, 10, 0))
        self.assertEqual(demo.frozen_scheduler(), (0, 1, 0))


if __name__ == "__main__":
    unittest.main()
