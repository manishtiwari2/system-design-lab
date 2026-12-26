# Design 09 · Coordination Service

Many systems keep one small, very reliable service that answers questions like "who is allowed to run this job?" and "what is the current setting?". Everything else trusts its answers, so a wrong one is worse than none. If it gives the same lock to two clients, both do the work. This design keeps its locks and settings in a replicated log, so they survive a crash of the leader. It also runs three ways to get this wrong: copying the lock too late, trusting clocks, and trusting a client that was asleep.

It's the runnable companion to the [coordination service mock interview](../../interviews/09-coordination-service.md). Read that for the full 45-minute answer (cluster size, reads, log growth, regions). Run this to see the core of it work.

## The design

![Clients send acquire, renew, release, get, put and watch to the leader. The leader stamps each command with a time and adds it to one Raft log that a majority agrees on (chapter 18). Five nodes apply the same commands with the same times to their own LockService (chapter 09), so each one says that B holds the job with token 2. Below, results from 200 runs. With each node's own clock, nodes disagree in 200 runs. With the leader's clock as it is, two clients hold the lock in 83 runs. With the time continued from the log, both are 0.](../../assets/designs/09-coordination-service.svg)

One idea carries the whole design: **a node may only use what is in the log.** Every node gets the same commands in the same order. If nothing else affects the result, all nodes reach the same state.

- **Agree:** every request goes to the **leader**, which adds it to the log. It counts once a **majority** of the nodes has it, so it survives a crash of any two out of five.
- **Lock:** a lock is a **lease**: it ends by itself after a while, so a client that dies can't keep it forever. Each lease comes with a **fencing token**, a number that rises every time the lock is given out.
- **Settings:** `put` names the version it expects. If someone else wrote in the meantime, it's refused, and the caller must read again.
- **Watch:** a watcher remembers its position in the log. After a failover it carries on from there on another node, so it misses nothing and sees nothing twice.

### The tricky part: what time is it?

A lease ends by time, and time isn't in the log unless you put it there.

1. **Each node checks its own clock.** This breaks even when every clock is perfect. A node that was cut off gets the missed commands late and applies them all at once. To that node, "A takes the lock" and "B takes the lock", two seconds apart, happen in the same moment. So it refuses B, while the others gave B the lock.
2. **The leader writes its clock into each command.** Now all nodes agree. But when the leader crashes, the next one has a different clock. If it's half a second fast, A's lease ends half a second early, while A is still using it.
3. **Each new leader carries on from the last time in the log.** It uses its own clock only to measure how long it has been leading. Whether that clock shows the right time no longer matters, only that it runs at the right speed.

The third way is what this design does. Its price: time that passed between the last command and the new leader taking over isn't counted, so **after a failover a lease can last longer than promised, but never shorter**. In the demo, B got the lock 0.8 s after A's lease should have ended, against 0.1 s for the other two ways. For a lock, late is the safe direction.

## Built from two chapters

Nothing here is re-implemented. Each part is imported, unchanged, from the chapter that teaches it:

| Part | Chapter | Its job in this design |
|---|---|---|
| One log that a majority agrees on | [18](../../18-raft-consensus/) | `RaftCluster` elects a leader, copies the log and never loses a committed command. It builds on [chapter 10](../../10-leader-election/)'s simulated network, which is how nodes crash and get cut off |
| Leases, tokens and safe release | [09](../../09-distributed-lock/) | Every node runs a `LockService` whose clock is the time in the log. The demo's storage is `FencedStorage` |

The demo also imports [chapter 19](../../19-database-replication/), to show the same lock on asynchronous replication. The time rule, the retries, the versions and the watches are this design's own code, because they are the design.

## The code

Three files: what one node does, the service around it, and the faults that attack it.

