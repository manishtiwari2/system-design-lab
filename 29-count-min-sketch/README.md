# 29 · Count-Min Sketch

> Count how often everything appears in a stream, in fixed memory, with error that only ever inflates.

![A Count-Min Sketch table: one item hashes to one counter in each row, and its estimate is the smallest of them](../assets/29-count-min-sketch.svg)

## The problem

A busy service sees millions of events: page views, search terms, IP addresses, error codes. You want to know which ones are frequent, the **heavy hitters**, without keeping a counter for every distinct value you have ever seen. That exact counter grows with the number of distinct items, and an attacker, or just a long tail of rare values, can make it grow without bound.

You do not need exact counts for this. You need "roughly how often, and never miss a heavy hitter", in memory you choose up front.

## How it works

A **Count-Min Sketch** is a table of counters with *depth* rows and *width* columns, all starting at 0, plus one hash function per row.

- **Update an item:** hash it once per row to pick one column in each row, and increment those *depth* counters.
- **Estimate an item:** hash it the same way and take the **minimum** of its counters. That is where the name comes from: count, then min.

Every counter an item touches holds its true count plus the counts of whatever other items collided into the same cell. Collisions only add, so every counter is at or above the truth, and the smallest one is the closest. The error is **one-sided**: an estimate is never below the true count, but a rare item, or even one never seen, can estimate above zero if heavy items collided into all of its cells.

**Sizing.** Width controls how big the error can be, depth controls how confident you are. With width = ceil(e / epsilon) and depth = ceil(ln(1 / delta)), the estimate exceeds the truth by at most epsilon times the total number of events, with probability at least 1 - delta, for any one item you ask about. Note the error is a share of the *total* stream, not of the item's own count, which is why heavy hitters are accurate and rare items are not.

## The code

All in [count_min_sketch.py](count_min_sketch.py):

