# JD.com / JD Cloud

JD.com operates a model-service platform **and publishes an inspectable clustered inference serving layer**. The engineering record is stronger than the former service-only description; neither the open code nor JoyMaaS APIs alone establish the configuration of every JD production deployment.

[← Organizations](README.md)

## First-party service evidence

| Source | Executed or externally visible contract | What cannot be concluded |
|---|---|---|
| **[xLLM Service](https://github.com/xLLM-AI/xllm/tree/f08c264d72d2ee6934a559fdc2a1078f90a04ac0/xllm-service)** · [migration notice](https://github.com/xLLM-AI/xllm-service/blob/0ea1b732c2180827d5768f59c600fb4b3a722a38/README.md#L15-L19) | The JD-credited cluster service moved into the engine repository. Pin both sides at one revision when tracing placement and worker selection. | The standalone repository is no longer maintained. The service scheduler is not evidence of JoyMaaS's private routing policy. |
| [JoyMaaS](https://joymaas.jdcloud.com/) · [model registry](https://joymaas.jdcloud.com/models) | Enterprise model-service gateway with a normalized API, authentication, rate limiting, routing, load balancing, fallback and usage/cost controls; serves JD-built models alongside third-party models. | A **published service/API surface**. Request-routing policy, internal P/D topology, kernel code and measured fleet utilization are **not publicly disclosed here**. |
| [JD JoyAI-VL-Interaction / LiveTTS](https://joymaas.jdcloud.com/models) | First-party multimodal interaction and streaming speech endpoints illustrate different execution and latency contracts in the same model gateway. | Endpoint inventory is not evidence of shared model architecture or internally optimized decode kernels. |
| [JD Cloud platform](https://www.jdcloud.com/) | Heterogeneous compute, GPU and enterprise model deployment product family; relevant infrastructure discovery source. | Broad vendor capability claims are not a benchmark or inspectable inference-engine mechanism. |

<a name="research-reading-angle"></a>

**First-party models, distinct surfaces.** The [JoyAI-LLM-Flash model card](https://huggingface.co/jdopensource/JoyAI-LLM-Flash) describes an open 48B/3B-active, 128K MLA MoE. [JoyAI-Code-1.5](https://joycode.jd.com/docs/user-guide/user-guide/models/) is documented as an IDE model option; it is not the same publication.

**Release boundary.** [xLLM v0.13.0](https://github.com/xLLM-AI/xllm/releases/tag/v0.13.0) lists multimodal DeepSeek-V4.1 Flash, MiniMax-M3.1-Flash W8A8 with DSpark on A3, and MiniMax-H3 video jobs. The [subsequent H3-Image integration](https://github.com/xLLM-AI/xllm/pull/3206) uses its own [sampler schedule](https://github.com/xLLM-AI/xllm/blob/04c69b073a55be1086e8a439ec6296c52a385e82/xllm-omni/python/dit/pipelines/minimax_h3_image.py#L101-L114). Its [four-device 910B2 example](https://github.com/xLLM-AI/xllm/blob/04c69b073a55be1086e8a439ec6296c52a385e82/docs/src/content/docs/en/cookbook/diffusion_models/minimax/minimax_h3_image.md#L7-L32) uses TP1/SP4 with graph, Cache-DiT and sparse attention disabled. The video selection rule below does not apply to this image request. Both are xLLM examples, independently of the fixed vLLM platform.

## Why can a full prefix hit earn zero routing credit?

The [CAR policy](https://github.com/xLLM-AI/xllm/blob/f08c264d72d2ee6934a559fdc2a1078f90a04ac0/xllm-service/xllm_service/scheduler/scheduler.cpp#L114-L128) chooses an instance, **not its local DP rank**. [Prefix scoring](https://github.com/xLLM-AI/xllm/blob/f08c264d72d2ee6934a559fdc2a1078f90a04ac0/xllm-service/xllm_service/scheduler/loadbalance_policy/cache_aware_routing.cpp#L33-L108) credits device hits plus weighted host-only hits as a fraction of the prompt. It takes the minimum over synchronized ranks of the current instance incarnation. A complete match on rank 0 with rank 1 unreported earns zero; a 60% device hit on both can therefore beat it at equal queue cost and positive cache weight.

[Prefill and decode score different resources](https://github.com/xLLM-AI/xllm/blob/f08c264d72d2ee6934a559fdc2a1078f90a04ac0/xllm-service/xllm_service/scheduler/loadbalance_policy/cache_aware_routing.cpp#L135-L179). Prefill minimizes a weighted mix of miss fraction and normalized queue length. Decode minimizes GPU cache occupancy plus queue cost: occupied space can be reserved for output rather than reusable input.

**When can a host page be reused?** [Main after #3287](https://github.com/xLLM-AI/xllm/pull/3287) keeps [the reservation in the completion callback](https://github.com/xLLM-AI/xllm/blob/04c69b073a55be1086e8a439ec6296c52a385e82/xllm/core/kv_cache/connector/hierarchy_cache_connector.cpp#L222-L245). It receives both the hit summary and whether the worker has stopped writing. The [read sequence](https://github.com/xLLM-AI/xllm/blob/04c69b073a55be1086e8a439ec6296c52a385e82/docs/src/content/docs/en/features/global_kvcache.md#L101-L113) permits publication of a valid prefix, release of unused pages or quarantine of unconfirmed writes. A client cancellation alone cannot show that a page is safe for another request.

## What makes a sparse video request fall back to dense?

The [MiniMax-H3 Ref2VA recipe](https://github.com/xLLM-AI/xllm/blob/f08c264d72d2ee6934a559fdc2a1078f90a04ac0/docs/src/content/docs/en/cookbook/diffusion_models/minimax/minimax_h3.md#L293-L343) is an **xLLM integration**, not JD model ownership. On 910B2, one documented layout uses four NPUs, TP2 × SP2, BF16 Python eager and resident weights. Enabling RainFusion is necessary but insufficient: [request admission](https://github.com/xLLM-AI/xllm/blob/f08c264d72d2ee6934a559fdc2a1078f90a04ac0/xllm/python/dit/models/transformers/minimax_h3.py#L762-L789) requires 50 steps and a matching packed grid; the [step policy](https://github.com/xLLM-AI/xllm/blob/f08c264d72d2ee6934a559fdc2a1078f90a04ac0/xllm-kernel/python/xllm_kernel/ops/attention/rainfusion/backend.py#L42-L59) only selects zero-based steps 8–35.

**One-row counterexample.** Hold the video grid at 37 × 24 × 42 and vary the rows preceding it (`video_start`) from 23,552 to 23,553. Both [geometries](https://github.com/xLLM-AI/xllm/blob/f08c264d72d2ee6934a559fdc2a1078f90a04ac0/xllm-kernel/python/xllm_kernel/ops/attention/rainfusion/backend.py#L158-L171) pack to 60,928 rows, 476 blocks and Top-R 96. But the [CPU planner](https://github.com/xLLM-AI/xllm/blob/f08c264d72d2ee6934a559fdc2a1078f90a04ac0/xllm-kernel/python/xllm_kernel/ops/attention/rainfusion/plan.py#L249-L326) produces 5,568 vs 5,569 reorder records. The latter exceeds capacity and returns `logical_geometry_exceeds_capacity`. Check `MINIMAX_H3_RF_ADMISSION` before comparing times. This is a planner boundary, not a measured NPU speedup.

**Status:** first-party **[OPEN CODE + SERVICE-CONTRACT]**; JD company attribution is stated by the xLLM Service repository, but submodule ownership and production adoption still require separate evidence. Do not claim private scheduling implementation from marketing text or recruitment descriptions.
