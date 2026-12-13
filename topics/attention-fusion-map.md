# Attention & Kernel Fusion — engineering reading map

[← Kernel topic](kernels-compilers.md) · [← Topics](README.md) · [Communities](../communities/README.md)

A discovery index for five principal inference ecosystems: model semantics → backend → library/custom op → physical kernel → serving step.

## 1. Separate the execution layers

| Layer | What to distinguish |
|---|---|
| Model computation | Softmax attention with MHA/MQA/GQA or MLA; recurrent/token-mixing layers such as GDN and KDA; hybrid models compose different layer types. |
| Visibility and state | Dense/causal/windowed/learned sparse selection; explicit, paged or compressed KV; recurrent state has different update and rollback semantics. MLA does not imply sparse selection. |
| Physical kernel | Tiling, online softmax, split-K reduction, gather, precision, layout, pipeline and hardware mapping. FlashAttention is an algorithm/implementation family, not a model attention architecture. |
| Backend and compiler | Shape/dtype/layout guards, metadata/workspace, kernel selection, graph capture and pattern replacement. A backend may dispatch several kernels; a compiler pass still needs a compatible implementation. |
| Runtime and serving | Prefill, extend, decode, mixed batches and multi-token verification; scheduling, context parallelism and communication change the actual workload and dependencies. |

Treat semantic approximation, arithmetic precision and physical execution as separate axes. Exact Top-K selection is not equivalent to exact dense attention. Paging is not attention sparsity. GDN/KDA state is not ordinary KV compression.

## 2. First-party implementation paths

