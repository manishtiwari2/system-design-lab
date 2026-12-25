"""Run the notification service: a provider outage, a retry policy, and duplicate messages."""

from __future__ import annotations

import random
from collections import Counter

from notification_service import CircuitBreaker, NotificationService, Provider

NOTIFICATIONS = 1_200  # one every 50 ms for 60 s, alternating SMS and email
TICK = 0.05  # seconds of simulated time per step
WORKERS = 8  # workers shared by both channels
OUTAGE = 20.0, 40.0  # the SMS provider is down from second 20 to second 40
LOST_REPLIES = 0.1  # part 2: share of the provider's replies that are lost
API_LOSS = 0.15  # part 2: share of the API's replies to the producer that are lost
CRASH = 0.05  # part 2: chance a worker dies after sending, before it acks the job


class SimulatedClock:
    """Time only moves when the demo says so, so every run prints the same numbers."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def run(breaker: bool, backoff: bool, api_keys: bool = True, provider_keys: bool = True,
        outage: tuple[float, float] = (0.0, 0.0), channels: tuple[str, ...] = ("sms", "email"),
        lost_replies: float = 0.0, api_loss: float = 0.0, crash: float = 0.0):
    """Every notification through the system, then every job drained. Same seeds every time."""
    clock = SimulatedClock()
    providers = {"sms": Provider(clock, outage, lost_replies, random.Random(3)),
                 "email": Provider(clock, (0.0, 0.0), lost_replies, random.Random(5))}
    breakers = {channel: CircuitBreaker(open_seconds=5.0, clock=clock) for channel in providers
                } if breaker else {}
    service = NotificationService(providers, clock, random.Random(4), breakers, backoff,
                                  api_keys, provider_keys)
    network, workers = random.Random(1), random.Random(2)
    busy_until, order_of = [0.0] * WORKERS, {}
    produced = 0
    while produced < NOTIFICATIONS or service.pending():
        clock.now = round(clock.now + TICK, 6)
        if produced < NOTIFICATIONS:
            while True:  # the producer retries with the same key until it hears back
                note = service.notify(f"order-{produced}", channels[produced % len(channels)])
                order_of[note] = produced
                if network.random() >= api_loss:
                    break
            produced += 1
        for worker in range(WORKERS):
            while busy_until[worker] <= clock.now:
                seconds = service.work(lambda: workers.random() < crash)
                if seconds is None:
                    break  # nothing to do
                busy_until[worker] = clock.now + seconds
                if seconds > 0:
                    break  # a failed-fast call costs nothing, so look at the next job
    return service, providers, breakers, order_of


def p95_delay(service: NotificationService, provider: Provider) -> float:
    """Seconds from 'asked to send' to 'first message really sent', for the slowest 5%."""
    first: dict[str, float] = {}
    for at, _, note in provider.sent:
        first.setdefault(note, at)
    delays = sorted(first[note] - service.created[note] for note in first)
    return delays[int(0.95 * (len(delays) - 1))]


def main() -> None:
    print("SIMULATION: an in-memory notification service built from chapters 06, 07 and 13\n")
    print(f"[1/3] {NOTIFICATIONS:,} notifications in {NOTIFICATIONS * TICK:.0f} s, half SMS and "
          f"half email, {WORKERS} workers shared by both.")
    print(f"      The SMS provider is down from second {OUTAGE[0]:.0f} to {OUTAGE[1]:.0f}: "
          f"every call waits 2 s, then times out.")
    print(f"      {'retry policy':<30}{'email p95':>10}{'SMS p95':>9}{'calls to the':>14}"
          f"{'worker s':>10}{'dead':>8}")
    print(f"      {'':<30}{'delay':>10}{'delay':>9}{'dead provider':>14}{'waiting':>10}"
          f"{'letters':>8}")
    runs = {}
    for label, breaker, backoff in (("retry at once", False, False),
                                    ("backoff and jitter", False, True),
                                    ("backoff, jitter and breaker", True, True)):
        service, providers, breakers, _ = runs[label] = run(breaker, backoff, outage=OUTAGE)
        print(f"      {label:<30}{p95_delay(service, providers['email']):>9.1f}s"
              f"{p95_delay(service, providers['sms']):>8.1f}s"
              f"{providers['sms'].requests_during_outage:>14,}"
              f"{service.wasted_seconds:>9,.0f}s{len(service.dead_letters):>8,}")
    print()

    print("[2/3] What the SMS breaker did in the last run:")
    for at, old, new, why in runs["backoff, jitter and breaker"][2]["sms"].transitions:
        print(f"      second {at:>5.1f}: {old.value} -> {new.value} ({why})")
    print()

    print(f"[3/3] No outage, but {LOST_REPLIES:.0%} of the provider's replies and {API_LOSS:.0%} "
          f"of the API's replies are lost,")
    print(f"      and {CRASH:.0%} of the time a worker dies after sending, before it acks.")
    print(f"      {'idempotency keys':<26}{'messages sent':>15}{'orders messaged 2+ times':>26}")
    twice = {}
    for label, api, provider in (("none", False, False), ("producer to API only", True, False),
                                 ("producer to API to provider", True, True)):
        service, providers, _, order_of = run(False, True, api, provider, channels=("sms",),
                                              lost_replies=LOST_REPLIES, api_loss=API_LOSS,
                                              crash=CRASH)
        per_order = Counter(order_of[note] for _, _, note in providers["sms"].sent)
        twice[label] = sum(count > 1 for count in per_order.values())
        print(f"      {label:<26}{len(providers['sms'].sent):>15,}{twice[label]:>26,}")
    print()

    outage_run = runs["backoff, jitter and breaker"]
    naive = runs["retry at once"]
    print("RESULT: with the SMS provider down, email p95 delay was "
          f"{p95_delay(naive[0], naive[1]['email']):.1f} s with retries alone and")
    print(f"        {p95_delay(outage_run[0], outage_run[1]['email']):.1f} s behind a breaker, "
          f"which spent {outage_run[0].wasted_seconds:.0f} s of worker time waiting "
          f"instead of {naive[0].wasted_seconds:.0f} s.")
    print(f"        Orders messaged twice: {twice['none']:,} without keys, "
          f"{twice['producer to API only']:,} with keys at the API alone,")
    print(f"        {twice['producer to API to provider']} with the key passed on to the provider.")

if __name__ == "__main__":
    main()
