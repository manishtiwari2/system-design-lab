"""Tests for the coordination service. Run with:  python -m unittest"""

from __future__ import annotations

import json
import math
import unittest

from chaos import crash_leader, holders_at_once, repair, run_chaos
from coordination import GIVE_UP_S, CoordinationService, Request
from raft import safety_violations
from state_machine import Lease, Replica, Value


def command(number: int, op: str, time: float, **args: object) -> str:
    return json.dumps({"id": f"r{number}", "op": op, "args": args, "time": time})


def started(seed: int = 0, **options: object) -> CoordinationService:
    service = CoordinationService(5, seed, **options)
    while not service.raft.leaders():
        service.tick()
    return service


def run_for(service: CoordinationService, seconds: float) -> None:
    end = service.now + seconds
    while service.now < end:
        service.tick()


class ReplicaTest(unittest.TestCase):
    LOG = [command(1, "acquire", 0, name="job", owner="A", ttl=10),
           command(2, "acquire", 9, name="job", owner="B", ttl=10),
           command(3, "acquire", 10, name="job", owner="B", ttl=10)]

    def test_a_lease_ends_by_the_time_in_the_log(self) -> None:
        replica = Replica()
        replica.catch_up(self.LOG)
        self.assertEqual(replica.answers, {"r1": Lease("job", "A", 1, 10), "r2": None,
                                           "r3": Lease("job", "B", 2, 20)})

    def test_applying_late_or_in_pieces_changes_nothing(self) -> None:
        at_once, in_pieces = Replica(), Replica()
        at_once.catch_up(self.LOG)
        for size in range(len(self.LOG) + 1):
            in_pieces.catch_up(self.LOG[:size])
        self.assertEqual(at_once.answers, in_pieces.answers)

    def test_with_its_own_clock_a_node_that_applies_late_gives_the_lock_to_someone_else(self):
        late = Replica(own_clock=lambda: 50.0)  # it was down, and replays everything at 50 s
        late.catch_up(self.LOG)
        self.assertEqual(late.locks.holder("job"), "A")

    def test_the_same_request_twice_is_applied_once(self) -> None:
        replica = Replica()
        replica.catch_up([self.LOG[0], self.LOG[0],
                          command(2, "put", 1, key="k", value="x", expected_version=0),
                          command(2, "put", 2, key="k", value="x", expected_version=0)])
        self.assertEqual(replica.answers["r1"].token, 1)
        self.assertEqual((replica.answers["r2"], replica.values["k"]), (1, Value("x", 1)))
        self.assertEqual(len(replica.changes), 1)

    def test_time_never_goes_backwards(self) -> None:
        replica = Replica()
        replica.catch_up([command(1, "get", 10, key="k"), command(2, "get", 4, key="k")])
        self.assertEqual(replica.time, 10)


