"""What a service does when requests arrive faster than it can finish them.

Every service has a *capacity*: the requests it can finish per second. Above it, the extra
requests have to go somewhere. There are only three choices: let them pile up in a queue, refuse
some of them (*load shedding*), or make the callers wait before they send more (*backpressure*).

Reading order:
    1. Request     - one request and the three moments that matter.
    2. WaitingLine - the queue in front of the workers. All three choices are in `offer`.
    3. simulate    - runs requests through a line and a fixed number of workers.
    4. Report      - how many were answered in time, answered too late, or refused.

Terms used below:
    worker   - handles one request at a time: a thread, a process, a connection.
    capacity - workers / service time. 10 workers at 0.1 s each finish 100 requests a second.
    overload - requests arriving faster than capacity.
    timeout  - how long a caller waits for an answer before it gives up and ignores it.
    goodput  - answers per second that arrived in time. Late answers are work, but not goodput.

SIMPLIFICATION: every request takes the same time, and refusing one costs nothing. In a real
service a refusal costs a little work too, so enough traffic can still take it down.
"""

from __future__ import annotations

import heapq
import math
from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum
from typing import NamedTuple


class WhenFull(Enum):
    REFUSE = "refuse"  # load shedding: say no now, so the caller can do something else
    HOLD = "hold"  # backpressure: the caller stays blocked until a place is free


@dataclass(eq=False)  # two requests made at the same moment are still two requests
class Request:
    created: float  # when the caller wanted to send it
    accepted: float | None = None  # when the service took it in; None if it was refused
    finished: float | None = None  # when the answer was ready


class WaitingLine:
    """First come, first served. `limit` is how many may wait; None means no limit."""

    def __init__(self, limit: int | None = None, when_full: WhenFull = WhenFull.REFUSE) -> None:
        # bool is an int in Python, but True isn't a sensible queue length.
        if limit is not None and (not isinstance(limit, int) or isinstance(limit, bool)
                                  or limit < 1):
            raise ValueError(f"limit must be None or a whole number >= 1, got {limit!r}")
        self.limit = limit
        self.when_full = WhenFull(when_full)
        self.longest = 0  # the most requests that ever waited: this is memory you pay for
        self._waiting: deque[Request] = deque()
        self._held: deque[Request] = deque()  # still at the caller, not in our memory

    def __len__(self) -> int:
        return len(self._waiting)

    def offer(self, request: Request, now: float) -> bool:
        """Try to join. False means not accepted: refused for good, or held for now."""
        if self.limit is None or len(self._waiting) < self.limit:
            self._accept(request, now)
            return True
        if self.when_full is WhenFull.HOLD:
            self._held.append(request)
        return False

    def take(self, now: float) -> Request | None:
        """The next request to work on, or None if nobody is waiting."""
        if not self._waiting:
            return None
        request = self._waiting.popleft()
        # A place is free. Give it to the caller held longest, before any new arrival can take
        # it. That's why `offer` never has to check for held callers: if there are any, it's full.
        if self._held:
            self._accept(self._held.popleft(), now)
        return request

    def _accept(self, request: Request, now: float) -> None:
        request.accepted = now
        self._waiting.append(request)
        self.longest = max(self.longest, len(self._waiting))


def simulate(arrivals: Iterable[float], line: WaitingLine, workers: int,
             service_time: float) -> list[Request]:
    """Send one request at each time in `arrivals` (in order), and run until all work is done."""
    if not isinstance(workers, int) or isinstance(workers, bool) or workers < 1:
        raise ValueError(f"workers must be a whole number >= 1, got {workers!r}")
    if not math.isfinite(service_time) or service_time <= 0:
        raise ValueError(f"service_time must be finite and > 0, got {service_time}")
    requests = [Request(created) for created in arrivals]
    if any(later.created < earlier.created for earlier, later in zip(requests, requests[1:])):
        raise ValueError("arrivals must be in time order")
    busy: list[float] = []  # a heap: when each busy worker will finish

    def start_work(now: float) -> None:
        while len(busy) < workers and (request := line.take(now)) is not None:
            # The worker can't tell that a caller has given up. It does the full work anyway.
            request.finished = now + service_time
            heapq.heappush(busy, request.finished)

    for request in requests:
        while busy and busy[0] <= request.created:  # first, everything that finishes before it
            start_work(heapq.heappop(busy))
        line.offer(request, request.created)
        start_work(request.created)
    while busy:  # no more arrivals: finish what is still waiting or held
        start_work(heapq.heappop(busy))
    return requests


class Report(NamedTuple):
    in_time: int
    late: int  # answered after the caller gave up: the work was done for nobody
    refused: int
    longest_answer: float  # seconds the slowest answer took, on the caller's timeout clock
    longest_hold: float  # seconds the unluckiest caller was blocked before being accepted


def report(requests: Iterable[Request], timeout: float, hold_counts: bool = False) -> Report:
    """Count the outcomes. A caller's timeout starts when the service accepts its request.

    With hold_counts=True it starts when the request was created, so being held uses it up. That
    is the honest setting for people: their patience starts when they click.
    """
    in_time = late = refused = 0
    longest_answer = longest_hold = 0.0
    for request in requests:
        if request.accepted is None or request.finished is None:
            refused += 1
            continue
        answer = request.finished - (request.created if hold_counts else request.accepted)
        in_time += answer <= timeout
        late += answer > timeout
        longest_answer = max(longest_answer, answer)
        longest_hold = max(longest_hold, request.accepted - request.created)
    return Report(in_time, late, refused, longest_answer, longest_hold)
