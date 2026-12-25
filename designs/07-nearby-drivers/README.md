# Design 07 · Nearby Drivers

A rider opens the app and wants the closest drivers, now. Measuring the distance to every driver gives the right answer and doesn't scale: every search costs as much as the whole fleet, and the fleet moves every four seconds. This design checks only the drivers in the 9 map cells around the rider and returns exactly the same list. It also runs the two mistakes that make the list quietly wrong: searching only the rider's own shard, and trusting the order in which location pings arrive.

It's the runnable companion to the [nearby drivers mock interview](../../interviews/07-nearby-drivers.md). Read that for the full 45-minute answer (estimates, caching, ranking by travel time, follow-ups); run this to see the core of it work.

## The design

![A driver's phone sends pings to the location service, which drops a ping older than the position it has and writes the rest to the one shard that owns the driver's geohash cell. A rider's search goes to the search service, which works out the rider's cell and its 8 neighbours and asks every shard that owns one of them. Below, a map of nine cells with a shard border running between two columns. The rider stands near the border, and the nearest driver is just across it, on the other shard. Drivers inside the 2 km circle are returned; the others in the nine cells are checked and dropped by real distance.](../../assets/designs/07-nearby-drivers.svg)

Two ideas carry the whole design: **search the cells around the rider, not the drivers**, and **a position is only as good as the moment it was measured.**

- **Ping:** each driver's phone sends its location every few seconds. The service turns it into a **geohash** (a short string that names a rectangle of the map, called a **cell**) and stores the driver on the **shard** (one of several servers) that owns that cell. If the driver has crossed into another shard's area, they are removed from the old one, or it would keep showing a ghost.
- **Order:** a phone that loses signal delivers its pings late, sometimes after newer ones. Every ping carries the time it was **measured**, and one that is older than the position already stored is dropped.
- **Search:** take the rider's cell and its 8 neighbours, ask every shard that owns at least one of them, measure the real distance to each driver found, and return the nearest 20 within 2 km.
- **Expire:** a position measured 30 seconds ago or more is removed, so a driver who closes the app disappears.

## Built from two chapters

Nothing here is re-implemented. Each part is imported, unchanged, from the chapter that teaches it:

| Part | Chapter | Its job in this design |
|---|---|---|
| Cells, neighbours, distance and the index | [16](../../16-geohashing/) | Each shard is one `GeoIndex`: drivers grouped by geohash cell, searched 9 cells at a time and filtered by real distance |
| Which shard owns a cell | [12](../../12-database-sharding/) | `RangePartitioner` gives each shard a run of geohashes, so neighbouring cells usually live together. `HashPartitioner` is the alternative that part 3 measures |

The ping rules, the expiry and the search across shards are this design's own code, because they are the design.

## The code

All in [nearby_drivers.py](nearby_drivers.py), 124 lines:

