"""Design a coordination service: locks and small config values that survive a failover.

SIMULATION: nodes are objects, the network is chapter 10's simulated one (nodes can crash and be
cut off from each other), and time is a number the caller moves forward. A crashed node keeps
its Raft log, as if it were on disk. Two chapters are imported unchanged:

    agree:  every change is a command in one replicated log, committed by a majority (chapter 18)
    lock:   each node applies those commands to its own LockService (chapter 09), in
            state_machine.py

A lease ends by time, and no two clocks agree. So the leader stamps each command with a time, and
that is the only time the locks ever see. Same log, same times, same answer on every node.

Terms used below:
    lease     - a lock that ends by itself after `ttl` seconds unless it is renewed.
    token     - a number that rises with every lease, so storage can refuse an old holder.
    log time  - the time stamped on commands. It never goes backwards, even with a new leader.
"""

from __future__ import annotations

import json
import random
import sys
from bisect import bisect_right
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from state_machine import Change, Lease, LockService, Replica

# Import the chapter, never copy it. parents[2] is the repo root.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "18-raft-consensus"))
from raft import RaftCluster  # noqa: E402

RETRY_S = 0.3  # no answer this long after sending: send the same request again
GIVE_UP_S = 5.0  # the client stops waiting; the request may still happen later
TIME_FROM = ("log", "leader", "node")  # "log" is right; the other two are bugs, for the demo


@dataclass(eq=False)
class Request:
    """A question to the service. `answer` means something once `done` is True."""
    id: str
    op: str
    args: dict[str, Any]
    sent_at: float  # when the client FIRST sent it, on its own clock
    done: bool = False
    gave_up: bool = False
    answer: Any = None
    answered_at: float | None = None
    node: int | None = None  # where it was last sent ...
    index: int = 0  # ... the log position it got there ...
    term: int = 0  # ... and that leader's term, to recognise it later
    last_try: float = 0.0

    @property
    def safe_until(self) -> float:
        """When the client must stop using its lease. Counted from sending, not from the answer:
        the lease began somewhere in between, and the client can't know where."""
        return self.sent_at + self.args["ttl"] if self.done and self.answer else self.sent_at


@dataclass(eq=False)
class Watch:
    key: str
    position: int  # everything up to this log position has been looked at
    changes: list[Change] = field(default_factory=list)


