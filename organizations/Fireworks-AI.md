# Fireworks AI

A production-oriented inference infrastructure provider with **first-party disclosures of a disaggregated execution stack**. Hosting other teams' foundation models does not establish ownership of those model architectures.

[← Organizations](README.md)

## Publicly described inference architecture

| First-party source | Executed systems concept | Evidence boundary |
|---|---|---|
| **[Disaggregated Inference Engine](https://fireworks.ai/platform/disaggregated-inference-engine)** | Separate prefill/decode capacity, disaggregated KV cache, prompt-aware routing, multi-node expert parallelism, custom precision and kernel optimizations. | Official **product architecture description**, without complete published source/experiment harness; advertised speedups are not independently verified or portable across models. |
| **[MiniMax M3 sparse prefill implementation](https://github.com/fw-ai-external/minimax-kernels/blob/b60c3f290f3eb7227d23b50f169e5145d3326288/docs/m3-sparse-attention.md)** | For each selected KV block, gather all queries that use it. The GPU builds an index, schedules work, computes partial outputs, then combines them; MiniMax owns the model, Fireworks publishes this SM100 implementation. | [Public B200 run](https://github.com/fw-ai-external/minimax-kernels/blob/b60c3f290f3eb7227d23b50f169e5145d3326288/docs/perf-results-b200.md#comparison-fp8), FP8, Q=1,024, KV=8,192, top-16, 23 distinct blocks: versus FlashInfer the module is 2.48× by CUDA-event time but 1.16× by summed device-kernel time (graphs off). Neither measures serving TTFT. |
| **[Sovereign inference](https://fireworks.ai/product/sovereign)** | Describes FireOptimizer configuration selection, pinned CUDA/NCCL/kernel rollout, canary verification and rollback under managed deployments. | Vendor-disclosed operating practices; an **84,000-configuration search space** is not a published autonomous-RSI algorithm or independently observed optimization gain. |

## What can an operator actually test?

- **Prefix reuse:** keep the prefix and target fixed; `x-session-affinity` encourages repeat routing, while `x-prompt-cache-isolation-key` forces separation even for identical text. On dedicated deployments compare the response headers `fireworks-cached-prompt-tokens` and `fireworks-prompt-tokens` with TTFT. A routing hint is not proof of a cache hit. [Prompt caching](https://docs.fireworks.ai/guides/prompt-caching)
- **Speculation:** compare the inherited deployment default, an explicit drafter or n-gram policy, and speculation disabled on the same target, shape and traffic. Dedicated deployments can return acceptance by proposal position; compare it with ITL and sustainable throughput, not in isolation. [Deployment controls and counters](https://docs.fireworks.ai/deployments/speculative-decoding)

**Evidence scope:** M3 kernel, tests and shape-level results are public. Whole-engine routing and commercial deployment results are vendor disclosures. Hosted checkpoints remain attributed to their model authors.