- [`for_error`](count_min_sketch.py#L36-L48): the sizing formulas above, so you ask for an error budget instead of guessing a table shape.
- [`_columns`](count_min_sketch.py#L50-L57): one BLAKE2 hash split into two halves gives one column per row. It is deterministic across runs and machines, unlike Python's salted `hash()`, which matters when sketches built on different machines must merge.
- [`update`](count_min_sketch.py#L59-L65) and [`estimate`](count_min_sketch.py#L67-L77): increment every row, then read the minimum. The table is one flat list whose size never changes, however long the stream runs.
- [`merge`](count_min_sketch.py#L79-L90): sketches with the same shape combine by adding counters cell by cell, so many machines can count locally and combine later.

## Run it

```bash
python demo.py
python -m unittest
```

The demo is a simulation: the stream is generated from a seeded skewed distribution, so the output is the same on every run. Real output:

![Animated recording of python demo.py](../assets/demos/29-count-min-sketch.svg)

The same output as text:

<!-- demo-output:start -->
```text
SIMULATION: 100,000 events over 20,000 possible items, seeded

[1/3] Heavy hitters: exact count vs sketch estimate (2,000 x 5 counters)
      item           exact  estimate   error
      item:0         9,586     9,593       7
      item:1         4,900     4,901       1
      item:2         3,161     3,168       7
      item:3         2,418     2,426       8
      item:4         1,822     1,825       3
      items underestimated: 0 of 13,223 seen

[2/3] Memory: fixed counters vs one entry per distinct item
      sketch counters: 10,000 (never grows, however long the stream runs)
      exact counter entries: 13,223 distinct items seen
      error bound: about 0.14% of the 100,000 total, so roughly 136 events

[3/3] Wider table, smaller error: average overestimate per seen item
         width  depth  counters  avg error  max error
           200      5     1,000      200.2      5,079
         2,000      5    10,000        8.7         46
        20,000      5   100,000        0.0          4

RESULT: 10,000 fixed counters tracked a 100,000-event stream over 13,223 distinct items,
        never undercounted any item, and put the top item (item:0) at 9,593 vs exact 9,586.
        Rare items carry the error: collisions only ever inflate.
```
<!-- demo-output:end -->

What to take from it:

- **Heavy hitters are accurate.** The top item's exact count is 9,586 and the estimate is 9,593, an error of 7 on a 100,000-event stream. The bound for this width is about 136 events, and the real errors are far inside it.
- **Nothing is ever undercounted.** Of 13,223 distinct items seen, 0 were underestimated. That is the guarantee you design around: if the estimate says an item is rare, it really is rare.
- **Memory is fixed.** 10,000 counters tracked the whole stream and would track a billion more events at the same size. The exact counter needed 13,223 entries here and grows with every new distinct item.
- **Width is the accuracy knob.** At width 200 the average error per item is 200.2 and the worst is 5,079. At width 20,000 the average error rounds to 0.0. Depth, by contrast, buys confidence that the bound holds, not a smaller bound.

## Predict, then run

Change one line in [demo.py](demo.py), write down what you expect, then run it. Each answer quotes the real output, and CI re-runs every experiment, so the answers can't go stale.

1. **`WIDTH = 200`**: shrink the table tenfold. What happens to the heavy hitters, and does anything get undercounted?
   <details><summary>Answer</summary>

   <!-- predict: WIDTH = 2_000 => WIDTH = 200 -->
   ```text
      item:0         9,586     9,727     141
      items underestimated: 0 of 13,223 seen
      sketch counters: 1,000 (never grows, however long the stream runs)
   ```
   The top item's error grows from 7 to 141, still small next to its 9,586 count, and still nothing is undercounted. A narrow sketch stays useful for finding heavy hitters long after its rare-item estimates become noise, because the error is bounded by a share of the total stream, and heavy hitters are a large share of it.
   </details>

## Trade-offs

| | Count-Min Sketch | Exact counter (hash map) | Sampling |
|---|---|---|---|
| Memory | Fixed, chosen up front | Grows with distinct items | Fixed sample size |
| Error | Only overestimates | None | Both directions |
| Rare items | Can look frequent | Exact | Usually missed entirely |
| Merge across machines | Add counters | Merge maps, grows | Merge samples, biased |
| List all items | Impossible, keys not stored | Yes | Only sampled ones |

- **You cannot list what you counted.** The sketch stores no keys, so "which items are heavy?" needs candidate keys from somewhere else: a cache of recent items, a sample, or the top of a separate structure. The sketch only answers "how often did this item appear?".
- **No deletes or decrements.** Subtracting would break the never-undercount guarantee once collisions are involved, and a counter shared with other items cannot tell whose count to remove.
- **Adversaries.** If attackers know the hash function, they can craft items that collide with a victim item and inflate its estimate. A keyed hash prevents that; BLAKE2 accepts a secret key.
- **What this chapter leaves out:** conservative update (increment only the smallest counters, which tightens rare-item estimates; it is challenge 1), and sketches for distinct counting, which is HyperLogLog's job, not this one's.

## How it's done in production

- **Redis** ships a Count-Min Sketch type. `CMS.INITBYPROB` takes an error rate and a probability and derives the width and depth from them, the same trade-off `for_error` makes here. Its docs warn that estimates below the error threshold, error rate times total count, should be treated as unreliable, which is the rare-item problem from the demo stated as an operating rule.
- The structure and its guarantee come from Cormode and Muthukrishnan's 2005 paper: width ceil(e / epsilon), depth ceil(ln(1 / delta)), estimate never below the truth and above it by at most epsilon times the total, with probability at least 1 - delta.

## Interview angle

1. "How does a Count-Min Sketch work, and what error does it make?" A width by depth table of counters, one hash per row. Update increments one counter per row; estimate is the minimum. It only overestimates, never undercounts. *Likely follow-up:* why the minimum and not the average? Every counter is the truth plus collisions, so the smallest has the least collision noise; an average keeps noise from every row.
2. "Size a sketch for error at most 0.1% of total events, 99% of the time." Epsilon 0.001 gives width ceil(e / 0.001) = 2,719; delta 0.01 gives depth ceil(ln 100) = 5; about 13,600 counters whatever the stream length. *Likely follow-up:* the stream grows 100x, what breaks? The absolute error bound grows with the total, so rare items drown, but heavy hitters, defined as a share of the total, stay just as accurate.
3. "Find the top 100 search terms today without storing every term." Count with a sketch, and keep candidate terms in a small heap or cache: when an item's estimate beats the current 100th place, track it. The sketch cannot list keys, so candidates must come from the stream itself. *Likely follow-up:* why not just sample 1% of queries? Sampling misses terms that are heavy in bursts and gives two-sided error; the sketch sees every event and never undercounts a candidate.
4. "Your sketch says a rare error code fired 50,000 times. Believe it?" Not without checking the bound: if epsilon times the total is near 50,000, collisions from heavy items explain it. Estimates below that threshold are noise. *Likely follow-up:* how do you confirm? Keep exact counters for items whose estimate crosses the threshold, or widen the sketch.
5. "Count frequencies across 100 servers and combine them." Give every server the same width, depth and hash functions, count locally, then add the tables cell by cell. The merged sketch equals one sketch fed the whole stream. *Likely follow-up:* what if servers used different widths? They cannot merge; the cells do not line up, so shape and hashing are part of the protocol.
6. "Count-Min Sketch or Bloom filter?" Different questions. A Bloom filter (chapter 08) answers "have I seen this?" with bits; a Count-Min Sketch answers "how often?" with counters. A counting Bloom filter looks similar but is sized for membership, not frequency error bounds. *Likely follow-up:* can a sketch tell you an item was never seen? No. An estimate of 0 proves absence, but collisions can make an unseen item estimate above 0.
7. "How do you stop one hot item ruining everyone else's estimates?" Widen the table so collisions are rarer, use conservative update so a hot item only increments its smallest counters, or count known heavy hitters exactly and sketch the rest. *Likely follow-up:* does more depth fix it? Depth buys confidence, not a smaller error bound; width is the knob for error size.
8. "When is approximate counting the wrong tool?" Billing, quotas with legal or money consequences, and anything needing exact per-item answers for rare items. The error is a share of the total, so the long tail is exactly where it is weakest. *Likely follow-up:* what do you use instead? Exact counters with a bounded key space, or exact counting for the items that matter and a sketch for the rest.

## Red flags

What makes an interviewer mark you down on this topic:

- Saying the estimate can be too low. It can't; collisions only inflate.
- Quoting the error as a percentage of the item's own count instead of the total stream.
- Claiming the sketch can list its heavy hitters without candidate keys from elsewhere.
- Adding depth to shrink the error bound. Depth buys confidence; width buys accuracy.

## Challenges

Build these yourself in the chapter's code, then run `python challenges.py`. Its tests fail until each challenge works, and pass when you've got it.

1. **Conservative update:** increment only the counters holding the item's current minimum. *Hint:* find the minimum first, then increment only cells equal to it; the estimate still rises by the full count.
2. **Heavy hitters:** given candidate items and a fraction, return those estimated at or above that share of the total, sorted by estimate. *Hint:* the sketch cannot enumerate keys, which is why candidates are passed in.

## Go further

- Redis docs, [Count-min sketch](https://redis.io/docs/latest/develop/data-types/probabilistic/count-min-sketch/): sizing by error and probability, and why estimates under the threshold should be ignored.
- Cormode and Muthukrishnan, [An Improved Data Stream Summary: The Count-Min Sketch and its Applications](https://www.cs.ox.ac.uk/people/graham.cormode/pubs/papers/cm-full.pdf): the original paper and the width, depth and error guarantee.
- Python docs, [`hashlib.blake2b`](https://docs.python.org/3/library/hashlib.html#hashlib.blake2b): the hash used here, including its optional secret key.
