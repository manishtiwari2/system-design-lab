# 31 · Service Discovery

![Animated recording of the demo](../assets/demos/31-service-discovery.svg)

## The problem

In a dynamic cluster, containers and VMs start, crash, and scale up on changing IP addresses and ports. Hardcoding hostnames breaks on the first deploy, and DNS alone caches stale records past a crash. Services need a live directory where instances register themselves, renew leases with heartbeats, and disappear quickly when they stop answering.

## What the demo proves

`python demo.py` runs three experiments against an in-memory `ServiceRegistry`:

1. **Registration & Heartbeat Expiry:** Three instances of `orders` register with a 10 s TTL. When `orders-3` stops sending heartbeats, `evict_expired()` removes it at `t=12s` and `discover('orders')` returns only `orders-1` and `orders-2`.
2. **Stale Client Cache vs. Fresh Lookup:** A `DiscoveryClient` with a 5 s cache TTL avoids hitting the registry on every request, but keeps routing to a deregistered instance (`pay-2`) until the cache expires at `t=5s`.
3. **Registry Outage & Stale-Cache Fallback:** When the registry becomes unreachable after the cache TTL expires, `DiscoveryClient` falls back to its last known list (`['cat-1', 'cat-2']`) rather than failing every request.

<!-- demo-output:start -->
```
== Part 1: Registration & Heartbeat Expiry ==
t=0s: registered ['orders-1', 'orders-2', 'orders-3']
t=12s: evicted ['orders-3'], remaining ['orders-1', 'orders-2']

== Part 2: Stale Client Cache vs. Fresh Lookup ==
t=0s: routed ['pay-1', 'pay-2', 'pay-1', 'pay-2'] (registry lookups: 1)
t=2s (cached): still routed ['pay-1', 'pay-2'] (registry lookups: 1)
t=5s (refreshed): routed ['pay-1', 'pay-1'] (registry lookups: 2)

== Part 3: Registry Outage & Stale-Cache Fallback ==
t=6s (registry down): served ['cat-1', 'cat-2'] via stale cache (fallbacks: 1)
```
<!-- demo-output:end -->

![Service discovery architecture](../assets/31-service-discovery.svg)

## How it works

1. **Register & renew:** Each instance registers its `host:port` and `ttl` in `ServiceRegistry`, then sends periodic `heartbeat()` calls to reset `last_heartbeat`.
2. **Evict & filter:** `evict_expired()` removes instances whose lease timed out, and `discover()` returns only `healthy`, non-expired instances.
3. **Cache & degrade gracefully:** `DiscoveryClient` caches `discover()` results for `cache_ttl` seconds to cut registry load, and falls back to its stale cache if `RegistryUnavailableError` is raised.

## Trade-offs

- **Client-side vs. server-side discovery:** Client-side (`ClientSideRouter`) saves a load-balancer hop but requires discovery/caching logic in every client runtime; server-side (`ServerSideRouter`) keeps clients simple behind one VIP.
- **Short vs. long cache TTL:** A short `cache_ttl` detects dead instances faster but sends more lookups to the registry; a longer `cache_ttl` lowers registry load at the cost of routing to recently stopped instances until refresh.

## The code

All in [discovery.py](discovery.py):

