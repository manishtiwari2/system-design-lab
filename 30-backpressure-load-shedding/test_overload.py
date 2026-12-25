"""Tests for overload.py. Run with:  python -m unittest"""

from __future__ import annotations

import math
import random
import unittest

from overload import Request, WaitingLine, WhenFull, report, simulate

REFUSE, HOLD = WhenFull.REFUSE, WhenFull.HOLD


def random_case(rng: random.Random) -> tuple[list[float], int, int, float]:
    """(arrivals, queue limit, workers, service time), sometimes overloaded and sometimes not."""
    now, arrivals = 0.0, []
    rate = rng.uniform(1, 40)
    for _ in range(rng.randrange(1, 200)):
        now += rng.expovariate(rate) if rng.random() < 0.9 else 0.0  # some arrive together
        arrivals.append(now)
    return arrivals, rng.randrange(1, 20), rng.randrange(1, 6), rng.uniform(0.05, 0.5)


class WaitingLineTest(unittest.TestCase):
    def test_first_come_first_served(self) -> None:
        line = WaitingLine()
        first, second = Request(0), Request(1)
        self.assertTrue(line.offer(first, 0))
        self.assertTrue(line.offer(second, 1))
        self.assertIs(line.take(2), first)
        self.assertIs(line.take(2), second)
        self.assertIsNone(line.take(2))

    def test_no_limit_accepts_everything(self) -> None:
        line = WaitingLine()
        self.assertTrue(all(line.offer(Request(0), 0) for _ in range(1000)))
        self.assertEqual((len(line), line.longest), (1000, 1000))
        line.take(1)
        line.take(1)
        line.offer(Request(1), 1)
        self.assertEqual((len(line), line.longest), (999, 1000))  # it remembers the peak

    def test_a_full_line_refuses_for_good(self) -> None:
        line = WaitingLine(2, REFUSE)
        requests = [Request(0) for _ in range(3)]
        self.assertEqual([line.offer(r, 0) for r in requests], [True, True, False])
        line.take(1)
        self.assertIsNone(requests[2].accepted)  # a free place doesn't bring it back
        self.assertTrue(line.offer(Request(1), 1))  # but the next caller can have it

    def test_a_full_line_holds_callers_and_lets_them_in_in_order(self) -> None:
        line = WaitingLine(1, HOLD)
        requests = [Request(0) for _ in range(3)]
        self.assertEqual([line.offer(r, 0) for r in requests], [True, False, False])
        self.assertIs(line.take(5), requests[0])
        self.assertEqual([r.accepted for r in requests], [0, 5, None])
        self.assertIs(line.take(7), requests[1])
        self.assertEqual(requests[2].accepted, 7)

    def test_a_new_arrival_cannot_overtake_a_held_caller(self) -> None:
        line = WaitingLine(1, HOLD)
        held, late_arrival = Request(0), Request(1)
        line.offer(Request(0), 0)
        line.offer(held, 0)
        line.take(1)  # frees a place, which goes to the held caller at once
        self.assertFalse(line.offer(late_arrival, 1))
        self.assertIs(line.take(2), held)

    def test_bad_limits_are_rejected(self) -> None:
        for limit in (0, -1, 1.5, True, math.nan):
            with self.subTest(limit=limit), self.assertRaises(ValueError):
                WaitingLine(limit)
        with self.assertRaises(ValueError):
            WaitingLine(1, "wait")


