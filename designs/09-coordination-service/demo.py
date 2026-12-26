"""Run the coordination service: change a setting, crash its leader, and try to steal a lock."""

from __future__ import annotations

import random
import sys
from pathlib import Path

from chaos import crash_leader, holders_at_once, repair
from coordination import CoordinationService, Request

# Import the chapters, never copy them. parents[2] is the repo root.
REPO = Path(__file__).resolve().parents[2]
for chapter in ("09-distributed-lock", "19-database-replication"):
    sys.path.insert(0, str(REPO / chapter))
from distributed_lock import FencedStorage  # noqa: E402
from replication import Replica, ReplicatedDatabase  # noqa: E402

NODES = 5  # part 3 loses two of them, and the other three are still a majority
RUNS = 200  # seeded runs per row in parts 2 and 3
CRASH_WITHIN_MS = 50  # part 2: the leader crashes this soon after granting the lock
COPY_DELAY_MS = (5, 50)  # part 2: how long the primary's writes take to reach a replica
CLOCK_ERROR_S = 0.5  # part 3: each node's clock is off by up to this much, either way
TTL = 2.0  # seconds a lease lasts, in parts 2 and 3
PAUSE_S = 15.0  # part 4: how long client A is frozen; its lease lasts 10 s


def start(seed: int, **options: float | str) -> CoordinationService:
    service = CoordinationService(NODES, seed, **options)
    while not service.raft.leaders():
        service.tick()
    return service


def run_for(service: CoordinationService, seconds: float) -> None:
    end = service.now + seconds
    while service.now < end:
        service.tick()


def async_failover(seed: int) -> bool:
    """The lock is a row in chapter 19's database. Do A and B both hold it after a failover?"""
    rng = random.Random(seed)
    database = ReplicatedDatabase([Replica(f"replica-{n}", COPY_DELAY_MS)
                                   for n in range(1, NODES)], "async", rng)
    database.write("job", "A", now_ms=0)  # A is told "it's yours" at once
    crash_ms = rng.uniform(0, CRASH_WITHIN_MS)
    promoted, _ = database.fail_over(crash_ms)
    holder, _ = database.read("job", promoted, crash_ms)
    return holder is None  # the new primary never heard of A, so it gives the lock to B


def raft_failover(seed: int) -> tuple[bool, float]:
    """The same crash, with the lock in the Raft log. (both hold it?, ms A waited for its lock)"""
    service = start(seed)
    a = service.acquire("job", "A", TTL)
    service.wait(a)
    run_for(service, random.Random(seed).uniform(0, CRASH_WITHIN_MS) / 1000)
    crash_leader(service)
    b = service.acquire("job", "B", TTL)
    service.wait(b)
    return holders_at_once([a, b]) > 0, (a.answered_at - a.sent_at) * 1000


def clock_run(seed: int, time_from: str) -> tuple[bool, bool, float]:
    """One follower is cut off, A gets the lock, the leader crashes, and B keeps asking.

    Returns (do the nodes disagree about the holder?, did A and B both hold it?, seconds from the
    end of A's lease until B got the lock).
    """
    rng = random.Random(seed)
    service = start(seed, clock_error_s=CLOCK_ERROR_S, time_from=time_from)
    leader = service.raft.leaders()[0][0]
    service.raft.partition({(leader + 1) % NODES})
    a = service.acquire("job", "A", TTL)
    service.wait(a)
    run_for(service, rng.uniform(0, TTL / 2))
    crash_leader(service)
    attempts: list[Request] = [a]
    while attempts[-1] is a or attempts[-1].answer is None:
        run_for(service, 0.05)
        attempts.append(service.acquire("job", "B", TTL))
        service.wait(attempts[-1])
    repair(service)  # the follower that was cut off now applies everything it missed, at once
    service.wait(service.get("nothing"))
    run_for(service, 0.1)
    holders = {replica.locks.holder("job") for replica in service.replicas}
    return (len(holders) > 1, holders_at_once(attempts) > 0,
            attempts[-1].answered_at - a.safe_until)