class ServiceTest(unittest.TestCase):
    def test_acquire_renew_release(self) -> None:
        service = started()
        lease = service.wait(service.acquire("job", "A", 1.0))
        run_for(service, 0.6)
        self.assertIsNone(service.wait(service.acquire("job", "B", 1.0)))
        self.assertEqual(service.wait(service.renew(lease, 1.0)).token, lease.token)
        run_for(service, 0.6)  # past the first end, but renewed
        self.assertIsNone(service.wait(service.acquire("job", "B", 1.0)))
        self.assertTrue(service.wait(service.release(lease)))
        self.assertEqual(service.wait(service.acquire("job", "B", 1.0)).token, lease.token + 1)

    def test_an_old_holder_can_neither_renew_nor_release(self) -> None:
        service = started()
        old = service.wait(service.acquire("job", "A", 0.5))
        run_for(service, 0.6)
        new = service.wait(service.acquire("job", "B", 5.0))
        self.assertIsNone(service.wait(service.renew(old, 5.0)))
        self.assertFalse(service.wait(service.release(old)))
        self.assertIsNotNone(service.wait(service.renew(new, 5.0)))

    def test_put_needs_the_current_version(self) -> None:
        service = started()
        self.assertIsNone(service.wait(service.get("k")))
        self.assertIsNone(service.wait(service.put("k", "x", expected_version=1)))
        self.assertEqual(service.wait(service.put("k", "a", expected_version=0)), 1)
        self.assertIsNone(service.wait(service.put("k", "b", expected_version=0)))
        self.assertEqual(service.wait(service.put("k", "c", expected_version=1)), 2)
        self.assertEqual(service.wait(service.get("k")), Value("c", 2))

    def test_bad_input_never_reaches_the_log(self) -> None:
        service = started()
        lease = Lease("job", "A", 1, 0)
        bad = [lambda ttl=ttl: service.acquire("job", "A", ttl)
               for ttl in (0, -1, True, math.nan, math.inf)]
        bad += [lambda: service.renew(lease, 0), lambda: service.acquire(["job"], "A", 1),
                lambda: service.acquire("job", 7, 1), lambda: service.put("k", 5, 0),
                lambda: service.put("k", "v", -1), lambda: service.put("k", "v", True),
                lambda: service.get(None)]
        for number, call in enumerate(bad):
            with self.subTest(number=number), self.assertRaises(ValueError):
                call()
        run_for(service, 0.2)
        self.assertTrue(all(not log for log in service.raft.logs.values()))
        with self.assertRaises(ValueError):
            CoordinationService(time_from="moon")

    def test_a_watch_sees_only_its_key_and_only_later_changes(self) -> None:
        service = started()
        service.wait(service.put("k", "before", 0))
        run_for(service, 0.2)  # let every node apply it
        watch = service.watch("k")
        service.wait(service.put("other", "x", 0))
        service.wait(service.put("k", "after", 1))
        run_for(service, 0.2)
        self.assertEqual([(c.key, c.value, c.version) for c in watch.changes], [("k", "after", 2)])


class FailoverTest(unittest.TestCase):
    def test_a_lock_survives_leader_crashes_and_tokens_go_on_rising(self) -> None:
        for seed in range(20):
            with self.subTest(seed=seed):
                service = started(seed)
                lease = service.wait(service.acquire("job", "A", 1.0))
                crash_leader(service)
                self.assertIsNone(service.wait(service.acquire("job", "B", 1.0)))
                crash_leader(service)  # three of five are left: still a majority
                run_for(service, 2.5)
                taken = service.wait(service.acquire("job", "B", 1.0))
                self.assertEqual((lease.token, taken.token), (1, 2))

    def test_a_cut_off_old_leader_grants_nothing(self) -> None:
        for seed in range(20):
            with self.subTest(seed=seed):
                service = started(seed)
                old = service.raft.leaders()[0][0]
                service.raft.partition({old})
                # Before anyone notices, two clients ask. Only the old leader is there to answer.
                requests = [service.acquire("job", owner, 3.0) for owner in "AB"]
                self.assertEqual({request.node for request in requests}, {old})
                run_for(service, 0.1)
                self.assertFalse(any(request.done for request in requests))
                for request in requests:  # retries reach the new leader
                    service.wait(request)
                self.assertEqual(sum(request.answer is not None for request in requests), 1)
                self.assertIsNone(service.replicas[old].locks.holder("job"))
                repair(service)
                service.wait(service.get("k"))
                run_for(service, 0.2)
                self.assertEqual(len({r.locks.holder("job") for r in service.replicas}), 1)

    def test_without_a_majority_nobody_gets_a_lock(self) -> None:
        service = started()
        for node in service.raft.nodes[:3]:
            node.alive = False
        start = service.now
        with self.assertRaises(TimeoutError):
            service.wait(service.acquire("job", "A", 1.0))
        self.assertAlmostEqual(service.now - start, GIVE_UP_S, places=1)

    def test_a_new_leaders_clock_can_be_an_hour_slow_or_fast(self) -> None:
        for error in (-3600.0, 3600.0):
            for seed in range(10):
                with self.subTest(error=error, seed=seed):
                    service = started(seed)
                    first = service.raft.leaders()[0][0]
                    service.clock_error = [0.0 if node == first else error for node in range(5)]
                    a = service.acquire("job", "A", 1.0)
                    service.wait(a)
                    crash_leader(service)
                    b = service.acquire("job", "B", 1.0)
                    while service.wait(b) is None:
                        run_for(service, 0.02)
                        b = service.acquire("job", "B", 1.0)
                    # Never early, and late by at most the time the new leader took to appear.
                    self.assertGreaterEqual(b.answered_at, a.safe_until)
                    self.assertLess(b.answered_at, a.safe_until + 1.0)

    def test_a_watch_misses_and_repeats_nothing_across_a_failover(self) -> None:
        for seed in range(20):
            with self.subTest(seed=seed):
                service = started(seed)
                watch = service.watch("k")
                for version in range(6):
                    if version in (2, 4):
                        crash_leader(service)
                    service.wait(service.put("k", str(version), version))
                run_for(service, 0.5)
                self.assertEqual([c.value for c in watch.changes], list("012345"))


