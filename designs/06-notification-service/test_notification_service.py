from __future__ import annotations

import random
import unittest

from notification_service import (MAX_ATTEMPTS, SEND_SECONDS, TIMEOUT_SECONDS, CircuitBreaker,
                                  NotificationService, Provider, ProviderTimeout)
from idempotency import IdempotencyConflict  # importable once notification_service set the paths


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


class ScriptedProvider(Provider):
    """A provider whose network fails exactly when the test says: 'request', 'reply' or ''."""

    def __init__(self, clock: FakeClock, losses: list[str] | None = None, down: bool = False):
        super().__init__(clock, (0.0, 0.0), 0.0, random.Random(0))
        self.losses, self.down, self.calls = losses or [], down, 0

    def send(self, key: str, notification: str) -> None:
        self.calls += 1
        loss = self.losses.pop(0) if self.losses else ""
        if self.down or loss == "request":
            raise ProviderTimeout(key)
        super().send(key, notification)
        if loss == "reply":
            raise ProviderTimeout(key)


def make(losses: list[str] | None = None, down: bool = False, breaker: bool = False,
         **options: bool) -> tuple[NotificationService, dict[str, ScriptedProvider], FakeClock]:
    """A service whose SMS provider is scripted. Email always works. One clock for everything."""
    clock = FakeClock()
    providers = {"sms": ScriptedProvider(clock, losses, down), "email": ScriptedProvider(clock)}
    breakers = {c: CircuitBreaker(open_seconds=5.0, clock=clock) for c in providers}
    service = NotificationService(providers, clock, random.Random(0),
                                  breakers if breaker else None, **options)
    return service, providers, clock


def drain(service: NotificationService, clock: FakeClock, seconds: float = 600.0) -> None:
    """Work until nothing is left, moving the clock forward to the next retry when idle.
    Bounded, so a bug that retries forever fails the test instead of hanging it."""
    end, steps = clock.now + seconds, 0
    while service.pending() and clock.now < end:
        while service.work() is not None:
            steps += 1
            if steps > 10_000:
                raise AssertionError("the service kept working without the clock moving")
        clock.now += 0.5


class ApiTest(unittest.TestCase):
    def test_a_retried_request_gets_the_same_notification(self) -> None:
        service, _, _ = make()
        first = service.notify("order-1", "sms")
        self.assertEqual(service.notify("order-1", "sms"), first)
        self.assertEqual(len(service.queue), 1)

    def test_a_different_key_is_a_different_notification(self) -> None:
        service, _, _ = make()
        self.assertNotEqual(service.notify("order-1", "sms"), service.notify("order-2", "sms"))

    def test_the_same_key_with_another_channel_is_refused(self) -> None:
        service, _, _ = make()
        service.notify("order-1", "sms")
        with self.assertRaises(IdempotencyConflict):
            service.notify("order-1", "email")

    def test_without_api_keys_a_retry_creates_a_second_notification(self) -> None:
        service, _, _ = make(api_keys=False)
        self.assertNotEqual(service.notify("order-1", "sms"), service.notify("order-1", "sms"))


class WorkerTest(unittest.TestCase):
    def test_nothing_to_do_returns_none(self) -> None:
        service, _, _ = make()
        self.assertIsNone(service.work())

    def test_a_healthy_provider_sends_once_and_the_job_is_acked(self) -> None:
        service, providers, clock = make()
        note = service.notify("order-1", "sms")
        self.assertEqual(service.work(), SEND_SECONDS)
        self.assertEqual([n for _, _, n in providers["sms"].sent], [note])
        clock.now += 31  # past the visibility timeout: an unacked job would be back by now
        self.assertIsNone(service.work())

    def test_each_channel_goes_to_its_own_provider(self) -> None:
        service, providers, _ = make()
        service.notify("a", "sms")
        service.notify("b", "email")
        while service.work() is not None:
            pass
        self.assertEqual(len(providers["sms"].sent), 1)
        self.assertEqual(len(providers["email"].sent), 1)

    def test_a_timeout_costs_the_worker_two_seconds_and_schedules_a_retry(self) -> None:
        service, _, _ = make(down=True)
        service.notify("order-1", "sms")
        self.assertEqual(service.work(), TIMEOUT_SECONDS)
        self.assertEqual(service.wasted_seconds, TIMEOUT_SECONDS)
        self.assertEqual(len(service.queue), 0)
        self.assertEqual(service.pending(), 1)  # waiting in the retry list, not lost

    def test_retries_wait_for_their_backoff_delay(self) -> None:
        service, providers, clock = make(["request"])
        service.notify("order-1", "sms")
        service.work()
        wait = service._retries[0][0] - clock.now
        self.assertGreater(wait, 0.0)
        clock.now += wait - 0.01
        self.assertIsNone(service.work())  # too early
        clock.now += 0.02
        self.assertEqual(service.work(), SEND_SECONDS)

    def test_without_backoff_a_retry_is_immediate(self) -> None:
        service, _, _ = make(["request"], backoff=False)
        service.notify("order-1", "sms")
        service.work()
        self.assertEqual(service.work(), SEND_SECONDS)

    def test_after_max_attempts_it_goes_to_the_dead_letters(self) -> None:
        service, providers, clock = make(down=True)
        note = service.notify("order-1", "sms")
        drain(service, clock)
        self.assertEqual(service.attempts[note], MAX_ATTEMPTS)
        self.assertEqual(providers["sms"].calls, MAX_ATTEMPTS)
        self.assertEqual(len(service.dead_letters), 1)
        self.assertEqual(service.pending(), 0)

    def test_a_dead_provider_does_not_stop_the_other_channel(self) -> None:
        service, providers, clock = make(down=True, breaker=True)
        for i in range(8):
            service.notify(f"sms-{i}", "sms")
        service.notify("mail", "email")
        drain(service, clock, seconds=30.0)
        self.assertEqual(len(providers["email"].sent), 1)


