"""Run nearby drivers: search against a full scan, late pings, and two ways to split the map."""

from __future__ import annotations

import heapq
import math
import random
from typing import NamedTuple

from nearby_drivers import (MAX_AGE_SECONDS, HashPartitioner, NearbyDrivers, Partitioner,
                            RangePartitioner, encode, haversine_km)

CITIES = {  # centre, and how many drivers are out. Riders search in the same proportions.
    "London": ((51.5074, -0.1278), 2_000),
    "New York": ((40.7128, -74.0060), 1_200),
    "Paris": ((48.8566, 2.3522), 800),
    "Sao Paulo": ((-23.5505, -46.6333), 600),
    "Tokyo": ((35.6762, 139.6503), 400),
}
SPREAD_KM = 7.0  # people crowd around the centre; this is the standard deviation
PING_SECONDS = 4.0
END = 60.0  # the run lasts a minute, then riders search
LATE = 0.1  # share of pings that lose signal and arrive 4 to 20 s late
GONE = 0.05  # share of drivers who close the app at second 20
SEARCHES = 500
RADIUS_KM = 2.0
LIMIT = 20
PRECISION = 5  # geohash length: cells of about 3 km x 5 km in London
# The map in five shards: each owns the geohashes from one start up to the next. "u" begins at
# longitude 0, so the border between two shards runs through London.
SHARD_STARTS = ["d", "g", "u", "x"]
SEED = 42


class Ping(NamedTuple):
    arrives_at: float
    driver: str
    lat: float
    lon: float
    measured_at: float