| Ecosystem | Discovery entry | What to follow |
|---|---|---|
| vLLM | [Attention backends](https://docs.vllm.ai/en/latest/design/attention_backends/) · [Fusion](https://docs.vllm.ai/en/latest/design/fusions/) | Backend compatibility, native extensions and compiler passes |
| vLLM-Ascend | [Attention](https://github.com/vllm-project/vllm-ascend/tree/main/vllm_ascend/attention) · [Native ops](https://github.com/vllm-project/vllm-ascend/tree/main/csrc) · [Graph mode](https://docs.vllm.ai/projects/ascend/en/main/user_guide/feature_guide/graph_mode.html) | FIA/MLA/SFA, GDN/KDA, GMM/MoE/MC2, graph fusion |
| SGLang | [Backend implementations](https://github.com/sgl-project/sglang/tree/main/python/sglang/srt/layers/attention) · [SGL Kernel NPU](https://github.com/sgl-project/sgl-kernel-npu) | Phase-specific dispatch, recurrent kernels and specialized execution |
| DeepSeek | [DeepInfer](https://github.com/deepseek-ai/DeepInfer) · [organization library index](../organizations/DeepSeek.md#execution-and-communication-libraries) | Model-specialized attention, GEMM, EP and native integration |
| CANN | [Ascend C](https://asc.gitcode.com/guide/) · [ops-transformer](https://gitcode.com/cann/ops-transformer) · [CATLASS](https://gitcode.com/cann/catlass) · [graph-autofusion](https://gitcode.com/cann/graph-autofusion) | Native operators, matrix templates and fusion |

### vLLM

[Selector and backend contract](https://github.com/vllm-project/vllm/tree/main/vllm/v1/attention) → [native operators](https://github.com/vllm-project/vllm/tree/main/csrc) → [fusion passes](https://github.com/vllm-project/vllm/tree/main/vllm/compilation/passes/fusion). The selector checks shape, dtype, cache and feature compatibility; backend metadata and physical kernel blocks are distinct from cache allocation. Follow the [fusion tracker](https://github.com/vllm-project/vllm/issues/36066) and [releases](https://github.com/vllm-project/vllm/releases).

### vLLM-Ascend

[Attention backend](https://github.com/vllm-project/vllm-ascend/tree/main/vllm_ascend/attention) → [native custom ops](https://github.com/vllm-project/vllm-ascend/tree/main/csrc) → [compilation](https://github.com/vllm-project/vllm-ascend/tree/main/vllm_ascend/compilation). Distinguish TorchNPU/CANN kernels, plugin-native fused ops, graph rewrites and ACLGraph/SuperKernel. Follow the [support matrix](https://docs.vllm.ai/projects/ascend/en/main/user_guide/support_matrix/feature_matrix.html) and [releases](https://github.com/vllm-project/vllm-ascend/releases). Qualification requires checking the actual installed stack.

### SGLang

[Backend guide](https://github.com/sgl-project/sglang/blob/72c9f47614978e7e5d031636bef734d46f10c249/docs/docs/advanced_features/attention_backend.mdx) · [SGL Kernel NPU](https://github.com/sgl-project/sgl-kernel-npu) · [NVIDIA Mega](https://github.com/sgl-project/sgl-nvidia-mega) · [AMD Mono](https://github.com/sgl-project/sgl-amd-mono). Phase-specific attention and model-specific fused execution are separate mechanisms. Follow [Monokernel RFC](https://github.com/sgl-project/sglang/issues/43949), [Low-Latency Mode](https://www.lmsys.org/blog/2026-10-18-sglang-low-latency-mode/) and [releases](https://github.com/sgl-project/sglang/releases).

### DeepInfer and DeepSeek's kernel stack

**Nov 26–28 Ascend refresh:** [FlashMLA sparse kernel body](https://github.com/deepseek-ai/FlashMLA/blob/main/csrc/ascend_kernels/prefill/sparse/kernel_body.h) uses explicit cross-core synchronization and FP4 KV unpacking; new fused Q-norm (when enabled), Q-RoPE, attention, conjugate O-RoPE and FP8 cast. [DeepInfer](https://github.com/deepseek-ai/DeepInfer) integrates fused attention, Mega Gate and Mega-MHC. [Stack overview](../organizations/DeepSeek.md#ascend-full-stack-refresh-2026-11-26--28).

[DeepInfer](https://github.com/deepseek-ai/DeepInfer) uses [FlashMLA](https://github.com/deepseek-ai/FlashMLA), [DeepGEMM](https://github.com/deepseek-ai/DeepGEMM), [DeepEP](https://github.com/deepseek-ai/DeepEP), [DeepSelect](https://github.com/deepseek-ai/DeepSelect), [TileKernels](https://github.com/deepseek-ai/TileKernels) and [DeepJIT](https://github.com/deepseek-ai/DeepJIT). See the [DeepSeek profile](../organizations/DeepSeek.md) for platform/release scope and [deployment Q&A](https://github.com/deepseek-ai/DeepInfer/blob/main/doc/inference_deployment_qa.md) for public versus production coverage. See [Ascend sparse prefill kernel](https://github.com/deepseek-ai/FlashMLA/blob/main/csrc/ascend_kernels/prefill/sparse/kernel_body.h) for a concrete implementation entry.

### CANN / Ascend native ecosystem

[Huawei profile](../organizations/Huawei.md) · [CANN community](https://gitcode.com/cann/community) · [CANN learning hub](https://gitcode.com/cann/cann-learning-hub) · [CANNBot](https://gitcode.com/cann/cannbot). Follow the upstream projects for new operator, compiler and device-runtime mechanisms.

**Engineering handoff:** use the upstream version, backend dispatch, operator source, correctness tests and device profiler; do not infer installed compatibility from a discovery index.

### Shared libraries and programming models

| Scope | Projects |
|---|---|
| Softmax attention and serving | [FlashAttention](https://github.com/Dao-AILab/flash-attention) · [FlashInfer](https://github.com/flashinfer-ai/flashinfer) |
| Recurrent attention | [FLA](https://github.com/fla-org/flash-linear-attention) · [FlashKDA](https://github.com/MoonshotAI/FlashKDA) · [FLA-NPU](https://github.com/flashserve/flash-linear-attention-npu) |
| Native and portable libraries | [FlashAttention NPU](https://github.com/MinghuasLab/flash-attention-npu) · [AITER](https://github.com/ROCm/aiter) · [HALOps](https://github.com/PaddlePaddle/HALOps) · [FlagGems](https://github.com/flagos-ai/FlagGems) · [FlagAttention](https://github.com/flagos-ai/FlagAttention) |
| Programming and compiler | [CUTLASS/CuTe](https://github.com/NVIDIA/cutlass) · [Triton](https://github.com/triton-lang/triton) · [Triton-Ascend](https://github.com/triton-lang/triton-ascend) · [TileLang](https://github.com/tile-ai/tilelang) · [PTO ISA](https://gitcode.com/cann/pto-isa) |

## 3. Read existing papers by technical question

These names point into existing canonical sections; they do not create new bibliography entries. The following two tables cover the 36 Attention & Sparse Kernels and 24 Fusion, Pipelines & Megakernels rows of the Nov 21 inventory, using each paper's existing mechanism description. Use these as problem-oriented reading routes; the complete paper descriptions and sources remain in the main Kernel topic.

### Attention kernel reading paths

| Question | Existing papers (36 total) |
|---|---|
| Exact attention dataflow, parallelism, reuse | FlashDecoding++, Hydragen, FastTree, LeanAttention, PAT, TyphoonMLA, PackInfer, FlashAttention-4, Reorienting the Vector Axis |
| Concurrent prefill/decode | POD-Attention |
| Sparse attention execution and routing | LightningMoBA (Accelerating Mixture of Block Attention), CompactAttention, FlashPrefill V2, FSA, BLASST, Accelerating Sparse Transformer Inference on GPU (STOF) |
| Indexer/scoring/selection | AttentionIndex, DTS, HISA, IndexCache, Guess-Verify-Refine, MISA, LiteTopK, DoSA |
| Low-precision or approximate attention execution | AscMLA, SageAttention, SageAttention2, TurboAttention, BitDecoding, TriAttention, FOSCAR |
| Composable attention programming | FlexAttention, Flashlight, SAS |
| Adjacent sparse matrix kernels (not token-selective attention) | GeneralSparse, SpInfer |

[Full paper records and sources](kernels-compilers.md#attention--sparse-kernels-37). Start with foundational FA/FA2/FA3 and FlashInfer in the [Kernel foundations](kernels-compilers.md#foundations). GeneralSparse and SpInfer concern SpMM/weight or matrix sparsity; their current placement is an adjacency issue, not evidence of a new attention algorithm. Defer canonical migration until the broader kernel catalog is reviewed.

### Fusion and execution-boundary reading paths

| Question | Existing papers (24 total) |
|---|---|
| Algebraic, epilogue and operator fusion | CODA, LightSeq, FuTransformer, ZipFusion |
| Larger fusion scope and dependency representation | ClusterFusion, FlashFuser, MonoMoE, MPK, Event Tensor, MeldKernel |
| Fine-grained scheduling, pipeline and overlap | PipeThreader, Twill, DynaFlow, KOSMOS, MegaOps, SubGPU |
| Graph/static execution and shape specialization | GraCE, LLMFolder, Taming Dynamic Diffusion LLM Inference through Virtual Static Execution, XY-Serve |
| Boundary selection, controls, alternative runtime and interference | One Megakernel is Not Enough, Understanding GPU Megakernels, BaseRT, MorphX |

[Full paper records and sources](kernels-compilers.md#fusion-pipelines--megakernels-24). Some entries concern general DNN execution, TTS, diffusion or training-heavy workloads; use their mechanism as context, not as proof of text-serving improvement.

Fusion can remove materialization, redundant reductions, launch/synchronization or idle gaps. It can also increase registers/UB pressure, reduce occupancy or create new dependencies. PDL and tile-level overlap can improve the critical path without combining launches. Do not infer a larger fusion scope is necessarily better.

### Cross-topic navigation

| If the question is about… | Canonical reading entry |
|---|---|
| Sparse token selection, quality and conditional compute | [Sparse Attention & Conditional Compute](moe-sparse-execution.md#sparse-attention--conditional-compute-27), e.g. MInference, Kascade, LServe |
| State residency, prefix reuse, sparse KV retrieval | [KV Cache & Context Memory](kv-cache-memory.md), e.g. Marconi, HYPIC and Sparse KV Retrieval |
| KV/recurrent-state precision and error | [Quantization & Compression](quantization-compression.md), KV Cache Quantization and Recurrent State Quantization |
| Attention parallelism and collective coordination | [Distributed Serving](distributed-serving.md#parallelism--scale-up-27), e.g. RingAttention, Context Parallelism, TPLA, SPLASH |
| Multi-token verification and recurrent-state semantics | [Decoding Acceleration](decoding-acceleration.md), Tree & Parallel Verification and Adaptive Speculation |
| Mixed prefill/decode scheduling | [Runtime & Scheduling](runtime-scheduling.md), with POD-Attention and XY-Serve as execution-layer links |

**Coverage gap:** the 36-row Attention & Sparse Kernels section has no clearly dedicated GDN/KDA kernel paper in its current mechanism summaries. Read [GDN](https://arxiv.org/abs/2412.06464) and [Kimi Linear/KDA](https://arxiv.org/abs/2510.26692) as architecture context, then the FLA/FlashKDA/FLA-NPU and engine implementations above. The recurrent-state quantization/cache topics are not substitutes for native operator coverage.

## 4. Recent PRs as mechanism probes (Nov 18–24)

This set began with the 2026-11-24 source review; newer status is linked where it changes the implementation to read. A merged PR is source integration, not necessarily an available package release or a universal performance gain.

| Upstream source | Mechanism and scope |
|---|---|
| [vLLM #69538](https://github.com/vllm-project/vllm/pull/69538) · merged after the fixed release | [v0.32.0](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/v1/attention/ops/triton_unified_attention.py#L569-L583) masks V after loading; the [merged path](https://github.com/vllm-project/vllm/blob/211a61485c7db7d7463f498d87e467feb79ad530/vllm/v1/attention/ops/triton_unified_attention.py#L435-L445) can mask during the load for plain causal sliding windows, padded head size ≥256 and no TD or per-sequence causal mode. In the author’s A100 test the head-256 kernel improved 1.11× geomean, but Gemma batch 1–8 decode steps were unchanged; do not count the kernel gain as serving throughput. |
| [vLLM #69218](https://github.com/vllm-project/vllm/pull/69218) · closed unmerged; superseded by [FlashAttention #219](https://github.com/vllm-project/flash-attention/commit/cb32b88131573a3d10784b851e583f3d8d47d406) | The abandoned engine-side logical-page split is not the shipped implementation. The merged Hopper H512/V512 library path reuses softmax probabilities across warpgroups and overlaps K/V loads; it handles 16-bit I/O, not FP8 KV. Profile the selected library path and any separate split-KV combine. |
| [vLLM #61428](https://github.com/vllm-project/vllm/pull/61428) · merged | AITER ROCm decode-only GDN: conv1d + delta rule + gated RMSNorm into one launch, with required library API version and unfused fallback. |
| [vLLM #69006](https://github.com/vllm-project/vllm/pull/69006) · open | Proposed FlashInfer DCP A2A + LSE reduction for MLA; depends on FlashInfer release and NCCL symmetric-memory workspace. |
| [Ascend #22573](https://github.com/vllm-project/vllm-ascend/pull/22573) · closed unmerged | Unmerged SFA Q-projection proposal: fold transposes into npu_transpose_batchmatmul so output is token-major contiguous, with dtype/dimension gates and bmm fallback. |
| [Ascend #22235](https://github.com/vllm-project/vllm-ascend/pull/22235) · merged · [CANN #15456](https://gitcode.com/cann/ops-transformer/pull/15456) | MsaIndexScore computes ordered block TopK after forced init/local block masking; MiniMax-M3 A5 consumes it directly, gated by aligned topk and hardware capability; fallback remains. |
| [Ascend #22720](https://github.com/vllm-project/vllm-ascend/pull/22720) · merged | A5 FP8 C8 indexer V2 metadata prepared once per compatible group; refresh values each build while preserving graph addresses and isolate draft buffers. Metadata reuse is not stale-value reuse. |
| [Ascend #22086](https://github.com/vllm-project/vllm-ascend/pull/22086) · merged | QSA preparation: fuse position gather/norm/rotation, compressed indexer-key preparation and cache writes, preserve raw-ring read-before-write; native V2 input preparation removes launches/intermediates. |
| [Ascend #21498](https://github.com/vllm-project/vllm-ascend/pull/21498) · merged | Layer-level BF16 GEMM+ReduceScatter for SP; owns the post-attention collective and returns the same shard on native and fallback paths. Model, hardware, token and inner-dimension gates; not the separate FX pass itself. |
| [Ascend issue #22898](https://github.com/vllm-project/vllm-ascend/issues/22898) · issue | SparseFlashMla standalone 910B3 gather/Cube pipeline proposal; a diagnostic signal, not a merged fix. |

**Keep following:** [vLLM fusion tracker](https://github.com/vllm-project/vllm/issues/36066), [SGLang monokernel RFC](https://github.com/sgl-project/sglang/issues/43949), [CANN community](https://gitcode.com/cann/community), and the [community daily-report website](https://lab.sage.org.ai/auto-research-report-website/) for merged-PR discovery. Add only cases that clarify a mechanism or a meaningful implementation boundary; replace superseded cases rather than accumulating a chronological feed.

For any implementation, ask: what workload/shape/precision activates it; what physical launch, copy, dependency or compute cost disappears; how are outputs/state preserved; and does the gain survive an engine-level comparison? Pin the software/hardware pair before measuring.

## 5. Follow a concrete operator through three upstream layers

The source pins below are reproducible entry points, not a compatibility matrix. For a deployment, capture its driver, firmware, CANN package, TorchNPU, engine/plugin SHA, SoC name, graph mode and loaded operator library before comparing a trace.

### Ascend: from TorchNPU name to the installed CANN binary

| Step | First-party source | What the source proves |
|---|---|---|
| Identify the SoC and package | [Ascend product mapping](https://www.hiascend.com/en-sg/document/detail/en/AscendFAQ/ProduTech/productform/hardwaredesc_0001.html) · [CANN 9.1 install packages](https://www.hiascend.com/doc_center/source/en/CANNCommunityEdition/910/softwareinst/instg/instg_0054.html) · [release bulletins](https://www.hiascend.com/productbulletins?tag=community) | A2 runtime name `ascend910b` is not A3 `ascend910_93` even where family IDs coincide. The 910B and 950 operator packages are separate. Versioned APIs, released packages and preview documentation are different evidence. |
| Resolve the actual attention op | [9.1 FIA V4](https://www.hiascend.com/document/detail/en/CANNCommunityEdition/910/API/aolapi/context/ops-transformer/aclnnFusedInferAttentionScoreV4.md) · [9.1 FIA V5](https://www.hiascend.com/document/detail/en/CANNCommunityEdition/910/API/aolapi/context/ops-transformer/aclnnFusedInferAttentionScoreV5.md) · [TorchNPU wrapper dispatch](https://github.com/Ascend/op-plugin/blob/95bc89dc97c13483265ad1c8ade3d7a30e36d466/op_plugin/ops/opapi/FusedInferAttentionScoreV2KernelNpuOpApi.cpp#L458-L470) | The current wrapper named V2 calls aclnn V4 off 950, V5 on 950. The release API product tables differ; a Python suffix or a mention in parameter prose does not prove support. The pinned wrapper is not necessarily the installed TorchNPU build. |
| Understand tiling and workspace | [host tiling](https://asc.gitcode.com/guide/programming_guide/advanced_programming/aclnn_operator_development/design_and_implementation/host_tiling_implementation.html) · [simplified-key runtime flow](https://asc.gitcode.com/guide/programming_guide/advanced_programming/aclnn_operator_development/invocation/simplified_key_runtime_flow.html) · [CATLASS](https://gitcode.com/cann/catlass) | Follow dispatch key → tiling data/block count/workspace → launch → device implementation. Use master guides for mechanisms; confirm the target operator actually ships for the SoC and toolkit. |
| Separate forms of fusion | [SuperKernel principles](https://asc.gitcode.com/guide/programming_guide/advanced_programming/super_kernel/principles.html) · [9.1 SK_BIND contract](https://www.hiascend.com/document/detail/en/CANNCommunityEdition/910/API/ascendcopapi/docs/en/api/Utils-API/SuperKernel/SK_BIND.md) · [graph-autofusion](https://gitcode.com/cann/graph-autofusion) · [ACLGraph modes](https://docs.vllm.ai/projects/ascend/en/main/user_guide/feature_guide/graph_mode.html) | Operator source fusion, compiler graph replacement, device-side binary fusion and replay solve different costs. In the 9.1 contract SK_BIND is an A2/A3 npugraph_ex API, not a 950 or GE entry point. Hold graph shape and static-kernel compilation fixed when measuring SuperKernel, then record actual fused tasks rather than inferring them from scope markers. |

**固定平台入口** · vLLM `v0.32.0` + vLLM-Ascend `v0.32.0rc1`。按[实际调用](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/attention_v1.py#L1295-L1307)和[形状及能力检查](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/attention/utils.py#L288-L321)确认普通注意力的分支。只在 DecodeOnly 且无滑窗时继续检查 PA，配置投机或硬件不支持时排除 PA。头维 512 有专门分支，其他头维要求 FULL_DECODE_ONLY 和配置内形状。分开记录是否捕获、输入行数、连续 KV 布局与最终算子。见[算子专题实验](kernels-compilers.md#固定平台实验)。

### Serving engines: from model/layout settings to the executed kernel

| Engine path | Source to read | Decision or check |
|---|---|---|
| vLLM attention | [V1 selector](https://github.com/vllm-project/vllm/blob/58bf048dbfd2b551134a9ad24b605b2833cb54f7/vllm/v1/attention/selector.py#L142-L233) · [official registry-derived matrix](https://docs.vllm.ai/en/latest/design/attention_backends/) | Check model attention kind, head size, dtype, KV kind/block size and features. A per-cache-kind override can take precedence over the global choice; backend acceptance is not yet an observed launch. |
| vLLM linear and fusion | [scaled GEMM selection](https://github.com/vllm-project/vllm/blob/58bf048dbfd2b551134a9ad24b605b2833cb54f7/vllm/model_executor/kernels/linear/__init__.py#L832-L873) · [activation+quant FX patterns](https://github.com/vllm-project/vllm/blob/58bf048dbfd2b551134a9ad24b605b2833cb54f7/vllm/compilation/passes/fusion/act_quant_fusion.py#L274-L309) | Even a forced kernel must pass support and quantization checks. A registered FX pattern is not proof it matched; log the effective backend and kernel launches at the target shape. |
| vLLM-Ascend main | [platform dispatch](https://github.com/vllm-project/vllm-ascend/blob/ed441a174a366f9fed60284ca5e39466715aa73c/vllm_ascend/platform.py#L450-L522) · [MHA/GQA forward](https://github.com/vllm-project/vllm-ascend/blob/ed441a174a366f9fed60284ca5e39466715aa73c/vllm_ascend/attention/attention_v1.py#L1382-L1421) | Platform picks a backend family; its forward still branches by phase, cache/window and compatibility. Report separate results for A2 and 950 rather than using the backend class name as the device path. |
| SGLang | [attention factories](https://github.com/sgl-project/sglang/blob/886c17fe24d32481e0d4fae167041f82d0a974ec/python/sglang/srt/layers/attention/attention_registry.py#L358-L420) · [block-FP8 GEMM dispatch](https://github.com/sgl-project/sglang/blob/886c17fe24d32481e0d4fae167041f82d0a974ec/python/sglang/srt/layers/quantization/fp8_utils.py#L834-L883) · [graph metadata PR #56601](https://github.com/sgl-project/sglang/pull/56601) | Check distinct prefill, decode and verify paths; FP8 choices vary with scale layout and SM family. Moving a metadata refresh inside a captured graph does not change attention arithmetic or by itself establish a serving gain. |

### DeepSeek: follow the producer-consumer contract, not just the peak

| Resource | Concrete experiment or code path | Boundary |
|---|---|---|
| FlashMLA | [current V4.1 ABI and release notes](https://github.com/deepseek-ai/FlashMLA/blob/98cea9223f942d0dac14e19a7151da860207d169/README.md) · [Ascend prefill deep dive](https://github.com/deepseek-ai/FlashMLA/blob/98cea9223f942d0dac14e19a7151da860207d169/docs/20260930-ascend-prefill-deep-dive.md#L81-L162) | The current release changed the KV ABI and dropped the earlier Hopper/model route. In the 950 prefill analysis, the 1C1V path loses to 1C2V for measured feed/transfer reasons. Reuse the experiment (gather and dequant bandwidth, Cube/Vector stalls, output traffic), not its tile ratios or claimed compatibility. |
| DeepGEMM / DeepGEMM-Ascend | [CUDA scale/layout contract](https://github.com/deepseek-ai/DeepGEMM/blob/09e7d8e7edfb12b84042526bff814844b2c1dbbf/README.md#L63-L90) · [Ascend FP8/FP4 dispatch](https://github.com/deepseek-ai/DeepGEMM-Ascend/blob/fd5d22d85e17d6b47bab5587a53cde4a7c3c7cf7/csrc/apis/gemm.hpp#L22-L33) · [Ascend BF16 dispatch](https://github.com/deepseek-ai/DeepGEMM-Ascend/blob/fd5d22d85e17d6b47bab5587a53cde4a7c3c7cf7/csrc/apis/gemm.hpp#L415-L450) | FP8×FP4 takes a dequantization path, not necessarily native FP4 compute. Published BF16 near peak is large M on 950DT, not small-M 910B2 performance. Profile packing and casts at the caller as well as the operator. |
| DeepJIT / TileKernels | [DeepJIT load/compile path](https://github.com/deepseek-ai/DeepJIT/blob/c1d103f455beace5b3d79f94581acbd88877f1e7/include/deep_jit/runtime/runtime.hpp#L65-L137) · [TileKernels mHC frontend](https://github.com/deepseek-ai/TileKernels/blob/370fc7fcc09a6f7ea04679ee65c9a9f3b50f4a18/tile_kernels/mhc/pre_big_fuse_kernel.py#L29-L64) | Separate cold compilation, warm binary load and launch. The same frontend API can have distinct CUDA/Ascend kernels and gated dtype/head shapes; it does not convey automatic parity. |
| DeepInfer | [model fused-path gates](https://github.com/deepseek-ai/DeepInfer/blob/68f0edbe7f273b2465303b014a5b763b0d3643df/deepinfer/model_executor/models/v4_modules/attn.py#L88-L159) · [backend output and fallback](https://github.com/deepseek-ai/DeepInfer/blob/68f0edbe7f273b2465303b014a5b763b0d3643df/deepinfer/model_executor/layers/attention_backend.py#L88-L138) | Follow the output: the fused route may produce FP8 plus scales directly for the next projection; the non-fused route produces BF16. Test the two-op chain including conversion/packing. Public 950 and SM100 recipes are not hardware-matched experiments or a production-runtime release. |

**Minimal lab:** fix model, shape, precision and topology; capture the selected backend/op and count device events and intermediate bytes before trying a native implementation. Repeat starting with a cold and warm JIT cache. If the op gets faster but TPOT does not, report the next dominant stage instead of advertising the operator percentage as a serving gain.

## 6. Compare a launch, a tile pipeline and a serving step

- An operator duration is not pure instruction time. See [msProf field definitions](https://github.com/Ascend/msprof/blob/26.1.0/docs/en/user_guide/profile_data_file_references.md) and [Nsight graph trace modes](https://docs.nvidia.com/nsight-systems/UserGuide/index.html#cuda-graph-trace); hold backend and shapes constant and collect a separate uninstrumented latency series.
- Follow producer bytes into the consumer. The [CATLASS 950 grouped MXFP8 example](https://gitcode.com/cann/catlass/tree/a663b217debc747c9986797161ad1fe02c52cd0f/examples/71_ascend950_fp8_mx_grouped_matmul_finalize_routing) still writes GEMM output through a workspace and offers schedules with different determinism. A fused entry point need not eliminate intermediate traffic.
- [MQFA static-graph tiling](https://gitcode.com/cann/ops-transformer/commit/8caa03400cf347e07dfc4c047c35f0815392ce1e) checks recorded sizes, not availability of a host pointer. [A6 FlashKDA](https://gitcode.com/cann/ops-transformer/commit/ea6dedb7c3599c5919bd5cd7a0edc545a6a83a83) computes the Mqk diagonal in FP32 before its existing BF16 cast. These main-tree contracts are not A2 package or speed claims.
