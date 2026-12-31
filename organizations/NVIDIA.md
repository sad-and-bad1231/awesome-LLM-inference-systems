# NVIDIA

[← Organizations](README.md) · [路由权重实验](global-engineering.md#改了权重为什么选路不变) · [专题对照](../topics/distributed-serving/industry.md)

## 从路由放行到读回校验

**一次请求要等哪一步？** 按下表分别查路由器、传输库和执行引擎。三个公开例子可独立核验，组合部署还要确认进程与版本。

| 工程入口 | 检查点 | 可做的对照 |
|---|---|---|
| [Dynamo 1.8.0](https://github.com/ai-dynamo/dynamo/releases/tag/v1.8.0) · [队首判定](https://github.com/ai-dynamo/dynamo/blob/v1.8.0/lib/router/scheduler/src/queue/dispatch.rs#L21-L45) | `Hold` 只记录尚未到期的最早复查时间。`Go` 可指定目标，开启容量排队时[还要过容量检查](https://github.com/ai-dynamo/dynamo/blob/v1.8.0/lib/router/scheduler/src/queue/dispatch.rs#L67-L100)。 | 记录进入队列、门控放行和实际派发三个时间。改变引擎优先级不会移除路由器的等待。 |
| [NIXL 1.6.0](https://github.com/ai-dynamo/nixl/releases/tag/v1.6.0) · [双端示例](https://github.com/ai-dynamo/nixl/blob/v1.6.0/examples/python/basic_two_peers.py#L48-L86) | 目标端发送描述符。发起端[提交 READ、轮询状态、验证内容](https://github.com/ai-dynamo/nixl/blob/v1.6.0/examples/python/basic_two_peers.py#L114-L143)。提交和轮询出错时调用 `exit(1)`，内容不符时却调用 `exit()`。 | 自动检查要断言内容。示例用全 1 张量，调换两行也能通过。改用逐行序号可检出错位。 |
| [TensorRT-LLM 1.4.0rc8](#tensorrt-llm-14-release-candidate-which-path-actually-runs) · 候选版 | 先查[能否原地扩容](https://github.com/NVIDIA/TensorRT-LLM/blob/v1.4.0rc8/tensorrt_llm/_torch/pyexecutor/kv_cache/kv_cache_manager_v2.py#L5844-L5922)，再查[连接器是否允许释放 KV](https://github.com/NVIDIA/TensorRT-LLM/blob/v1.4.0rc8/docs/source/features/sleep-wakeup.md#L194-L207)。 | 记录池地址和有效块数。原地扩容成功后仍会清空启动分析阶段写入的块。 |

[Rubin 实测配置](#which-rubin-results-apply-to-a-running-service)使用另一版 Dynamo 与 vLLM 分支。不能把三项示例的行为归给那组提交。

<a name="official-nvidia-model-family-crosswalk-2026-10-24"></a>

## NVIDIA model families and runtime choices

**First-party model registry:** [NVIDIA-hosted model cards](https://build.nvidia.com/nvidia) and [official Nemotron family overview](https://www.nvidia.com/en-us/ai-data-science/foundation-models/nemotron/). This is different from the **TensorRT-LLM / Dynamo / NIXL** software stack.

| Published model family | Named variants and inference relevance | Source |
|---|---|---|
| Nemotron 3 | **Nano (30B-A3B / 4B), Nano Omni, Super (120B-A12B), Ultra (550B-A55B)**; hybrid Mamba/Transformer MoE and low-latency Agent workloads | [Official Nemotron family](https://www.nvidia.com/en-us/ai-data-science/foundation-models/nemotron/) |
| Nemotron 3.5 | **Lightning 30B-A3B**, **Bolt E4B**, [**Bolt 74B-A9B**](https://research.nvidia.com/labs/nemotron/Nemotron-3.5-Bolt-24GB/) with IQ2_XXS experts, **Super VL 120B-A12B**. The [NVFP4 release](https://huggingface.co/nvidia/NVIDIA-Nemotron-3.5-Super-VL-120B-A12B-NVFP4/blob/ae1368329b1fc76b71534c5d04b87b35d9cc6e15/README.md) lists native MTP but its GB10 quick start actually selects a separate LiLiCorr draft via DFlash, seven proposals and one sequence | [Official model catalog](https://build.nvidia.com/nvidia) |
| Nemotron 3.5 Decision 8B | Scores supplied answers in one bidirectional pass per read. The default pairs each question with its own copy of the state. Throughput mode shares the state but prevents it from attending to the questions, so predictions can change. | [December 15 checkpoint](https://huggingface.co/nvidia/NVIDIA-Nemotron-3.5-Decision-8B-NVFP4/blob/ef1a265d1bb1cf78685ef48cf249a9e3e0b28535/README.md#L272-L287) · [vLLM can split a shared request into several reads](https://huggingface.co/nvidia/NVIDIA-Nemotron-3.5-Decision-8B-NVFP4/blob/ef1a265d1bb1cf78685ef48cf249a9e3e0b28535/README.md#L435-L452). Report reads per decision and accuracy together. |
| Nemotron retrieval / document | Nemotron 3/3.5 Embed, Rerank, OCR, Parse; distinct encoder/retrieval/document workloads from text decoding | [Official model catalog](https://build.nvidia.com/nvidia) |
| Other NVIDIA models | Speech/safety/content-specific Nemotron and non-LLM physical/vision foundation models live in the **provider catalog**; catalog size does not count distinct LLM architectures | [Official model catalog](https://build.nvidia.com/nvidia) |

NVIDIA [scheduled Nemotron 4 Super for early 2027](https://nvidianews.nvidia.com/news/nvidia-open-models-advance-frontier-for-enterprises-and-industries). Keep that roadmap separate from the released checkpoints above. NIM also hosts other developers' models such as DeepSeek and Qwen.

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

**Which queue did a priority change affect?** The December 14 development snapshot in [Dynamo #20521](https://github.com/ai-dynamo/dynamo/pull/20521) (merged into `main`) separates [router order from engine priority](https://github.com/ai-dynamo/dynamo/blob/f8811ac92ebd96b4d209fe4323962221ddec1f25/docs/fern/pages/developer-guide/knowledge-base/modular-components/router/custom-admission-control.md#L296-L302). A gate can nominate a waiting request, but the router [checks the keyed lane head, request ID and worker capacity](https://github.com/ai-dynamo/dynamo/blob/f8811ac92ebd96b4d209fe4323962221ddec1f25/lib/router/scheduler/src/queue/dispatch.rs#L69-L105). On dispatch, a [gate-supplied priority overrides the ingress value](https://github.com/ai-dynamo/dynamo/blob/f8811ac92ebd96b4d209fe4323962221ddec1f25/lib/router/scheduler/src/queue/dispatch.rs#L353-L379); absence preserves it.

In [Dynamo 1.8.0](https://github.com/ai-dynamo/dynamo/blob/v1.8.0/docs/fern/pages/developer-guide/knowledge-base/modular-components/router/custom-admission-control.md#L292-L305), the classifier sets `set_backend_priority` without reordering the router queue. The dispatch gate now answers `Hold` or `Go`. [A worker freeing capacity](https://github.com/ai-dynamo/dynamo/blob/v1.8.0/docs/fern/pages/developer-guide/knowledge-base/modular-components/router/custom-admission-control.md#L361-L363) alone does not wake a held request. Trace notifications and hold deadlines, then compare arrival → dispatch and dispatch → first model step separately.

## Communication and kernels

| Project | Role | Official source |
|---|---|---|
| **NIXL** | Asynchronous transfer interface for disaggregated inference and KV movement across heterogeneous memory/storage. | [GitHub](https://github.com/ai-dynamo/nixl) |
| **CUTLASS / CuTe** | GPU GEMM, tiling and data-movement programming primitives. | [GitHub](https://github.com/NVIDIA/cutlass) |
| **Transformer Engine** | Low-precision Transformer execution primitives. | [GitHub](https://github.com/NVIDIA/TransformerEngine) |
| **NCCL / NVSHMEM** | Multi-GPU collective communication and GPU-initiated communication substrates. | [NCCL](https://github.com/NVIDIA/nccl) · [NVSHMEM](https://github.com/NVIDIA/nvshmem) |

## TensorRT-LLM 1.4 release candidate: which path actually runs?

From [v1.4.0rc6](https://github.com/NVIDIA/TensorRT-LLM/releases/tag/v1.4.0rc6) through [rc8](https://github.com/NVIDIA/TensorRT-LLM/blob/v1.4.0rc8/docs/source/features/kvcache.md#L80-L101), V2 is the default KV manager. Under `auto`, disaggregated serving keeps a model's V2 preference only with Python/NIXL. [V2 sleep](https://github.com/NVIDIA/TensorRT-LLM/blob/v1.4.0rc8/docs/source/features/sleep-wakeup.md#L194-L207) distinguishes capacity-only connectors from KV-moving ones. A transceiver, KV-moving connector or attached lender prevents KV release. Excluding `KV_CACHE` lets a worker release other supported resources.

For BF16 [TRTLLM-Gen MoE](https://github.com/NVIDIA/TensorRT-LLM/blob/1921d69f852a4cae110b7414739a24e1d5f8d818/docs/source/release-notes.md#L84-L89), both hidden size and the **per-rank** intermediate shard must be multiples of 128 for the native path; other shapes fall back to CUTLASS. Changing TP can thus change the kernel even when model, dtype and backend setting stay the same.

**What survives startup profiling?** [PR #23372](https://github.com/NVIDIA/TensorRT-LLM/pull/23372) introduced in-place expansion. In [rc8](https://github.com/NVIDIA/TensorRT-LLM/blob/v1.4.0rc8/tensorrt_llm/_torch/pyexecutor/kv_cache/kv_cache_manager_v2.py#L5844-L5922), an eligible single-pool V2 manager can resize existing GPU and host allocations. Cold-page codecs, mixed-precision KV and KV connectors still force a rebuild. Even after this check, a [change in GPU allocation granularity](https://github.com/NVIDIA/TensorRT-LLM/blob/v1.4.0rc8/tensorrt_llm/_torch/pyexecutor/kv_cache/kv_cache_manager_v2.py#L5930-L5946) sends all ranks back to construction. A successful resize preserves pool addresses and clears profiling blocks. Measure startup separately from prefix reuse.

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

## Which Rubin results apply to a running service?

NVIDIA's [Q3 FY2027 filing](https://www.sec.gov/Archives/edgar/data/1045810/000104581026000101/nvda-20261025.htm) confirms production shipments. [EC2 general availability](https://aws.amazon.com/about-aws/whats-new/2026/12/amazon-ec2-p7-verarubin-rubin-available/) covers both P7-VeraRubin UltraServers with 72 GPUs in one NVLink domain and eight-GPU P7-Rubin instances. Neither disclosure identifies a customer's serving stack.

In the [November MLPerf Endpoints report, Table 1 and note 2](https://developer.nvidia.com/blog/nvidia-vera-rubin-nvl72-leads-agentic-inference-performance-on-mlperf-endpoints-v1-0/), the DeepSeek-V4.1-Flash comparison at **1,024 concurrent queries** gives 307.36 versus 56.65 tokens/s per user on **20 Rubin versus 4 GB300 GPUs**. NVIDIA labels the Rubin results provisional and GB300 results verified. The throughput/kW comparison selected different runs, using 24 versus 4 GPUs and a floor of 280 tokens/s per user. Neither comparison isolates a kernel. [Source receipt](../reviews/NOVEMBER_2026_HIGH_RECALL_RESWEEP_20261121.md).

NVIDIA's **December 13** MLPerf Endpoints v1.0 submissions match the GPU count. Both run DeepSeek-V4.1-Flash on six nodes with four GPUs each, using the vLLM fork `zihaok/vllm@0e8eeb6` and Dynamo `1.6.0.dev20261016`. Both results were **provisional** at review. Run 7 holds concurrency at 1,024.

| Standardized division | Model precision | System tokens/s | Tokens/s per user | p90 TTFT | Provisioned power |
|---|---|---:|---:|---:|---:|
| [Vera Rubin](https://results.mlcommons.org/endpoints/report?run=52d4d8a7-2b35-43eb-8104-03ae8f779144&source=phase2&submission=25102f74-eae2-44dd-9aa5-c6ab05ec024b) | NVFP4 | 226,205.8 | 220.9 | 361.3 ms | 75.67 kW |
| [GB300](https://results.mlcommons.org/endpoints/report?run=a32c3d1a-b53b-441f-a4a4-98b70ea8b120&source=phase2&submission=7277fbbc-6d13-4d96-a43e-5802d8a006f2) | MXFP4 | 152,102.0 | 148.5 | 1,058.7 ms | 45 kW |

Precision and provisioned power differ. Both submissions used an earlier Dynamo build. Check the following components independently.

- **Kernel selection.** [TensorRT-LLM 1.4.0rc8](https://github.com/NVIDIA/TensorRT-LLM/blob/v1.4.0rc8/docs/source/release-notes.md#L11-L17) defaults to dense PrimTS MLA for eligible generation-only batches on Rubin (SM107). The [performance gate](https://github.com/NVIDIA/TensorRT-LLM/blob/v1.4.0rc8/tensorrt_llm/_torch/attention/backends/fmha/prims_ts.py#L483-L500) requires explicit `TLLM_FMHA_LIBS=+prims_ts` on SM100/103. Record cold compilation separately. DeepSeek-V4 **sparse** MLA has its own selection rules.
- **Serving process.** [Dynamo 1.8.0's vLLM sidecar](https://github.com/ai-dynamo/dynamo/blob/v1.8.0/lib/sidecar/vllm/src/lib.rs#L4-L9) connects to the separate engine over native gRPC. In [NVIDIA's AgentX comparison](https://developer.nvidia.com/blog/run-any-inference-engine-in-its-own-container-with-a-more-modular-dynamo/), Fig. 4 scales CPU cores against a mock engine. Fig. 5 compares the sidecar with the in-process worker on GB200 NVL72 and DeepSeek-V4.1 Flash. Check CPU saturation before attributing a throughput change to GPU execution.
- **KV transport.** [NIXL 1.6.0](https://github.com/ai-dynamo/nixl/blob/v1.6.0/src/plugins/ucx/ucx_backend.cpp#L42-L54) disables UCX scatter-gather list offload by default and [gates it on writes](https://github.com/ai-dynamo/nixl/blob/v1.6.0/src/plugins/ucx/ucx_backend.cpp#L539-L545). [December 29 main](https://github.com/ai-dynamo/nixl/blob/37690e709168a7372dff0b1db027a9ea0a4c9b03/src/plugins/ucx/ucx_backend.cpp#L51-L74) defaults it on with SGL build support, UCX runtime ≥1.24 and no failover error mode. [Dispatch now passes the operation through](https://github.com/ai-dynamo/nixl/blob/37690e709168a7372dff0b1db027a9ea0a4c9b03/src/plugins/ucx/ucx_backend.cpp#L683-L692). Trace reads and writes separately.

**Portability check.** With prefill context parallelism 1, [vLLM 0.36.0 NIXL pull](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/config/vllm.py#L1875-L1893) requires decode context parallelism 1 or TP. [Core main](https://github.com/vllm-project/vllm/blob/37b2451dfbb028753125338cc8659343f488a291/vllm/config/vllm.py#L1922-L1933) drops that equality check for MLA. [Ascend 0.35.0rc1 pairs with core 0.35.0](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc1/docs/source/community/versioning_policy.md#L24-L28). Its [Hy4-Flash P/D example](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc1/docs/source/tutorials/models/HY4-Flash.md#L5-L13) is a reference design. [Ascend main](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/docs/source/tutorials/models/HY4-Flash.md#L5-L13) still reports validation only on 950DT. Recheck the connector and layout on [910B2 (A2)](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/device/hardware.py#L25-L31) with the [fixed core 0.32.0 and Ascend 0.32.0rc1 pair](../topics/README.md#固定实验平台).
