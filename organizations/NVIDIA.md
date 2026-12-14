# NVIDIA

NVIDIA's **first-party inference software stack**, from serving engines and cluster orchestration to GPU communication and kernels. This page intentionally excludes multi-institution academic collaborations; those belong in the paper collections, not the company index.

[← Organizations](../README.md#organizations)

<a name="official-nvidia-model-family-crosswalk-2026-10-24"></a>

## NVIDIA model families and runtime choices

**First-party model registry:** [NVIDIA-hosted model cards](https://build.nvidia.com/nvidia) and [official Nemotron family overview](https://www.nvidia.com/en-us/ai-data-science/foundation-models/nemotron/). This is different from the **TensorRT-LLM / Dynamo / NIXL** software stack.

| Published model family | Named variants and inference relevance | Source |
|---|---|---|
| Nemotron 3 | **Nano (30B-A3B / 4B), Nano Omni, Super (120B-A12B), Ultra (550B-A55B)**; hybrid Mamba/Transformer MoE and low-latency Agent workloads | [Official Nemotron family](https://www.nvidia.com/en-us/ai-data-science/foundation-models/nemotron/) |
| Nemotron 3.5 | **Lightning 30B-A3B**, **Bolt E4B**, **Super VL 120B-A12B**. The [NVFP4 release](https://huggingface.co/nvidia/NVIDIA-Nemotron-3.5-Super-VL-120B-A12B-NVFP4/blob/ae1368329b1fc76b71534c5d04b87b35d9cc6e15/README.md) lists native MTP but its GB10 quick start actually selects a separate LiLiCorr draft via DFlash, seven proposals and one sequence | [Official model catalog](https://build.nvidia.com/nvidia) |
| Nemotron retrieval / document | Nemotron 3/3.5 Embed, Rerank, OCR, Parse; distinct encoder/retrieval/document workloads from text decoding | [Official model catalog](https://build.nvidia.com/nvidia) |
| Other NVIDIA models | Speech/safety/content-specific Nemotron and non-LLM physical/vision foundation models live in the **provider catalog**; catalog size does not count distinct LLM architectures | [Official model catalog](https://build.nvidia.com/nvidia) |

**Model ownership is separate from runtime support.** NIM can host DeepSeek or Qwen checkpoints without making them NVIDIA model families.

### SoloSpec: how can one set of weights implement two passes?

NVIDIA publishes matched adapters for [Nemotron 3.5 Lightning](https://huggingface.co/nvidia/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-SoloSpec/blob/11f07f1b0baa89981bafb370c7811c50bd6c29ad/README.md), [Qwen3.8-27B](https://huggingface.co/nvidia/Qwen3.8-27B-SoloSpec/blob/5c95e259eb0d6cb3b897e8d171566656616a7304/README.md) and [DiffusionGemma](https://huggingface.co/nvidia/diffusiongemma-26B-A4B-it-NVFP4-SoloSpec/blob/4adb7f811350d5d02045cec93831a0ccb65b3704/README.md). Drafting enables LoRA and predicts masked tokens in parallel. Verification disables it and accepts a causal prefix. Even the DiffusionGemma adapter here targets its **autoregressive text decoder**. Sharing weights avoids a second base model, not the draft pass.

For Lightning, the [single-request GB200 recipe](https://github.com/NVlabs/SoloSpec/blob/0c91261fa8c22c8a2a0e5e7adeee04ddece82ee1/serving/vllm/nemotron-lightning/README.md#trace-a-learned-tree-for-one-request) uses an NVFP4 target, FP8 KV and a [specific vLLM wheel plus source overlays](https://github.com/NVlabs/SoloSpec/blob/0c91261fa8c22c8a2a0e5e7adeee04ddece82ee1/serving/vllm/nemotron-lightning/runtime.py#L18-L25). To check that **LiteTree actually branched**, the [worker trace](https://github.com/NVlabs/SoloSpec/blob/0c91261fa8c22c8a2a0e5e7adeee04ddece82ee1/serving/vllm/nemotron-lightning/trace_tree.py#L103-L169) matches the scorer's parent array against the active verifier rows and checks the learned acceptance callback. A valid chain `[-1,0,1]` can pass `--require-all-learned`; `--require-branch` additionally needs siblings, as in `[-1,0,0]`. Exclude placeholder prefill drafts and time without the synchronizing tracer.

## Inference and serving

| Project | Role | Official source |
|---|---|---|
| **TensorRT-LLM** | LLM inference engine: quantization, batching, attention kernels and distributed execution. | [GitHub](https://github.com/NVIDIA/TensorRT-LLM) |
| **Dynamo** | Routes using overlap and assigned work. In [v1.7.1's router](https://docs.nvidia.com/dynamo/v1.7.1/knowledge-base/modular-components/router/router-design), a prefix a peer *might* supply can improve the routing score but remains in the booked prefill load: a fetch hint can miss. Compare the hint with the worker's completed transfer before counting saved prefill. | [GitHub](https://github.com/ai-dynamo/dynamo) |
| **Triton Inference Server** | General model-serving server and backend/scheduling integration; broader than LLMs. | [GitHub](https://github.com/triton-inference-server/server) |
| **NVIDIA Model Optimizer** | Quantization and model compression workflows supporting efficient deployment. | [GitHub](https://github.com/NVIDIA/Model-Optimizer) |

**Which queue did a priority change affect?** [Dynamo #20521](https://github.com/ai-dynamo/dynamo/pull/20521), merged Dec 14 after v1.7.1, separates [router order from engine priority](https://github.com/ai-dynamo/dynamo/blob/f8811ac92ebd96b4d209fe4323962221ddec1f25/docs/fern/pages/developer-guide/knowledge-base/modular-components/router/custom-admission-control.md#L296-L302). A gate can nominate a waiting request, but the router [checks the keyed lane head, request ID and worker capacity](https://github.com/ai-dynamo/dynamo/blob/f8811ac92ebd96b4d209fe4323962221ddec1f25/lib/router/scheduler/src/queue/dispatch.rs#L69-L105). On dispatch, a [gate-supplied priority overrides the ingress value](https://github.com/ai-dynamo/dynamo/blob/f8811ac92ebd96b4d209fe4323962221ddec1f25/lib/router/scheduler/src/queue/dispatch.rs#L353-L379); absence preserves it. An engine that ignores priority need not reorder anything. Compare arrival → dispatch and dispatch → first model step separately.

## Communication and kernels

| Project | Role | Official source |
|---|---|---|
| **NIXL** | Asynchronous transfer interface for disaggregated inference and KV movement across heterogeneous memory/storage. | [GitHub](https://github.com/ai-dynamo/nixl) |
| **CUTLASS / CuTe** | GPU GEMM, tiling and data-movement programming primitives. | [GitHub](https://github.com/NVIDIA/cutlass) |
| **Transformer Engine** | Low-precision Transformer execution primitives. | [GitHub](https://github.com/NVIDIA/TransformerEngine) |
| **NCCL / NVSHMEM** | Multi-GPU collective communication and GPU-initiated communication substrates. | [NCCL](https://github.com/NVIDIA/nccl) · [NVSHMEM](https://github.com/NVIDIA/nvshmem) |

## TensorRT-LLM 1.4 release candidate: which path actually runs?

In [v1.4.0rc6](https://github.com/NVIDIA/TensorRT-LLM/releases/tag/v1.4.0rc6), V2 is the default KV manager; under `auto`, disaggregated serving retains a model's V2 preference only with Python/NIXL. [The selection rules](https://github.com/NVIDIA/TensorRT-LLM/blob/1921d69f852a4cae110b7414739a24e1d5f8d818/docs/source/features/kvcache.md#selecting-the-kv-cache-manager) also identify model-specific overrides. Sleep no longer forces V1: [V2 can release its KV pools](https://github.com/NVIDIA/TensorRT-LLM/blob/1921d69f852a4cae110b7414739a24e1d5f8d818/docs/source/features/sleep-wakeup.md#L199-L210), but a KV-moving connector or transceiver blocks KV release. That restriction is on **sleep**, not ordinary V2 serving.

For BF16 [TRTLLM-Gen MoE](https://github.com/NVIDIA/TensorRT-LLM/blob/1921d69f852a4cae110b7414739a24e1d5f8d818/docs/source/release-notes.md#L84-L89), both hidden size and the **per-rank** intermediate shard must be multiples of 128 for the native path; other shapes fall back to CUTLASS. Changing TP can thus change the kernel even when model, dtype and backend setting stay the same.

**After rc6: reusing the manager does not mean reusing its tokens.** On December 11, [main PR #23372](https://github.com/NVIDIA/TensorRT-LLM/pull/23372) let an eligible single-pool V2 manager grow its existing GPU (and, if present, host) allocation after startup profiling. [The gate and resize contract](https://github.com/NVIDIA/TensorRT-LLM/blob/5c51d1e4053317e20a89c39c45c9f3b3e7f1d4e9/tensorrt_llm/_torch/pyexecutor/kv_cache/kv_cache_manager_v2.py#L5569-L5634) exclude cold-page codecs, mixed-precision KV and KV connectors, among other configurations; they keep the rebuild path. The [resize clears profiling blocks](https://github.com/NVIDIA/TensorRT-LLM/blob/5c51d1e4053317e20a89c39c45c9f3b3e7f1d4e9/tensorrt_llm/_torch/pyexecutor/kv_cache/kv_cache_manager_v2.py#L5661-L5679) but preserves pool virtual addresses. This avoids a second initialization, not a production prompt prefill or a decode step.

## November 5, 2026: co-designed agent KV memory hierarchy

NVIDIA's [first-party technical source](https://developer.nvidia.com/blog/five-ways-nvidia-co-design-maximizes-the-value-of-every-byte-in-the-ai-factory/) is a **vendor performance/architecture report**, not a new peer-reviewed systems paper or independent reproduction. Five distinct levers must not be counted as five separate benchmark results:

| Stack mechanism | What is exposed | Evidence and deployment boundary |
|---|---|---|
| **NVFP4 weight and KV** | Reduce low-bit model and KV memory footprints to allocate more HBM to concurrent sessions | NVFP4 KV is **approximate** and some DeepSeek-V4-Pro quality scores change; NVIDIA's peak ratios depend on model and comparison precision, not universal BF16-equivalent execution |
| **Wide-EP + TensorRT-LLM** | Spread MoE Expert weight storage and execution across devices for greater cache headroom and arithmetic intensity | Cost/throughput depends on expert distribution and collective topology; not a new NVIDIA ownership claim for the model |
| **Dynamo + NIXL KV tiering** | KV-aware routing, P/D transfer and multi-level KV cache runner | Distinguish global KV placement and transport from attention-kernel timing or a production cluster Goodput guarantee |
| **Vera CPU / NVLink-C2C idle-agent KV** | Fast CPU-side Tool execution shortens idle intervals; move session KV out of HBM into large coherent CPU memory while tools are running | This is a **Vera/Rubin-specific hardware/runtime co-design**; not demonstrated as an Ascend NPU result |
| **CMX G3.5 context storage** | BlueField-4 STX + Spectrum-X + DOCA Memos + Dynamo/NIXL pool NVMe KV across nodes | NVIDIA reports **up to 5×** token output/power-efficiency gains **against traditional storage on selected workloads**. Pod-level design/announcement is not proof that generic NVMe or all engines deliver 5× |

**Systems interpretation:** the new frontier is **session state lifecycle and data placement spanning tools, GPU, host and pod storage**, not “larger HBM automatically means faster decoding.” Inspect published code/release versions of Dynamo/NIXL/DOCA Memos separately before claiming a reproducible implementation.

**Boundary.** First-party software and documentation only. Research coauthored with Stanford, UW, CMU and other labs is not automatically classified as NVIDIA work. Software feature and hardware support claims depend on the linked repository version.

**November 16, 2026 source update:** [MLPerf Endpoints v1.0 agentic inference technical discussion](https://developer.nvidia.com/blog/nvidia-vera-rubin-nvl72-leads-agentic-inference-performance-on-mlperf-endpoints-v1-0/) involves Dynamo state-aware routing, agent trace/context reuse, and model-specific GPU kernels. Preserve GPU count, per-user interactivity and throughput-per-watt definitions; vendor-reported results are not locally reproduced or comparable to 910B2. [Source receipt](../reviews/NOVEMBER_2026_HIGH_RECALL_RESWEEP_20261121.md).
