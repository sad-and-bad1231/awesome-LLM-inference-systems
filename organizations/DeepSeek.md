# DeepSeek

**Model architecture ↔ inference kernel ↔ expert communication.** The focus is on how DeepSeek's public work changes *inference computation, KV state, sparsity, MoE dispatch and deployment*. Model-quality and RL results appear only as context; they are not misrepresented as serving-system papers.

[← Home](../README.md) · [Distributed Serving](../topics/distributed-serving.md)

## Official model-family crosswalk (updated 2026-11-12)

**First-party catalog:** [DeepSeek official research/releases](https://www.deepseek.com/en/news/) and [API changelog](https://api-docs.deepseek.com/updates/). Model weights, API aliases and experimental releases are not interchangeable.

| Official model or family | Lifecycle / inference significance | Source |
|---|---|---|
| DeepSeek-V2 / V2.5 | Historical MLA + DeepSeekMoE architecture and serving-state foundation | [V2 code/report](https://github.com/deepseek-ai/DeepSeek-V2) |
| DeepSeek-V3 / V3.1 / V3.1-Terminus | MLA/MoE + MTP lineage; distinct model revisions rather than new serving frameworks | [V3 official code](https://github.com/deepseek-ai/DeepSeek-V3) · [API updates](https://api-docs.deepseek.com/updates/) |
| DeepSeek-R1 / R1-0528 | Reasoning/long-output *workload* evolution; do not count as kernel papers | [R1 official repository](https://github.com/deepseek-ai/DeepSeek-R1) |
| DeepSeek-V3.2-Exp / V3.2 / V3.2-Speciale | DSA sparse indexer and MLA serving kernel demand; Speciale is a model variant | [V3.2 code](https://github.com/deepseek-ai/DeepSeek-V3.2) · [official news](https://www.deepseek.com/en/news/) |
| DeepSeek-V4 Preview / V4-Flash / V4-Pro | 2026 V4 generation, long-context and high-throughput model releases; model availability and alias state require release-specific documentation | [Official April 2026 V4 preview release](https://www.deepseek.com/en/news/) · [API changelog](https://api-docs.deepseek.com/updates/) |
| DeepSeek-V4-Flash-Vision-Exp | August 2026 experimental visual model; now **retired** from API, alias maps to V4.1 Flash | [API changelog](https://api-docs.deepseek.com/updates/) |
| DeepSeek-V4.1-Flash / V4.1-Flash-1017 | 552B causal encoder–decoder asymmetric MoE (8B active input / 16B output), native vision and lower KV footprint. **1017 is the Oct 17 model revision**, not a distinct V4.1 architecture or new inference engine. `deepseek-flash` API alias points to the updated model; **1017 open weights** are available. | [Sep 10 architecture announcement](https://www.deepseek.com/en/news/deepseek-v4-1-flash/) · [Oct 17 API revision](https://api-docs.deepseek.com/updates/) · [official 1017 weights](https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash-1017) |

**DeepSeek V4.1 Pro watch (checked 2026-11-20):** no verified V4.1-Pro model card/weight/API route appears on the [official news list](https://www.deepseek.com/en/news/) or [API changelog](https://api-docs.deepseek.com/updates/). Important alias correction: the [September 10 official announcement](https://www.deepseek.com/news/deepseek-v4-1-flash/) explicitly states that since **September 14**, requests to the historic `deepseek-v4-pro` alias are routed to **V4.1 Flash** pending a future V4.1 Pro. Thus the *alias is not proof that V4 Pro weights remain deployed*. **V4 Pro ≠ V4.1 Pro ≠ V4.1 Flash architecture**, but an API alias may presently route to Flash.

**November 13 API/agent-workload update:** the [official DeepSeek API changelog](https://api-docs.deepseek.com/updates/) adds web search, file input, URL reading and safety checks. These may change request sequencing, token lengths, tool-latency and cache reuse in hosted Agent workflows. They **do not** disclose a new native inference engine or a new DeepSeek-V4.1-Pro checkpoint.

**Systems map:** model dataflow → [DeepInfer](https://github.com/deepseek-ai/DeepInfer) (public offline path; production E/P/D + KV design described separately) → [FlashMLA](https://github.com/deepseek-ai/FlashMLA) / [DeepSelect](https://github.com/deepseek-ai/DeepSelect) (attention and indexer kernels) → [DeepGEMM](https://github.com/deepseek-ai/DeepGEMM) / [DeepEP](https://github.com/deepseek-ai/DeepEP) and their [Ascend backends](https://github.com/deepseek-ai/DeepGEMM-Ascend) / [DeepEP-Ascend](https://github.com/deepseek-ai/DeepEP-Ascend) → [TileKernels](https://github.com/deepseek-ai/TileKernels) / independently maintained [TileLang](https://github.com/tile-ai/tilelang) + [DeepJIT](https://github.com/deepseek-ai/DeepJIT). Do not infer that commercial API models, open-weight checkpoints and open-sourced runtime features have identical deployment scope.

## Ascend full-stack refresh (2026-11-26 / 28)

**December 1 announcement:** [same-day report quoting DeepSeek](https://original.ifeng.com/c/8yVWc84vTIv) confirms public release of production-derived Ascend inference code. The corresponding [DeepInfer Nov 28 release](https://github.com/deepseek-ai/DeepInfer) is the concrete source anchor; the report does not establish that the omitted production infrastructure is now public. Reported online metrics on V4.1 Flash / 950DT-PC16 UBL128: mean input 98.44K tokens, median TTFT 277 ms, single-stream output 137.9 tokens/s, average input cache hit 97.20%; fully loaded prefill 26.03K tokens/s/card excluding hits versus 929.6K including hits. These are vendor-reported production figures via the report, not matched offline benchmarks. Single-stream speed is not aggregate per-card output throughput. Original Dec 1 announcement not directly retrieved.

The [September 30 Huawei/DeepSeek announcement](https://www.hiascend.com/activities/dynamic-news/796) covers native compute, communication and TileLang; the Nov 26 library releases and [Nov 28 DeepInfer performance update](https://github.com/deepseek-ai/DeepInfer) connect these components to a public offline engine.

| Layer | Recent first-party changes | Reading route |
|---|---|---|
| Engine/runtime | Fused attention, Mega Gate/MHC, FP8 einsum output, native DeepSelect, batch invariance, deterministic sampling, hugepage KV allocation, UDMA EPLB, graph-captured sampling/verification and pinned-host I/O; prefill post-processing overlap | [DeepInfer README](https://github.com/deepseek-ai/DeepInfer) · [deployment Q&A](https://github.com/deepseek-ai/DeepInfer/blob/main/doc/inference_deployment_qa.md) · [runtime](../topics/runtime-scheduling.md) |
| GEMM/fusion | Nov 26 release; MAD abstractions, resident operand and explicit multi-stage MTE/MAD paths; Mega Gate/MHC/MoE | [PR #35](https://github.com/deepseek-ai/DeepGEMM-Ascend/pull/35) · [BF16 kernel](https://github.com/deepseek-ai/DeepGEMM-Ascend/blob/main/deep_gemm/include/deep_gemm/bf16_gemm.hpp) · [kernels](../topics/kernels-compilers.md) |
| Attention/KV | Ascend fused norm/RoPE/attention/RoPE/cast; updated sparse kernels; FP8/FP4 KV format compatibility break Sep 30 | [FlashMLA](https://github.com/deepseek-ai/FlashMLA) · [technical report](https://github.com/deepseek-ai/FlashMLA/blob/main/docs/20260930-ascend-prefill-deep-dive.md) · [KV](../topics/kv-cache-memory.md) |
| EP/MoE | Cached EP metadata, deferred epilogue, expanded dispatch and deterministic ordering; UDMA expert weight shuffle is distinct from token exchange | [DeepEP-Ascend](https://github.com/deepseek-ai/DeepEP-Ascend) · [EP handle](https://github.com/deepseek-ai/DeepEP-Ascend/blob/main/deep_ep/buffers/ep.py) · [MoE](../topics/moe-sparse-execution.md) · [distributed](../topics/distributed-serving.md) |
| Selection/decoding | DeepSelect v1.1.0 adds Ascend FP32 TopK; DSpark confidence-scheduled verification and graph capture | [DeepSelect](https://github.com/deepseek-ai/DeepSelect) · [Ascend variable-length scheduling](https://github.com/deepseek-ai/DeepInfer/blob/main/deepinfer/model_executor/layers/tilelang_ops/asc/schedule_mtp_varlen.py) · [decode](../topics/decoding-acceleration.md) |
| Numerical formats | TileLang FP8/FP4 casting, dequantization and fused SwiGLU; shared scales/layout across GEMM, communication and KV | [TileKernels](https://github.com/deepseek-ai/TileKernels) · [quantization](../topics/quantization-compression.md) |
| Toolchain | Bisheng/ACL backend, dependency-sensitive JIT keys, atomic disk-cache publication, cache fallback | [DeepJIT](https://github.com/deepseek-ai/DeepJIT) · [disk cache](https://github.com/deepseek-ai/DeepJIT/blob/main/include/deep_jit/cache/disk.hpp) · [TileLang](https://github.com/tile-ai/tilelang) |

**Deployment:** [CANN supernode/TP/single-card and ASC-COMM/CANNBot-DSL practice links](https://www.hiascend.com/activities/dynamic-news/796). The released DeepInfer runs offline; production KV service, disaggregated serving and cross-replica balancing are not a complete public stack. Nov 28 engine and current DeepGEMM-Ascend/TileKernels require CANN 9.3 (FlashMLA documents 9.2+); the earlier DeepGEMM benchmark uses CANN 9.20, DeepEP validates 950DT/CANN 9.2 with PoC firmware. Do not infer 910B compatibility or equate kernel peak/throughput with online serving goodput.

## Architecture papers and official artifacts

| Work | Status | Inference-system contribution / boundary | Primary source |
|---|---|---|---|
| **DeepSeek-V2** (2024) | Technical report | Multi-head Latent Attention (MLA) compresses KV state; DeepSeekMoE makes sparse-expert execution a central serving concern. | [Paper](https://arxiv.org/abs/2405.04434) · [Official repo](https://github.com/deepseek-ai/DeepSeek-V2) |
| **DeepSeek-V3** (2024) | Technical report | Production-scale MLA/MoE design, Multi-Token Prediction and engineering tradeoffs; FP8/DualPipe details primarily concern **training**. | [Paper](https://arxiv.org/abs/2412.19437) · [Official repo](https://github.com/deepseek-ai/DeepSeek-V3) |
| **DeepSeek-V3.2-Exp** (2025) | Official experimental release | Introduces DeepSeek Sparse Attention (DSA), motivating indexer TopK and sparse MLA kernel implementations. Experimental release, not a conference paper. | [Official repo](https://github.com/deepseek-ai/DeepSeek-V3.2-Exp) |
| **DeepSeek-V3.2** (2025) | Technical report | DeepSeek Sparse Attention: long-context computation is reduced through learned fine-grained sparse selection. Discussion of RL and agent performance is outside this page's systems focus. | [Paper](https://arxiv.org/abs/2512.02556) · [Official repo](https://github.com/deepseek-ai/DeepSeek-V3.2) |
| **DeepSeek-V4.1-Flash / -1017** (2026) | Official model release + Oct 17 checkpoint revision | Asymmetric causal encoder–decoder MoE (552B total; 8B/16B activated in input/output phases), designed to reduce KV-storage costs. **1017** further targets shorter task runs and agent-harness workflows; its self-feedback RL is a **training claim**, not RSI of a deployed inference engine. No independently controlled throughput improvement is established by the model update alone. | [Architecture](https://www.deepseek.com/en/news/deepseek-v4-1-flash/) · [1017 release](https://api-docs.deepseek.com/news/news261017/) · [open weights](https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash-1017) |

## Execution and communication libraries

| Work | Type | Technical role | Official source |
|---|---|---|---|
| **FlashMLA** | CUDA / Ascend attention kernels | Current code targets V4.1 sparse prefill and FP8/FP4 KV-cache decoding. The Ascend sparse kernels target **Ascend 950 / CANN 9.2.0+**. The 2026-09-30 release removes Hopper and earlier V3/V3.2/V4.0 model-format support and changes the FP8/FP4 KV layout; pin a compatible commit for older models. | [Repository and compatibility notice](https://github.com/deepseek-ai/FlashMLA) |
| **DeepGEMM** | CUDA kernel library | FP8/FP4/BF16 GEMM, fused MoE operations and scoring primitives; GPU implementation. | [Repository](https://github.com/deepseek-ai/DeepGEMM) |
| **DeepGEMM-Ascend** | Ascend kernel backend | DeepGEMM-API-compatible BF16/FP8/FP4 GEMM, MQA indexer logits and MegaMoE. The latest build requires CANN 9.3.0; the earlier benchmark uses Ascend 950DT/CANN 9.20. | [Repository](https://github.com/deepseek-ai/DeepGEMM-Ascend) |
| **DeepEP** | CUDA expert-parallel communication | GPU All-to-All dispatch/combine for MoE training and inference. The Ascend implementation is a separate backend, not implied by this CUDA repository. | [Repository](https://github.com/deepseek-ai/DeepEP) |
| **DeepEP-Ascend** | Ascend communication backend | MoE EP dispatch/combine All-to-All, FP8 dispatch and deferred epilogues; uses Ascend C with HCCL/HCOMM, UBMEM and URMA. Public validation is **Ascend 950DT / CANN 9.2.0 / PoC HDK**; PP, Bucket collectives and Engram remote-access paths have narrower or developing coverage, and other Ascend generations are not established. | [Repository](https://github.com/deepseek-ai/DeepEP-Ascend) |
| **DeepSelect** | TopK / sampling kernels | DSA indexer and sampler TopK for CUDA and Ascend. The documented Ascend path is narrower: BF16 and (since v1.1.0) FP32 input, TopK up to 4096; do not imply CUDA dtype/shape parity. | [Repository](https://github.com/deepseek-ai/DeepSelect) |
| **DeepJIT** | Runtime JIT toolchain | Header-only C++20 runtime shared by CUDA and Ascend extensions: compile, cache, load and launch kernels; supports local/distributed cache. DeepGEMM-Ascend and DeepEP-Ascend cite it as their JIT layer. | [Repository](https://github.com/deepseek-ai/DeepJIT) |
| **TileKernels** | Official TileLang kernel library | MoE routing, Engram, quantization and mHC kernels used in DeepSeek's internal training/inference workloads. Public Ascend backend targets **Ascend 950 / CANN 9.3.0+**, not 910B2/CANN 9.1. | [Repository](https://github.com/deepseek-ai/TileKernels) |
| **DeepInfer** (2026) | Open-source inference engine | Production-derived V4.1-Flash offline runtime: Attention DP/balanced CP, MoE EP+EPLB, DSpark confidence-scheduled verification, bounded SWA replay, asynchronous scheduling and optimized kernels. **The public release is not a complete online service**: its README lists the KV-cache system, VE/P/D disaggregation and DP-replica load balancing as not included. Targets NVIDIA SM100 and Ascend 950 / CANN 9.3 (Nov 28 release). | [Official repository](https://github.com/deepseek-ai/DeepInfer) · [Deployment Q&A](https://github.com/deepseek-ai/DeepInfer/blob/main/doc/inference_deployment_qa.md) |
| **deepseek-recipe** | API-to-token I/O | Rust/Python request/response conversion, model-specific prompt encoding, multimodal preprocessing and streaming parsing; **does not itself perform inference or transport**. | [Repository](https://github.com/deepseek-ai/deepseek-recipe) |
| **DeepSeek-V3 inference demo** | Reference inference implementation | Exposes model architecture/configuration and checkpoint-conversion workflow; **not** a production serving runtime. | [Official repository](https://github.com/deepseek-ai/DeepSeek-V3/tree/main/inference) |

## Production serving architecture — what is and is not open-sourced

DeepSeek's [V4.1-Flash deployment Q&A](https://github.com/deepseek-ai/DeepInfer/blob/main/doc/inference_deployment_qa.md) describes the production design behind the public runtime: **Vision Encoder / Prefill / Decode disaggregation**, separate load balancers for each stage plus Expert Parallel, and a dedicated **3FS-backed KV-cache storage** tier. Its example configuration uses smaller Prefill groups (EP2–8 / DP2–8) and Wide-EP Decode groups (EP64–128 / DP64–128); these are deployment-specific recommendations, not universal defaults. Agent traffic uses a 72-hour cache TTL and chatbot traffic up to 7 days in the disclosed configuration.

The Q&A explicitly says KV-cache management and load-balancing code remain tightly coupled to internal infrastructure and are **not fully open-sourced**. Treat the production architecture description as an engineering disclosure, not as code present in DeepInfer. In particular, do not describe the public offline release as a complete P/D serving stack.

## Compiler ecosystem — correct ownership

**[TileLang](https://github.com/tile-ai/tilelang)** ([ICLR 2026](https://proceedings.iclr.cc/paper_files/paper/2026/hash/76fb92288bf90360c527efb0d1c2aba6-Abstract-Conference.html)) is a separately maintained tiled Kernel DSL/compiler, **not a DeepSeek-owned project**. DeepSeek uses it for [TileKernels](https://github.com/deepseek-ai/TileKernels) and provides research-oriented [DSA examples](https://github.com/tile-ai/tilelang/tree/main/examples/deepseek_v32). The published Ascend 950 backend is not proof that the frozen Ascend 910B2/CANN 9.1.0 pair can run it.

## Related context — not counted as serving research

**DeepSeek-R1** ([paper](https://arxiv.org/abs/2501.12948), [official repo](https://github.com/deepseek-ai/DeepSeek-R1)) changes *workload demand* through long reasoning traces but is principally a reasoning/RL contribution, not a serving-system design. Keep it as workload context rather than classifying it as a systems paper.

## Reading order

**V2 MLA → V3 MoE/MTP → V3.2 DSA → V4.1 asymmetric architecture → DeepInfer + production E/P/D/KV design → FlashMLA/DeepSelect → DeepGEMM/DeepEP → Ascend backends (950; component-specific CANN 9.2–9.3) → TileKernels/TileLang + DeepJIT.** This traces the path from model state representation to kernels, communication and serving topology.

**Scope boundary.** This is not an exhaustive index of DeepSeek model checkpoints, releases, OCR/RL work or community forks. A formal research paper, an official technical report and an open-source implementation are distinct evidence types. Features and supported models evolve rapidly; follow each repository's version notes before interpreting the code.