class CoordinationService:
    def __init__(self, nodes: int = 5, seed: int = 0, clock_error_s: float = 0.0,
                 time_from: str = "log") -> None:
        if time_from not in TIME_FROM:
            raise ValueError(f"time_from must be one of {TIME_FROM}, got {time_from!r}")
        self.raft = RaftCluster(nodes, random.Random(seed))
        self.time_from = time_from
        self._rng = random.Random(seed + 1)
        self.clock_error = [self._rng.uniform(-clock_error_s, clock_error_s)
                            for _ in range(nodes)]
        self.replicas = [Replica((lambda node=node: self.clock(node)) if time_from == "node"
                                 else None) for node in range(nodes)]
        self._took_over: dict[int, tuple[int, float, float]] = {}  # term, log time, own clock
        self._pending: list[Request] = []
        self._watches: list[Watch] = []
        self._ids = 0

    # ---- time ----

    @property
    def now(self) -> float:
        """Real time in seconds. Only clients and the demo may look: no node knows it exactly."""
        return self.raft.now / 1000

    def clock(self, node: int) -> float:
        return self.now + self.clock_error[node]

    def _stamp(self, node: int) -> float:
        """The time a leader writes into a command."""
        if self.time_from != "log":
            return self.clock(node)
        # Carry on from the last time in the log. A leader's own clock is used only to measure how
        # long it has been leading, so it doesn't matter whether that clock is slow or fast.
        _, log_time, own_clock = self._took_over[node]
        return log_time + (self.clock(node) - own_clock)

    def _note_new_leaders(self) -> None:
        for node, term in self.raft.leaders():
            if self._took_over.get(node, (None,))[0] != term:
                log = self.raft.logs[node]
                log_time = json.loads(log[-1].command)["time"] if log else 0.0
                self._took_over[node] = (term, log_time, self.clock(node))

    # ---- clients: each call returns a Request; `wait` for it, or keep calling `tick` ----

    def acquire(self, name: str, owner: str, ttl: float) -> Request:
        """Answer: a Lease, or None if someone holds the lock."""
        return self._start("acquire", name=name, owner=owner, ttl=ttl)

    def renew(self, lease: Lease, ttl: float) -> Request:
        """Answer: the longer Lease, or None if it already ended."""
        return self._start("renew", name=lease.name, owner=lease.owner, token=lease.token, ttl=ttl)

    def release(self, lease: Lease) -> Request:
        """Answer: False if it already ended, so it may be someone else's by now."""
        return self._start("release", name=lease.name, owner=lease.owner, token=lease.token)

    def get(self, key: str) -> Request:
        """Answer: a Value, or None. It goes through the log too, so it is never out of date."""
        return self._start("get", key=key)

    def put(self, key: str, value: str, expected_version: int) -> Request:
        """Answer: the new version, or None if the version isn't `expected_version` (0 = new)."""
        return self._start("put", key=key, value=value, expected_version=expected_version)

    def watch(self, key: str) -> Watch:
        """Every later change to `key` appears in `.changes`: in order, each exactly once. If the
        node it starts on is behind, the first few may be from just before the call."""
        watch = Watch(key, self._any_live_replica().applied)
        self._watches.append(watch)
        return watch

    def _start(self, op: str, **args: Any) -> Request:
        # A bad command would crash every node that applies it, so it must never reach the log.
        for name in ("name", "owner", "key", "value"):
            if not isinstance(args.get(name, ""), str):
                raise ValueError(f"{name} must be text, got {args[name]!r}")
        if "ttl" in args:  # chapter 09 knows this rule: let a throwaway lock service check it
            LockService().acquire("check", "check", args["ttl"])
        expected = args.get("expected_version", 0)
        if isinstance(expected, bool) or not isinstance(expected, int) or expected < 0:
            raise ValueError(f"expected_version must be a whole number >= 0, got {expected!r}")
        self._ids += 1
        request = Request(f"r{self._ids}", op, args, self.now)
        self._pending.append(request)
        self._send(request)
        return request

    def wait(self, request: Request) -> Any:
        while not request.done:
            if request.gave_up:
                raise TimeoutError(f"no answer to {request.op} within {GIVE_UP_S:g} s")
            self.tick()
        return request.answer

    # ---- the service ----

    def _send(self, request: Request) -> None:
        leaders = [node for node, _ in self.raft.leaders()]  # a cut-off old leader still counts
        request.node = self._rng.choice(leaders) if leaders else None
        if request.node is not None:
            command = {"id": request.id, "op": request.op, "args": request.args,
                       "time": self._stamp(request.node)}
            request.index = self.raft.propose(request.node, json.dumps(command)) or 0
            request.term = self.raft.nodes[request.node].term
            request.last_try = self.now

    def tick(self, step_ms: float = 10) -> None:
        self.raft.tick(step_ms)
        self._note_new_leaders()
        for replica, commands in zip(self.replicas, self.raft.applied.values()):
            replica.catch_up(commands)
        self._pending = [request for request in self._pending if not self._poll(request)]
        for watch in self._watches:
            self._feed(watch)

    def _poll(self, request: Request) -> bool:
        """True once the client has its answer or has stopped waiting."""
        node = request.node
        # "Our index is committed" isn't enough: a new leader may have put ANOTHER command there.
        # Same index and same term means it is ours (Raft's log matching rule).
        if (node is not None and self.raft.commit_index[node] >= request.index > 0
                and self.raft.logs[node][request.index - 1].term == request.term):
            request.answer = self.replicas[node].answers[request.id]
            request.done, request.answered_at = True, self.now
            return True
        if self.now - request.sent_at >= GIVE_UP_S:
            request.gave_up = True
            return True
        if request.node is None or self.now - request.last_try >= RETRY_S:
            self._send(request)
        return False

    def _any_live_replica(self) -> Replica:
        live = [node.id for node in self.raft.nodes if node.alive]
        return self.replicas[self._rng.choice(live or [0])]

    def _feed(self, watch: Watch) -> None:
        # The watcher may talk to a different node each time. That's safe because its place is a
        # log position: a node that is behind has nothing to add, and none repeats a change.
        replica = self._any_live_replica()
        if replica.applied > watch.position:
            start = bisect_right(replica.changes, watch.position, key=lambda change: change.index)
            watch.changes += [c for c in replica.changes[start:] if c.key == watch.key]
            watch.position = replica.applied
