# Cloudflare / Workers AI

[← Organizations](README.md) · [首 token 的来源](global-engineering.md#收到回执能证明什么) · [专题对照](../topics/distributed-serving/industry.md)

## 交接失败后会话还在吗

在 Infire 的 [`start_decode`](https://github.com/cloudflareresearch/infire/blob/eab00796fc483c44d02a6d22a938896f872643e2/infire-server/src/disaggregated/kv_transfer.rs#L387-L420) 上分别构造三种失败。回执版本、请求 ID 或完成状态不符时还没取走会话。长度不符时已按 ID 取走会话，报错前会放回。若安装页表时报错，函数会直接返回错误，这一分支没有同样的放回操作。

复测时检查会话表、页表安装次数和[首次发送](https://github.com/cloudflareresearch/infire/blob/eab00796fc483c44d02a6d22a938896f872643e2/infire-server/src/disaggregated/kv_transfer.rs#L422-L442)，不要假定所有错误都能原样重试。下面另列 Workers AI 运营报告。

## First-party engineering evidence

| Source | Reusable mechanism | Boundary |
|---|---|---|
| [P/D disaggregation for input-heavy agents](https://blog.cloudflare.com/high-performance-llms) (2026-04-16) | The router estimates outstanding prefill and decode tokens in their respective pools, coordinates KV handoff, and carries prefill-side cached-token accounting into the decode response (including SSE). | After a production traffic shift at fixed GPU count, p90 time/token moved from roughly 100 ms to 20–30 ms. Traffic volume also changed: a before/after observation, not a matched-load disaggregation ablation. |
| [Kimi K2.6 and GLM 5.2 on SGLang](https://blog.cloudflare.com/smaller-faster-safer-models/) (2026-08-03) | **KV capacity and weight bandwidth are different bottlenecks.** On disaggregated H200 Kimi decode, BF16 vs FP8 KV delivered 1,558 vs 1,489 tok/s at concurrency 32; only FP8 fit 64 requests (2,192 tok/s). | The ~41% peak gain is from greater admission, not faster fixed-batch attention. In the separate GLM **weight** experiment, INT4 helped decode but reduced prefill throughput from ~10,160 to 8,660 tok/s; the operator kept FP8 weights for prefill. |
| [Workers AI prompt caching](https://developers.cloudflare.com/workers-ai/features/prompt-caching/) | On supported models, put stable tokens first. Where session affinity is used, `x-session-affinity` biases placement. The TEPD router below can choose P without it. A token mismatch ends reuse from that position. Inspect the response’s cached **input-token** count. | Reusing the same key still requires matching enough tokens to fill cache blocks. A reported cached token is not a cached HTTP response or an output token. |
| [Cross-request KV exposure and SGLang remediation](https://blog.cloudflare.com/kv-cache-exposure-remediation/) (2026-10-26) | Documents a prefill rejection/transfer/decode admission mismatch that exposed stale cross-request KV pages; links coordinated upstream **SGLang v0.5.20–0.5.22** fixes covering admission, abort/acknowledgment and transfer/release lifecycle. | **Incident and remediation report**, not a generalized claim that current deployments leak; verify patched versions and model-specific configuration before inference. |
| [AI Gateway caching](https://developers.cloudflare.com/ai-gateway/features/caching/) | Caches completed response objects for identical requests at gateway layer. | **Response cache ≠ KV prefix cache**; do not combine hit metrics or exactness claims. |

## Infire: when can decode emit the first token?

Cloudflare [released Infire on Dec 11](https://blog.cloudflare.com/open-sourcing-infire/) as a [Rust/CUDA reference engine](https://github.com/cloudflareresearch/infire/blob/eab00796fc483c44d02a6d22a938896f872643e2/README.md), not its engine for new model deployments. Follow Kimi K2.7 Code through two 8×H200 servers:

1. **Move the right bytes.** TP4/PP2 prefill samples `y0` and exports **prompt** KV through Mooncake RDMA. Each TP8/PP1 decode rank `r` takes 30 layers from rank `r % 4` and 31 from `4 + r % 4`. Both sources reserve 31 slots: copying the first stage’s whole stride would insert a spurious layer. See the [FP8 page layout](https://github.com/cloudflareresearch/infire/blob/eab00796fc483c44d02a6d22a938896f872643e2/docs/disagg-pd.md#kv-transfer) and [transfer construction](https://github.com/cloudflareresearch/infire/blob/eab00796fc483c44d02a6d22a938896f872643e2/infire-server/src/disaggregated/prefill.rs#L35-L90).
2. **Commit without replaying the prompt.** [Decode checks the receipt and token count](https://github.com/cloudflareresearch/infire/blob/eab00796fc483c44d02a6d22a938896f872643e2/infire-server/src/disaggregated/kv_transfer.rs#L387-L442), enqueues page-map uploads and emits `y0`; [ordering on each decode stream](https://github.com/cloudflareresearch/infire/blob/eab00796fc483c44d02a6d22a938896f872643e2/infire/src/cuda.rs#L2790-L2813) protects the next KV read without waiting for every rank’s upload on the model thread. The receipt carries the sampled ID, not its KV. If the output budget is one, decode has no forward pass; otherwise it consumes `y0` to generate `y1` unless already finished.

**The winner changes with concurrency.** In Cloudflare’s [isolated comparison with SGLang 0.5.18](https://blog.cloudflare.com/open-sourcing-infire/), the 8k-input / 50-output TP4/PP2 curves show Infire losing on median per-request input tokens/s and TTFT at concurrency 1–2, then winning at 4–32. The decode plot uses **50 input / 4,096 output**, TP8/PP1. These phase tests cannot be added into one service speedup or used to explain the earlier production p90 change.

## When can the vision encoder be skipped?

In [Cloudflare’s Dec 23 TEPD report](https://blog.cloudflare.com/tepd-disaggregation/), CPU tokenizers supply token IDs before prefill placement. A reusable prefix covering an entire image lets the load balancer skip that image. It sends the remaining images to encoder GPUs in parallel and forwards positions and transfer metadata to P and D. Prefill can start fetching cached KV while the encoder works.

- **Same prefix hit rate, different encoder work.** The DeepSeek V4.1 Flash 1214 replay used 512 MP-DocVQA questions, eight output tokens and three trials per point. Both systems used 4×H200 for P and 8×H200 for D. TEPD added four single-H200 encoders and four CPU tokenizer replicas. At concurrency 32 both reused 99.36% of prompt tokens, yet image encodes fell from 1,485 to 278 and p90 TTFT from 3.16 to 0.49 s. Request throughput rose 4.2× overall and 3.1× per active GPU.
- **Cost of moving tokenization.** With cache-aware routing disabled and warm GPUs, million-token prompts at 4.5 requests/s took 1.43 s median TTFT with two remote renderers versus 1.01 s locally. A separate renderer test spent 10 ms tokenizing and 73 ms converting IDs to JSON on average. The production cutover’s 51.9% lower p95 TTFT also spans changes in fleet size and traffic mix.

## Research contract

A disaggregated engine must guarantee **request admission → KV ownership → transfer completion → safe release** across cancellation, overload and failure. Optimize with *both* TTFT/TPOT/Goodput and multi-tenant isolation/error-path testing. The engineering counterexample is more instructive than a speedup headline.

**Status:** production-operator engineering posts, public docs, community-upstream fix links; no local replication.
