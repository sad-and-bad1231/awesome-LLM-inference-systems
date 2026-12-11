# Cloudflare / Workers AI

A **real serving operator** with unusually specific first-party material on cache locality, disaggregated inference, low-bit memory use and **KV lifecycle correctness**. Unlike generic provider API docs, some reports disclose real production failures and upstream engineering fixes.

[← Organizations](README.md)

## First-party engineering evidence

| Source | Reusable mechanism | Boundary |
|---|---|---|
| [P/D disaggregation for input-heavy agents](https://blog.cloudflare.com/high-performance-llms) (2026-04-16) | The router estimates outstanding prefill and decode tokens in their respective pools, coordinates KV handoff, and carries prefill-side cached-token accounting into the decode response (including SSE). | After a production traffic shift at fixed GPU count, p90 time/token moved from roughly 100 ms to 20–30 ms. Traffic volume also changed: a before/after observation, not a matched-load disaggregation ablation. |
| [Kimi K2.6 and GLM 5.2 on SGLang](https://blog.cloudflare.com/smaller-faster-safer-models/) (2026-08-03) | **KV capacity and weight bandwidth are different bottlenecks.** On disaggregated H200 Kimi decode, BF16 vs FP8 KV delivered 1,558 vs 1,489 tok/s at concurrency 32; only FP8 fit 64 requests (2,192 tok/s). | The ~41% peak gain is from greater admission, not faster fixed-batch attention. In the separate GLM **weight** experiment, INT4 helped decode but reduced prefill throughput from ~10,160 to 8,660 tok/s; the operator kept FP8 weights for prefill. |
| [Workers AI prompt caching](https://developers.cloudflare.com/workers-ai/features/prompt-caching/) | On supported models, put stable tokens first and use `x-session-affinity` to bias placement; a token mismatch ends reuse from that position. Inspect the response’s cached **input-token** count. | Same affinity key is not a hit guarantee: the prefix must match and be long enough for cache blocks. A reported cached token is not a cached HTTP response or an output token. |
| [Cross-request KV exposure and SGLang remediation](https://blog.cloudflare.com/kv-cache-exposure-remediation/) (2026-10-26) | Documents a prefill rejection/transfer/decode admission mismatch that exposed stale cross-request KV pages; links coordinated upstream **SGLang v0.5.20–0.5.22** fixes covering admission, abort/acknowledgment and transfer/release lifecycle. | **Incident and remediation report**, not a generalized claim that current deployments leak; verify patched versions and model-specific configuration before inference. |
| [AI Gateway caching](https://developers.cloudflare.com/ai-gateway/features/caching/) | Caches completed response objects for identical requests at gateway layer. | **Response cache ≠ KV prefix cache**; do not combine hit metrics or exactness claims. |

## Research contract

A disaggregated engine must guarantee **request admission → KV ownership → transfer completion → safe release** across cancellation, overload and failure. Optimize with *both* TTFT/TPOT/Goodput and multi-tenant isolation/error-path testing. The engineering counterexample is more instructive than a speedup headline.

**Status:** production-operator engineering posts, public docs, community-upstream fix links; no local replication.
