# Predibase

LoRAX is Predibase’s historical many-adapter server. The indexed GitHub release history records an Oct 12, 2026 archive. At year-end the original `predibase/lorax` repository returned 404. [LoRAX docs](https://loraexchange.ai/) remain readable, and the links below use a public fork preserving the **v0.12.1** revision. The fork is an archival source, with no claim of resumed upstream maintenance.

[← Organizations](README.md)

## Historical runtime: one base model, many adapters

| Artifact | Mechanism | Boundary |
|---|---|---|
| [Adapter admission and exchange](https://github.com/ContactPoint/lorax/blob/c0e5798318a6b826572c612ddd4cf44621aa4add/router/src/queue.rs#L337-L440) · [launcher controls](https://loraexchange.ai/reference/launcher/) | Heterogeneous batches can share one base model. New adapters enter only below the active-count cap and within the remaining memory budget; an in-use adapter cannot be evicted just because its exchange interval expired. | More GPU memory reserved for adapters leaves less room for KV. The number of adapters addressable by ID is not the number resident, active in one batch, or guaranteed a latency SLO. |
| [Adapter-scoped prefix lookup](https://github.com/ContactPoint/lorax/blob/c0e5798318a6b826572c612ddd4cf44621aa4add/router/src/radix.rs#L84-L118) · [adapter compatibility](https://loraexchange.ai/models/adapters/) | When prefix caching is enabled, the router finds the radix root by adapter index *before* matching prompt tokens. A shared base model therefore does not make the same prompt a KV cache hit across two different adapter indices. | This is a cache-identity contract, not a multi-tenant isolation certification. The server originated as a Hugging Face TGI fork; the published kernels draw on Punica. |

**Does the oldest request always run first?** No. The historical router [reads the front request’s enqueue time](https://github.com/ContactPoint/lorax/blob/c0e5798318a6b826572c612ddd4cf44621aa4add/router/src/queue.rs#L91-L94), but [first prefers ready, nonempty queues still inside their activation interval](https://github.com/ContactPoint/lorax/blob/c0e5798318a6b826572c612ddd4cf44621aa4add/router/src/queue.rs#L299-L335). A younger request on a newly activated adapter can beat an older one on an expired adapter. If all eligible queues have expired, the oldest head wins again. Distinguish **time since activation** from **queue wait** when diagnosing fairness.

**Can a smaller adapter skip the queue?** In the [pending-adapter loop](https://github.com/ContactPoint/lorax/blob/c0e5798318a6b826572c612ddd4cf44621aa4add/router/src/queue.rs#L410-L438), the router inspects only the front entry. If download has not established its cost, or its cost exceeds the remaining budget, the loop stops even with a free slot. A smaller, ready adapter behind it waits too. This happens before the fairness comparison among active queues. For the separate cost of reserving slots up front, see [Baseten’s rollout example](Baseten.md#how-many-policies-can-share-a-rollout-worker).

## Research reading angle

The systems problem is **adapter residency and batching interference**: which adapters stay in GPU memory; what to prefetch; whether mixed batches retain kernel efficiency; and how tenant/model-isolation affects request fairness. Evaluate cache miss, adapter-load time, TTFT/TPOT tail, throughput at fixed model/adapter count and batch/concurrency.

**Status:** historical source and live first-party documentation. For a current deployment, verify the engine and supported base-model/adapter combination rather than assuming this archived server is maintained.
