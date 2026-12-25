"""Demo: one burst of traffic, three services. Then the service itself gets slow.

SIMULATION: simulated time, one process. Arrival times are random but seeded, so every service
gets exactly the same requests and every run prints the same numbers.
"""

from __future__ import annotations

import random
import sys
from collections.abc import Callable
from pathlib import Path

from overload import WaitingLine, WhenFull, report, simulate

# Reuse chapter 01's token bucket by importing it, not copying it.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "01-rate-limiter"))
from rate_limiter import TokenBucket  # noqa: E402

WORKERS = 10
SERVICE_TIME = 0.1  # seconds of work per request
CAPACITY = round(WORKERS / SERVICE_TIME)  # requests per second
TIMEOUT = 1.0  # callers give up after this many seconds
NORMAL_RATE = 80  # requests per second
BURST_RATE = 150
BURST_START, BURST_SECONDS = 10, 20
TOTAL_SECONDS = 100
SLICE = 10  # part 2 shows this many seconds per row
QUEUE_LIMIT = 30  # at 100 requests a second, the last in line waits 0.3 s
HOLD_COUNTS = False  # True: callers are people, so time spent held uses up their timeout
SLOWDOWN = 2  # in part 3, each request takes this many times longer

SERVICES: dict[str, Callable[[], WaitingLine]] = {
    "no limit": WaitingLine,
    "refuse": lambda: WaitingLine(QUEUE_LIMIT, WhenFull.REFUSE),
    "hold callers": lambda: WaitingLine(QUEUE_LIMIT, WhenFull.HOLD),
}


def traffic() -> list[float]:
    """Arrival times. Gaps are random, because independent callers don't arrive evenly."""
    rng = random.Random(30)
    now, arrivals = 0.0, []
    while True:
        in_burst = BURST_START <= now < BURST_START + BURST_SECONDS
        now += rng.expovariate(BURST_RATE if in_burst else NORMAL_RATE)
        if now >= TOTAL_SECONDS:
            return arrivals
        arrivals.append(now)


def through_rate_limiter(arrivals: list[float]) -> list[float]:
    """Only the arrivals that a token bucket set to the normal capacity lets in."""
    now = 0.0
    bucket = TokenBucket(capacity=WORKERS, refill_rate=CAPACITY, clock=lambda: now)
    allowed = []
    for now in arrivals:
        if bucket.allow():
            allowed.append(now)
    return allowed


def main() -> None:
    arrivals = traffic()
    print(f"SIMULATION: a service that can finish {CAPACITY} requests a second. "
          f"Callers give up after {TIMEOUT:g} s\n")

    print(f"[1/3] {NORMAL_RATE} requests a second, but {BURST_RATE} for {BURST_SECONDS} seconds. "
          f"{len(arrivals):,} requests in all")
    print(f"      {'when the queue is full':<24}{'in time':>9}{'too late':>10}{'refused':>9}"
          f"{'longest queue':>15}{'slowest answer':>16}{'longest hold':>14}")
    runs, reports = {}, {}
    for name, make_line in SERVICES.items():
        line = make_line()
        runs[name] = simulate(arrivals, line, WORKERS, SERVICE_TIME)
        reports[name] = result = report(runs[name], TIMEOUT, HOLD_COUNTS)
        label = "(no limit, never full)" if line.limit is None else name
        print(f"      {label:<24}{result.in_time:>9,}{result.late:>10,}{result.refused:>9,}"
              f"{line.longest:>15,}{result.longest_answer:>14.1f} s{result.longest_hold:>12.1f} s")
    print()

    print(f"[2/3] Answered in time, for the requests created in each {SLICE} seconds")
    print(f"      {'created':<14}{'requests':>9}" + "".join(f"{name:>14}" for name in SERVICES)
          + f"{'longest hold':>14}")
    for start in range(0, TOTAL_SECONDS, SLICE):
        end = start + SLICE
        cells = ""
        for requests in runs.values():
            sent = [request for request in requests if start <= request.created < end]
            result = report(sent, TIMEOUT, HOLD_COUNTS)
            cells += f"{result.in_time / len(sent):>14.0%}"
        burst = "  <- burst" if BURST_START <= start < BURST_START + BURST_SECONDS else ""
        print(f"      {f'{start} to {end} s':<14}{len(sent):>9,}{cells}"
              f"{result.longest_hold:>12.1f} s{burst}")
    print()

    print("[3/3] The same traffic: a fixed rate limit in front, against a limit on the queue")
    print(f"      {'':<39}{'in time':>9}{'too late':>10}{'refused':>9}")
    allowed = through_rate_limiter(arrivals)
    for slowdown in (1, SLOWDOWN):
        seconds = SERVICE_TIME * slowdown
        print(f"      each request takes {seconds:g} s (capacity {WORKERS / seconds:g} a second)")
        limited = report(simulate(allowed, WaitingLine(), WORKERS, seconds), TIMEOUT)
        shed = report(simulate(arrivals, SERVICES["refuse"](), WORKERS, seconds), TIMEOUT)
        for name, result, refused in (
                (f"rate limit of {CAPACITY} a second", limited, len(arrivals) - len(allowed)),
                (f"queue limit of {QUEUE_LIMIT}", shed, shed.refused)):
            print(f"        {name:<37}{result.in_time:>9,}{result.late:>10,}{refused:>9,}")
    print()

    unlimited, refuse, hold = reports.values()
    print(f"RESULT: with no limit, {unlimited.late:,} of {len(arrivals):,} answers came too late "
          "to be used.")
    print(f"        Refusing {refuse.refused:,} requests left {refuse.late:,} late ones. "
          f"Holding callers refused {hold.refused:,}")
    print(f"        and left {hold.late:,} late, but blocked one caller for "
          f"{hold.longest_hold:.1f} s.")


if __name__ == "__main__":
    main()
