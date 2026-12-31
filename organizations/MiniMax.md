# MiniMax

[← Organizations](README.md) · [← Home](../README.md) · [2026-11-13 primary-source audit](../reviews/MINIMAX_BYTEDANCE_PRIMARY_SOURCE_AUDIT_20261113.md) · [主机端布局检查](china-engineering.md#只用-cpu-做检查) · [专题对照](../topics/kv-cache-memory/industry.md)

## 从一个磁盘块追到使用它的算子

[M4 报告](#minimax-m4--modelsystemhardware-co-design-2026-12-04)说明为何需要稀疏读。[MFlashKV](https://github.com/MiniMax-AI/MFlashKV/blob/2f06a7af613936d6bca4c1caaaa4749320497598/README.md#L14-L23)公开可单独使用的块 I/O。沿提交 `2f06a7a` 中的昇腾 950 AIV 样例检查下列顺序，调用方仍要管理缓存映射与注意力依赖。

1. [读入口](https://github.com/MiniMax-AI/MFlashKV/blob/2f06a7af613936d6bca4c1caaaa4749320497598/examples/ascend/read.cc#L1-L6)设定操作类型。[传输函数](https://github.com/MiniMax-AI/MFlashKV/blob/2f06a7af613936d6bca4c1caaaa4749320497598/examples/ascend/block_io.hpp#L62-L78)在同一条 ACL 流上提交、收尾并同步，取回状态，成功才写出数据。提交成功只能说明工作已排入。
2. [异常路径](https://github.com/MiniMax-AI/MFlashKV/blob/2f06a7af613936d6bca4c1caaaa4749320497598/examples/ascend/block_io.hpp#L114-L130)中，未完成的传输仍可能引用页面。示例用 `aclshmem_global_exit(1)` 终止两个 rank，避开正常路径的同步释放。接入服务时要为仍可能被写入的页面设计隔离与回收流程。
3. [CUDA 槽位与端点版本](#when-is-a-selected-m4-page-safe-to-consume)和 [MSA v1 内核](#which-megakernel-is-public)分别核对。公开示例无法复原报告中的 M4 Fast MegaEngine。

## 1. The technology map

[M4 服务设计](#inference-execution-and-serving) · [MFlashKV](#when-is-a-selected-m4-page-safe-to-consume) · [H3 与社区部署](#4-public-inference-infrastructure-and-deployment-boundary) · [模型目录](#2-major-model-families--complete-the-map-not-every-api-revision)

## 2. Major model families — complete the map, not every API revision

| Family | Public lineage and main contribution | Official entry |
|---|---|---|
| **M-series (text and multimodal understanding)** | **MiniMax-01 → M1 → M2/M2.1/M2.5/M2.7 → M3/M3.1-Flash → M4**. MiniMax-01 established the Lightning Attention lineage; **M1** publicly documented hybrid attention, long-reasoning test-time scaling and CISPO RL; M3/M3.1 move toward indexed MSA and DSpark/QAT; M4 scales to 2.74T total / 66B active with MSA2 and storage-aware serving. | [Research chronology](https://www.minimax.io/blog) · [M1 source](https://github.com/MiniMax-AI/MiniMax-M1) · [M3](https://github.com/MiniMax-AI/MiniMax-M3) · [M4 report](https://github.com/MiniMax-AI/MiniMax-M4/blob/d9eb072eccf724f68ad96c53d0a57cd887d4843c/docs/MiniMax_M4_Technical_Report.pdf) · [M3.1 model card](https://huggingface.co/MiniMaxAI/MiniMax-M3.1-Flash) |
| **H-series / Hailuo (video, native audio-video)** | Hailuo 01/02/2.3 are the earlier video-product lineage; **H3** publicly exposes a unified 33B Omni Transformer and staged audio-video generation with up to 2K regeneration. | [H3 research](https://www.minimax.io/blog/minimax-h3) · [H3 repository](https://github.com/MiniMax-AI/MiniMax-H3) |
| **Image** | **H3-Image**, released with open weights on Nov 11, emphasizes generation/editing, references and high-resolution output. | [Launch](https://www.minimax.io/blog/minimax-h3-image) · [weights](https://huggingface.co/MiniMaxAI/MiniMax-H3-Image) |
| **Speech** | **Speech 2.8 HD/Turbo** and earlier speech families emphasize expressive TTS, voice identity and audio creation; HD/Turbo are service variants unless separate architectures are documented. | [Official release](https://www.minimax.io/news/minimax-speech-28) · [developer docs](https://platform.minimax.io/docs/) |
| **Music** | **Music 3.0** uses a global–local Hybrid-LM with structured/acoustic representation and waveform generation for longer composition. | [Technical release](https://www.minimax.io/blog/minimax-music-3-0-next-generation-open-weights-production-ready-versatile-music-model) |

For **text output**, investigate TTFT/TPOT and long-context performance; for **audio/video/image generation**, reason about startup delay, stage latency, generated duration/resolution and output quality. Do not compare their advertised performance on a single text-token TPS scale.

## MiniMax-M4 — model–system–hardware co-design (2026-12-04)

**First-party technical report** · [M4 repository](https://github.com/MiniMax-AI/MiniMax-M4/blob/d9eb072eccf724f68ad96c53d0a57cd887d4843c/README.md#L15-L23) · [78-page report](https://github.com/MiniMax-AI/MiniMax-M4/blob/d9eb072eccf724f68ad96c53d0a57cd887d4843c/docs/MiniMax_M4_Technical_Report.pdf) · [official launch](https://www.minimax.io/blog/m4). The repository still describes weights as forthcoming at the Dec 31 check. [Hosted M4 and M4-Highspeed](https://platform.minimax.io/docs/guides/text-generation) are service choices. The report describes additional internal components.

M4 targets intelligence per unit of available compute across heterogeneous accelerator pools. Its 2.74T-parameter, 66B-active, 68-layer native multimodal MoE uses 384 routed experts (top-4) plus a shared expert per MoE layer, and 1M-token context. The report's Figure 1 gives 1,589 decode tokens/s/chip at 100 tokens/s/user on Ascend 950DT; comparisons with GB200/GB300 use different models and external InferenceX data, not same-model hardware A/B.

### Inference execution and serving

| Mechanism | Design and evidence (report section) | Topic |
|---|---|---|
| MSA2 | §2.1, §3.1: 128 query heads share a 256-d KV vector; value uses its 192 non-rotary dimensions. Top-128 blocks of 16 tokens (2,048 retrieved tokens); 16 index query heads, 4× compressed index keys, two-layer lookahead. Logical selection blocks independent of compute tiles, Q-outer traversal, shared gradient accumulation, packed 16-bit scores and block IDs for TopK. Fig. 6 reports useful attention FLOPs/s relative to MSA: 3.98× BF16 forward, 1.54× backward, 4.48× FP8 prefill, 8× FP8 decode, excluding indexer/TopK. | [Kernels](../topics/kernels-compilers.md) · [Sparse execution](../topics/moe-sparse-execution.md) |
| MFlashKV | §3.3.2: local/remote SSD complete histories; HBM compressed indices, pinned sink/local blocks and hot KV. 16 × 256 FP8 bytes = 4 KiB per page. Actual lookahead selections drive deduplication, reservation and prefetch; separate GPU I/O submission/completion avoids resident polling. Late reads still stall attention. | [KV memory](../topics/kv-cache-memory.md) |
| Domestic supernode kernels | §3.3.1: descending index scores make first-block softmax maximum likely; speculative online softmax falls back on invalid reference (~10% kernel gain). Separate indexer devices exploit slack (~10% E2E latency reduction, <2% throughput loss). DP-to-TP token layout, quantization and communication overlap; QK GEMM + RMSNorm/RoPE/FP8/KV writes, O GEMM + reduce-scatter (~8% E2E latency reduction). Report describes Zhenwu M890 / Ascend 950DT supernodes. | [Kernels](../topics/kernels-compilers.md) · [Distributed](../topics/distributed-serving.md) |
| Attention–FFN disaggregation (AFD) | §3.3.3: non-supernode attention pools use small microbatches while fixed-width EP16 groups aggregate expert tokens; cross-microbatch shared-expert GEMM, INT8 combine, two-level provisioning and microbatch tuning. Combine limits useful expert load before FFN compute saturation; EP32 is not automatically better. Fig. 12 is an analytical model. | [Distributed](../topics/distributed-serving.md) · [MoE](../topics/moe-sparse-execution.md) |
| Power-aware execution | §3.3.4: projection kernels change frequency state inherited by subsequent attention/MoE kernels. Reduce energy per operation via tile ordering/layout/reuse; optimize whole pipeline rather than isolated latency; ABBA interleaving with measured frequency. Output-projection tuning yields nearly 6% multilayer prefill latency reduction, over half from successors. | [Runtime](../topics/runtime-scheduling.md) · [Benchmarking](../topics/benchmarking-analysis.md) |
| Fast MegaEngine | §3.3.5: small-batch TP8, one indexer rank, two persistent kernels per layer, producer/consumer workgroups and async copy, in-kernel TP via epoch-tagged peer records, early dependent launches, two captured graphs. 136 kernels per 68-layer step (137 on indexer rank); not a whole-model single kernel or demonstrated Ascend 910B2 port. | [Kernels](../topics/kernels-compilers.md) · [Runtime](../topics/runtime-scheduling.md) |
| Quantization-aware training | §2.4.2: from 1M mid-training through RL, matched quantized forward/rollout/inference; block-scaled FP4 routed experts and index Q/K, FP8 attention/shared-expert projections and sparse attention, precision-matched backward. | [Quantization](../topics/quantization-compression.md) |
| DSpark and rollout anchor replay | §2.4.3, §6.4.2: replace pretraining MTP with 5-layer dense DSpark, stop draft gradients at backbone; online co-training and replay of actual drafting anchors avoids policy drift and uniform-anchor mismatch. Fig. 27 on coding RL: frozen EAL 4.42→4.23 (including bonus), replay keeps 4.4–4.6; not an online-serving speedup measurement. | [Decoding](../topics/decoding-acceleration.md) |

### When is a selected M4 page safe to consume?

The [MFlashKV snapshot `783ca52`](https://github.com/MiniMax-AI/MFlashKV/blob/783ca5206aafaa5a4bed6ab1b4dc43c19cf3ac3d/README.md#L16-L23) exposes separate contracts for slot assignment, I/O and consumption.

1. **Reserve a slot.** [CUDA PureLRU](https://github.com/MiniMax-AI/MFlashKV/blob/783ca5206aafaa5a4bed6ab1b4dc43c19cf3ac3d/include/mflashkv/lru.hpp#L29-L36) takes distinct keys and their count in device memory. A hit keeps its slot. A miss takes one of the oldest unreferenced slots and [publishes the mapping](https://github.com/MiniMax-AI/MFlashKV/blob/783ca5206aafaa5a4bed6ab1b4dc43c19cf3ac3d/lru/cuda/lru.cuh#L397-L416) before the caller fills the payload.
2. **Issue the read.** [Submit](https://github.com/MiniMax-AI/MFlashKV/blob/783ca5206aafaa5a4bed6ab1b4dc43c19cf3ac3d/API_IOLINK.md#L19-L24) can overlap at most `depth − 1` requests per link with intervening work. Finish drains that wave and issues any remainder.
3. **Consume by status.** A [fused CUDA read](https://github.com/MiniMax-AI/MFlashKV/blob/783ca5206aafaa5a4bed6ab1b4dc43c19cf3ac3d/API_IOLINK.md#L95-L106) can change destination bytes even on failure. Require the finish dependency and [per-request success](https://github.com/MiniMax-AI/MFlashKV/blob/783ca5206aafaa5a4bed6ab1b4dc43c19cf3ac3d/API_IOLINK.md#L28-L36). A later wave may be left unsubmitted.

**Can an existing caller just relink?** [Merged #51](https://github.com/MiniMax-AI/MFlashKV/pull/51) unified the C++ GPU API in `mflashkv/io.hpp` and changed the host option layout. That patch preserved the batch descriptors, kernel target ABI and Ascend API. [Rebuild both sides](https://github.com/MiniMax-AI/MFlashKV/blob/783ca5206aafaa5a4bed6ab1b4dc43c19cf3ac3d/API_IOLINK.md#L38-L48) with matching `MFLASHKV_IO_DEPTH` and [exactly one GPU backend](https://github.com/MiniMax-AI/MFlashKV/blob/783ca5206aafaa5a4bed6ab1b4dc43c19cf3ac3d/include/mflashkv/io.hpp#L7-L51). Each [24-byte request needs a 64-byte status slot aligned to 64 bytes](https://github.com/MiniMax-AI/MFlashKV/blob/783ca5206aafaa5a4bed6ab1b4dc43c19cf3ac3d/include/mflashkv/batch.hpp#L17-L42) for its 4 KiB transfer. The PR compares CUDA and HIP compiler output and uses stubs for MUSA. Its authors report no physical GPU, NIC or SSD tests for this change.

**Which endpoints need replacing?** Separately, [#22](https://github.com/MiniMax-AI/MFlashKV/pull/22) moved the HBM completion queue and data offsets to follow each queue's [runtime depth](https://github.com/MiniMax-AI/MFlashKV/blob/783ca5206aafaa5a4bed6ab1b4dc43c19cf3ac3d/include/mflashkv/target_uapi.h#L12-L21). [Endpoint ABI 7](https://github.com/MiniMax-AI/MFlashKV/blob/783ca5206aafaa5a4bed6ab1b4dc43c19cf3ac3d/target/README.md#L55-L57) requires rebuilding the target, HBM owner and initiators and exporting fresh endpoints. [#49](https://github.com/MiniMax-AI/MFlashKV/pull/49) permits reusing an exclusive local queue after a successful DRAM reset. [HBM queues](https://github.com/MiniMax-AI/MFlashKV/blob/783ca5206aafaa5a4bed6ab1b4dc43c19cf3ac3d/API_IOLINK.md#L88-L91) still require target reinitialization. The [local SSD benchmark](https://github.com/MiniMax-AI/MFlashKV/pull/46) used DRAM staging.

| Initiator | Scope of the public examples |
|---|---|
| [CUDA, HIP, MUSA](https://github.com/MiniMax-AI/MFlashKV/blob/783ca5206aafaa5a4bed6ab1b4dc43c19cf3ac3d/README.md#L49-L59) | CUDA supports local NVMe or RoCE. HIP uses ROCm XIO and MUSA uses S5000 with mlx5 over RoCE. CUDA I/O starts at Ampere, while PureLRU requires Hopper or newer. |
| [Ascend 950 AIV](https://github.com/MiniMax-AI/MFlashKV/blob/783ca5206aafaa5a4bed6ab1b4dc43c19cf3ac3d/README.md#L205-L222) | Separate `ascend.hpp` and [ACL stream ordering](https://github.com/MiniMax-AI/MFlashKV/blob/783ca5206aafaa5a4bed6ab1b4dc43c19cf3ac3d/API_IOLINK.md#L146-L159). The example uses two ACLSHMEM ranks on distinct devices, a depth of 256 and a same-host DRAM target over UDMA. This does not qualify the 910B2 or supply a serving connector. |

The [maintainer integration note](https://github.com/MiniMax-AI/MFlashKV/issues/13#issuecomment-7579149478) distinguishes the released I/O core from the rest of an engine: the caller still owns SSD block mapping and eviction, graph/stream ordering before attention, and P/D warm-up and RDMA handoff. The separate [community adapter proposal #29](https://github.com/MiniMax-AI/MFlashKV/pull/29) was still open against `main` on Jan 1 (Beijing time). Its proposed PureLRU bindings for vLLM, SGLang and TensorRT-LLM do not establish released support for an accelerator-initiated NVMe path.

### Which MegaKernel is public?

The [MSA main page](https://github.com/MiniMax-AI/MSA/blob/3418b9cf6811c501b75efb6a399c42713d65a8f8/README.md#msa2) describes M4's MSA2 and links an independently maintained branch. The pinned [nv_dev decode path](https://github.com/MiniMax-AI/MSA/blob/0fb4f84eba9a36a244f8952d6d89dbc33085c121/inference/high_tps/msa_v1/README.md) is **M3.1 / MSA v1**: attention DP2 × TP4, MoE TP8 on one NVLink node, eight physical query slots per request. [Context creation](https://github.com/MiniMax-AI/MSA/blob/0fb4f84eba9a36a244f8952d6d89dbc33085c121/inference/high_tps/msa_v1/decode_layer/communication.py#L107-L170) defaults to staged attention and mega MoE. Switching just attention to `mega` gives two kernels per layer per rank. The older whole-layer kernel uses four GPUs and one request: comparing it to the eight-GPU path changes topology, not just fusion. Neither identifies M4's production Fast MegaEngine.

### Training and RL infrastructure (adjacent systems context)

[Forge V2.0 (Dec 4, 2026)](https://www.minimax.io/blog/forge-v2) complements the M4 report with predictive EPD switching, fast-lane routing, and rollout/training bitwise-alignment goals. Treat these as first-party production disclosures, not a released Forge implementation.

The M4 report (§6.4) separates trajectory packing, versioned model updates and rollout execution. Use §3.3 for serving measurements. [MiniMax-M1](https://github.com/MiniMax-AI/MiniMax-M1) · [official publication pointers](https://github.com/MiniMax-AI/MiniMax-AI.github.io) · [Forge](https://www.minimax.io/blog/forge-scalable-agent-rl-en-1779896141)

## 3. Research direction beyond the flagship models

- **Reasoning, verification and evolution:** [MaxProof](https://www.minimax.io/blog/minimax-maxproof-math-proof-evolution) combines mathematical proof generation, verification and iterative search. MiniMax has also discussed [M2.7 self-evolution research](https://www.minimax.io/blog); these should not be conflated with released autonomous kernel optimization or recursive improvement of an inference server.
- **Product/agent orchestration:** [MiniMax Agent Team](https://www.minimax.io/blog/minimax-agent-team-long-running-1779893953) documents leader/worker/verifier roles and stateful long-task execution. This is an **agent application runtime / harness**, not a GPU scheduler.

## 4. Public inference infrastructure and deployment boundary

| Public surface | Established scope | Important boundary |
|---|---|---|
| [M3/M3.1 model and deployment guidance](https://github.com/MiniMax-AI/MiniMax-M3) | Sparse-attention model, deployment recipes mentioning vLLM/SGLang/Transformers/KTransformers; DSpark/QAT described in [M3.1](https://www.minimax.io/blog/minimax-m31f) | Neither the existence of model weights nor published speed claims proves a reusable MiniMax-owned complete production serving engine, or a tested Ascend 910B2 path. |
| [H3 weights/repository](https://github.com/MiniMax-AI/MiniMax-H3) | Omni Transformer, visual/audio VAE, self-host options including diffusion-serving frameworks | Initial public inference provides **full attention**; the hosted **H3-Context-IR** pipeline and native sparse-attention implementation are **not** part of that initial public release. |
| [FastH3 on vLLM-Omni](https://github.com/vllm-project/vllm-omni/pull/6909) | Separate FastVideo student and serving integration, not the hosted H3 sparse kernel: the [adapter checks](https://github.com/vllm-project/vllm-omni/blob/c59b48b47e8359827b27f54cbdb18ba0da2836b4/vllm_omni/diffusion/models/minimax_h3/fasth3.py#L622-L638) require VSA and local/pure Ulysses, rejecting Ring/AllGather SP. | The merged PR reports B300 ×8, one timed request per shape/backend after warm-up, four forwards, different dense/VSA adapters: 10-second output took 9.838→7.278 s including MP4, with higher peak memory. This is neither a backend-only ablation nor an Ascend H3 result. [Follow the padding fallback](../topics/kernels-compilers.md#industry-practice--engineering-developments). |
| [MiniMax developer platform](https://platform.minimax.io/docs/) | Hosted text, image/video, speech and music API contracts, developer access | A model endpoint/service tier is not a disclosed internal router, P/D implementation, GPU kernel or independent benchmark. |

## 5. Products and reading order

[M4 repository](https://github.com/MiniMax-AI/MiniMax-M4) · [MSA paper](https://arxiv.org/abs/2606.13392) · [Product directory](https://www.minimax.io/about) · [Research chronology](https://www.minimax.io/blog) · [Hailuo](https://hailuoai.video/). For deployment, start with the released checkpoint and verify the engine revision.

**Evidence checked Dec 30, 2026.** M4 performance figures retain the authors' hardware and workloads. The public components do not reproduce the complete serving system.
