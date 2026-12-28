"""Service discovery: registration, heartbeats, client caching, and stale fallback.

SIMULATION: instances, the registry, and clients are in-memory Python objects, and time is a
float controlled by a clock function. No network sockets or external packages are used.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

Clock = Callable[[], float]


class RegistryUnavailableError(Exception):
    """Raised when the service registry cannot be reached."""


@dataclass
class Instance:
    """One running copy of a service."""

    instance_id: str
    service: str
    host: str
    port: int
    healthy: bool = True
    last_heartbeat: float = 0.0
    ttl: float = 10.0


class ServiceRegistry:
    """Central directory of live service instances with heartbeat-based eviction."""

    def __init__(self, clock: Clock) -> None:
        self._clock = clock
        self._services: dict[str, dict[str, Instance]] = {}
        self.available = True
        self.lookup_count = 0

    def register(
        self,
        service: str,
        instance_id: str,
        host: str,
        port: int,
        ttl: float = 10.0,
    ) -> Instance:
        inst = Instance(
            instance_id=instance_id,
            service=service,
            host=host,
            port=port,
            healthy=True,
            last_heartbeat=self._clock(),
            ttl=ttl,
        )
        self._services.setdefault(service, {})[instance_id] = inst
        return inst

    def deregister(self, service: str, instance_id: str) -> bool:
        bucket = self._services.get(service)
        if not bucket or instance_id not in bucket:
            return False
        del bucket[instance_id]
        return True

    def heartbeat(self, service: str, instance_id: str) -> bool:
        inst = self._services.get(service, {}).get(instance_id)
        if inst is None:
            return False
        inst.last_heartbeat = self._clock()
        return True

    def set_healthy(self, service: str, instance_id: str, healthy: bool) -> bool:
        inst = self._services.get(service, {}).get(instance_id)
        if inst is None:
            return False
        inst.healthy = healthy
        return True

    def evict_expired(self, now: float | None = None) -> list[str]:
        current = self._clock() if now is None else now
        evicted: list[str] = []
        for service, bucket in list(self._services.items()):
            for instance_id, inst in list(bucket.items()):
                if current - inst.last_heartbeat > inst.ttl:
                    del bucket[instance_id]
                    evicted.append(instance_id)
        return evicted

    def discover(self, service: str) -> list[Instance]:
        if not self.available:
            raise RegistryUnavailableError("service registry is unreachable")
        self.lookup_count += 1
        now = self._clock()
        bucket = self._services.get(service, {})
        return [
            inst
            for inst in bucket.values()
            if inst.healthy and (now - inst.last_heartbeat <= inst.ttl)
        ]


class DiscoveryClient:
    """Client-side discovery cache with TTL and stale-cache fallback."""

    def __init__(self, registry: ServiceRegistry, clock: Clock, cache_ttl: float = 5.0) -> None:
        self._registry = registry
        self._clock = clock
        self._cache_ttl = cache_ttl
        self._cache: dict[str, tuple[float, list[Instance]]] = {}
        self.stale_fallbacks = 0

    def get_instances(self, service: str) -> list[Instance]:
        now = self._clock()
        cached = self._cache.get(service)
        if cached is not None and (now - cached[0]) < self._cache_ttl:
            return list(cached[1])
        try:
            fresh = self._registry.discover(service)
            self._cache[service] = (now, list(fresh))
            return fresh
        except RegistryUnavailableError:
            if cached is not None:
                self.stale_fallbacks += 1
                return list(cached[1])
            raise


class ClientSideRouter:
    """Client queries its own DiscoveryClient and picks an instance round-robin."""

    def __init__(self, client: DiscoveryClient) -> None:
        self._client = client
        self._index: dict[str, int] = {}

    def next_instance(self, service: str) -> Instance | None:
        instances = self._client.get_instances(service)
        if not instances:
            return None
        idx = self._index.get(service, 0) % len(instances)
        self._index[service] = idx + 1
        return instances[idx]


class ServerSideRouter:
    """Load balancer queries the ServiceRegistry directly on behalf of callers."""

    def __init__(self, registry: ServiceRegistry) -> None:
        self._registry = registry
        self._index: dict[str, int] = {}

    def next_instance(self, service: str) -> Instance | None:
        instances = self._registry.discover(service)
        if not instances:
            return None
        idx = self._index.get(service, 0) % len(instances)
        self._index[service] = idx + 1
        return instances[idx]