class SimulateTest(unittest.TestCase):
    def test_one_worker_by_hand(self) -> None:
        requests = simulate([0, 1, 1, 10], WaitingLine(), workers=1, service_time=2)
        self.assertEqual([r.finished for r in requests], [2, 4, 6, 12])

    def test_two_workers_run_side_by_side(self) -> None:
        requests = simulate([0, 0, 0], WaitingLine(), workers=2, service_time=2)
        self.assertEqual([r.finished for r in requests], [2, 2, 4])

    def test_a_worker_that_finishes_now_takes_the_line_before_a_new_arrival(self) -> None:
        # At 2 s the worker finishes and starts the second request, which frees the only place.
        requests = simulate([0, 1, 2], WaitingLine(1, REFUSE), workers=1, service_time=2)
        self.assertEqual([r.finished for r in requests], [2, 4, 6])

    def test_overload_grows_the_unlimited_line_and_never_the_limited_ones(self) -> None:
        arrivals = [i / 20 for i in range(400)]  # 20 a second, for 20 s, and capacity is 10
        longest = {}
        for name, line in (("none", WaitingLine()), ("refuse", WaitingLine(5, REFUSE)),
                           ("hold", WaitingLine(5, HOLD))):
            simulate(arrivals, line, workers=1, service_time=0.1)
            longest[name] = line.longest
        self.assertGreater(longest["none"], 190)  # about half of what arrived
        self.assertEqual((longest["refuse"], longest["hold"]), (5, 5))

    def test_with_spare_capacity_all_three_do_the_same(self) -> None:
        arrivals = [i / 5 for i in range(100)]  # 5 a second, and capacity is 10
        results = [report(simulate(arrivals, line, 1, 0.1), timeout=1)
                   for line in (WaitingLine(), WaitingLine(1, REFUSE), WaitingLine(1, HOLD))]
        self.assertEqual(results[0], results[1])
        self.assertEqual(results[0], results[2])
        self.assertEqual(results[0].in_time, 100)

    def test_no_arrivals(self) -> None:
        self.assertEqual(report(simulate([], WaitingLine(), 1, 1), 1), (0, 0, 0, 0.0, 0.0))

    def test_bad_arguments_are_rejected(self) -> None:
        for workers, service_time in ((0, 1), (1.5, 1), (True, 1), (1, 0), (1, -1),
                                      (1, math.nan), (1, math.inf)):
            with self.subTest(workers=workers, service_time=service_time):
                with self.assertRaises(ValueError):
                    simulate([0], WaitingLine(), workers, service_time)
        with self.assertRaises(ValueError):
            simulate([2, 1], WaitingLine(), 1, 1)


class PropertyTest(unittest.TestCase):
    """The chapter's claims, on 200 random mixes of traffic, limits, workers and speeds."""

    def test_a_limit_caps_how_long_an_accepted_request_takes(self) -> None:
        rng = random.Random(1)
        for case in range(200):
            arrivals, limit, workers, service_time = random_case(rng)
            # At most `limit` are in line, and the workers clear `workers` of them per round.
            slowest = (math.ceil(limit / workers) + 1) * service_time
            for when_full in WhenFull:
                with self.subTest(case=case, when_full=when_full.value):
                    line = WaitingLine(limit, when_full)
                    result = report(simulate(arrivals, line, workers, service_time), 1)
                    self.assertLessEqual(result.longest_answer, slowest + 1e-9)
                    self.assertLessEqual(line.longest, limit)

    def test_holding_loses_nothing_and_saves_no_time(self) -> None:
        # The work is the same and so is the capacity, so every answer is ready at the same
        # moment. Backpressure moves the wait out of the service. It doesn't remove it.
        rng = random.Random(2)
        for case in range(200):
            arrivals, limit, workers, service_time = random_case(rng)
            with self.subTest(case=case):
                unlimited = simulate(arrivals, WaitingLine(), workers, service_time)
                held = simulate(arrivals, WaitingLine(limit, HOLD), workers, service_time)
                self.assertEqual([r.finished for r in held], [r.finished for r in unlimited])

    def test_every_request_is_counted_once_and_workers_are_never_overbooked(self) -> None:
        rng = random.Random(3)
        for case in range(200):
            arrivals, limit, workers, service_time = random_case(rng)
            for line in (WaitingLine(), WaitingLine(limit, REFUSE), WaitingLine(limit, HOLD)):
                with self.subTest(case=case, limit=line.limit, when_full=line.when_full.value):
                    requests = simulate(arrivals, line, workers, service_time)
                    result = report(requests, timeout=1)
                    self.assertEqual(result.in_time + result.late + result.refused, len(arrivals))
                    done = sorted(r.finished for r in requests if r.finished is not None)
                    # The nth-next finish must be at least one service time later.
                    for finish, later in zip(done, done[workers:]):
                        self.assertGreaterEqual(later - finish, service_time - 1e-9)


class ReportTest(unittest.TestCase):
    def test_outcomes(self) -> None:
        requests = [Request(0, 0, 1), Request(0, 0, 1.5), Request(0), Request(0, 3, 4)]
        self.assertEqual(report(requests, timeout=1), (2, 1, 1, 1.5, 3))

    def test_for_people_being_held_counts(self) -> None:
        requests = [Request(0, 3, 4)]
        self.assertEqual(report(requests, timeout=1), (1, 0, 0, 1, 3))
        self.assertEqual(report(requests, timeout=1, hold_counts=True), (0, 1, 0, 4, 3))


if __name__ == "__main__":
    unittest.main()
