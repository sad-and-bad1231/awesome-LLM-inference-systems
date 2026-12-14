# Fireworks AI

A production-oriented inference infrastructure provider with **first-party disclosures of a disaggregated execution stack**. Hosting other teams' foundation models does not establish ownership of those model architectures.

[← Organizations](README.md)

## Publicly described inference architecture

| First-party source | Executed systems concept | Evidence boundary |
|---|---|---|
| **[Disaggregated Inference Engine](https://fireworks.ai/solutions/disaggregated-inference-engine)** | Separate prefill/decode capacity, disaggregated KV cache, prompt-aware routing, multi-node expert parallelism, custom precision and kernel optimizations. | Official **product architecture description**, without complete published source/experiment harness; advertised speedups are not independently verified or portable across models. |
| **[MiniMax M3 sparse prefill implementation](https://github.com/fw-ai-external/minimax-kernels/blob/b60c3f290f3eb7227d23b50f169e5145d3326288/docs/m3-sparse-attention.md)** | For each selected KV block, gather all queries that use it. The GPU builds an index, schedules work, computes partial outputs, then combines them; MiniMax owns the model, Fireworks publishes this SM100 implementation. | [Public B200 run](https://github.com/fw-ai-external/minimax-kernels/blob/b60c3f290f3eb7227d23b50f169e5145d3326288/docs/perf-results-b200.md#comparison-fp8), FP8, Q=1,024, KV=8,192, top-16, 23 distinct blocks: versus FlashInfer the module is 2.48× by CUDA-event time but 1.16× by summed device-kernel time (graphs off). Neither measures serving TTFT. |
| **[Sovereign inference](https://fireworks.ai/product/sovereign)** | Describes FireOptimizer configuration selection, pinned CUDA/NCCL/kernel rollout, canary verification and rollback under managed deployments. | Vendor-disclosed operating practices; an **84,000-configuration search space** is not a published autonomous-RSI algorithm or independently observed optimization gain. |

## Why does a faster stream save less time in an agent loop?

[DeepSeek V4.1 Flash 1017 Ultra-fast](https://fireworks.ai/blog/ultra-fast-now-generally-available) keeps KV precision but removes row padding and groups layers by token block. Fireworks reports roughly 10% fewer KV bytes read per decode step; grouping also replaces many per-layer transfers with a few large ones. Test those separately: bytes per decode step and copy count per handoff. Sparse kernels, fusion, parallel layout and speculation also changed, so this is not a packing-only ablation.

On eight SWE-bench Verified issues, mini-swe-agent 2.4.6 ran two agents at once with session affinity. Both endpoints solved 8/8. Reported streaming rose from ~250 to ~1,200 tokens/s, but model wait fell from 14.8 to 6.0 minutes (2.47×), with only a 1.4× improvement in median TTFT per call. Short turns repeatedly pay first-token latency. The wait measure excludes tool execution; the separate production cache-hit rate is not this sample’s hit rate.

## What can an operator actually test?

- **Prefix reuse:** keep the prefix and target fixed; `x-session-affinity` encourages repeat routing, while `x-prompt-cache-isolation-key` forces separation even for identical text. On dedicated deployments compare the response headers `fireworks-cached-prompt-tokens` and `fireworks-prompt-tokens` with TTFT. A routing hint is not proof of a cache hit. [Prompt caching](https://docs.fireworks.ai/guides/prompt-caching)
- **Speculation:** compare the inherited deployment default, an explicit drafter or n-gram policy, and speculation disabled on the same target, shape and traffic. Dedicated deployments can return acceptance by proposal position; compare it with ITL and sustainable throughput, not in isolation. [Deployment controls and counters](https://docs.fireworks.ai/deployments/speculative-decoding)
- **Admission vs. backlog:** on vLLM/SGLang deployments, the [autoscaler’s](https://docs.fireworks.ai/deployments/autoscaling.md) `concurrent_requests` counts running work, not the engine queue. With multiple targets it chooses the largest replica recommendation, then takes the minimum across the scale-up window. A burst can vanish before replicas start; plot engine-queued requests, recommended replicas and ready replicas separately.

**Evidence scope:** M3 kernel, tests and shape-level results are public. Whole-engine routing and commercial deployment results are vendor disclosures. Hosted checkpoints remain attributed to their model authors.
