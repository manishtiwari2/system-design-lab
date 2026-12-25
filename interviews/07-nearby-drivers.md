# Mock Interview 7 · Design "Nearby Drivers"

> "Design the part of a ride-hailing app that shows riders the available drivers near them."

Want to see the core of this design run? [Design 07: nearby drivers](../designs/07-nearby-drivers/) searches 9 cells instead of every driver and gets the same answer, and shows why a rider near a shard border needs two shards and why the last ping to arrive isn't always the newest.

## 1. Clarify (5 min)

- **What's "nearby"?** *Drivers within about 2 km, nearest first, up to 20 results.*
- **How fresh?** *Drivers send their location every 4 seconds; results can be a few seconds stale.*
- **Scale?** *Assume 1 million active drivers at peak, and 50,000 rider searches per second.*

## 2. Estimate (5 min)

- **Location writes:** 1 million drivers / 4 s = **250,000 updates per second**. That's the dominant load.
- **Data size:** 1 million × (driver ID, lat, lon, status, timestamp) at roughly 50 bytes is about **50 MB**. It fits in memory.

The numbers say: a write-heavy, in-memory index where data is tiny but changes constantly.

## 3. API and data (5 min)

- `PUT /drivers/{id}/location {lat, lon, status}`
- `GET /drivers/nearby?lat=&lon=&radius_km=2 -> [{driver_id, distance_m}]`
- In memory: `geohash cell -> set of driver IDs`, and `driver ID -> (lat, lon, cell, updated_at)`.

## 4. High-level design (10 min)

```
driver apps --> location service --> in-memory geo index, sharded by region (geohash prefix)
rider app   --> search service   --> the shard(s) for the rider's cell + 8 neighbours
```

## 5. Deep dives (15 min)

**The index.** ([chapter 16](../16-geohashing/))
Encode each location as a geohash. Pick a precision whose cells are at least the search radius, then search the rider's cell **plus its 8 neighbours**, and filter by real distance. In the chapter 16 demo, that checked 454 points instead of 50,000 with exactly the same results, while searching only the rider's own cell missed 52% of them. Two points 69 m apart can share no prefix at all.

**Handling 250,000 writes a second.**
Updating a driver means removing them from their old cell and adding them to the new one, but only when the cell changes, which most updates don't. Keep it in memory, and expire drivers who haven't reported in 30 seconds.

**Pings arrive late and out of order.** ([chapter 23](../23-stream-windowing/))
A phone that loses signal in a tunnel uploads its queued pings in a burst. If the server applies them in arrival order, an old ping can move the driver backwards. Stamp each ping with the device's time (event time) and ignore any ping older than the one already stored. Arrival order is a poor stand-in: in the chapter 23 demo, 3,148 of 31,920 phone events landed in a different minute when counted by arrival time. Clamp device timestamps that are far from the server's clock, since a wrong phone clock is common.

**Sharding.** ([chapter 12](../12-database-sharding/))
Shard by geohash prefix, so a city lives on one or a few shards. Watch for hot regions (a stadium after a game) and searches near a shard boundary, which need neighbour cells from another shard.

**Caching.** ([chapter 02](../02-lru-cache/))
Cache search results per cell for a second or two in busy areas. Many riders in the same cell can share one result.

## 6. Follow-ups you'll get

1. **"Rank by straight-line distance?"** It's a good first filter. Then rank the top candidates by estimated travel time from a routing service.
2. **"A downtown cell has 5,000 drivers."** Use finer precision in dense areas, or an adaptive index such as a quadtree.
3. **"Near the date line or the poles?"** Neighbour calculation must wrap longitude; chapter 16's code does.
4. **"Why not a database with a geo index?"** At 250,000 updates a second, an in-memory index is simpler and cheaper; persist trips, not every ping.

## 7. Red flags interviewers notice

- Searching only the rider's own geohash cell.
- Scanning every driver to compute distances.
- Writing every location ping to a disk-based database.
- Using geohash precision without relating it to the search radius.
