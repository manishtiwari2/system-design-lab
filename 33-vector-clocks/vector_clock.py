"""Vector clocks: tracking causality without synchronized physical clocks.

SIMULATION: replicas are in-memory objects and there is no network. Every causal rule
is real: happened-before overwrites, concurrent writes become siblings, and reconcile
merges sibling clocks before advancing the local counter.
"""

from __future__ import annotations

from dataclasses import dataclass, field


class VectorClock:
    """Immutable map from node_id to logical counter."""

    def __init__(self, counts: dict[str, int] | None = None) -> None:
        self.counts: dict[str, int] = {
            k: v for k, v in (counts or {}).items() if v > 0
        }

    def increment(self, node_id: str) -> VectorClock:
        updated = dict(self.counts)
        updated[node_id] = updated.get(node_id, 0) + 1
        return VectorClock(updated)

    def merge(self, other: VectorClock) -> VectorClock:
        keys = set(self.counts) | set(other.counts)
        return VectorClock({
            k: max(self.counts.get(k, 0), other.counts.get(k, 0))
            for k in keys
        })

    def compare(self, other: VectorClock) -> str:
        """Return 'equal', 'before', 'after', or 'concurrent'."""
        keys = set(self.counts) | set(other.counts)
        less = False
        greater = False
        for k in keys:
            a = self.counts.get(k, 0)
            b = other.counts.get(k, 0)
            if a < b:
                less = True
            elif a > b:
                greater = True
        if not less and not greater:
            return "equal"
        if less and not greater:
            return "before"
        if greater and not less:
            return "after"
        return "concurrent"

    def __eq__(self, other: object) -> bool:
        return isinstance(other, VectorClock) and self.counts == other.counts

    def __repr__(self) -> str:
        items = ", ".join(f"{k}:{self.counts[k]}" for k in sorted(self.counts))
        return "{" + items + "}"


@dataclass(frozen=True)
class VersionedValue:
    """A stored value paired with the vector clock that produced it."""

    value: object
    clock: VectorClock


@dataclass
class ReplicaStore:
    """Key-value replica that preserves concurrent writes as siblings."""

    node_id: str
    _data: dict[str, list[VersionedValue]] = field(default_factory=dict)
    _counter: int = 0

    def get(self, key: str) -> list[VersionedValue]:
        return list(self._data.get(key, []))

    def put(
        self,
        key: str,
        value: object,
        context_clock: VectorClock | None = None,
    ) -> VersionedValue:
        base = context_clock if context_clock is not None else VectorClock()
        self._counter = max(self._counter, base.counts.get(self.node_id, 0)) + 1
        updated = dict(base.counts)
        updated[self.node_id] = self._counter
        return self._apply(key, VersionedValue(value, VectorClock(updated)))

    def _apply(self, key: str, incoming: VersionedValue) -> VersionedValue:
        existing = self._data.get(key, [])
        kept: list[VersionedValue] = []
        for item in existing:
            rel = item.clock.compare(incoming.clock)
            if rel in ("after", "equal"):
                return item
            if rel == "concurrent":
                kept.append(item)
            # rel == "before": dominated by incoming, so drop it
        kept.append(incoming)
        self._data[key] = kept
        return incoming

    def reconcile(
        self,
        key: str,
        resolved_value: object,
        context_clocks: list[VectorClock],
    ) -> VersionedValue:
        merged = VectorClock()
        for clk in context_clocks:
            merged = merged.merge(clk)
        return self.put(key, resolved_value, merged)
