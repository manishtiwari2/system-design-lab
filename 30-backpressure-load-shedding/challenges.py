"""Challenges for chapter 30. Run with:  python challenges.py

These tests fail until you build the features they describe. Edit overload.py.
Hints are in the README's "Challenges" section.

Challenge 1 - Throw away stale requests.
    Add `max_wait` to WaitingLine (seconds, or None for no limit). When a worker asks for the next
    request, `take` skips every request that has waited longer than that, and returns the first
    one that hasn't. A skipped request never gets a `finished` time, so `report` counts it as
    refused.

Challenge 2 - Keep places for the requests that matter.
    Add `important: bool = True` to Request, and `reserved: int = 0` to WaitingLine. An unimportant
    request is refused as soon as only `reserved` places are left. An important one may use every
    place. Reserving the whole line, or more, is a mistake: raise ValueError.
"""

from __future__ import annotations

import unittest

from overload import Request, WaitingLine, WhenFull, report, simulate


class Challenge1MaxWait(unittest.TestCase):
    def test_a_stale_request_is_skipped(self) -> None:
        line = WaitingLine(max_wait=2)
        stale, exactly, fresh = Request(0), Request(3), Request(4)
        for request in (stale, exactly, fresh):
            line.offer(request, request.created)
        self.assertIs(line.take(5), exactly)  # it waited 2 s, which is not longer than 2 s
        self.assertIs(line.take(5), fresh)
        self.assertIsNone(line.take(5))

    def test_a_line_of_only_stale_requests_is_empty(self) -> None:
        line = WaitingLine(max_wait=1)
        line.offer(Request(0), 0)
        self.assertIsNone(line.take(9))
        self.assertEqual(len(line), 0)

    def test_skipping_lets_held_callers_in(self) -> None:
        line = WaitingLine(1, WhenFull.HOLD, max_wait=1)
        held = Request(0)
        line.offer(Request(0), 0)
        line.offer(held, 0)
        self.assertIs(line.take(9), held)  # its wait in the line began at 9 s, not at 0

    def test_it_saves_a_line_with_no_length_limit(self) -> None:
        arrivals = [i / 20 for i in range(400)]  # 20 a second for 20 s, and capacity is 10
        without = report(simulate(arrivals, WaitingLine(), 1, 0.1), timeout=1)
        with_it = report(simulate(arrivals, WaitingLine(max_wait=0.8), 1, 0.1), timeout=1)
        self.assertGreater(without.late, 350)
        self.assertEqual(with_it.late, 0)
        self.assertGreater(with_it.in_time, 190)


class Challenge2Reserved(unittest.TestCase):
    def test_unimportant_requests_leave_the_reserved_places_free(self) -> None:
        line = WaitingLine(5, reserved=2)
        reports = [line.offer(Request(0, important=False), 0) for _ in range(4)]
        self.assertEqual(reports, [True, True, True, False])
        payments = [line.offer(Request(0, important=True), 0) for _ in range(3)]
        self.assertEqual(payments, [True, True, False])

    def test_requests_are_important_unless_you_say_otherwise(self) -> None:
        line = WaitingLine(2, reserved=1)
        self.assertEqual([line.offer(Request(0), 0) for _ in range(3)], [True, True, False])

    def test_reserving_everything_is_a_mistake(self) -> None:
        for reserved in (3, 4, -1):
            with self.subTest(reserved=reserved), self.assertRaises(ValueError):
                WaitingLine(3, reserved=reserved)


if __name__ == "__main__":
    unittest.main()