- [`Instance`](discovery.py#L20-L29): represents a registered service instance with its `healthy` flag, `last_heartbeat`, and `ttl`.
- [`ServiceRegistry`](discovery.py#L32-L102): stores instances per service, renews leases via `heartbeat()`, removes expired entries in `evict_expired()`, and filters healthy, non-expired instances in `discover()`.
- [`DiscoveryClient`](discovery.py#L105-L128): caches `discover()` results for `cache_ttl` seconds and falls back to the stale list if `RegistryUnavailableError` is raised.
- [`ClientSideRouter`](discovery.py#L131-L144) and [`ServerSideRouter`](discovery.py#L147-L160): compare client-side round-robin routing (via `DiscoveryClient`) with server-side routing (querying `ServiceRegistry` directly).

## Run it

```bash
python demo.py
python -m unittest
```

## How it's done in production

- **HashiCorp Consul** maintains a service catalog backed by Raft consensus and active health checks (HTTP, TCP, or TTL heartbeats); unhealthy nodes are excluded from DNS and HTTP API discovery responses.
- **Netflix Eureka** uses client-side discovery: clients cache the registry locally, send periodic heartbeats (default 30 s), and rely on **self-preservation mode**—if too many heartbeats drop at once (e.g., a network partition), Eureka stops evicting instances so a partition doesn't wipe the entire catalog.
- **Kubernetes** provides server-side discovery via `Service` objects, `EndpointSlice`s, and `kube-proxy` / CoreDNS: pods that pass their readiness probes are marked ready in the `EndpointSlice`, and pods that fail stay in the `EndpointSlice` marked not ready so `kube-proxy` stops routing new traffic to them.

## Interview angle

1. "Client-side vs. server-side service discovery?" In client-side discovery (e.g., Eureka), the caller queries the registry, caches the list, and load-balances locally—fewer network hops, but every language/client needs discovery logic. In server-side discovery (e.g., Kubernetes `Service` + `kube-proxy` or AWS ALB), callers talk to a stable VIP/load balancer that queries the registry. *Likely follow-up:* which is easier to operate across polyglot microservices? Server-side, because clients just make a normal HTTP/gRPC call to one address.
2. "Why not just use DNS for service discovery?" Standard DNS clients and OS resolvers often cache records past their TTL (or ignore short TTLs), so traffic keeps hitting dead instances. *Likely follow-up:* how does Consul or Kubernetes work around this? By using short TTLs (e.g., 0–5 s), health-checked SRV/A records, or bypassing DNS with an HTTP/gRPC watch API or `kube-proxy` iptables/IPVS rules.
3. "Push vs. pull for registry updates?" Pull (polling every N seconds) is simple and stateless, but wastes bandwidth when nothing changes and adds up to N seconds of staleness. Push (long-polling, watches, or gRPC streams) delivers changes immediately, at the cost of holding open connections. *Likely follow-up:* what happens when 10,000 clients reconnect after a registry restart? A thundering herd—mitigate with jittered reconnects and local stale-cache fallback.
4. "What happens if the service registry itself goes down?" Clients with a local cache can keep routing to the last known healthy instances (stale-cache fallback), trading freshness for availability. *Likely follow-up:* what about new instances that start during the outage? They won't be discovered until the registry recovers, which is usually acceptable for a short outage.
5. "What is Eureka's self-preservation mode, and why does it exist?" If a network partition cuts off clients from the registry, their heartbeats time out even though the instances are healthy. Self-preservation pauses eviction when the renewal rate drops below a threshold so the registry doesn't delete healthy capacity. *Likely follow-up:* what is the downside? Truly dead instances stay in the catalog until the partition heals.
6. "How do you avoid dropping in-flight requests during a deploy?" Mark the instance as draining (or fail its readiness probe) *before* shutting it down, wait for the propagation delay (cache TTL + load balancer health-check interval), and only then close existing connections. *Likely follow-up:* why wait after failing the readiness probe? Because `EndpointSlice` updates and client caches take a few seconds to propagate.
7. "Heartbeat TTL vs. active health checks?" With heartbeats, the service pushes "I'm alive" to the registry; with active health checks, the registry (or a local agent) probes `/health`. Active checks catch a hung process that can still send a background heartbeat, while heartbeats scale easily without the registry probing every port. *Likely follow-up:* what should `/health` check? Readiness to serve traffic (e.g., local process health, not necessarily every downstream dependency, or a single downstream outage marks the whole fleet unhealthy).
8. "How do you handle multi-zone or multi-region discovery?" Tag instances with their zone/region and prefer local-zone instances first to minimize cross-zone latency and data-transfer costs, falling back to other zones only when local capacity is unhealthy.

## Red flags

- Assuming DNS TTLs are always respected by every HTTP client and runtime.
- Failing all requests immediately when the registry is unreachable instead of using a stale local cache.
- Shutting down an instance the instant it deregisters without a graceful drain window.
- Making `/health` fail whenever any downstream service is slow, causing cascading fleet-wide eviction.

## Challenges

Build these yourself in `discovery.py`, then run `python challenges.py`.

1. **Graceful drain:** add a `draining` flag to `Instance` so draining instances are excluded from `discover()` before deregistering.
2. **Zone-aware routing:** add a `zone` attribute to `Instance` and prefer instances in the caller's zone, falling back to other zones only when none are healthy locally.

## Go further

- HashiCorp Consul, [Consensus Protocol](https://developer.hashicorp.com/consul/docs/architecture/consensus) and [Health Checks](https://developer.hashicorp.com/consul/docs/services/usage/checks): Raft-backed catalog and active/TTL health checks.
- Netflix Eureka, [Server Self-Preservation Mode](https://github.com/Netflix/eureka/wiki/Server-Self-Preservation-Mode) and [Eureka at a glance](https://github.com/Netflix/eureka/wiki/Eureka-at-a-glance): client-side discovery, caching, and pausing evictions during partitions.
- Kubernetes, [Service](https://kubernetes.io/docs/concepts/services-networking/service/) and [EndpointSlices](https://kubernetes.io/docs/concepts/services-networking/endpoint-slices/): server-side discovery and readiness-driven endpoints.
- [RFC 1035](https://www.rfc-editor.org/rfc/rfc1035): Domain Names — Implementation and Specification (DNS TTLs and caching).
