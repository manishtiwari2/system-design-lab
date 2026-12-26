"""One node's copy of the locks and values: a pure function of the log.

Raft (chapter 18) gives every node the same commands in the same order. That is only useful if
applying them gives the same result everywhere, so nothing in here may depend on the node: not on
its clock, not on when it applies a command, and not on how often a command was sent.

Terms used below:
    log time - the time stamped on the last command applied. It never goes backwards.
    version  - how many times a value was written. `put` succeeds only if you name the right one.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, NamedTuple

# Import the chapter, never copy it. parents[2] is the repo root.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "09-distributed-lock"))
from distributed_lock import Clock, Lease, LockService  # noqa: E402


class Value(NamedTuple):
    value: str
    version: int


class Change(NamedTuple):
    index: int  # its position in the log: the same on every node
    key: str
    value: str
    version: int


class Replica:
    """One node's locks and values. Built only by applying the log, in order."""

    def __init__(self, own_clock: Clock | None = None) -> None:
        """own_clock is THE BUG, kept for the demo: leases that end by this node's own clock."""
        self.time = 0.0  # log time
        self.locks = LockService(clock=own_clock or (lambda: self.time))
        self.values: dict[str, Value] = {}
        self.changes: list[Change] = []  # what watchers read
        self.answers: dict[str, Any] = {}  # request id -> its answer
        self.applied = 0

    def catch_up(self, commands: list[str]) -> None:
        for command in commands[self.applied:]:
            self.applied += 1
            request = json.loads(command)
            self.time = max(self.time, request["time"])
            # A retry can put the same request in the log twice. Applying `acquire` twice would
            # refuse the client its own lock, so the second copy changes nothing (chapter 13).
            if request["id"] not in self.answers:
                self.answers[request["id"]] = self._execute(request["op"], request["args"])

    def _execute(self, op: str, args: dict[str, Any]) -> Any:
        if op == "acquire":
            return self.locks.acquire(**args)
        if op in ("renew", "release"):
            # Chapter 09 finds the lease by name and token; its own expiry time is the one used.
            lease = Lease(args["name"], args["owner"], args["token"], expires_at=0.0)
            return self.locks.renew(lease, args["ttl"]) if op == "renew" else \
                self.locks.release(lease)
        current = self.values.get(args["key"])
        if op == "get":
            return current
        version = current.version if current else 0
        if args["expected_version"] != version:
            return None  # someone else wrote first: the caller must read again and decide again
        self.values[args["key"]] = Value(args["value"], version + 1)
        self.changes.append(Change(self.applied, args["key"], *self.values[args["key"]]))
        return version + 1
