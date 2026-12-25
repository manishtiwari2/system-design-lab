from __future__ import annotations

import math
import random
import unittest

from nearby_drivers import (MAX_AGE_SECONDS, HashPartitioner, NearbyDrivers, RangePartitioner,
                            encode, haversine_km, largest_safe_radius_km, neighbours)

LONDON = (51.5074, -0.1278)
# Longitude 0 runs through Greenwich: geohashes west of it start with "g", east with "u".
WEST, EAST = (51.4779, -0.0005), (51.4779, 0.0005)


class FakeClock:
    def __init__(self) -> None:
        self.now = 1_000.0

    def __call__(self) -> float:
        return self.now


def make(boundaries: tuple[str, ...] = ("u",), **options) -> tuple[NearbyDrivers, FakeClock]:
    clock = FakeClock()
    return NearbyDrivers(RangePartitioner(list(boundaries)), clock, **options), clock


def names(service: NearbyDrivers, where: tuple[float, float], **options) -> list[str]:
    return [driver for driver, _ in service.nearby(*where, **options)]


class SearchTest(unittest.TestCase):
    def test_nearest_first_with_real_distances(self) -> None:
        service, clock = make()
        for name, offset in (("far", 0.010), ("near", 0.001), ("middle", 0.005)):
            service.ping(name, LONDON[0] + offset, LONDON[1], clock.now)
        self.assertEqual(names(service, LONDON), ["near", "middle", "far"])
        _, km = service.nearby(*LONDON)[0]
        self.assertAlmostEqual(km, haversine_km(*LONDON, LONDON[0] + 0.001, LONDON[1]))

    def test_limit_keeps_the_nearest(self) -> None:
        service, clock = make()
        for n in range(30):
            service.ping(f"d{n:02}", LONDON[0] + n * 0.0001, LONDON[1], clock.now)
        self.assertEqual(names(service, LONDON, limit=3), ["d00", "d01", "d02"])
        self.assertEqual(len(service.nearby(*LONDON)), 20)

    def test_drivers_outside_the_radius_are_left_out(self) -> None:
        service, clock = make()
        service.ping("outside", LONDON[0] + 0.02, LONDON[1], clock.now)  # about 2.2 km north
        self.assertEqual(service.nearby(*LONDON), [])
        self.assertEqual(service.examined, 1)  # it was a candidate, then failed the real check

    def test_no_drivers(self) -> None:
        self.assertEqual(make()[0].nearby(*LONDON), [])

    def test_a_radius_wider_than_the_cells_is_refused_not_answered_wrongly(self) -> None:
        service, _ = make(precision=6)
        with self.assertRaises(ValueError):
            service.nearby(*LONDON, radius_km=2.0)

    def test_bad_input_is_refused(self) -> None:
        service, _ = make()
        for radius in (-1.0, math.nan, math.inf):
            with self.subTest(radius=radius), self.assertRaises(ValueError):
                service.nearby(*LONDON, radius_km=radius)
        with self.assertRaises(ValueError):
            service.nearby(91.0, 0.0)

    def test_core_property_same_answer_as_measuring_every_driver(self) -> None:
        """Anywhere on Earth, for any way of splitting the map, including the date line."""
        for place in (LONDON, WEST, (0.0, 0.0), (-17.8, 179.999), (64.1, -21.9)):
            for partitioner in (RangePartitioner(["g", "gcpv", "s", "u", "u10h"]),
                                HashPartitioner(7)):
                with self.subTest(place=place, partitioner=type(partitioner).__name__):
                    rng, clock = random.Random(7), FakeClock()
                    service = NearbyDrivers(partitioner, clock)

                    def somewhere() -> tuple[float, float]:
                        lon = place[1] + rng.uniform(-0.1, 0.1)
                        return place[0] + rng.uniform(-0.05, 0.05), (lon + 180) % 360 - 180

                    drivers = {f"d{n}": somewhere() for n in range(400)}
                    for name, where in drivers.items():
                        service.ping(name, *where, clock.now)
                    for _ in range(20):
                        rider = somewhere()
                        exact = sorted((haversine_km(*rider, *where), name)
                                       for name, where in drivers.items())
                        expected = [(name, km) for km, name in exact if km <= 2.0][:20]
                        self.assertEqual(service.nearby(*rider), expected)


class SafeRadiusTest(unittest.TestCase):
    def test_everything_within_the_safe_radius_is_inside_the_nine_cells(self) -> None:
        for lat in (0.01, 51.5, -51.5, 80.0):
            cell = encode(lat, 0.02, 5)
            nine, radius = {cell, *neighbours(cell)}, largest_safe_radius_km(cell)
            for degrees in range(0, 360, 5):
                angle = math.radians(degrees)
                # Just inside the radius, in every direction from this rider.
                north = math.degrees(radius * 0.999 / 6371.0) * math.cos(angle)
                east = math.degrees(radius * 0.999 / 6371.0) * math.sin(angle)
                point = lat + north, 0.02 + east / math.cos(math.radians(lat))
                with self.subTest(lat=lat, degrees=degrees):
                    self.assertIn(encode(*point, 5), nine)

    def test_there_is_no_safe_radius_at_the_pole(self) -> None:
        self.assertAlmostEqual(largest_safe_radius_km(encode(89.99, 0.0, 5)), 0.0)