class SimulatedClock:
    """Time only moves when the demo says so, so every run prints the same numbers."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def moved(lat: float, lon: float, north_km: float, east_km: float) -> tuple[float, float]:
    km_per_degree = haversine_km(0.0, 0.0, 1.0, 0.0)
    return (lat + north_km / km_per_degree,
            lon + east_km / km_per_degree / math.cos(math.radians(lat)))


def people(rng: random.Random, share: float = 1.0) -> list[tuple[float, float]]:
    """Random places in every city, as many as it has drivers (or a share of that)."""
    return [moved(*centre, rng.gauss(0, SPREAD_KM), rng.gauss(0, SPREAD_KM))
            for centre, drivers in CITIES.values() for _ in range(round(drivers * share))]


def drive(rng: random.Random) -> list[Ping]:
    """Every ping of the run, in the order it reaches the server."""
    pings = []
    for n, start in enumerate(people(rng)):
        speed, heading = rng.uniform(0, 0.015), rng.uniform(0, math.tau)  # km per second
        last = 20.0 if rng.random() < GONE else END
        at = rng.uniform(0, PING_SECONDS)
        while at <= last:
            km = speed * at
            where = moved(*start, km * math.cos(heading), km * math.sin(heading))
            delay = rng.uniform(4, 20) if rng.random() < LATE else rng.uniform(0, 0.5)
            pings.append(Ping(at + delay, f"driver-{n}", *where, at))
            at += PING_SECONDS
    return sorted(ping for ping in pings if ping.arrives_at <= END)


def run(pings: list[Ping], partitioner: Partitioner,
        use_measured_time: bool = True) -> NearbyDrivers:
    clock = SimulatedClock()
    service = NearbyDrivers(partitioner, clock, PRECISION, use_measured_time)
    for ping in pings:
        clock.now = ping.arrives_at
        service.ping(ping.driver, ping.lat, ping.lon, ping.measured_at)
    clock.now = END
    service.nearby(0.0, 0.0, 0.0)  # any search first removes the drivers who went silent
    return service


def nearest(service: NearbyDrivers, rider: tuple[float, float],
            drivers: set[str] | None = None) -> list[tuple[str, float]]:
    """The right answer, by measuring the distance to every driver (or to the ones given)."""
    distances = ((haversine_km(*rider, *service.positions[d][:2]), d)
                 for d in (service.positions if drivers is None else drivers))
    return [(d, km) for km, d in heapq.nsmallest(LIMIT, distances) if km <= RADIUS_KM]


def main() -> None:
    rng = random.Random(SEED)
    pings = drive(rng)
    riders = people(rng, SEARCHES / sum(drivers for _, drivers in CITIES.values()))
    by_prefix = run(pings, RangePartitioner(SHARD_STARTS))
    online = len(by_prefix.positions)
    print("SIMULATION: an in-memory driver search built from chapters 12 and 16\n")

    checked, asked, wrong, own_checked, own_wrong, border = 0, 0, 0, 0, 0, 0
    for rider in riders:
        right = nearest(by_prefix, rider)
        wrong += by_prefix.nearby(*rider, RADIUS_KM, LIMIT) != right
        checked, asked = checked + by_prefix.examined, asked + by_prefix.shards_asked
        border += by_prefix.shards_asked > 1
        own = by_prefix.shards[by_prefix.shard_of(encode(*rider, PRECISION))]
        own_wrong += nearest(by_prefix, rider, own.nearby(*rider, RADIUS_KM)) != right
        own_checked += own.examined
    print(f"[1/3] {online:,} drivers online in {len(CITIES)} cities, {len(riders)} riders. "
          f"Who are the {LIMIT} nearest within {RADIUS_KM:.0f} km?")
    print(f"      {'method':<38}{'drivers checked':>16}{'wrong lists':>13}")
    for label, checks, mistakes in (
            ("measure every driver", online, 0),
            ("9 cells, every shard that owns one", checked / len(riders), wrong),
            ("9 cells, only the rider's own shard", own_checked / len(riders), own_wrong)):
        print(f"      {label:<38}{checks:>16,.0f}{mistakes:>13,}")
    print(f"      {border} of the {len(riders)} searches had cells in more than one shard.\n")

    moves = by_prefix.cell_changes / sum(by_prefix.pings_per_shard)
    print(f"[2/3] {len(pings):,} pings in {END:.0f} s. {LATE:.0%} are sent late, and {GONE:.0%} "
          f"of drivers close the app at second 20.")
    print(f"      {'which ping wins':<24}{'drivers in an old place':>25}{'worst error':>13}"
          f"{'left, but still shown':>23}")
    newest = {ping.driver: ping for ping in sorted(pings, key=lambda ping: ping.measured_at)}
    old_places, ghosts = {}, {}
    for label, service in (("the last to arrive", run(pings, RangePartitioner(SHARD_STARTS),
                                                      use_measured_time=False)),
                           ("the last one measured", by_prefix)):
        left = {d for d in service.positions if newest[d].measured_at <= END - MAX_AGE_SECONDS}
        errors = [haversine_km(*service.positions[d][:2], newest[d].lat, newest[d].lon) * 1000
                  for d in service.positions if d not in left]
        old_places[label], ghosts[label] = sum(error > 0 for error in errors), len(left)
        print(f"      {label:<24}{old_places[label]:>25,}{f'{max(errors):,.0f} m':>13}"
              f"{len(left):>23,}")
    print(f"      Only {moves:.1%} of the pings used moved a driver to another cell.\n")

    by_hash = run(pings, HashPartitioner(len(SHARD_STARTS) + 1))
    hash_asked = 0
    for rider in riders:
        by_hash.nearby(*rider, RADIUS_KM, LIMIT)
        hash_asked += by_hash.shards_asked
    print(f"[3/3] Two ways to split the map over {len(by_hash.shards)} shards")
    print(f"      {'a cell goes to a shard by':<30}{'shards asked per search':>25}"
          f"{'busiest shard':>20}")
    busiest = {}
    for label, service, total in (("its geohash prefix", by_prefix, asked),
                                  ("a hash of its geohash", by_hash, hash_asked)):
        busiest[label] = max(service.pings_per_shard) / sum(service.pings_per_shard)
        print(f"      {label:<30}{total / len(riders):>25.2f}"
              f"{f'{busiest[label]:.0%} of pings':>20}")
    print()

    print(f"RESULT: 9 cells gave {len(riders) - wrong} of {len(riders)} riders the right list by "
          f"checking {checked / len(riders):,.0f} drivers, not {online:,}.")
    print(f"        Asking only the rider's own shard got {own_wrong} lists wrong.")
    print(f"        Trusting arrival order left {old_places['the last to arrive']} drivers in an "
          f"old place and {ghosts['the last to arrive']} who had left.")


if __name__ == "__main__":
    main()
