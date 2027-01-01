# System Design Lab

**Run 32 system design concepts in plain Python and watch each one work, with nothing to install.**

[![CI](https://github.com/manishtiwari2/system-design-lab/actions/workflows/ci.yml/badge.svg)](https://github.com/manishtiwari2/system-design-lab/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)

<!-- Top demo: this is an animated recording of a real run, made by scripts/make_terminal_svg.py.
     To show your own GIF instead, save it as assets/demo.gif (about 800px wide, under 5 MB)
     and change the path below. -->
![Animated recording of chapter 03's demo](assets/demos/03-consistent-hashing.svg)

## Try it in one command

You need [Git](https://git-scm.com/downloads) and [Python 3.11 or newer](https://www.python.org/downloads/). No packages, no `.env` file, no database.

```bash
git clone https://github.com/manishtiwari2/system-design-lab.git; cd system-design-lab; python learn.py demo 03
```

It ends like this: adding a server moves 80% of keys with `hash % N` and 17% with a hash ring.

No Python on this machine? Open the repo in your browser instead, with Python ready (needs a GitHub account), and run `python learn.py demo 03` in its terminal:

[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/manishtiwari2/system-design-lab)

## Quickstart

Run these from the `system-design-lab` folder:

```bash
python learn.py list        # see all chapters and designs
python learn.py demo 13     # retries that charge a customer twice, and the fix
python learn.py test 03     # run one chapter's tests
python quiz.py 03           # quiz yourself on that chapter
```

Then read the chapter's README, for example [03 Consistent Hashing](03-consistent-hashing/).

[First-hour guide](START_HERE.md) · [4-week study plan](STUDY_PLAN.md) · [Mock interviews](interviews/) · [End-to-end designs](designs/) · [Cheat sheet](CHEATSHEET.md) · [Glossary](GLOSSARY.md) · [Troubleshooting](#troubleshooting)

**Have an hour?** [START_HERE.md](START_HERE.md) is a guided first hour: four demos, and a question to answer before each one, so you find out what you actually expected.

## Why this repo

![System Design Lab, maintained by Manish Tiwari](assets/banner.svg)

**Maintained by [Manish Tiwari](https://github.com/manishtiwari2)**

**Most system design resources tell you how things work. This one lets you run them.**

32 core system design concepts, each as roughly 150 lines of readable Python that you run with one command, and that **shows you the idea working**: the double charge an idempotency key prevents, the 80% of keys that move when you add a server to `hash % N`, the committed write a Raft cluster refuses to lose. Each chapter then tells you what real systems do differently, and what interviewers will ask you about it.

- **Runnable, not just readable.** `python demo.py` prints the concept happening. No frameworks, no `pip install`: Python 3.11+ standard library only.
- **Every number is real.** CI checks each README's output against a fresh run on Linux and Windows on every push, and on macOS daily. Nothing is typed by hand.
- **Built for interviews.** 240 interview questions (8 per chapter), each with an answer hint and the follow-up you'll likely get next, plus 11 full mock interviews, a 120-question terminal quiz, a [4-week study plan](STUDY_PLAN.md) and the questions as [Anki flashcards](STUDY_PLAN.md#flashcards).
- **Sourced.** Every claim about Redis, Stripe, Cassandra, AWS, Raft and the rest links to a primary source: official docs, the original paper, or the engineering blog.
- **Tested.** 600+ unit tests, including property tests ("a hash ring only moves keys to the new node") and chaos tests ("no two Raft nodes ever apply different commands").

> Preparing for an interview, now or one day? Star the repo so it's one click away the week before yours. It also helps the next person preparing find it.

## Project commands

Run these commands from the repository root using Python 3.11 or newer. No packages are required.

| Command | Purpose |
|---|---|
| `python learn.py list` | Browse the chapters and complete designs |
| `python learn.py demo 03` | Run a chapter demo by number |
| `python learn.py demo designs/01` | Run the complete URL shortener design |
| `python learn.py test 03` | Test a single chapter |
| `python learn.py test` | Run all chapter, design and repository tests |
| `python learn.py check` | Run tests and validate documentation and generated recordings |
| `python quiz.py 03` | Practice the chapter questions |

Pass demo options after the chapter or design ID. For example, `python learn.py demo 13 --seed 7` runs the retry simulation with a different seed. Use `python learn.py demo 13 --help` to see the options that demo accepts.

You can also run `python demo.py` and `python -m unittest` directly inside any chapter or design folder.

## The chapters

### Part 1 · Handling traffic

| # | Chapter | What the demo proves |
|---|---|---|
| 01 | [Rate Limiter](01-rate-limiter/) | Both algorithms cut a 30-request burst to 10, then disagree: the token bucket allows 9 more in the next half second, the sliding window allows 0 |
| 04 | [Load Balancer](04-load-balancer/) | Least connections cuts average request time from 4.67 to 2.80 ticks around one slow server; health checks let 2 requests hit a dead one first |
| 07 | [Circuit Breaker](07-circuit-breaker/) | Turns 73 two-second timeouts into instant failures, saving 146 s of waiting, yet trips 2.4 s *after* the outage, for a reason you need to know |
| 30 | [Backpressure & Load Shedding](30-backpressure-load-shedding/) | A 20-second burst makes 6,195 of 9,426 answers too late when the queue has no limit; refusing 914 requests early leaves 0 late, and holding callers refuses none but blocks one for 9.1 s |
| 13 | [Idempotency Keys & Retries](13-idempotency-and-retries/) | Lost replies charge 181 customers twice without idempotency keys and none with them; jitter cuts a 1,000-request retry spike to 165 |
| 24 | [Distributed Tracing](24-distributed-tracing/) | Halving a service off the critical path saves 0 ms, on it 29 ms; one service dropping `traceparent` splits a trace in two; head sampling keeps 4 of 34 failures, tail sampling all 34 |
| 31 | [Service Discovery](31-service-discovery/) | Heartbeat expiry evicts dead instances, a 5 s client cache serves stale routes until refresh, and stale-cache fallback keeps routing during a registry outage |

### Part 2 · Storing and finding data at scale

| # | Chapter | What the demo proves |
|---|---|---|
| 02 | [LRU Cache](02-lru-cache/) | A cache holding 1% of the keys serves 21% of requests; 20% of the keys serves 69% |
| 03 | [Consistent Hashing](03-consistent-hashing/) | Adding a 5th server moves 80% of keys with `hash % N` and 17% with a hash ring, and shows why Python's `hash()` breaks it |
| 05 | [URL Shortener](05-url-shortener/) | From one known sequential code, an attacker finds all 999 other links; 10,000 guesses at random codes find 0 |
| 20 | [Caching Strategies](20-caching-strategies/) | Cache-aside hit 65.8% against write-through's 95.0%; a hot key's stampede of about 41 database loads drops to 1 with single-flight or XFetch |
| 21 | [CDN & Edge Caching](21-cdn-edge-caching/) | Origin requests fell from 50,000 to 10,565 and latency from 170 to 52 ms; ETags cut origin bytes from 528 to 161 MB; a raw cache key cut hits from 79% to 34% |
| 08 | [Bloom Filter](08-bloom-filter/) | 23.4 KB answers "definitely not here" for 99% of missing keys with zero false negatives; overfilled 5x, it's wrong 83% of the time |
| 29 | [Count-Min Sketch](29-count-min-sketch/) | 10,000 fixed counters tracked 100,000 events over 13,223 distinct items, never undercounted any, and put the top item at 9,593 vs exact 9,586 |
| 27 | [Database Indexes](27-database-indexes/) | A B-tree finds one row in 4 disk pages instead of 1,000; random IDs make it write 34,106 pages where increasing IDs write 1,019, and an LSM tree writes 1,460 for both |
| 12 | [Database Sharding](12-database-sharding/) | Range sharding on increasing IDs sends 100% of new writes to one shard; hashing fixes that but makes every range query ask all shards |
| 16 | [Geohashing](16-geohashing/) | Two points 69 m apart share no prefix; searching 9 cells checks 454 shops instead of 50,000, while skipping the neighbours misses 52% |
| 22 | [Inverted Index & Search](22-search-inverted-index/) | A rare-word query checks 405 postings instead of 50,000 titles with identical results; counting matches ranks a keyword-stuffed listing first, BM25 ranks it last |

### Part 3 · Never losing a write

| # | Chapter | What the demo proves |
|---|---|---|
| 06 | [Message Queue](06-message-queue/) | A worker crash causes 2 duplicate deliveries, a zombie worker's stale acknowledgement is refused, and a poison message reaches the dead-letter queue |
| 11 | [Write-Ahead Log](11-write-ahead-log/) | Every acknowledged write survives a crash, a half-written record is cut off safely, and damage mid-log stops start-up instead of deleting 6 good records |
| 28 | [Transactions & Isolation](28-transactions-and-isolation/) | Two people buy the last of 10 seats and snapshot isolation sells 11; of 86 ways to overlap two transactions, read committed gets 57 wrong, snapshot 36 and serializable 0, for 1.6% of payments run twice |
| 14 | [Event Sourcing](14-event-sourcing/) | Two servers overdraw an account to -50 without a version check; with one, the second withdrawal is re-decided and refused |
| 19 | [Database Replication](19-database-replication/) | Reading 50 ms after a write, 101 of 200 users saw stale data on a replica; async failover lost 3 confirmed writes, semi-sync 27 when its acking replica died too |
| 23 | [Stream Processing & Windowing](23-stream-windowing/) | Counting by arrival time puts 3,148 taps in the wrong minute; a 30 s watermark makes first results 96.7% complete, and allowed lateness makes every count exact |
| 32 | [Saga Pattern](32-saga-pattern/) | A shipping failure after inventory reservation and payment triggers reverse-order compensations, restoring `stock=10` and `balance=200` with idempotent retries |
| 33 | [Transactional Outbox](33-transactional-outbox/) | Random crashes leave 41 of 1,000 dual-write orders orphaned (4.1%), while an atomic outbox + relay leaves 0 orphaned and deduplicates relay retries |

### Part 4 · Coordinating many machines

| # | Chapter | What the demo proves |
|---|---|---|
| 09 | [Distributed Lock](09-distributed-lock/) | A client paused past its lease overwrites newer data even though the lock service worked perfectly; fencing tokens reject the stale write |
| 10 | [Leader Election](10-leader-election/) | A crashed leader is replaced in 190 ms; during a partition two nodes believe they lead; identical timeouts deadlock 100 of 100 elections |
| 15 | [Gossip Protocol](15-gossip-protocol/) | 10,000 nodes learn an update in 11 rounds at 2 messages per node per round, even with 30% message loss and 20% of nodes dead |
| 17 | [Merkle Trees](17-merkle-trees/) | 47 hash comparisons find 3 differences among 100,000 keys, and one hashing shortcut lets a forged dataset match the real root |
| 18 | [Raft Consensus](18-raft-consensus/) | In 200 randomized crash-and-partition runs: 0 safety violations with Raft's voting rule, 143 without it |

### Part 5 · Security

| # | Chapter | What the demo proves |
|---|---|---|
| 25 | [Authorization](25-authorization/) | Checking only the login lets one employee read 2,987 other people's documents; random IDs hide them until IDs leak (25 of 25 read); checking every request: 0. Answering 403 reveals 1,987 real IDs, 404 reveals 0 |

### Part 6 · Planning

| # | Chapter | What the demo proves |
|---|---|---|
| 26 | [Capacity Estimation](26-capacity-estimation/) | Rounding every input to one digit changes no estimate by more than 22%; Little's Law predicts 154.2 requests in flight and the simulation measures 154.3; one worker at 95% busy takes 16x its work time, at 50% 2x |

## Ace the interview: classic prompts and the chapters that answer them

Each prompt has a **full 45-minute mock interview** in [`interviews/`](interviews/): clarifying questions, estimates, API, architecture, deep dives that cite the chapter demos, follow-ups, and the red flags interviewers notice.

### End-to-end designs

Combine the chapter implementations into complete services and observe their behavior under simulated traffic and failures. See [all designs](designs/) for the architecture, code and experiments.

| Design | Run from the root | Highlight |
|---|---|---|
| [URL shortener](designs/01-url-shortener/) | `python learn.py demo designs/01` | 85% of 100,000 redirects avoid the database |
| [Chat app](designs/02-chat-app/) | `python learn.py demo designs/02` | Sequence numbers and message IDs eliminate misordering and duplicates in the simulation |
| [Payment system](designs/03-payment-system/) | `python learn.py demo designs/03` | End-to-end idempotency eliminates duplicate charges across 2,000 orders |
| [News feed](designs/04-news-feed/) | `python learn.py demo designs/04` | Hybrid fan-out uses 10% of push writes and 49% of pull reads |
| [Key-value store](designs/05-kv-store/) | `python learn.py demo designs/05` | A Raft-backed store passes all 50 seeded linearizability checks during faults |
| [Notification service](designs/06-notification-service/) | `python learn.py demo designs/06` | A circuit breaker keeps a dead SMS provider from slowing email, and one idempotency key stops duplicate messages |
| [Nearby drivers](designs/07-nearby-drivers/) | `python learn.py demo designs/07` | Nine geohash cells find the 20 nearest drivers by checking 244 of 4,735, with the same answer as checking all of them |
| [Job scheduler](designs/08-job-scheduler/) | `python learn.py demo designs/08` | 368 scheduler and worker crashes in 2,400 runs, and no run is lost or applied twice |
| [Coordination service](designs/09-coordination-service/) | `python learn.py demo designs/09` | A lock kept in a Raft log survives every one of 200 leader crashes; with asynchronous replication, 57 crashes give it to two clients |
| [Distributed cache](designs/10-distributed-cache/) | `python learn.py demo designs/10` | Two copies keep the hit rate at 100.0% vs 82.9% when a node dies, tombstones cut stale reads from 200 to 0, and hot-key replicas drop peak load from 3.17x to 1.10x |

### Mock interview topics

| When the interviewer says... | Read | What you'll be able to discuss |
|---|---|---|
| ["Design a rate limiter"](interviews/01-rate-limiter.md) | 01, 13, 04 | Token bucket vs. sliding window, Redis + Lua atomicity, global limits across regions, 429 + `Retry-After` |
| ["Design TinyURL"](interviews/02-url-shortener.md) | 05, 02, 12, 01, 20, 21, 27 | Base62, collision maths, enumeration attacks, 301 vs. 302, caching the read path, sharding the store, what random codes cost an index, CDN cache keys, stampedes on viral links |
| ["Design a distributed cache"](interviews/03-distributed-cache.md) | 02, 03, 15, 17, 20 | Eviction, consistent hashing with virtual nodes, hot keys, membership by gossip, repairing replicas, stampede defences, write-through vs. write-back |
| ["Design a key-value store"](interviews/04-key-value-store.md) (Dynamo, Cassandra) | 03, 08, 11, 27, 15, 17, 18, 19 | Partitioning, LSM trees against B-trees, Bloom filters on the read path, durability, failure detection, anti-entropy, consensus, stale replica reads |
| ["Design a payment system"](interviews/05-payment-system.md) | 13, 06, 14, 28, 09, 19, 24 | Idempotency keys, at-least-once delivery, an event-sourced ledger, optimistic concurrency, isolation levels, fencing, replication modes for the ledger, tracing a slow checkout |
| ["Design a notification or email service"](interviews/06-notification-service.md) | 06, 13, 07, 01, 23, 24 | Queues and fan-out, dead-letter queues, retries with jitter, breakers on flaky providers, tracing a lost message, late webhooks |
| ["Design nearby drivers"](interviews/07-nearby-drivers.md) (Uber, Yelp) | 16, 12, 02, 23 | Geohash cells and neighbours, sharding by region, caching hot areas, moving objects, late and out-of-order pings |
| ["Design a job scheduler"](interviews/08-job-scheduler.md) | 09, 10, 06, 13 | Leases and fencing so a job runs once, electing the scheduler, queues for the work |
| ["Design a config or coordination service"](interviews/09-coordination-service.md) | 10, 18, 09, 11, 19 | Terms and majorities, log replication, odd cluster sizes, leases built on consensus, why async replication isn't enough |
| ["Design a chat or messaging app"](interviews/10-chat-app.md) | 06, 04, 12, 13, 19, 21, 22 | Per-conversation ordering, connection balancing, sharding by user, duplicate-safe delivery, read-your-writes, media on a CDN, history search |
| ["Design a news feed"](interviews/11-news-feed.md) (Twitter, Instagram) | 06, 02, 12, 03, 20, 21, 26 | Push vs. pull vs. hybrid fan-out, the celebrity problem, timelines as a cache of post IDs, caching only active users, sharding by user, hot post lists, sizing the fan-out workers |

## Test yourself

```bash
python quiz.py              # 10 random questions across all chapters
python quiz.py --count 5    # 5 random questions instead (1 up to the whole quiz)
python quiz.py 03           # every question for one chapter
```

A 120-question multiple-choice quiz (4 per chapter, separate from the 240 interview questions), each with an explanation and the chapter to reread if you miss it. Every chapter also has two hands-on challenges: build the feature, then run `python challenges.py` to check it.

## Night-before cheat sheet

[CHEATSHEET.md](CHEATSHEET.md) puts all 32 chapters on one page: the idea, the trade-off, the number to remember from each demo, and the interview question it answers.

[NUMBERS.md](NUMBERS.md) is the page of figures for estimates: latencies, powers of two, requests per day to per second, and the downtime each nine allows. A test recalculates every computed figure on it.

## What's inside every chapter

1. **The problem**, as a concrete scenario with real-feeling numbers.
2. **How it works**, with a diagram and every term defined before it's used.
3. **The code**: about 150 commented lines, with README links to the exact lines that matter.
4. **A deterministic demo** whose real output is in the README, plus what to notice in it.
5. **Trade-offs**: the approach against its alternatives, and what the chapter deliberately leaves out.
6. **How it's done in production**, with every claim linked to a primary source.
7. **8 interview questions**, each with an answer hint and the likely follow-up.
8. **Red flags**: the mistakes that make interviewers mark you down.
9. **Two hands-on challenges** in `challenges.py`, with tests that pass once you've built them.
10. **Go further**: papers, docs and talks.

## How to study

**Have a month? Follow the [4-week study plan](STUDY_PLAN.md):** one chapter a day, a mock interview every week, checkboxes to tick in your fork, and all 240 interview questions as an [Anki flashcard deck](STUDY_PLAN.md#flashcards).

Shorter routes:

- **Interview in two weeks:** 01, 05, 02, 03, 04, 13, 06, 12. Run each demo, then answer that chapter's interview questions out loud before reading the hints.
- **Fundamentals first:** go in number order. Later chapters import earlier ones (05 uses 02's cache, 12 uses 03's hash, 18 builds on 10's election), so each one builds on what you've already read.
- **Distributed systems deep dive:** 09, 10, 15, 17, 18, after 03 and 11.
- **Data at scale:** 27 and 28 for what happens inside one database, then 19, 20, 21, 22, 23, then 24 to see where a request's time goes.
- **Security:** 05, then 25: why unguessable IDs aren't the same as access control.
- **Before any mock interview:** 26, to size the system in the first five minutes and say why you plan for 70% busy.

The best way to learn any chapter: change one constant in `demo.py`, predict the new output, then run it.

## Troubleshooting

| Problem | Fix |
|---|---|
| `python: command not found` (macOS, Linux) | Use `python3` in place of `python`. |
| Windows says Python was not found, or opens the Microsoft Store | Use `py` in place of `python`, or install Python from [python.org](https://www.python.org/downloads/). |
| Errors from an old Python | Check `python --version`. You need 3.11 or newer. |
| `can't open file ... learn.py` | Run `cd system-design-lab` first. |
| `The token '&&' is not a valid statement separator` (Windows PowerShell) | Put `;` between commands, or run them one at a time. |
| `python challenges.py` shows `FAILED` | This is expected. The tests pass after you build the challenge. |

Still stuck? [Open an issue](https://github.com/manishtiwari2/system-design-lab/issues/new/choose) with the command, the full output and your Python version.

## Winter of Code Social 2026

This project is part of [Winter of Code Social 2026](https://woc.codesocial.tech). Beginners are welcome.

1. Register on the [WOCS site](https://woc.codesocial.tech), so merged pull requests earn points.
2. Star this repository. You must do this before you contribute.
3. Pick an [open `wocs` issue](https://github.com/manishtiwari2/system-design-lab/issues?q=is%3Aissue+is%3Aopen+label%3Awocs) and comment on it to claim it.
4. Follow [how WOCS contributions work](CONTRIBUTING.md#winter-of-code-social-2026).

Questions? Ask on the issue or in the [Code Social Discord](https://discord.gg/MSTNyRSPYW).

## Contributing

Corrections, new chapters and translations are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) first: every chapter follows the same structure, and CI checks that README output matches a real run.

New here? Pick a [good first issue](https://github.com/manishtiwari2/system-design-lab/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22) or browse [all open issues](https://github.com/manishtiwari2/system-design-lab/issues):

1. Comment on the issue and wait until it is assigned to you. Ask about anything unclear.
2. Fork the repo and create a branch from `main`.
3. Make the change and run `python learn.py check`.
4. Open a pull request with `Closes #<number>` in the description.

The full steps are in [your first pull request](CONTRIBUTING.md#your-first-pull-request).

Questions, ideas or something you built on a chapter? Contact [Manish Tiwari](https://github.com/manishtiwari2) through his GitHub profile. Contributions can be submitted as pull requests to [this repository](https://github.com/manishtiwari2/system-design-lab).

## Maintainer

**[Manish Tiwari](https://github.com/manishtiwari2)** owns and maintains System Design Lab.

<p align="left">
  <a href="https://github.com/manishtiwari2"><img src="assets/contributors/manishtiwari2.svg" width="136" alt="Manish Tiwari"></a>
</p>

System Design Lab builds on the MIT-licensed System Design Mastery project. See [Original project credits](CREDITS.md) for the source and its contributor acknowledgments.

If this repo helped a concept click, a star helps the next learner find it.

## License

[MIT](LICENSE)
