from __future__ import annotations

import unittest

from discovery import (
    ClientSideRouter,
    DiscoveryClient,
    RegistryUnavailableError,
    ServerSideRouter,
    ServiceRegistry,
)


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


class ServiceRegistryTest(unittest.TestCase):
    def test_register_and_discover(self) -> None:
        clock = FakeClock()
        reg = ServiceRegistry(clock)
        reg.register("auth", "auth-1", "10.0.0.1", 8080, ttl=10.0)
        found = reg.discover("auth")
        self.assertEqual([i.instance_id for i in found], ["auth-1"])

    def test_deregister_removes_instance(self) -> None:
        clock = FakeClock()
        reg = ServiceRegistry(clock)
        reg.register("auth", "auth-1", "10.0.0.1", 8080)
        self.assertTrue(reg.deregister("auth", "auth-1"))
        self.assertFalse(reg.deregister("auth", "auth-1"))
        self.assertEqual(reg.discover("auth"), [])

    def test_heartbeat_renews_ttl_and_evicts_expired(self) -> None:
        clock = FakeClock()
        reg = ServiceRegistry(clock)
        reg.register("auth", "auth-1", "10.0.0.1", 8080, ttl=10.0)
        reg.register("auth", "auth-2", "10.0.0.2", 8080, ttl=10.0)

        clock.now = 6.0
        self.assertTrue(reg.heartbeat("auth", "auth-1"))

        clock.now = 12.0
        evicted = reg.evict_expired()
        self.assertEqual(evicted, ["auth-2"])
        self.assertEqual([i.instance_id for i in reg.discover("auth")], ["auth-1"])

    def test_discover_filters_unhealthy_and_expired(self) -> None:
        clock = FakeClock()
        reg = ServiceRegistry(clock)
        reg.register("auth", "auth-1", "10.0.0.1", 8080, ttl=10.0)
        reg.register("auth", "auth-2", "10.0.0.2", 8080, ttl=10.0)
        reg.set_healthy("auth", "auth-1", False)
        clock.now = 11.0
        self.assertEqual(reg.discover("auth"), [])


class DiscoveryClientTest(unittest.TestCase):
    def test_cache_hit_and_expiry(self) -> None:
        clock = FakeClock()
        reg = ServiceRegistry(clock)
        reg.register("api", "api-1", "10.0.0.1", 8000, ttl=20.0)
        client = DiscoveryClient(reg, clock, cache_ttl=5.0)

        client.get_instances("api")
        clock.now = 3.0
        client.get_instances("api")
        self.assertEqual(reg.lookup_count, 1)

        clock.now = 5.0
        client.get_instances("api")
        self.assertEqual(reg.lookup_count, 2)

    def test_stale_cache_fallback_when_registry_down(self) -> None:
        clock = FakeClock()
        reg = ServiceRegistry(clock)
        reg.register("api", "api-1", "10.0.0.1", 8000, ttl=20.0)
        client = DiscoveryClient(reg, clock, cache_ttl=5.0)
        client.get_instances("api")

        clock.now = 6.0
        reg.available = False
        instances = client.get_instances("api")
        self.assertEqual([i.instance_id for i in instances], ["api-1"])
        self.assertEqual(client.stale_fallbacks, 1)

    def test_registry_down_with_cold_cache_raises(self) -> None:
        clock = FakeClock()
        reg = ServiceRegistry(clock)
        reg.available = False
        client = DiscoveryClient(reg, clock, cache_ttl=5.0)
        with self.assertRaises(RegistryUnavailableError):
            client.get_instances("api")


class RouterTest(unittest.TestCase):
    def test_client_and_server_routers_round_robin(self) -> None:
        clock = FakeClock()
        reg = ServiceRegistry(clock)
        reg.register("svc", "s1", "10.0.0.1", 80)
        reg.register("svc", "s2", "10.0.0.2", 80)

        client_router = ClientSideRouter(DiscoveryClient(reg, clock, cache_ttl=5.0))
        server_router = ServerSideRouter(reg)

        self.assertEqual(
            [client_router.next_instance("svc").instance_id for _ in range(3)],
            ["s1", "s2", "s1"],
        )
        self.assertEqual(
            [server_router.next_instance("svc").instance_id for _ in range(3)],
            ["s1", "s2", "s1"],
        )


if __name__ == "__main__":
    unittest.main()
