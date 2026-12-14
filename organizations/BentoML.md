# BentoML

[← Organizations](README.md)

Open model-serving and deployment infrastructure with a published runtime/packaging implementation. **Not primarily a new CUDA attention or token scheduler design.**

| Source | Technical relevance | Evidence boundary |
|---|---|---|
| [BentoML](https://github.com/bentoml/BentoML) | Model service APIs, deployment artifacts, scalable execution processes, request handling and orchestration across model types. | Broader AI inference framework; LLM per-token scheduler is usually supplied by integrated engines. |
| [BentoML deployment documentation](https://docs.bentoml.com/) | Packaging, autoscaling, endpoint behavior, model load and observability. | First-party docs, not evidence of a proprietary faster attention kernel. |

## LLM-specific execution interface (first-party code and docs)

The [official vLLM deployment example](https://docs.bentoml.org/en/latest/examples/vllm.html) wraps the **existing vLLM engine** in a BentoML Service; it does *not* replace vLLM's Paged KV manager, speculative decoding kernels or per-token scheduler.

| Layer / source | What is actually implemented or controlled | Measure / do not infer |
|---|---|---|
| [BentoVLLM P/D router](https://github.com/bentoml/BentoVLLM/blob/b9bc6fbc7f7d6f4b2e2f678f19f85562cc7c0a6e/deepseek-v2-lite-pd/components/router.py#L99-L148) | Round-robins the P and D pools, sends P a non-streaming one-token request, drains that response, then forwards the original request to D and returns its output. | This is an example of routing, not KV-aware placement: [vLLM 0.11.0](https://github.com/bentoml/BentoVLLM/blob/b9bc6fbc7f7d6f4b2e2f678f19f85562cc7c0a6e/deepseek-v2-lite-pd/requirements.txt) runs the [P2P-NCCL KV producer](https://github.com/bentoml/BentoVLLM/blob/b9bc6fbc7f7d6f4b2e2f678f19f85562cc7c0a6e/deepseek-v2-lite-pd/components/prefill.py#L11-L59) and [consumer](https://github.com/bentoml/BentoVLLM/blob/b9bc6fbc7f7d6f4b2e2f678f19f85562cc7c0a6e/deepseek-v2-lite-pd/components/decode.py#L11-L58), using TP1, eager mode and disabled prefix caching. P/D transfer does not imply cross-request prefix reuse. |
| [Workers and request concurrency](https://docs.bentoml.org/en/latest/build-with-bentoml/parallelize-requests.html) · [adaptive dispatcher](https://github.com/bentoml/BentoML/blob/adb91c7c8169b00ee04c1f0a804afebe0c845cfd/src/bentoml/_internal/marshal/dispatcher.py#L288-L327) | Service workers are processes; a batchable API can separately fit processing time to recent batch sizes and combine that estimate with the oldest request’s wait before dispatch or cancellation. | These are **whole API requests**, not vLLM’s iteration-level token batches. `max_latency_ms` can lead to a [503 on overload](https://docs.bentoml.org/en/latest/get-started/adaptive-batching.html), not a guarantee of client-visible token latency. |
| [Model packaging and lifecycle](https://docs.bentoml.org/en/latest/examples/vllm.html) | Service image, dependency pins, model handling and deployment resource configuration | Cold-start and model-load latency are separate from steady-state TPOT |
| [BentoCloud deployment scaling](https://docs.bentoml.org/en/bentocloud/examples/vllm.html) | Replica min/max scaling and resource quotas; deployment interface may require the hosted BentoCloud product | Product-level scale-up is **not** proof that a single GPU decodes faster |

**A queue-length counterexample.** In the [steady-state dispatcher](https://github.com/bentoml/BentoML/blob/adb91c7c8169b00ee04c1f0a804afebe0c845cfd/src/bentoml/_internal/marshal/dispatcher.py#L291-L322), with two or more jobs, the oldest job can be cancelled when its wait **plus estimated batch time** reaches the limit. A lone job does not take that branch: if the execution slot is busy, its **actual wait** triggers cancellation. [Batchable API registration](https://github.com/bentoml/BentoML/blob/adb91c7c8169b00ee04c1f0a804afebe0c845cfd/src/_bentoml_impl/server/app.py#L121-L135) supplies the overload fallback. A latency drop among survivors can reflect earlier shedding; track completions and rejections at the same offered load.

**Engineering question:** when TTFT rises, time the API queue, P execution, KV handoff, D admission and first streamed chunk separately. Increasing the worker count can change memory replication as well as queue length; keep the engine, offered load and device budget fixed before attributing a gain.

**Research fit:** service API → model-worker lifecycle, cold start and orchestration overhead; measure independently of the integrated model engine. No local performance replication.
