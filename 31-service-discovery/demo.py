"""Run three service discovery experiments:
1. Registration and heartbeat expiry.
2. Stale client cache vs. fresh lookup.
3. Registry outage and stale-cache fallback.
"""

from __future__ import annotations

from discovery import ClientSideRouter, DiscoveryClient, ServiceRegistry


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def part_1_registration_and_expiry() -> None:
    print("== Part 1: Registration & Heartbeat Expiry ==")
    clock = FakeClock()
    reg = ServiceRegistry(clock)
    for i in (1, 2, 3):
        reg.register("orders", f"orders-{i}", "10.0.0.1", 8000 + i, ttl=10.0)
    print(f"t=0s: registered {[i.instance_id for i in reg.discover('orders')]}")

    clock.now = 6.0
    reg.heartbeat("orders", "orders-1")
    reg.heartbeat("orders", "orders-2")
    # orders-3 stops sending heartbeats

    clock.now = 12.0
    evicted = reg.evict_expired()
    alive = [i.instance_id for i in reg.discover("orders")]
    print(f"t=12s: evicted {evicted}, remaining {alive}")


def part_2_stale_client_cache() -> None:
    print("\n== Part 2: Stale Client Cache vs. Fresh Lookup ==")
    clock = FakeClock()
    reg = ServiceRegistry(clock)
    reg.register("payments", "pay-1", "10.0.1.1", 9001, ttl=10.0)
    reg.register("payments", "pay-2", "10.0.1.2", 9002, ttl=10.0)

    client = DiscoveryClient(reg, clock, cache_ttl=5.0)
    router = ClientSideRouter(client)

    first = [router.next_instance("payments").instance_id for _ in range(4)]
    print(f"t=0s: routed {first} (registry lookups: {reg.lookup_count})")

    clock.now = 2.0
    reg.deregister("payments", "pay-2")
    cached_route = [router.next_instance("payments").instance_id for _ in range(2)]
    print(f"t=2s (cached): still routed {cached_route} (registry lookups: {reg.lookup_count})")

    clock.now = 5.0
    fresh_route = [router.next_instance("payments").instance_id for _ in range(2)]
    print(f"t=5s (refreshed): routed {fresh_route} (registry lookups: {reg.lookup_count})")


def part_3_registry_outage_fallback() -> None:
    print("\n== Part 3: Registry Outage & Stale-Cache Fallback ==")
    clock = FakeClock()
    reg = ServiceRegistry(clock)
    reg.register("catalog", "cat-1", "10.0.2.1", 7001, ttl=10.0)
    reg.register("catalog", "cat-2", "10.0.2.2", 7002, ttl=10.0)

    client = DiscoveryClient(reg, clock, cache_ttl=5.0)
    _ = client.get_instances("catalog")  # warm cache at t=0

    clock.now = 6.0  # cache TTL expired
    reg.available = False  # registry goes down
    fallback = [i.instance_id for i in client.get_instances("catalog")]
    print(f"t=6s (registry down): served {fallback} via stale cache "
          f"(fallbacks: {client.stale_fallbacks})")


if __name__ == "__main__":
    part_1_registration_and_expiry()
    part_2_stale_client_cache()
    part_3_registry_outage_fallback()
