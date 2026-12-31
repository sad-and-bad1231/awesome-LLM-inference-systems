# Groq

用 [Groq Python SDK 的用量结构](https://github.com/groq/groq-python/blob/55066d94acca028c3cb74e050f2711b80ade6298/src/groq/types/completion_usage.py#L17-L52)区分三种记录。`prompt_tokens_details` 缺失时命中量未知，存在时再区分 `cached_tokens` 为零或正数。串行与突发请求分开统计，并保留未完成请求的状态码。只看成功样本的生成速度会漏掉容量拒绝。

[← Organizations](README.md) · [计时与回放](../topics/benchmarking-analysis/industry.md)

## Public hardware and execution concepts

| Source | Inference systems relevance | Evidence boundary |
|---|---|---|
| **[Groq LPU overview](https://groq.com/blog/the-groq-lpu-explained)** (2025) | On-chip SRAM emphasis, deterministic/static compiler-coordinated execution and synchronized multi-chip dataflow for low-latency autoregressive serving. | First-party **architecture explanation**, not an independently reproduced GPU-vs-LPU energy, throughput or cost comparison. |
| **[Groq platform](https://groq.com/platform)** | Hosted and dedicated inference. Groq's [Dec 2 platform update](https://groq.com/blog/letter-from-the-ceo-building-the-new-groq-as-the-fast-ai-cloud) distinguishes the original production LPU fleet from planned 2027 NVIDIA Groq 3 LPX / Vera Rubin expansion. | A current API timing does not identify a rack, much less benchmark a future one. |

## Systems comparison boundary

Groq's explicitly scheduled memory/communication architecture changes the cost model for **memory residency, pipeline partitioning and token latency**. It should be compared with GPUs/TPUs/Cerebras under matched checkpoint, precision, context, concurrency, hardware count, quality constraints and cost. Do not infer its internal scheduler/runtime implementation from the API interface.

**Control generation separately from presentation.** The [Qwen 3.8 27B endpoint](https://console.groq.com/docs/model/qwen/qwen3.8-27b) exposes `reasoning_effort="none"` for instruct mode, while `reasoning_format="hidden"` changes which text the client sees. A final-answer-only stream is not evidence that thinking was disabled. Fix both settings when comparing token counts and time to first visible answer.

**A fast failure is not a fast completion.** [Groq’s Flex tier](https://console.groq.com/docs/flex-processing) can return HTTP **498** (`capacity_exceeded`) when capacity runs out. Absent an explicit `x-should-retry` override, the [Python SDK’s retry predicate](https://github.com/groq/groq-python/blob/55066d94acca028c3cb74e050f2711b80ade6298/src/groq/_base_client.py#L775-L808) retries 429 but not 498. When comparing [service tiers](https://console.groq.com/docs/service-tiers), count rejected attempts and include client backoff in time to successful completion. A successful-request-only latency histogram hides overload.

**Why can a warm burst still hit a rate limit?** [Groq’s accounting rules](https://console.groq.com/docs/prompt-caching) credit cached input tokens **after processing**. Concurrent requests can reach the limit before those credits arrive. Replay an identical prefix serially and then in a burst, logging submitted tokens, returned cache credits and 429s separately from Flex 498s. Match the idle interval because entries expire after two hours without use. This tests a client-visible accounting rule. It cannot locate cached state on the chip.

**What an API caller can measure.** A matching prefix on a supported GPT-OSS model is eligible for reuse. A repeat can still miss. Use `usage.prompt_tokens_details.cached_tokens` to check which repeats hit. The [Chat SDK's usage schema](https://github.com/groq/groq-python/blob/55066d94acca028c3cb74e050f2711b80ade6298/src/groq/types/completion_usage.py#L17-L52) separates optional queue, prompt and completion times. Its `total_time` combines prompt and completion, not client-observed wall time. Record the first nonempty streamed chunk at the client as well. Neither the cache counter nor completion tokens/s reveals the LPU placement policy.
