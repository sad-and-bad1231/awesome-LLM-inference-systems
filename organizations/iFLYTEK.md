# iFLYTEK / Spark

First-party **domestic heterogeneous inference infrastructure and edge/cloud model deployment** signals. This page separates publicly documented model/runtime compatibility from claims about an undisclosed proprietary optimization.

[← Organizations](README.md)

## Verified execution-facing sources

| Source | Relevance | Boundary |
|---|---|---|
| [Spark AI computing platform (AICC)](https://spark-aicc.iflytek.com/aicc-portal/) | Provides online/batch model deployment, managed heterogeneous accelerator resources (Ascend, Cambricon, Hygon, NVIDIA in vendor docs) and a model-inference service layer. | **Product/platform architecture**, not published kernel schedule, benchmark harness or actual equal-budget end-to-end comparisons. |
| [iFLYTEK Open Source](https://github.com/iFLYTEK) · [Astron projects](https://opensource.iflytek.com/) | Public enterprise agent/workflow ecosystem and operating-platform integration. | **Agent application infrastructure** and orchestration should not be called token-level inference-engine optimization. |
| [Spark X2.6 infrastructure disclosure](https://iflytekresearch.iflytek.com/technology/model_lGHb2dUqb7X1a56leC) · [launch](https://iflytekresearch.iflytek.com/news/news_lkSOLo0pVBAXbQOZI5) | The team describes four tiers of KV cache combined with distributed inference and adaptive compute/storage coordination on domestic clusters. It distinguishes on-device, cloud and split execution. | The announcement gives no per-tier media, promotion policy or matched serving denominator for its 4.5× efficiency figure. Do not assign that figure to cache hits alone. |
| [Earlier serving-service projects](https://iflytek.github.io/) | Historical published inference-service framework and MLOps infrastructure overview. | Historic source may be **general AI serving**, not specifically modern vLLM-compatible autoregressive decode. |

<a name="research-reading-angle"></a>

## What does a client actually observe?

In the [MaaS Chat protocol](https://www.xfyun.cn/doc/spark/MaaS-Chat.html), an SSE client that stops at `finish_reason` loses the usage frame. Request `stream_options.include_usage: true`, then read past the finish frame to `[DONE]`. The optional `prompt_tokens_details.cached_tokens` is **part of** `prompt_tokens`. For streams with that field, divide summed cached tokens by summed prompt tokens and report missing coverage separately.

Do not reuse that parser blindly. The [Spark-X2.5 Messages contract](https://www.xfyun.cn/doc/spark/Spark-X2.5.html) can report `cache_read_input_tokens = -1` on a miss. Handle the sentinel before aggregation. Neither protocol identifies which of the disclosed tiers supplied the state or when it became ready for attention.

**Status:** first-party platform/service disclosures; limited publicly inspectable modern inference-engine internals.