class ShardingTest(unittest.TestCase):
    def test_a_search_at_a_shard_border_finds_drivers_on_both_sides(self) -> None:
        service, clock = make()
        service.ping("west", *WEST, clock.now)
        service.ping("east", *EAST, clock.now)
        self.assertEqual([service.shard_of(encode(*p, 5)) for p in (WEST, EAST)], [0, 1])
        self.assertEqual(names(service, WEST), ["west", "east"])
        self.assertEqual(service.shards_asked, 2)

    def test_a_search_far_from_a_border_asks_one_shard(self) -> None:
        service, _ = make()
        service.nearby(*LONDON)
        self.assertEqual(service.shards_asked, 1)

    def test_crossing_a_border_leaves_no_ghost_behind(self) -> None:
        service, clock = make()
        service.ping("d", *WEST, clock.now)
        clock.now += 4
        service.ping("d", *EAST, clock.now)
        self.assertEqual(names(service, WEST), ["d"])
        self.assertEqual([len(s.nearby(*WEST, 2.0)) for s in service.shards], [0, 1])
        self.assertEqual((service.cell_changes, service.pings_per_shard), (1, [1, 1]))

    def test_moving_inside_a_cell_is_not_a_cell_change(self) -> None:
        service, clock = make()
        service.ping("d", *LONDON, clock.now)
        service.ping("d", LONDON[0] + 0.0001, LONDON[1], clock.now)
        self.assertEqual(service.cell_changes, 0)


class PingOrderTest(unittest.TestCase):
    def test_an_older_ping_that_arrives_later_is_ignored(self) -> None:
        service, clock = make()
        self.assertTrue(service.ping("d", *EAST, clock.now))
        self.assertFalse(service.ping("d", *WEST, clock.now - 8))
        self.assertEqual(service.positions["d"][:2], EAST)
        self.assertEqual(service.ignored, 1)

    def test_arrival_order_would_move_the_driver_backwards(self) -> None:
        service, clock = make(use_measured_time=False)
        service.ping("d", *EAST, clock.now)
        self.assertTrue(service.ping("d", *WEST, clock.now - 8))
        self.assertEqual(service.positions["d"][:2], WEST)

    def test_a_phone_clock_that_runs_ahead_does_not_freeze_the_driver(self) -> None:
        service, clock = make()
        service.ping("d", *WEST, clock.now + 3_600)  # the clock is an hour ahead
        clock.now += 4
        self.assertTrue(service.ping("d", *EAST, clock.now))
        self.assertEqual(service.positions["d"][:2], EAST)

    def test_a_bad_ping_changes_nothing(self) -> None:
        service, clock = make()
        service.ping("d", *LONDON, clock.now)
        for bad in ((91.0, 0.0, clock.now), (math.nan, 0.0, clock.now), (*EAST, math.nan)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                service.ping("d", *bad)
        self.assertEqual(names(service, LONDON), ["d"])


class ExpiryTest(unittest.TestCase):
    def test_a_silent_driver_disappears_after_the_limit(self) -> None:
        service, clock = make()
        service.ping("d", *LONDON, clock.now)
        clock.now += MAX_AGE_SECONDS - 0.1
        self.assertEqual(names(service, LONDON), ["d"])
        clock.now += 0.1
        self.assertEqual(names(service, LONDON), [])
        self.assertEqual(service.positions, {})

    def test_each_ping_restarts_the_limit(self) -> None:
        service, clock = make()
        for _ in range(20):
            service.ping("d", *LONDON, clock.now)
            clock.now += 4
        self.assertEqual(names(service, LONDON), ["d"])

    def test_a_late_ping_cannot_bring_an_expired_driver_back(self) -> None:
        service, clock = make()
        service.ping("d", *LONDON, clock.now)
        sent_earlier = clock.now - 1
        clock.now += MAX_AGE_SECONDS
        self.assertFalse(service.ping("d", *LONDON, sent_earlier))
        self.assertEqual(names(service, LONDON), [])

    def test_an_expired_driver_can_come_back_with_a_fresh_ping(self) -> None:
        service, clock = make()
        service.ping("d", *LONDON, clock.now)
        clock.now += 100
        self.assertTrue(service.ping("d", *EAST, clock.now))
        self.assertEqual(names(service, EAST), ["d"])


if __name__ == "__main__":
    unittest.main()