def paused_client(check_tokens: bool) -> tuple[int, int | None, bool, str]:
    """(A's token, B's token, was A's late write accepted?, what the file says at the end)"""
    service = start(seed=0)
    storage = FencedStorage(check_tokens)
    lease_a = service.wait(service.acquire("report", "A", ttl=10.0))
    crash_leader(service)  # the tokens must go on rising under the next leader
    run_for(service, PAUSE_S)  # A is frozen, for example by a long garbage collection
    lease_b = service.wait(service.acquire("report", "B", ttl=10.0))
    if lease_b:
        storage.write("report.csv", "written by B", lease_b.token)
    accepted = storage.write("report.csv", "written by A", lease_a.token)
    return lease_a.token, lease_b and lease_b.token, accepted, storage.data["report.csv"]


def main() -> None:
    print(f"SIMULATION: a coordination service on {NODES} nodes, built from chapters 09 and 18\n")

    print("[1/4] A setting, two writers and a watcher")
    service = start(seed=0)
    watch = service.watch("timeout")
    service.wait(service.put("timeout", "30", expected_version=0))
    seen = service.wait(service.get("timeout"))
    print(f"      both writers read timeout={seen.value}, version {seen.version}")
    for writer, value in (("first", "45"), ("second", "60")):
        version = service.wait(service.put("timeout", value, seen.version))
        print(f"      {writer} writer puts {value}, expecting version {seen.version}: "
              f"{'refused, read it again' if version is None else f'saved as version {version}'}")
    old = crash_leader(service)
    version = service.wait(service.put("timeout", "90", expected_version=2))
    print(f"      node {old}, the leader, crashes. A put of 90 is saved as version {version}")
    run_for(service, 0.2)
    print(f"      the watcher saw: {', '.join(c.value for c in watch.changes)}\n")

    print(f"[2/4] A gets the lock, the leader crashes within {CRASH_WITHIN_MS} ms, "
          f"B asks for the lock. {RUNS} runs")
    print(f"      {'where the lock is kept':<34}{'both hold it':>14}{'A waited for it':>18}")
    both_async = sum(async_failover(seed) for seed in range(RUNS))
    raft = [raft_failover(seed) for seed in range(RUNS)]
    both_raft, waited = sum(both for both, _ in raft), sum(ms for _, ms in raft) / RUNS
    print(f"      {'asynchronous replication (ch 19)':<34}{both_async:>14}{0:>15} ms")
    print(f"      {'Raft log (ch 18)':<34}{both_raft:>14}{waited:>15.0f} ms\n")

    print(f"[3/4] When does a lease end? Clocks are off by up to {CLOCK_ERROR_S:g} s. {RUNS} runs "
          "of a cut-off\n      follower, a leader crash, and B waiting for A's lease to end")
    print(f"      {'time comes from':<34}{'nodes disagree':>16}{'both hold it':>14}"
          f"{'B waited after the end':>24}")
    results = {}
    for time_from, label in (("node", "each node's own clock"),
                             ("leader", "the leader's clock, as it is"),
                             ("log", "the log, continued by each leader")):
        runs = [clock_run(seed, time_from) for seed in range(RUNS)]
        disagree, both = sum(run[0] for run in runs), sum(run[1] for run in runs)
        results[time_from] = disagree, both
        wait = sum(run[2] for run in runs) / RUNS
        print(f"      {label:<34}{disagree:>16}{both:>14}{wait:>22.1f} s")
    print()

    print("[4/4] A's lease lasts 10 s. The leader crashes and A is frozen for "
          f"{PAUSE_S:g} s. Then A writes")
    for check, label in ((False, "storage ignores tokens"), (True, "storage checks tokens")):
        token_a, token_b, accepted, content = paused_client(check)
        b_part = "B is refused" if token_b is None else f"B gets token {token_b} and writes"
        print(f"      {label}: A has token {token_a}, {b_part}.")
        print(f"        A's write is {'accepted' if accepted else 'refused'}. "
              f"The file says {content!r}")
    print()

    print(f"RESULT: after a failover, two clients held the lock in {both_async} of {RUNS} runs "
          f"with asynchronous\n        replication and {both_raft} with Raft. Nodes using their "
          f"own clocks disagreed in {results['node'][0]} runs,\n        and nodes using the time "
          f"in the log in {results['log'][0]}.")


if __name__ == "__main__":
    main()
