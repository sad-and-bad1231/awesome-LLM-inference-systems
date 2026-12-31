# Fireworks AI

用两种故障读 [FireAttention 报告](https://fireworks.ai/research/privacy-by-design-fireworks-approach-to-the-dangers-of-context-corruption)。先交换两条等长请求的整页及其标签，再只改正确页内的一个值。前者考查请求与位置，后者要求内容校验。另见下表的 [MiniMax 稀疏预填充](https://github.com/fw-ai-external/minimax-kernels/blob/b60c3f290f3eb7227d23b50f169e5145d3326288/docs/m3-sparse-attention.md)，SM100 的实现归 Fireworks，[模型与 MFlashKV](MiniMax.md) 的资料归 MiniMax。

[← Organizations](README.md) · [交付校验](global-engineering.md#收到回执能证明什么) · [专题对照](../topics/kv-cache-memory/industry.md)

## Publicly described inference architecture

| First-party source | Executed systems concept | Evidence boundary |
|---|---|---|
| **[Disaggregated Inference Engine](https://fireworks.ai/solutions/disaggregated-inference-engine)** | Separate prefill/decode capacity, disaggregated KV cache, prompt-aware routing, multi-node expert parallelism, custom precision and kernel optimizations. | Official **product architecture description**, without complete published source/experiment harness; advertised speedups are not independently verified or portable across models. |
| **[MiniMax M3 sparse prefill implementation](https://github.com/fw-ai-external/minimax-kernels/blob/b60c3f290f3eb7227d23b50f169e5145d3326288/docs/m3-sparse-attention.md)** | For each selected KV block, gather all queries that use it. The GPU builds an index, schedules work, computes partial outputs, then combines them; MiniMax owns the model, Fireworks publishes this SM100 implementation. | [Public B200 run](https://github.com/fw-ai-external/minimax-kernels/blob/b60c3f290f3eb7227d23b50f169e5145d3326288/docs/perf-results-b200.md#comparison-fp8), FP8, Q=1,024, KV=8,192, top-16, 23 distinct blocks: versus FlashInfer the module is 2.48× by CUDA-event time but 1.16× by summed device-kernel time (graphs off). Neither measures serving TTFT. |
| **[Sovereign inference](https://fireworks.ai/product/sovereign)** | Describes FireOptimizer configuration selection, pinned CUDA/NCCL/kernel rollout, canary verification and rollback under managed deployments. | Vendor-disclosed operating practices; an **84,000-configuration search space** is not a published autonomous-RSI algorithm or independently observed optimization gain. |

## Why does a faster stream save less time in an agent loop?

[DeepSeek V4.1 Flash 1017 Ultra-fast](https://fireworks.ai/blog/ultra-fast-now-generally-available) keeps KV precision but removes row padding and groups layers by token block. Fireworks reports roughly 10% fewer KV bytes read per decode step; grouping also replaces many per-layer transfers with a few large ones. Test those separately: bytes per decode step and copy count per handoff. Sparse kernels, fusion, parallel layout and speculation also changed, so this is not a packing-only ablation.

On eight SWE-bench Verified issues, mini-swe-agent 2.4.6 ran two agents at once with session affinity. Both endpoints solved 8/8. Reported streaming rose from ~250 to ~1,200 tokens/s, but model wait fell from 14.8 to 6.0 minutes (2.47×), with only a 1.4× improvement in median TTFT per call. Short turns repeatedly pay first-token latency. The wait measure excludes tool execution; the separate production cache-hit rate is not this sample’s hit rate.

## Did the receiver get the intended state?

In [FireAttention’s production checks](https://fireworks.ai/research/privacy-by-design-fireworks-approach-to-the-dangers-of-context-corruption), tags travel with the cache through host offload and P/D transfer. The receiver checks on device before attention. GQA and MLA tags identify the expected prefix, position and layer, with an optional check of the values themselves. A recurrent snapshot always includes a content check because it lacks individually addressable token rows. A tag can catch a page from the wrong sequence. Detecting damaged values in the right page needs the content check. Synchronization and [safe page release](Cloudflare.md#research-contract) still matter.

## Can an agent reuse documents in a different order?

An independently cached document lacks attention to the documents preceding it in the new prompt. In [Fireworks’ Dec 21 study, Figs. 3 and 5](https://fireworks.ai/research/reusing-document-kv-caches), DeepSeek V4.1 Flash 1214 recomputes the first 128 positions of each later document and spends another 5% of later-document rows on question-selected 16-token blocks.

- **Quality.** On 4,000 held-out questions with 8K–42K prompts and FP4 expert weights, this repaired 12.5% of later-document rows on average. Reviewed accuracy fell from 85.5% to 83.8%, missing the one-point target. Cross-document questions accounted for 64 of 69 net losses.
- **Latency.** With ten synthetic 100K-token documents already in GPU cache, a 1K query, four GB300s and batch one, median time through first-token selection fell from 183.8 to 9.1 s. Full prefill ran twice. Cache construction, fetch from storage, queueing and network time were outside the timer. The authors did not test accuracy at this length.

This research result does not establish which repair policy, if any, the hosted prompt cache uses.

## What can an operator actually test?

- **Prefix reuse:** keep the prefix and target fixed; `x-session-affinity` encourages repeat routing, while `x-prompt-cache-isolation-key` forces separation even for identical text. On dedicated deployments compare the response headers `fireworks-cached-prompt-tokens` and `fireworks-prompt-tokens` with TTFT. A routing hint is not proof of a cache hit. [Prompt caching](https://docs.fireworks.ai/guides/prompt-caching)
- **Speculation:** compare the inherited deployment default, an explicit drafter or n-gram policy, and speculation disabled on the same target, shape and traffic. Dedicated deployments can return acceptance by proposal position; compare it with ITL and sustainable throughput, not in isolation. [Deployment controls and counters](https://docs.fireworks.ai/deployments/speculative-decoding)
- **Background agents.** [Fireworks’ Flex and Spot contract](https://fireworks.ai/blog/flex-spot-generally-available) protects running Flex requests from preemption. Spot admits work on spare capacity and prioritizes existing sessions over new starts. Track time spent waiting and retrying under `Retry-After` alongside time spent generating. [Groq’s Flex tier](Groq.md#systems-comparison-boundary) has a different failure contract despite the similar name.
- **Admission vs. backlog:** on vLLM/SGLang deployments, the [autoscaler’s](https://docs.fireworks.ai/deployments/autoscaling.md) `concurrent_requests` counts running work, not the engine queue. With multiple targets it chooses the largest replica recommendation, then takes the minimum across the scale-up window. A burst can vanish before replicas start; plot engine-queued requests, recommended replicas and ready replicas separately.

**Evidence scope:** M3 kernel, tests and shape-level results are public. Whole-engine routing and commercial deployment results are vendor disclosures. Hosted checkpoints remain attributed to their model authors.