- [state_machine.py](state_machine.py), 74 lines. [`Replica`](state_machine.py#L36-L74) is one node's locks and values.
  - [Line 42](state_machine.py#L42) is the heart of the design: chapter 09's `LockService` accepts any clock, so it gets one that returns the time in the log.
  - [Lines 53 to 56](state_machine.py#L53-L56) apply a repeated request once. Without this, a client that asks again because the answer got lost would be refused its own lock.
- [coordination.py](coordination.py), 215 lines. The service and its clients.
  - [`_stamp`](coordination.py#L98-L105) and [`_note_new_leaders`](coordination.py#L107-L112) are the time rule from above.
  - [`_poll`](coordination.py#L187-L202) decides when a client gets its answer: only when its own command is committed. That's why an old leader that was cut off can't give out a lock.
  - [`safe_until`](coordination.py#L58-L61) tells a client when to stop using its lease. It counts from when the request was *sent*, not from when the answer came back, because the lease may have started at any moment in between.
  - [`_start`](coordination.py#L143-L157) checks the input first. A command that makes a node crash would crash every node, because they all apply it.
- [chaos.py](chaos.py), 77 lines. [`run_chaos`](chaos.py#L37-L77) lets six clients compete while nodes crash and get cut off, and [`holders_at_once`](chaos.py#L29-L34) looks for two clients that both had good reason to believe they held the lock.

## Run it

```bash
python demo.py
python -m unittest
```

The demo is a simulation: nodes are objects, the network is chapter 10's simulated one, time is a number the code moves forward, and every crash and clock error comes from a fixed seed. A crashed node keeps its log, as if it were on disk. Real output:

![Animated recording of python demo.py](../../assets/demos/designs/09-coordination-service.svg)

The same output as text:

<!-- demo-output:start -->
```text
SIMULATION: a coordination service on 5 nodes, built from chapters 09 and 18

[1/4] A setting, two writers and a watcher
      both writers read timeout=30, version 1
      first writer puts 45, expecting version 1: saved as version 2
      second writer puts 60, expecting version 1: refused, read it again
      node 3, the leader, crashes. A put of 90 is saved as version 3
      the watcher saw: 30, 45, 90

[2/4] A gets the lock, the leader crashes within 50 ms, B asks for the lock. 200 runs
      where the lock is kept              both hold it   A waited for it
      asynchronous replication (ch 19)              57              0 ms
      Raft log (ch 18)                               0             35 ms

[3/4] When does a lease end? Clocks are off by up to 0.5 s. 200 runs of a cut-off
      follower, a leader crash, and B waiting for A's lease to end
      time comes from                     nodes disagree  both hold it  B waited after the end
      each node's own clock                          200             0                   0.1 s
      the leader's clock, as it is                     0            83                   0.1 s
      the log, continued by each leader                0             0                   0.8 s

[4/4] A's lease lasts 10 s. The leader crashes and A is frozen for 15 s. Then A writes
      storage ignores tokens: A has token 1, B gets token 2 and writes.
        A's write is accepted. The file says 'written by A'
      storage checks tokens: A has token 1, B gets token 2 and writes.
        A's write is refused. The file says 'written by B'

RESULT: after a failover, two clients held the lock in 57 of 200 runs with asynchronous
        replication and 0 with Raft. Nodes using their own clocks disagreed in 200 runs,
        and nodes using the time in the log in 0.
```
<!-- demo-output:end -->

What to notice:

- **Part 1: the second writer is refused, not ignored.** Both read version 1. The first write made it version 2, so the second one was based on old data. The watcher saw every value once, although the leader crashed in the middle.
- **Part 2: asynchronous replication lost the lock in 57 of 200 failovers.** A was told "it's yours" before any copy existed. When the primary crashed first, the new one had never heard of A and gave the lock to B. With Raft, A gets no answer until a majority has the command, so A waits (35 ms here, because chapter 18 sends its log along with a heartbeat every 50 ms).
- **Part 3, own clocks: the nodes disagreed in every run.** The node that was cut off still says A holds the lock. If it became the leader later, it would also hand out a token that was already used.
- **Part 3, the leader's clock: all nodes agreed, and it was still wrong.** In 83 of 200 runs the new leader ended A's lease early and gave the lock to B while A was still entitled to it. Agreement alone isn't enough: the nodes can agree on a wrong time.
- **Part 4: the service did everything right, and the file was still damaged.** A was frozen, woke up and wrote, not knowing its lease was over. No lock service can prevent that. Only the storage can, by refusing token 1 after it has seen token 2.

## Predict, then run

Change one line in [demo.py](demo.py), write down what you expect, then run it. Each answer quotes the real output, and CI re-runs every experiment, so the answers can't go stale.

1. **`CLOCK_ERROR_S = 0.0`**: every clock is perfect. Which of the three ways are safe now?
   <details><summary>Answer</summary>

   <!-- predict: CLOCK_ERROR_S = 0.5 => CLOCK_ERROR_S = 0.0 -->
   ```text
   each node's own clock                          200             0                   0.1 s
   the leader's clock, as it is                     0             0                   0.1 s
   the log, continued by each leader                0             0                   0.8 s
   ```
   The leader's clock becomes safe, but only because no clock is ever wrong. Nodes using their own clocks still disagree in all 200 runs: the problem was never that the clocks differ, but that nodes apply the same command at different moments.
   </details>

2. **`CRASH_WITHIN_MS = 10`**: the leader crashes sooner after granting the lock. What happens in part 2?
   <details><summary>Answer</summary>

   <!-- predict: CRASH_WITHIN_MS = 50 => CRASH_WITHIN_MS = 10 -->
   ```text
   asynchronous replication (ch 19)             179              0 ms
   Raft log (ch 18)                               0             35 ms
   ```
   179 of 200 locks are lost, because there's hardly any time to copy them. Raft still loses none. Its promise doesn't depend on how fast the copies are, because A hears nothing until they exist.
   </details>

3. **`PAUSE_S = 5.0`**: A wakes up while its 10-second lease is still running. Does the storage refuse A's write?
   <details><summary>Answer</summary>

   <!-- predict: PAUSE_S = 15.0 => PAUSE_S = 5.0 -->
   ```text
   storage checks tokens: A has token 1, B is refused.
     A's write is accepted. The file says 'written by A'
   ```
   No, and it shouldn't. A still holds the lock, B was refused, and token 1 is the newest the storage has seen. The check only stops writers that have really been replaced.
   </details>

## Trade-offs

| | Asynchronous copies | This design |
|---|---|---|
| **A granted lock survives a failover** | Not always: 57 of 200 were lost | Yes |
| **Time to grant a lock** | Immediate | One trip to a majority |
| **When the network splits** | Both sides may hand out the lock | The smaller side hands out nothing |
| **After a failover** | The lock may be free too early | A lease may last longer than promised |
| **Good fit** | Locks that only save work, where a rare double run is harmless | Locks and settings that must never be wrong |

## How it's done in production

- **Consul** makes the same promise about time. Its docs describe a session's TTL as a lower limit: it's never ended early, may be ended late, and starts again when a new leader takes over. They also warn that time may not run at the same speed on the client and the servers.
- **etcd** is built on Raft too. Its lease code restarts all leases when a node becomes the leader. So that a long lease doesn't start from zero every time, the leader can write the remaining time into the Raft log now and then.
- **etcd's docs are clear about locks:** owning a lease doesn't prove that you hold the lock, because the server and the client measure time with their own clocks. To protect something outside etcd, that resource must check a version number itself. That's part 4 of the demo.
- **Jepsen** tested etcd 3.4.3 in 2020. Reads, writes and watches behaved as they should, but its locks could be held by two clients at once, most often with leases of 1 to 3 seconds.
- **Redis' docs** describe part 2 step by step: A gets the lock, the master crashes before copying it, the replica takes over, and B gets the same lock.
- **Google's Chubby** calls its fencing token a **sequencer**. For servers that can't check one, it has a **lock-delay**: if a holder fails, nobody can take the lock for a while (at most a minute), so late requests from the old holder have time to arrive.

## What this design leaves out

Each of these is a good interview follow-up:

- **Shorter waits after a failover.** If the leader wrote the time into the log every second, even when nobody asks for anything, a new leader would know better how much of each lease is left. It costs one log entry a second.
- **Clocks that run at a different speed.** The design ignores what a clock shows, but trusts how fast it runs. Real clients stop using a lease a little before it ends.
- **A growing log.** The log, the answers and the list of changes are kept forever here. Real systems save a **snapshot** of the state and delete the old log ([chapter 11](../../11-write-ahead-log/)), and forget old request IDs after a while ([chapter 13](../../13-idempotency-and-retries/)).
- **Cheaper reads.** `get` goes through the log, so it's never out of date, but it costs as much as a write. [Design 05](../05-kv-store/) shows what goes wrong when a leader simply answers from its own copy.
- **Waiting in line.** A client that is refused must ask again. Real services let it watch the lock, or queue for it.

## Go further

- [Consul: Sessions](https://developer.hashicorp.com/consul/docs/dynamic-app-config/sessions): what a TTL promises, clock speed, and lock-delay.
- etcd: [Notes on the usage of lock and lease](https://etcd.io/docs/v3.5/learning/why/#notes-on-the-usage-of-lock-and-lease), and [the code that manages leases](https://github.com/etcd-io/etcd/blob/main/server/lease/lessor.go) (see `Promote` and `Checkpoint`).
- [Jepsen: etcd 3.4.3](https://jepsen.io/analyses/etcd-3.4.3), Kyle Kingsbury, 2020: section 3.2 is about locks.
- [Distributed Locks with Redis](https://redis.io/docs/latest/develop/clients/patterns/distributed-locks/): why a replica isn't enough.
- [The Chubby lock service for loosely-coupled distributed systems](https://static.googleusercontent.com/media/research.google.com/en//archive/chubby-osdi06.pdf), Mike Burrows, 2006: section 2.4 covers sequencers and lock-delay.
- [How to do distributed locking](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html), Martin Kleppmann, 2016: the paused client, and why the storage must check the token.
- [Chapter 09](../../09-distributed-lock/) and [chapter 18](../../18-raft-consensus/): the two parts this design imports.