- [Lines 28 to 33](nearby_drivers.py#L28-L33) put the two chapter folders on the import path and import them. If a chapter fixes a bug, this design gets the fix too.
- [`largest_safe_radius_km`](nearby_drivers.py#L46-L53): 9 cells only cover the search circle if a cell is at least as wide and as tall as the radius. Cells get narrower towards the poles, so this is measured where the rider is. A wider search is refused ([line 104](nearby_drivers.py#L104)): an error is better than a list that silently misses drivers.
- [`ping`](nearby_drivers.py#L75-L97): the key line is [line 85](nearby_drivers.py#L85), which drops a ping that is older than the stored position or past the age limit. [Line 83](nearby_drivers.py#L83) caps the phone's time at the server's: without that, one ping from a phone whose clock runs an hour ahead would make all its real pings look old, and the driver would freeze on the map. [Line 92](nearby_drivers.py#L92) removes the ghost when a driver changes shard.
- [`nearby`](nearby_drivers.py#L99-L115): [line 108](nearby_drivers.py#L108) is the point of the design. It collects the owners of all 9 cells in a set, so each shard is asked once, however many of the cells it owns.
- [`_expire`](nearby_drivers.py#L117-L124): a heap keeps the oldest position on top, so this looks only at the ones that are due, not at every driver.

## Run it

```bash
python demo.py
python -m unittest
```

The demo is a simulation: drivers drive in straight lines around five city centres, the shards are objects in one process, time is a simulated clock, and every position and delay comes from a fixed seed. Distances are real great-circle distances. Real output:

![Animated recording of python demo.py](../../assets/demos/designs/07-nearby-drivers.svg)

The same output as text:

<!-- demo-output:start -->
```text
SIMULATION: an in-memory driver search built from chapters 12 and 16

[1/3] 4,735 drivers online in 5 cities, 500 riders. Who are the 20 nearest within 2 km?
      method                                 drivers checked  wrong lists
      measure every driver                             4,735            0
      9 cells, every shard that owns one                 244            0
      9 cells, only the rider's own shard                238           17
      38 of the 500 searches had cells in more than one shard.

[2/3] 70,595 pings in 60 s. 10% are sent late, and 5% of drivers close the app at second 20.
      which ping wins           drivers in an old place  worst error  left, but still shown
      the last to arrive                            276        238 m                     19
      the last one measured                           0          0 m                      0
      Only 1.0% of the pings used moved a driver to another cell.

[3/3] Two ways to split the map over 5 shards
      a cell goes to a shard by       shards asked per search       busiest shard
      its geohash prefix                                 1.08        36% of pings
      a hash of its geohash                              4.36        25% of pings

RESULT: 9 cells gave 500 of 500 riders the right list by checking 244 drivers, not 4,735.
        Asking only the rider's own shard got 17 lists wrong.
        Trusting arrival order left 276 drivers in an old place and 19 who had left.
```
<!-- demo-output:end -->

What to notice:

- **Part 1: the same answer for a twentieth of the work.** The search measured 244 drivers instead of 4,735 and gave all 500 riders exactly the list a full scan gives. The saving grows with the fleet: a full scan gets slower when drivers join in Tokyo, and a search in London doesn't.
- **Part 1: one shard isn't enough near a border.** The border between two shards runs through London, along longitude 0. Asking only the rider's own shard saves almost nothing (238 drivers instead of 244) and got 17 lists wrong. Nothing fails when that happens: the rider just isn't shown the closest car. All 17 were among the 38 searches whose cells had more than one owner.
- **Part 2: arrival order moves drivers backwards.** When the last ping to *arrive* wins, a delayed one overwrites a newer one. At the end, 276 drivers were in an old place, up to 238 m away. Comparing the time each ping was measured brings that to 0, for one comparison per ping.
- **Part 2: it also shows drivers who have left.** 19 drivers had closed the app 40 seconds earlier and were still offered to riders, because a late ping looked like news. The 30-second limit has to count from when a position was measured, not from when it arrived.
- **Part 2: most pings are cheap.** Only 1.0% of them moved a driver to another cell. The rest just replace a pair of coordinates, which is why an in-memory index can take so many writes.
- **Part 3: splitting by prefix or by hash is a real trade-off.** By geohash prefix, neighbouring cells live together and a search asks 1.08 shards on average, but the shard with most of London takes 36% of all pings. A hash spreads the load better, 25%, and makes nearly every search ask nearly every shard: 4.36 of 5. It doesn't reach an even 20%, because it spreads *cells*, and a city-centre cell holds far more drivers than one in the suburbs. Prefix wins here, and a hot area is fixed by splitting its range (experiment 2).

## Predict, then run

Change one line in [demo.py](demo.py), write down what you expect, then run it. Each answer quotes the real output, and CI re-runs every experiment, so the answers can't go stale.

1. **`PRECISION = 4`**: one character less, so each cell is 32 times bigger. What does it cost, and is the answer still right?
   <details><summary>Answer</summary>

   <!-- predict: PRECISION = 5 => PRECISION = 4 -->
   ```text
   9 cells, every shard that owns one               1,241            0
   197 of the 500 searches had cells in more than one shard.
   its geohash prefix                                 1.39        36% of pings
   ```
   Still right, for five times the work: 1,241 drivers measured instead of 244, because 9 big cells cover a whole city. More searches touch a border too, 197 instead of 38. Bigger cells are always safe and never cheap, so pick the smallest cell that is still at least as big as the radius. Going the other way, `PRECISION = 6` makes cells smaller than 2 km, and the service refuses the search.
   </details>

2. **`SHARD_STARTS = ["d", "g", "gcpv", "u", "x"]`**: add a sixth shard by splitting the busiest one, through the middle of London. What gets better, and what gets worse?
   <details><summary>Answer</summary>

   <!-- predict: SHARD_STARTS = ["d", "g", "u", "x"] => SHARD_STARTS = ["d", "g", "gcpv", "u", "x"] -->
   ```text
   9 cells, only the rider's own shard                210           38
   109 of the 500 searches had cells in more than one shard.
   its geohash prefix                                 1.24        24% of pings
   ```
   The busiest shard falls from 36% of pings to 24%. The price is a new border in a crowded place: 109 searches now need more than one shard instead of 38, and the shortcut of asking one shard would get 38 lists wrong instead of 17. Splitting a hot area moves work from pings to searches.
   </details>

3. **`PING_SECONDS = 20.0`**: phones report every 20 seconds to save battery. Pings are still up to 20 seconds late. Does arrival order still do damage?
   <details><summary>Answer</summary>

   <!-- predict: PING_SECONDS = 4.0 => PING_SECONDS = 20.0 -->
   ```text
   [1/3] 4,667 drivers online in 5 cities, 500 riders. Who are the 20 nearest within 2 km?
   the last to arrive                              0          0 m                     26
   ```
   Not to positions: a ping that is less than 20 seconds late always lands before the next one, so nothing is overtaken. But 26 drivers who left are still shown, because lateness still passes for freshness. There's a new cost too: 4,667 drivers are online instead of 4,735. With 20 seconds between pings, one late ping is enough to push an honest driver past the 30-second limit. The limit has to allow for a few missed pings.
   </details>

## How it's done in production

- **Redis has this search built in, and it works the same way.** Its [GEOADD](https://redis.io/docs/latest/commands/geoadd/) page says a radius query works "by checking the 1+8 areas needed to cover the whole shape and discarding elements outside it": the cell, its 8 neighbours, then a real distance check. The index is an ordinary sorted set, so a driver who leaves is removed with `ZREM`.
- **Asking for few results doesn't make a search cheap.** Redis's [GEOSEARCH](https://redis.io/docs/latest/commands/geosearch/) page gives the cost in terms of the elements in the bounding area, not the number returned, and warns that a very small `COUNT` over a very large area may still be slow. That's the difference between the 244 drivers checked here and the 20 returned.
- **Squares aren't the only cells.** [H3](https://h3geo.org/docs/highlights/aggregation/), Uber's open-source grid, uses hexagons: all 6 neighbours are the same distance away, while a square's 8 neighbours are at two different distances.
- **Event time is a standard idea in stream processors.** Apache Flink's [notions of time](https://nightlies.apache.org/flink/flink-docs-stable/docs/concepts/time/) separate event time, when something happened on the device that produced it, from processing time, which depends on how fast records arrive. This design's `measured_at` is event time. [Chapter 23](../../23-stream-windowing/) builds the full version, with windows and watermarks.

## What this design leaves out

Each of these is a good interview follow-up, and most have a chapter:

- **Busy drivers.** A driver on a trip should leave the index and come back when it ends. That's a status field on each ping, and the same ordering rule must cover it.
- **A shared driver table.** One object here knows every driver's last cell and time. With many location servers, that record needs its own store, sharded by driver ID, so any server can spot an old ping or a ghost.
- **Phone clocks that run behind.** A clock 30 seconds slow makes every ping look expired, and the driver never appears. A real service compares the phone's clock with its own and corrects the difference. A clock that runs ahead is capped here, which means its late pings can't be told from fresh ones.
- **Replicas.** A shard that crashes loses its map. It refills within one ping interval, but searches need another copy to ask until then ([chapter 19](../../19-database-replication/)).
- **Caching.** Riders in the same busy cell can share a result for a second or two ([chapter 02](../../02-lru-cache/)).
- **Travel time.** The nearest driver in a straight line may be across a river. Rank these 20 by estimated arrival with a routing service.
- **Matching.** Showing a driver doesn't reserve them. Two riders can pick the same car, and only one may get it ([chapter 28](../../28-transactions-and-isolation/)).

## Go further

- [Redis: GEOADD](https://redis.io/docs/latest/commands/geoadd/) and [GEOSEARCH](https://redis.io/docs/latest/commands/geosearch/): how the sorted set stores points, the 1+8 areas, and the cost of a search.
- [H3: aggregation](https://h3geo.org/docs/highlights/aggregation/): why hexagons.
- [Apache Flink: timely stream processing](https://nightlies.apache.org/flink/flink-docs-stable/docs/concepts/time/): event time against processing time.
- [Chapter 16](../../16-geohashing/) and [chapter 12](../../12-database-sharding/): the two parts this design imports.
