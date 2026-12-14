# Predibase

LoRAX is Predibase’s historical implementation of many-adapter serving. [Official LoRAX documentation](https://loraexchange.ai/) remains the entry point; the original GitHub repository was marked archived on 2026-10-12 and its public source URL is no longer retrievable in this review. The code links below preserve the **original v0.12.1 commit** in a public fork, not a new upstream.

[← Organizations](README.md)

## Historical runtime: one base model, many adapters

| Artifact | Mechanism | Boundary |
|---|---|---|
| [Adapter admission and exchange](https://github.com/ContactPoint/lorax/blob/c0e5798318a6b826572c612ddd4cf44621aa4add/router/src/queue.rs#L337-L440) · [launcher controls](https://loraexchange.ai/reference/launcher/) | Heterogeneous batches can share one base model. New adapters enter only below the active-count cap and within the remaining memory budget; an in-use adapter cannot be evicted just because its exchange interval expired. | More GPU memory reserved for adapters leaves less room for KV. The number of adapters addressable by ID is not the number resident, active in one batch, or guaranteed a latency SLO. |
| [Adapter-scoped prefix lookup](https://github.com/ContactPoint/lorax/blob/c0e5798318a6b826572c612ddd4cf44621aa4add/router/src/radix.rs#L84-L118) · [adapter compatibility](https://loraexchange.ai/models/adapters/) | When prefix caching is enabled, the router finds the radix root by adapter index *before* matching prompt tokens. A shared base model therefore does not make the same prompt a KV cache hit across two different adapter indices. | This is a cache-identity contract, not a multi-tenant isolation certification. The server originated as a Hugging Face TGI fork; the published kernels draw on Punica. |

**Does the oldest request always run first?** No. The historical router [reads the front request’s enqueue time](https://github.com/ContactPoint/lorax/blob/c0e5798318a6b826572c612ddd4cf44621aa4add/router/src/queue.rs#L91-L94), but [first prefers ready, nonempty queues still inside their activation interval](https://github.com/ContactPoint/lorax/blob/c0e5798318a6b826572c612ddd4cf44621aa4add/router/src/queue.rs#L299-L335). A younger request on a newly activated adapter can beat an older one on an expired adapter. If all eligible queues have expired, the oldest head wins again. Distinguish **time since activation** from **queue wait** when diagnosing fairness.

## Research reading angle

The systems problem is **adapter residency and batching interference**: which adapters stay in GPU memory; what to prefetch; whether mixed batches retain kernel efficiency; and how tenant/model-isolation affects request fairness. Evaluate cache miss, adapter-load time, TTFT/TPOT tail, throughput at fixed model/adapter count and batch/concurrency.

**Status:** historical source and live first-party documentation. For a current deployment, verify the engine and supported base-model/adapter combination rather than assuming this archived server is maintained.
