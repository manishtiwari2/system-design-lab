"""Break the service on purpose: crashes, partitions, and a check for two holders of one lock.

SIMULATION, like the service it attacks. Every choice comes from one seeded generator, so a seed
replays exactly.
"""

from __future__ import annotations

import random

from coordination import CoordinationService, Request, Watch


def crash_leader(service: CoordinationService) -> int:
    """Stop the newest leader. Returns its id."""
    node, _ = max(service.raft.leaders(), key=lambda leader: leader[1])
    service.raft.nodes[node].alive = False
    return node


def repair(service: CoordinationService) -> None:
    """Every node back, network whole again."""
    service.raft.heal()
    for node in service.raft.nodes:
        if not node.alive:
            service.raft.restart(node.id)  # with its log, term and vote: Raft keeps them on disk


def holders_at_once(requests: list[Request]) -> int:
    """Pairs of clients that both had good reason to believe they held the same lock."""
    held = [r for r in requests if r.op == "acquire" and r.done and r.answer]
    return sum(a.args["name"] == b.args["name"]
               and max(a.answered_at, b.answered_at) < min(a.safe_until, b.safe_until)
               for i, a in enumerate(held) for b in held[i + 1:])


def run_chaos(seed: int, time_from: str = "log", seconds: float = 6.0,
              fault_chance: float = 0.02) -> tuple[CoordinationService, list[Request], Watch]:
    """Six clients want one lock and count in one shared value while nodes crash and get cut off.

    Then everything is repaired and every open request gets its answer or gives up.
    """
    rng = random.Random(seed)
    service = CoordinationService(5, seed, clock_error_s=1.0, time_from=time_from)
    watch = service.watch("counter")
    requests: list[Request] = []
    latest: dict[int, Request] = {}  # each client's last request
    while service.now < seconds:
        if rng.random() < fault_chance:
            action = rng.choice(("crash", "cut off", "repair"))
            node = rng.randrange(5)
            if action == "crash":
                service.raft.nodes[node].alive = False
            elif action == "cut off":
                service.raft.partition({node})
            else:
                repair(service)
        for client in range(6):
            last = latest.get(client)
            if (last and not last.done and not last.gave_up) or rng.random() > 0.05:
                continue
            if last and last.op == "get":  # count one up from what it just read
                value, version = last.answer or ("0", 0)
                latest[client] = service.put("counter", str(int(value) + 1), version)
            elif rng.random() < 0.5:
                latest[client] = service.get("counter")
            else:
                latest[client] = service.acquire("job", f"client-{client}", ttl=0.5)
            requests.append(latest[client])
        service.tick()
    repair(service)
    while any(not r.done and not r.gave_up for r in requests):
        service.tick()
    service.wait(service.get("counter"))  # a new leader commits older entries with its first own
    for _ in range(20):
        service.tick()
    return service, requests, watch
