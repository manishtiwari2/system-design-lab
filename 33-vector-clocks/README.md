# 33 · Vector Clocks

![Animated recording of the demo](../assets/demos/33-vector-clocks.svg)

## The problem

In a leaderless or multi-leader distributed store, physical clocks drift—so "last-write-wins" based on wall-clock timestamps can silently drop concurrent updates. **Vector clocks** track causality using a per-node logical counter map (`{node_id: count}`). By comparing two vector clocks, a system can tell whether one version **happened-before** another (safe to overwrite), or whether two writes happened **concurrently** (a conflict that must be preserved as siblings and resolved by the application).

## What the demo proves

`python demo.py` runs three experiments against `ReplicaStore`:

1. **Physical Clock Drift vs. Causality:** Node B's wall clock is skewed behind Node A's, so LWW drops B's write. Vector clocks see `{A:1}` and `{B:1}` are concurrent and preserve both.
2. **Causal Overwrite:** Node B reads `{A:1}` and writes with that context clock, producing `{A:1, B:1}`, which cleanly overwrites `{A:1}` with no conflict.
3. **Concurrent Writes & Sibling Reconciliation:** Concurrent writes on A and B produce two siblings (`{A:1}` and `{B:1}`); `reconcile()` merges their clocks and increments A's counter to `{A:2, B:1}`.

<!-- demo-output:start -->
```
== Part 1: Physical Clock Drift vs. Causality ==
LWW winner (by wall clock): cart=[book] (dropped B's write)
Vector clock siblings: [(['book'], '{A:1}'), (['pen'], '{B:1}')]

== Part 2: Causal Overwrite ==
After causal update A -> B: [('alice-v2', '{A:1, B:1}')]

== Part 3: Concurrent Writes & Sibling Reconciliation ==
Concurrent siblings on A: [({'python'}, '{A:1}'), ({'distributed'}, '{B:1}')]
After reconcile on A: [(['distributed', 'python'], '{A:2, B:1}')]
```
<!-- demo-output:end -->

![Vector clocks sibling and reconciliation flow](../assets/33-vector-clocks.svg)

## How it works

1. **Increment on write:** When a node writes a key with a `context_clock`, it increments its own entry in the vector clock.
2. **Compare on apply:** When a replica receives a version, it compares clocks: if the incoming clock is `after` an existing one, it overwrites it; if `before` or `equal`, it is ignored; if `concurrent`, both are kept as siblings.
3. **Reconcile on read-repair or next write:** The client merges the sibling clocks element-wise (`max`), passes the merged clock as context, and collapses the siblings into one version.

## Trade-offs

- **No silent data loss vs. client complexity:** Vector clocks never silently drop concurrent writes like LWW, but clients must handle sibling lists and implement reconciliation logic.
- **Metadata growth vs. pruning:** A vector clock grows with the number of distinct writers/nodes; pruning old entries bounds size, at the risk of false concurrency if a pruned node reappears.

## The code

All in [vector_clock.py](vector_clock.py):

- [`VectorClock`](vector_clock.py#L13-L58): immutable `{node_id: count}` map with `increment()`, `merge()`, and `compare()`.
- [`VersionedValue`](vector_clock.py#L62-L66): pairs a stored value with its `VectorClock`.
- [`ReplicaStore`](vector_clock.py#L70-L115): stores sibling lists per key, never reuses its own counter, overwrites dominated versions in `_apply()`, and collapses siblings in `reconcile()`. (Keeping both writes as siblings when two clients omit context requires **Dotted Version Vectors**.)

## Run it

```bash
python demo.py
python -m unittest
```

## How it's done in production

- **Amazon Dynamo** (2007) used vector clocks to capture causality across leaderless replicas, returning siblings on reads for application-level reconciliation (e.g., merging shopping carts) and pruning clocks when they exceeded a size threshold.
- **Riak** uses vector clocks (and later **Dotted Version Vectors**) to track object causality across vnodes, letting clients resolve siblings on read or via CRDTs.

## Interview angle

1. "Why does Last-Write-Wins (LWW) lose data?" Physical clocks drift across machines (NTP skew, VM pauses), so a later real-world write can carry an earlier timestamp and be silently dropped.
2. "How do you compare two vector clocks?" Clock A is `before` B if every counter in A is `<=` B's and at least one is strictly `<`. If neither is `<=` the other, they are `concurrent`.
3. "What happens when two clients write concurrently?" Both versions are kept as siblings and returned on the next read so the application can merge them.
4. "How do you bound vector clock growth?" Prune the oldest-updated node entries once the clock exceeds a threshold (as Dynamo does), or use Dotted Version Vectors.
5. "Vector clocks vs. Lamport timestamps?" Lamport timestamps give a partial order (if A -> B then L(A) < L(B)), but cannot tell if two events are concurrent; vector clocks can.
6. "Who resolves siblings?" Either the client on read (e.g., unioning shopping cart items) or the database using a CRDT.
7. "Why pass a context clock on `put()`?" Without the context clock from the prior `get()`, the store cannot tell whether your write supersedes the old value or is concurrent with it.
8. "When is LWW still acceptable?" When writes are idempotent or only the latest state matters and occasional lost updates under contention are acceptable (e.g., metrics or cache).

## Red flags

- Using `time.time()` to order writes across distributed nodes without mentioning clock skew.
- Confusing Lamport timestamps with vector clocks (claiming Lamport timestamps detect concurrency).
- Forgetting that `put()` needs the `context_clock` from `get()` to establish causality.

## Challenges

Build these yourself in `vector_clock.py`, then run `python challenges.py`.

1. **Clock pruning:** add `prune(max_entries)` to `VectorClock` so clocks stay bounded.
2. **Dotted Version Vectors (DVV):** implement `DottedVersionVector` to track a `(node, counter)` dot separately from the base context.

## Go further

- DeCandia et al., [Dynamo: Amazon's Highly Available Key-value Store](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf) (SOSP 2007): §4.4 data versioning with vector clocks.
- Leslie Lamport, [Time, Clocks, and the Ordering of Events in a Distributed System](https://lamport.azurewebsites.net/pubs/time-clocks.pdf) (1978): happened-before relation.
- Riak, [Vector Clocks & Dotted Version Vectors](https://docs.riak.com/riak/kv/latest/learn/concepts/causal-context/index.html): causal context in production.