class ChaosTest(unittest.TestCase):
    def test_the_promises_hold_through_random_faults(self) -> None:
        grants = 0
        for seed in range(60):
            with self.subTest(seed=seed):
                service, requests, watch = run_chaos(seed)
                self.assertEqual(safety_violations(service.raft), 0)
                self.assertEqual(holders_at_once(requests), 0)
                first = service.replicas[0]
                for other in service.replicas[1:]:
                    self.assertEqual((first.applied, first.time, first.answers, first.values),
                                     (other.applied, other.time, other.answers, other.values))
                # Every writer added one to what it read, so a lost update would leave the
                # counter behind the number of writes that succeeded.
                counter = first.values.get("counter", Value("0", 0))
                saved = sum(r.op == "put" and r.answer is not None for r in requests)
                self.assertEqual(int(counter.value), counter.version)
                self.assertGreaterEqual(counter.version, saved)
                self.assertEqual([c.version for c in watch.changes],
                                 list(range(1, counter.version + 1)))
                for log in service.raft.logs.values():
                    times = [json.loads(entry.command)["time"] for entry in log]
                    self.assertEqual(times, sorted(times))
                tokens = [r.answer.token for r in requests if r.op == "acquire" and r.answer]
                self.assertEqual(len(tokens), len(set(tokens)))
                grants += len(tokens)
        self.assertGreater(grants, 200)  # the runs really did hand out locks

    def test_the_same_faults_catch_both_wrong_clocks(self) -> None:
        both_held = sum(holders_at_once(run_chaos(seed, "leader")[1]) > 0 for seed in range(30))
        self.assertGreater(both_held, 0)
        service, _, _ = run_chaos(0, "node")
        granted = [[key for key, answer in replica.answers.items() if isinstance(answer, Lease)]
                   for replica in service.replicas]
        self.assertTrue(any(other != granted[0] for other in granted[1:]))

    def test_a_seed_replays_exactly(self) -> None:
        first, second = run_chaos(3)[1], run_chaos(3)[1]
        self.assertEqual([(r.id, r.answer, r.answered_at) for r in first],
                         [(r.id, r.answer, r.answered_at) for r in second])


class HoldersAtOnceTest(unittest.TestCase):
    def test_it_counts_overlaps_on_the_same_lock(self) -> None:
        def held(name: str, sent: float, answered: float) -> Request:
            return Request("r", "acquire", {"name": name, "ttl": 10.0}, sent, done=True,
                           answer=Lease(name, "x", 1, 0), answered_at=answered)

        self.assertEqual(holders_at_once([held("a", 0, 1), held("a", 8, 9)]), 1)
        self.assertEqual(holders_at_once([held("a", 0, 1), held("a", 8, 10)]), 0)
        self.assertEqual(holders_at_once([held("a", 0, 1), held("b", 1, 2)]), 0)
        self.assertEqual(held("a", 3, 5).safe_until, 13)


if __name__ == "__main__":
    unittest.main()