class BreakerTest(unittest.TestCase):
    def test_an_open_breaker_skips_the_provider_and_the_attempt(self) -> None:
        service, providers, clock = make(down=True, breaker=True)
        sms = providers["sms"]
        for i in range(6):
            service.notify(f"order-{i}", "sms")
        busy = [service.work() for _ in range(6)]
        self.assertEqual(busy[:5], [TIMEOUT_SECONDS] * 5)  # five failures open the breaker
        self.assertEqual(busy[5], 0.0)  # the sixth fails fast: no waiting
        self.assertEqual(sms.calls, 5)
        self.assertEqual(service.attempts["n6"], 0)  # and it did not use up an attempt
        self.assertEqual(service.wasted_seconds, 5 * TIMEOUT_SECONDS)

    def test_the_parked_job_comes_back_when_the_breaker_may_have_closed(self) -> None:
        service, _, clock = make(down=True, breaker=True)
        for i in range(6):
            service.notify(f"order-{i}", "sms")
        for _ in range(6):
            service.work()
        self.assertIn("n6", [job for _, _, job in service._retries])
        due = min(at for at, _, job in service._retries if job == "n6")
        self.assertEqual(due, clock.now + 5.0)

    def test_the_breaker_closes_again_when_the_provider_recovers(self) -> None:
        service, providers, clock = make(down=True, breaker=True)
        sms = providers["sms"]
        for i in range(12):
            service.notify(f"order-{i}", "sms")
        drain(service, clock, seconds=10.0)
        sms.down = False
        drain(service, clock, seconds=600.0)
        self.assertEqual(service.pending(), 0)
        self.assertEqual(len(service.dead_letters), 0)
        self.assertEqual(len(sms.sent), 12)


class DuplicateTest(unittest.TestCase):
    def test_a_lost_reply_is_retried_without_a_second_message(self) -> None:
        service, providers, clock = make(["reply"])
        service.notify("order-1", "sms")
        drain(service, clock)
        self.assertEqual(providers["sms"].calls, 2)
        self.assertEqual(len(providers["sms"].sent), 1)

    def test_without_the_provider_key_a_lost_reply_sends_twice(self) -> None:
        service, providers, clock = make(["reply"], provider_keys=False)
        service.notify("order-1", "sms")
        drain(service, clock)
        self.assertEqual(len(providers["sms"].sent), 2)

    def test_a_worker_that_dies_before_acking_does_not_cause_a_second_message(self) -> None:
        service, providers, clock = make()
        service.notify("order-1", "sms")
        service.work(crashes=lambda: True)  # sent, then died before the ack
        clock.now += 31  # the visibility timeout passes and the job is handed out again
        service.work()
        self.assertEqual(len(providers["sms"].sent), 1)

    def test_the_same_crash_without_the_key_sends_twice(self) -> None:
        service, providers, clock = make(provider_keys=False)
        service.notify("order-1", "sms")
        service.work(crashes=lambda: True)
        clock.now += 31
        service.work()
        self.assertEqual(len(providers["sms"].sent), 2)

    def test_a_lost_request_sends_nothing_so_the_retry_sends_it(self) -> None:
        service, providers, clock = make(["request"])
        service.notify("order-1", "sms")
        drain(service, clock)
        self.assertEqual(len(providers["sms"].sent), 1)


class ProviderTest(unittest.TestCase):
    def test_a_down_provider_sends_nothing_and_counts_the_request(self) -> None:
        clock = FakeClock()
        provider = Provider(clock, (10.0, 20.0), 0.0, random.Random(0))
        clock.now = 15.0
        with self.assertRaises(ProviderTimeout):
            provider.send("k", "n1")
        self.assertEqual((provider.sent, provider.requests_during_outage), ([], 1))
        clock.now = 20.0  # the outage window is half-open: 20.0 is already up again
        provider.send("k", "n1")
        self.assertEqual(len(provider.sent), 1)

    def test_a_repeated_key_is_sent_once(self) -> None:
        provider = Provider(FakeClock(), (0.0, 0.0), 0.0, random.Random(0))
        provider.send("k", "n1")
        provider.send("k", "n1")
        provider.send("other", "n1")
        self.assertEqual([key for _, key, _ in provider.sent], ["k", "other"])


if __name__ == "__main__":
    unittest.main()
