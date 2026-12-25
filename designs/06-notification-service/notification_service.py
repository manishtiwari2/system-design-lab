"""Design a notification service: one provider goes down, and nobody else should notice.

SIMULATION: each provider is an object, the network is method calls that may fail, and time is
a number the caller moves forward. What's real is the logic, and three chapters are imported
unchanged:

    notify:  producer -> API: retries deduplicated by idempotency key (chapter 13)
             -> a queue of notification IDs (chapter 06), shared by all channels
    send:    worker takes an ID -> that channel's circuit breaker (chapter 07) -> provider
             a failure waits with backoff and jitter (chapter 13), then retries
             after too many failures: the dead-letter queue (chapter 06)

Terms used below:
    provider        - the company that really sends the message (an SMS or email provider).
    circuit breaker - stops calling a provider that is failing, so workers don't wait for it.
    dead letters    - notifications we gave up on. A person looks at them; they are not lost.
"""

from __future__ import annotations

import heapq
import itertools
import random
import sys
from pathlib import Path
from typing import Callable

# Import the chapters, never copy them. parents[2] is the repo root.
REPO = Path(__file__).resolve().parents[2]
for chapter in ("06-message-queue", "07-circuit-breaker", "13-idempotency-and-retries"):
    sys.path.insert(0, str(REPO / chapter))
from circuit_breaker import CircuitBreaker, CircuitOpenError  # noqa: E402
from idempotency import IdempotencyStore, backoff_delays  # noqa: E402
from message_queue import Queue  # noqa: E402

Clock = Callable[[], float]
SEND_SECONDS = 0.05  # a healthy provider answers in 50 ms
TIMEOUT_SECONDS = 2.0  # a dead one is waited for 2 s, then given up on
MAX_ATTEMPTS = 6


class ProviderTimeout(Exception):
    """No reply from the provider. The message may or may not have been sent."""


class Provider:
    """SIMULATION of a message provider: down for a window, and it honours an idempotency key."""

    def __init__(self, clock: Clock, outage: tuple[float, float], lost_replies: float,
                 rng: random.Random) -> None:
        self._clock, self._outage = clock, outage
        self._lost_replies, self._rng = lost_replies, rng
        self._seen: set[str] = set()  # keys it has already sent a message for
        self.sent: list[tuple[float, str, str]] = []  # (time, key, notification): real messages
        self.requests_during_outage = 0

    def send(self, key: str, notification: str) -> None:
        now = self._clock()
        if self._outage[0] <= now < self._outage[1]:
            self.requests_during_outage += 1
            raise ProviderTimeout(key)  # the request is lost: nothing is sent
        if key not in self._seen:  # a repeated key sends nothing new
            self._seen.add(key)
            self.sent.append((now, key, notification))
        if self._rng.random() < self._lost_replies:
            raise ProviderTimeout(key)  # it was sent, but the caller never hears


class NotificationService:
    """The notification API, its queue, its workers' logic, and the retry policy."""

    def __init__(self, providers: dict[str, Provider], clock: Clock, rng: random.Random,
                 breakers: dict[str, CircuitBreaker] | None = None, backoff: bool = True,
                 api_keys: bool = True, provider_keys: bool = True) -> None:
        self.providers, self.breakers = providers, breakers or {}  # both keyed by channel
        self._clock, self._rng = clock, rng
        self.backoff, self.api_keys, self.provider_keys = backoff, api_keys, provider_keys
        self._requests = IdempotencyStore(ttl_seconds=24 * 3600, clock=clock)
        self.queue = Queue("notifications", visibility_timeout=30.0, clock=clock)
        self.dead_letters = Queue("dead-letters", visibility_timeout=30.0, clock=clock)
        self._retries: list[tuple[float, int, str]] = []  # (due time, order, ID): a delay queue
        self._order = itertools.count()
        self._plan: dict[str, list[float]] = {}  # the wait before each retry of one notification
        self.attempts: dict[str, int] = {}
        self.created: dict[str, float] = {}
        self.channel: dict[str, str] = {}
        self.wasted_seconds = 0.0  # worker time spent waiting for a provider that never answered

    def notify(self, idempotency_key: str, channel: str) -> str:
        """POST /notifications. A retry with the same key gets the same notification ID."""
        if not self.api_keys:
            return self._create(channel)
        return self._requests.handle(idempotency_key, {"channel": channel},
                                     lambda: self._create(channel))

    def _create(self, channel: str) -> str:
        note = f"n{len(self.created) + 1}"
        self.created[note], self.attempts[note] = self._clock(), 0
        self.channel[note] = channel
        waits = MAX_ATTEMPTS - 1  # the first try is not a retry
        self._plan[note] = (backoff_delays(waits, 1.0, 30.0, True, self._rng)
                            if self.backoff else [0.0] * waits)  # 0: retry again at once
        self.queue.send(note)
        return note

    def pending(self) -> int:
        return len(self.queue) + len(self._retries)

    def _later(self, note: str, wait: float) -> None:
        heapq.heappush(self._retries, (self._clock() + wait, next(self._order), note))

    def work(self, crashes: Callable[[], bool] = lambda: False) -> float | None:
        """Take one notification and try to send it. Returns the seconds the worker was busy,
        or None when there was nothing to do."""
        while self._retries and self._retries[0][0] <= self._clock():
            self.queue.send(heapq.heappop(self._retries)[2])  # a retry whose wait is over
        job = self.queue.receive()
        if job is None:
            return None
        note, permit = job.body, None
        breaker = self.breakers.get(self.channel[note])
        if breaker:
            try:
                permit = breaker.acquire()
            except CircuitOpenError:
                # Fail fast: don't call the provider, don't use up an attempt, and look again
                # when the breaker may have closed. The worker is free at once.
                self._later(note, breaker.open_seconds)
                self.queue.delete(job.receipt)
                return 0.0
        self.attempts[note] += 1
        # THE key decision: the notification's own ID makes every attempt the same message.
        key = note if self.provider_keys else f"{note}/attempt-{self.attempts[note]}"
        try:
            self.providers[self.channel[note]].send(key, note)
        except ProviderTimeout:
            if permit:
                breaker.release(permit, failed=True)
            self.wasted_seconds += TIMEOUT_SECONDS
            if self.attempts[note] >= MAX_ATTEMPTS:
                self.dead_letters.send(note)  # a person looks at these
            else:
                self._later(note, self._plan[note][self.attempts[note] - 1])
            self.queue.delete(job.receipt)
            return TIMEOUT_SECONDS
        if permit:
            breaker.release(permit, failed=False)
        if not crashes():  # a crash before the ack: the job comes back after 30 s
            self.queue.delete(job.receipt)
        return SEND_SECONDS
