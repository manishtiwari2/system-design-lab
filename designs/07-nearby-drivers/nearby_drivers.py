"""Design "nearby drivers": find the closest drivers without measuring the distance to them all.

SIMULATION: each shard is an object in this process, the network is a method call, and time is a
number the caller moves forward. What's real is the logic, and two chapters are imported
unchanged:

    ping:    driver -> drop it if it's older than the position we have
             -> geohash cell (chapter 16) -> the shard that owns the cell (chapter 12)
    search:  rider -> the rider's cell and its 8 neighbours -> every shard that owns one of them
             -> real distances (chapter 16) -> the nearest drivers first
    expire:  a position older than 30 seconds is removed, so nobody is shown a driver who left

Terms used below:
    ping        - one location report from a driver's phone, sent every few seconds.
    measured at - when the phone took the reading. It can arrive much later, after newer ones.
    cell        - the map rectangle one geohash stands for. Here about 3 km x 5 km in London.
    shard       - one of several servers, each holding the drivers in its part of the map.
"""

from __future__ import annotations

import heapq
import math
import sys
from pathlib import Path
from typing import Callable, NamedTuple

# Import the chapters, never copy them. parents[2] is the repo root.
REPO = Path(__file__).resolve().parents[2]
for chapter in ("12-database-sharding", "16-geohashing"):
    sys.path.insert(0, str(REPO / chapter))
from geohash import GeoIndex, bounds, encode, haversine_km, neighbours  # noqa: E402
from sharding import HashPartitioner, Partitioner, RangePartitioner  # noqa: E402, F401

Clock = Callable[[], float]
MAX_AGE_SECONDS = 30.0  # an older position says little about where the driver is now


class Position(NamedTuple):
    lat: float
    lon: float
    measured_at: float
    cell: str


def largest_safe_radius_km(cell: str) -> float:
    """The widest search the 9 cells around `cell` can answer without missing anyone."""
    lat_min, lat_max, lon_min, lon_max = bounds(cell)
    height = lat_max - lat_min
    # Cells get narrower towards the poles, so measure where the 9 cells are narrowest.
    narrowest = min(90.0, max(abs(lat_min - height), abs(lat_max + height)))
    return min(haversine_km(lat_min, lon_min, lat_max, lon_min),
               haversine_km(narrowest, lon_min, narrowest, lon_max))


class NearbyDrivers:
    """The location service and the search service, over one geo index per shard."""

    def __init__(self, partitioner: Partitioner, clock: Clock, precision: int = 5,
                 use_measured_time: bool = True) -> None:
        self._partitioner, self._clock, self.precision = partitioner, clock, precision
        self.use_measured_time = use_measured_time  # False: trust arrival order, to compare
        self.shards = [GeoIndex(precision) for _ in range(partitioner.shard_count)]
        self.positions: dict[str, Position] = {}
        self._by_age: list[tuple[float, str]] = []  # heap of (measured at, driver), oldest first
        self.pings_per_shard = [0] * partitioner.shard_count
        self.ignored = 0  # pings too old to use
        self.cell_changes = 0  # pings that moved a driver to another cell
        self.examined = 0  # drivers distance-checked by the last search
        self.shards_asked = 0  # shards the last search had to ask

    def shard_of(self, cell: str) -> int:
        return self._partitioner.shard_for(cell)

    def ping(self, driver: str, lat: float, lon: float, measured_at: float) -> bool:
        """PUT /drivers/{id}/location. False if the ping was too old to use."""
        if not math.isfinite(measured_at):
            raise ValueError(f"measured_at must be a finite number, got {measured_at!r}")
        cell = encode(lat, lon, self.precision)  # raises on bad coordinates, before any change
        now = self._clock()
        self._expire(now)
        # A phone whose clock runs ahead would otherwise make all its later pings look old.
        at = min(measured_at, now) if self.use_measured_time else now
        old = self.positions.get(driver)
        if at <= now - MAX_AGE_SECONDS or (old and at < old.measured_at):
            self.ignored += 1
            return False
        shard = self.shard_of(cell)
        if old and old.cell != cell:
            self.cell_changes += 1
            if self.shard_of(old.cell) != shard:  # or the old shard keeps showing a ghost
                self.shards[self.shard_of(old.cell)].remove(driver)
        self.shards[shard].add(driver, lat, lon)
        self.pings_per_shard[shard] += 1
        self.positions[driver] = Position(lat, lon, at, cell)
        heapq.heappush(self._by_age, (at, driver))
        return True

    def nearby(self, lat: float, lon: float, radius_km: float = 2.0,
               limit: int = 20) -> list[tuple[str, float]]:
        """GET /drivers/nearby. (driver, distance in km), nearest first."""
        self._expire(self._clock())
        cell = encode(lat, lon, self.precision)
        if radius_km > largest_safe_radius_km(cell):
            raise ValueError(f"a {radius_km} km search reaches past the 8 neighbours of a "
                             f"length-{self.precision} cell; use a lower precision")
        # The neighbours of one cell can belong to several shards, so ask each owner once.
        owners = {self.shard_of(c) for c in [cell, *neighbours(cell)]}
        found: set[str] = set()
        self.examined, self.shards_asked = 0, len(owners)
        for shard in owners:
            found |= self.shards[shard].nearby(lat, lon, radius_km)
            self.examined += self.shards[shard].examined
        distances = ((haversine_km(lat, lon, *self.positions[d][:2]), d) for d in found)
        return [(driver, km) for km, driver in heapq.nsmallest(limit, distances)]

    def _expire(self, now: float) -> None:
        """Remove every driver whose newest position is too old."""
        while self._by_age and self._by_age[0][0] <= now - MAX_AGE_SECONDS:
            at, driver = heapq.heappop(self._by_age)
            position = self.positions.get(driver)
            if position and position.measured_at == at:  # else a newer ping replaced this one
                self.shards[self.shard_of(position.cell)].remove(driver)
                del self.positions[driver]
