# iFLYTEK / Spark

**测首字前先排除零输出。** [星火 Chat 文档](https://www.xfyun.cn/doc/spark/MaaS-Chat.html)中 `max_tokens=0` 对应零输出上限。若同时设置 `max_completion_tokens`，以后者为准。按请求 ID 关联用量帧，再分别记录首个思考片段和正文片段。缺正文的请求单列，不能把连接建立时间填成首字时间。该接口可用于校验采集器，不能识别集群中的缓存层次。

[← Organizations](README.md) · [流式计时](china-engineering.md#相似指标计时范围不同) · [专题对照](../topics/benchmarking-analysis/industry.md)

## Verified execution-facing sources

| Source | Relevance | Boundary |
|---|---|---|
| [Spark AI computing platform (AICC)](https://spark-aicc.iflytek.com/aicc-portal/) | Provides online/batch model deployment, managed heterogeneous accelerator resources (Ascend, Cambricon, Hygon, NVIDIA in vendor docs) and a model-inference service layer. | **Product/platform architecture**, not published kernel schedule, benchmark harness or actual equal-budget end-to-end comparisons. |
| [iFLYTEK Open Source](https://github.com/iFLYTEK) · [Astron projects](https://opensource.iflytek.com/) | Public enterprise agent/workflow ecosystem and operating-platform integration. | **Agent application infrastructure** and orchestration should not be called token-level inference-engine optimization. |
| [Spark X2.6 infrastructure disclosure](https://iflytekresearch.iflytek.com/technology/model_lGHb2dUqb7X1a56leC) · [launch](https://iflytekresearch.iflytek.com/news/news_lkSOLo0pVBAXbQOZI5) | The team describes four tiers of KV cache combined with distributed inference and adaptive compute/storage coordination on domestic clusters. It distinguishes on-device, cloud and split execution. | The announcement gives no per-tier media, promotion policy or matched serving denominator for its 4.5× efficiency figure. Do not assign that figure to cache hits alone. |
| [Earlier serving-service projects](https://iflytek.github.io/) | Historical published inference-service framework and MLOps infrastructure overview. | Historic source may be **general AI serving**, not specifically modern vLLM-compatible autoregressive decode. |

**Which Spark endpoint?** The [MaaS catalog](https://maas.xfyun.cn/document/guide/2%E3%80%81%E6%A8%A1%E5%9E%8B%E4%BB%8B%E7%BB%8D/2.1.1%20Spark-X2.6.html) lists three text endpoints. `spark-x2.6` is a 293B/30B-active MoE with 1M context. `spark-x2.6-4b` also lists 1M but offers high, low and no reasoning effort. `spark-x2.6-preview` lists 256K. The catalog does not establish that the 4B variant uses the disclosed cluster cache.

**Keep speech and text separate.** In its 2025 annual report, iFLYTEK reports an 84% inference cost reduction for speech. [Page 11](https://static.cninfo.com.cn/finalpage/2026-04-29/1225233581.PDF#page=11) calls the architecture autoregressive and [page 31](https://static.cninfo.com.cn/finalpage/2026-04-29/1225233581.PDF#page=31) calls it non-autoregressive. The [2026 interim report, p. 10](https://static.cninfo.com.cn/finalpage/2026-08-21/1225485550.PDF#page=10) dates the X2-Flash API to April. Neither filing ties that speech result to X2.6 text serving.

<a name="research-reading-angle"></a>

## What does a client actually observe?

In the [MaaS Chat protocol](https://www.xfyun.cn/doc/spark/MaaS-Chat.html), an SSE client that stops at `finish_reason` loses the usage frame. Request `stream_options.include_usage: true`, then read past the finish frame to `[DONE]`. The optional `prompt_tokens_details.cached_tokens` is **part of** `prompt_tokens`. For streams with that field, divide summed cached tokens by summed prompt tokens and report missing coverage separately.

**Count generated work once.** The [Spark Chat protocol](https://maas.xfyun.cn/document/guide/3%E3%80%81API%20%E6%8E%A5%E5%8F%A3/3.1%20%E6%98%9F%E7%81%AB%E6%A8%A1%E5%9E%8B%20API/3.1.1%20Chat.html) includes reasoning and visible output in `max_completion_tokens`. The [OpenAI-compatible usage fields](https://www.xfyun.cn/doc/spark/MaaS-Chat.html) already include reasoning in `completion_tokens`. Adding `reasoning_tokens` again overstates throughput. In a streaming run, time first reasoning and first visible content separately. For parallel tools, reconstruct argument fragments by `delta.tool_calls[].index` before timing each handoff.

Do not reuse that parser blindly. The [Spark-X2.5 Messages contract](https://www.xfyun.cn/doc/spark/Spark-X2.5.html) can report `cache_read_input_tokens = -1` on a miss. Handle the sentinel before aggregation. Neither protocol identifies which of the disclosed tiers supplied the state or when it became ready for attention.

**Status:** first-party platform/service disclosures; limited publicly inspectable modern inference-engine internals.
