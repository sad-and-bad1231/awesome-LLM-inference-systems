# KV Cache & Context Memory

[← Topics](README.md) · [← Home](../README.md)

## Overview & principles

### Start here: follow one request

**What is cached?** In a causal decoder with self-attention, adding a token leaves earlier tokens' representations unchanged. Prefill processes the prompt and stores its per-layer keys and values. Each later step computes the current position's query/key/value, adds the new K/V, and attends to accessible history. It does not need earlier queries or recomputed historical projections. Dense attention still reads the historical K/V; avoiding recomputation does not remove that memory traffic.

**How much?** For an ordinary full-attention model with equal K/V head dimensions, no sharding or replication, and a uniform dtype, KV payload bytes are `tokens × layers × 2 × KV heads × head dimension × bytes per element`. With 32 layers, 8 KV heads, head dimension 128 and BF16, that is **128 KiB per token**, or **1 GiB for 8,192 tokens** before allocator rounding, metadata and unused slots. Count KV heads, not query heads; compute per-rank footprints from actual sharding/replication. MLA compressed state and hybrid/sliding-window layers require their own layouts and retention rules.

| Mechanism | What changes | What to measure |
|---|---|---|
| [Paged allocation](https://arxiv.org/abs/2309.06180) | Logical token blocks map to physical slots; a growing request does not need contiguous allocation. Paging alone does not shrink KV per token | Free/occupied blocks, wasted tail slots, active sequences |
| [Prefix reuse](https://docs.vllm.ai/en/stable/design/prefix_caching/) | Reuse already computed full blocks for a matching leading token sequence. Hashing incorporates parent-block identity and relevant request context | Reused **tokens** by tier, remaining prefill, cold/warm TTFT |
| [Host offload](https://docs.vllm.ai/projects/ascend/en/v0.30.0/user_guide/feature_guide/kv_cache_cpu_offload.html) and shared storage | Retain state outside accelerator memory; a hit may still require a copy back. Local host tiers and shared pools have different placement and cost | Load bytes, exposed restore latency, eviction and reuse distance |
| [Prefill/decode handoff](distributed-serving.md) | Move one active request's state to the worker that will continue generating. This does not require a hit from a previous request | Exposed handoff latency, transfer bytes, remote failures |
| Quantized/sparse/windowed KV | Change representation or what each step reads and retains. Quality and kernel support depend on the mechanism and model | Actual bytes read, TPOT, backend support and quality |

**One trace through the code:** in vLLM V1, follow [`KVCacheManager`](https://github.com/vllm-project/vllm/blob/main/vllm/v1/core/kv_cache_manager.py) through `get_computed_blocks` and `allocate_slots`, then [`BlockPool`](https://github.com/vllm-project/vllm/blob/main/vllm/v1/core/block_pool.py) for physical allocation, references and eviction. [Hybrid cache management](https://docs.vllm.ai/en/stable/design/hybrid_kv_cache_manager/) adds group-specific state requirements: a hit in one group alone is not a valid resume point. For Ascend, compare the manager's block IDs with the `blockTable` input in [CANN 9.1 SparseFlashAttention](https://www.hiascend.com/en-sg/document/detail/en/CANNCommunityEdition/910/API/aolapi/context/ops-transformer/aclnnSparseFlashAttention.md). The operator consumes a device layout; it does not choose what a request can reuse.

A useful first comparison is the same prompt and output budget under a cold miss, a device-resident hit and a host/store hit. Track reused tokens and TTFT (time to first token), and separately compare TPOT (time per output token) at a matched live context length. A hit saves prefill work; it does not by itself shorten the context that dense decode reads.

## Open-source ecosystem

- **Prefix identity and hybrid state:** [vLLM V1 prefix caching](https://docs.vllm.ai/en/stable/design/prefix_caching/) chains block hashes; the [Hybrid KV Cache Manager](https://docs.vllm.ai/en/stable/design/hybrid_kv_cache_manager/) finds a reusable prefix across cache groups whose layers can have different state lifetimes.
- **Ascend device, host, and shared pool:** CANN 9.1 [ScatterPaKvCache](https://www.hiascend.com/document/detail/en/CANNCommunityEdition/910/API/aolapi/context/ops-transformer/aclnnScatterPaKvCache.md) writes at supplied positions; [SparseFlashAttention](https://www.hiascend.com/document/detail/en/CANNCommunityEdition/910/API/aolapi/context/ops-transformer/aclnnSparseFlashAttention.md) can consume a paged block table. These are operator interfaces, not reuse policy. vLLM-Ascend [CPU offload (v0.30.0)](https://docs.vllm.ai/projects/ascend/en/v0.30.0/user_guide/feature_guide/kv_cache_cpu_offload.html) moves blocks over asynchronous NPU streams; [Ascend Store](https://docs.vllm.ai/projects/ascend/en/main/user_guide/feature_guide/kv_cache_pool_ascend_store.html) shares reusable prefixes across replicas, independently of direct P/D handoff. The [V4.1-Flash recipe](https://docs.vllm.ai/projects/ascend/en/latest/tutorials/models/DeepSeek-V4.1-Flash.html) has a non-layerwise A2 configuration; a different experimental 950DT prefill example opts into a layerwise path. Model/backend/role are separate support boundaries.
- **GPU comparisons:** [SGLang HiCache](https://docs.sglang.io/docs/advanced_features/hicache_design) extends radix prefix reuse to host memory and optional storage; cross-instance reuse needs a shared backend. [TensorRT LLM](https://nvidia.github.io/TensorRT-LLM/features/kvcache.html) exposes retention-priority eviction and host offload. Compare restore cost and cold/warm TTFT separately. See also [vLLM KV offloading](https://docs.vllm.ai/en/stable/features/kv_offloading_usage/) for a local tier and [MooncakeStoreConnector](https://docs.vllm.ai/en/stable/features/mooncake_store_connector_usage/) for a shared store.

### Read the main path as a state machine

**Snapshots (2026-12-08):** [vLLM main `cc5391e`](https://github.com/vllm-project/vllm/tree/cc5391ef5811f1f7efe7629a073b7f995bc43739), [vLLM-Ascend main `8c990b6`](https://github.com/vllm-project/vllm-ascend/tree/8c990b602b257a02f7e0c338619d615f44c12601), independent source reads. Ascend's [verified-main CI pin](https://github.com/vllm-project/vllm-ascend/blob/8c990b602b257a02f7e0c338619d615f44c12601/.github/vllm-main-verified.commit) is vLLM `bb3c77d`, not the independent snapshot. For actual measurements also pin CANN, driver, hardware, backend and model/layout.

| Problem in the request path | vLLM source | Ascend scope and what a result needs to show |
|---|---|---|
| Is a cached prefix semantically reusable? | [Block key inputs](https://github.com/vllm-project/vllm/blob/cc5391ef5811f1f7efe7629a073b7f995bc43739/vllm/v1/core/kv_cache_utils.py#L690-L710), [hit and allocation](https://github.com/vllm-project/vllm/blob/cc5391ef5811f1f7efe7629a073b7f995bc43739/vllm/v1/core/kv_cache_manager.py#L315-L377), [hybrid coordinator](https://github.com/vllm-project/vllm/blob/cc5391ef5811f1f7efe7629a073b7f995bc43739/vllm/v1/core/kv_cache_coordinator.py). | Matching attention pages alone cannot establish usable recurrent/SWA state. [Ascend #24894](https://github.com/vllm-project/vllm-ascend/pull/24894) covers a divergent-local-hybrid scenario with remote KDA state; A3 probe is not a matched fully completed A/B speedup. |
| Can the engine reserve pages and proceed? | [Running/waiting scheduler](https://github.com/vllm-project/vllm/blob/cc5391ef5811f1f7efe7629a073b7f995bc43739/vllm/v1/core/sched/scheduler.py#L1592-L1672) distinguishes discovered tokens, reservations, in-flight load and completion. [#71363](https://github.com/vllm-project/vllm/pull/71363) pins the committed load plan through a deferred stage. | [Ascend Store connector](https://github.com/vllm-project/vllm-ascend/blob/8c990b602b257a02f7e0c338619d615f44c12601/vllm_ascend/distributed/kv_transfer/kv_pool/ascend_store/ascend_store_connector.py) has separate scheduler/worker hooks. Treat matched, successfully loaded and ready tokens as different numbers. |
| Is this storage reuse or transfer of live request state? | [Tiered offload](https://github.com/vllm-project/vllm/blob/cc5391ef5811f1f7efe7629a073b7f995bc43739/vllm/v1/kv_offload/tiering/manager.py), [MooncakeStore](https://github.com/vllm-project/vllm/tree/cc5391ef5811f1f7efe7629a073b7f995bc43739/vllm/distributed/kv_transfer/kv_connector/v1/mooncake_store), [Mooncake direct P/D](https://github.com/vllm-project/vllm/blob/cc5391ef5811f1f7efe7629a073b7f995bc43739/docs/features/mooncake_connector_usage.md#L78-L118). | [Ascend Store guide](https://github.com/vllm-project/vllm-ascend/blob/8c990b602b257a02f7e0c338619d615f44c12601/docs/source/user_guide/feature_guide/kv_cache_pool_ascend_store.md) and [Ascend P2P family](https://github.com/vllm-project/vllm-ascend/tree/8c990b602b257a02f7e0c338619d615f44c12601/vllm_ascend/distributed/kv_transfer/kv_p2p) have different backend/model constraints. A2 non-layerwise recipe is not a platform-wide restriction; a 950DT layerwise recipe is not A2 proof. |
| Can the buffer be retired or reused? | [Raw pool ownership](https://github.com/vllm-project/vllm/blob/cc5391ef5811f1f7efe7629a073b7f995bc43739/vllm/v1/core/block_pool.py); [GPU MRV2 drain ordering #59410](https://github.com/vllm-project/vllm/pull/59410) keeps late writes from crossing into a new owner. | [#24768](https://github.com/vllm-project/vllm-ascend/pull/24768) shifts a save fence to actual reuse, not elimination of synchronization; [#24005](https://github.com/vllm-project/vllm-ascend/pull/24005) addresses registration lifetime after sleep/wake. Validate lifetime and layout before performance. |

**Two counterexamples worth retaining.** [Ascend #23751](https://github.com/vllm-project/vllm-ascend/pull/23751) improved a component without improving single-long-request TTFT in its A3 author comparison. [Ascend #25043](https://github.com/vllm-project/vllm-ascend/pull/25043) is open, not a shipped default: it combines one external read per unique key plus device fanout with metadata caching. Its A3 result does not isolate fanout. Test equal hit rate with same-key versus different-key requests, and measure source bytes, physical copies, exposed time and verified outputs separately.

## Industry practice & engineering developments

**MiniMax M4 / MFlashKV (Dec 2026).** [M4 report §§2.1, 3.1, 3.3.2](https://github.com/MiniMax-AI/MiniMax-M4/blob/d9eb072eccf724f68ad96c53d0a57cd887d4843c/docs/MiniMax_M4_Technical_Report.pdf): the trained two-layer lookahead emits the sparse block addresses actually consumed later; 16 tokens of its shared 8-bit KV fit one 4 KiB SSD page. This is **live decode history**, not cold prefix restoration. The [open MFlashKV transport](https://github.com/MiniMax-AI/MFlashKV/blob/d9abc9d4d152347b2ddcc4bfca6352596f69c326/README.md) supplies accelerator-issued submit/finish on supported CUDA or Ascend 950 paths, not the full M4 planner or a proven 910B2 path. Late data still stalls attention.

**DeepInfer V4.1-Flash:** The [November 28 performance update](https://github.com/deepseek-ai/DeepInfer/blob/700814822b63fd04b73146b7deb346380cd90351/README.md#news) adds hugepage KV allocation on Ascend 950DT; that stack documents CANN 9.3. [FlashMLA](https://github.com/deepseek-ai/FlashMLA) separately documents V4.1 FP8/FP4 KV layouts and the September 30 packing compatibility break. The [deployment Q&A](https://github.com/deepseek-ai/DeepInfer/blob/700814822b63fd04b73146b7deb346380cd90351/doc/inference_deployment_qa.md#kv-cache-storage) describes a wider service than the public allocator and kernels. This 3FS path persists cross-turn block state; it does not page the disclosed live decode working set out of device memory. [Stack overview](../organizations/DeepSeek.md#ascend-full-stack-refresh-2026-11-26--28).

Follow [Mooncake](../organizations/Moonshot-Kimi.md), [DeepSeek](../organizations/DeepSeek.md) and [Alibaba](../organizations/Qwen-Alibaba.md) for production state placement and storage; compare the actual cache manager/connector contracts in the linked engines.

### DeepSeek production KV state and storage

[Deployment Q&A](https://github.com/deepseek-ai/DeepInfer/blob/700814822b63fd04b73146b7deb346380cd90351/doc/inference_deployment_qa.md#kv-cache-storage) documents the production GPU storage path. Open DeepInfer provides allocation/device operations, not the entire storage/control plane.

| State | Placement and semantics |
|---|---|
| In-flight block/state KV | Device memory owned by active engines. |
| Paged block KV (main KV + indexer K) | Dedicated 3FS SSD cluster; [10+2 erasure coding is provided by the file system](https://github.com/deepseek-ai/DeepInfer/blob/700814822b63fd04b73146b7deb346380cd90351/doc/inference_deployment_qa.md#L109-L113), not application-level replication. Any prefill engine can hit a prefix, reducing prefix-affinity constraints on routing and decoupling storage scaling/failure domains. |
| SWA KV | Local host memory; distributed directory for remote fetch; fixed StateBlock, persisted window separate from recomputed YOCO consumer state. Not stored on 3FS. |
| Bounded replay | [YOCO hit cap and replay](https://github.com/deepseek-ai/DeepInfer/blob/700814822b63fd04b73146b7deb346380cd90351/doc/inference_deployment_qa.md#L237-L245): for input length `L` the hit cap is `L − 134` (128-token window + 6 speculative backtracking slots). The candidate block hit is 128-token aligned; a missing SWA state causes a one-block fallback. Encoder replay reuses block KV unchanged and rebuilds approximate SWA state; decoder replay state is used only for decode and is not persisted. |
| I/O and compatibility | Metadata matching precedes routing; asynchronous fetch to host shared memory, per-layer swap-in overlaps forward (Q&A's GDR is GPU-specific). Deployment config, weights and user group identify cache compatibility; tokenizer/layout/value changes invalidate old cache. |

Retention: 72h agent / 7d chatbot. Compare reuse intervals, cache hit rate, storage cost, write/read traffic, TTFT and routing freedom. [Ascend paged KV load](https://github.com/deepseek-ai/DeepInfer/blob/700814822b63fd04b73146b7deb346380cd90351/deepinfer/model_executor/layers/tilelang_ops/asc/load_paged_kv_cache.py) exposes layout/stride/FP4 scale contract, not remote storage implementation. [Distributed topology](distributed-serving.md#deepseek-production-topology-parallelism-traffic-and-fleet-lifecycle).

**Companion problems:** [SAGE Workbench P/D](https://workbench.sage.org.ai/#/topics/pd-disaggregation) separates handoff, transfer tails and shared prefix reuse; the [SLO topic](https://workbench.sage.org.ai/#/topics/slo-inference-execution) adds restore, decode read bandwidth and client-visible timing.

## Foundations

| Paper | Venue | Representative affiliations | Why it matters |
|---|---|---|---|
| [Efficient Memory Management for Large Language Model Serving with PagedAttention](https://doi.org/10.1145/3600006.3613165) | SOSP 2023 | UC Berkeley · Stanford · UC San Diego | Paged KV Cache 与 vLLM；突破动态 KV 内存碎片和请求间复用。 |
| [Mooncake: Trading More Storage for Less Computation — A KVCache-centric Architecture for Serving LLM Chatbot](https://www.usenix.org/conference/fast25/presentation/qin) | FAST 2025 | Moonshot AI · Tsinghua University | 生产 KV Cache 共享与分离式存储，构建长上下文 Serving 数据路径。 |
| [vAttention: Dynamic Memory Management for Serving LLMs without PagedAttention](https://doi.org/10.1145/3669940.3707256) | ASPLOS 2025 | Microsoft Research · IISc | CUDA 虚拟内存实现 KV 虚拟连续、物理按需分配；PagedAttention 的替代。 |
| [Strata: Hierarchical Context Caching for Long Context Language Model Serving](https://www.usenix.org/conference/osdi26/presentation/xie-zhiqiang) | OSDI 2026 | Stanford · NVIDIA · collaborators | 解耦 GPU 与主机 KV 布局以合并 I/O；调度器处理冷加载中的并发命中并重叠加载与计算（SGLang，GPU）。 |

## Surveys

| Lens | Survey | Publication | Scope |
|---|---|---|---|
| Long-context CAP trade-offs | [The CAP Principle for LLM Serving: A Survey of Long-Context Large Language Model Serving](https://arxiv.org/abs/2405.11299) | arXiv 2024 (survey preprint) | Context/Accuracy/Performance 三目标及长上下文 Serving 的用户感知权衡；CAP 是研究分类与设计启发式，不是形式化不可能性定理。 |
| KV: token / model / systems | [A Survey on Large Language Model Acceleration based on KV Cache Management](https://openreview.net/forum?id=z3JZzu9EA3) | TMLR 2025 | HKUST/PolyU/HUST 等；比较 KV 选择、压缩、量化及系统管理；包含算法层。 |
| KV: system behavior | [Towards Efficient Large Language Model Serving: A Survey on System-Aware KV Cache Optimization](https://aclanthology.org/2026.findings-acl.1916/) | ACL Findings 2026 | 墨尔本大学/HUST；Temporal/Spatial/Structural 维度分析 Serving-time KV；排除重训型方法。 |

## Research directions (6)

Start from the failure mode. Each paper has one primary home; the smaller problem groups below separate semantic validity, resource ownership and exposed time rather than treating all cache hits or all offload as equivalent.

| Direction | Papers | First problem to inspect |
|---|---:|---|
| [Prefix & Session Reuse](#prefix--session-reuse-46) | 46 | [P1](#p1-find-the-right-prefix-and-preserve-its-identity) · [P2](#p2-repair-a-moved-or-edited-context) · [P3](#p3-keep-sessions-and-workflow-state-between-calls) |
| [Eviction, Compression & Quantization](#eviction-compression--quantization-60) | 60 | [C1](#c1-size-the-retained-working-set) · [C2](#c2-encode-the-retained-state-cheaply) · [C3](#c3-recover-quality-or-change-the-workload-contract) |
| [Sparse KV Retrieval](#sparse-kv-retrieval-20) | 20 | [S1](#s1-choose-what-to-retrieve-under-an-accuracy-budget) · [S2](#s2-supply-a-live-sparse-read-without-stalling) · [S3](#s3-reduce-prefill-work-without-changing-decode-inference-claims) |
| [Offloading & Tiered Storage](#offloading--tiered-storage-30) | 30 | [O1](#o1-restore-reusable-state-on-the-first-token-path) · [O2](#o2-feed-live-decode-history-or-move-attention-near-storage) · [O3](#o3-retain-idle-state-without-stalls-or-wear) |
| [Distributed KV Sharing & Transfer](#distributed-kv-sharing--transfer-18) | 18 | [D1](#d1-reuse-state-across-replicas-and-model-variants) · [D2](#d2-place-and-move-state-for-an-active-request) |
| [Paging & Cache Allocation](#paging--cache-allocation-7) | 7 | [A1](#a1-map-physical-pages-without-blocking-growth) · [A2](#a2-fit-other-data-and-stage-device-reads) |
| **Total** | **181** | |

## Papers (181)

### Prefix & Session Reuse (46)

#### P1 Find the right prefix and preserve its identity

真正可复用的语义前缀、命中率和需求暴露；输入重排必须另查语义是否保持。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [KaleidoKV: Rearranging Evidence for Efficient KV Cache Reuse in Offline RAG Inference](https://arxiv.org/abs/2611.19253) | arXiv 2026 (preprint) | 在已知离线 RAG Batch 中联合重排证据顺序、使用 Prefix Trie 增量规划并按依赖 Admission，减少相同文档的 Prefill 重算；作者四工作负载×四模型报最强对照约 1.24–1.75× 吞吐（含规划时间）。只适用于可重排证据且语义等价的离线 RAG。（KEEP_PREPRINT_EVIDENCED; REAL_ENGINE; AUTHOR_REPORTED） |
| 2024 | [Prompt Cache: Modular Attention Reuse for Low-Latency Inference](https://proceedings.mlsys.org/paper_files/paper/2024/hash/a66caa1703fe34705a4368c3014c1966-Abstract-Conference.html) | MLSys 2024 | 通过显式 Prompt Module 与位置约束实现跨请求 Attention State 复用，降低重复前缀处理。（KEEP_FOUNDATIONAL） |
| 2025 | [HotPrefix: Hotness-Aware KV Cache Scheduling for Efficient Prefix Sharing in LLM Inference Systems](https://doi.org/10.1145/3749168) | PACMMOD 2025 | 根据 Prefix 热度与缓存效益控制 KV Admission/Placement/Eviction，提高多请求共享 Prefix 的服务效率。 |
| 2025 | [TokenLake: A Unified Segment-level Prefix Cache Pool for Fine-grained Elastic Long-Context LLM Serving](https://arxiv.org/abs/2508.17219) | arXiv 2025 (preprint) | 把多请求 prefix cache 按段汇成统一池，用 heavy-hitter 感知的负载均衡做段级调度，并对池内 KV 去重与整理碎片，再以声明式缓存接口支撑弹性长上下文服务；吞吐最高提升 2.6 倍，缓存命中率提升约 2 倍。 |
| 2026 | [ContextPilot: Fast Long-Context Inference via Context Reuse](https://proceedings.mlsys.org/paper_files/paper/2026/hash/b0131b6ee02a00b03fc3320176fec8f5-Abstract-Conference.html) | MLSys 2026 | 通过跨请求 **Context Index + 对齐/去重 + 语境提示** 最大化可重用 Prefix KV，同时维持所测 RAG/Agent 长上下文任务质量；作者报告 Prefill Latency **最高降低 3×**，**不是**新 KV 无损语义等价证明或跨全部负载保证。**G0_ALIAS_RESOLVED**：2025 预印本 **RAGBoost** 与正式发表的 **ContextPilot** 使用 **同一 arXiv ID [2511.03475](https://arxiv.org/abs/2511.03475)**、同一作者团队和 [正式作者代码](https://github.com/EfficientContext/ContextPilot)；**只计一次**，不能将旧标题再次准入。**AUTHOR_REPORTED / NOT_REPRODUCED**。 |
| 2026 | [Prefix-Cache-Aware Data Reordering for LLM-Augmented Database Analytics](https://proceedings.mlr.press/v306/li26gn.html) | ICML 2026 | SOLO 基于 Prefix Radix Tree 同构关系重排行列 Prompt，让 LLM 增强型数据库分析更容易命中 Prefix KV Cache；有实测 Prefill 吞吐和规划开销。 |

#### P2 Repair a moved or edited context

位置变化、跨块依赖与混合状态可能不再满足精确复用。读 CacheBlend、HYPIC 与 CacheWeave，比较恢复质量和额外重算。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2025 | [Cache-Craft: Managing Chunk-Caches for Efficient Retrieval-Augmented Generation](https://doi.org/10.1145/3725273) | PACMMOD 2025 | 跨 RAG Query 复用非连续 Chunk KV，按位置与依赖修正少量重计算，结合 Cache Admission/Eviction 控制质量。 |
| 2025 | [CacheBlend: Fast Large Language Model Serving for RAG with Cached Knowledge Fusion](https://doi.org/10.1145/3689031.3696098) | EuroSys 2025 | 支持非连续知识块 KV 复用，降低 RAG 请求的 Prefill 重计算。（KEEP_FOUNDATIONAL） |
| 2025 | [DepCache: A KV Cache Management Framework for GraphRAG with Dependency Attention](https://doi.org/10.1145/3769778) | PACMMOD 2025 | 针对 GraphRAG 文本/依赖图的 Cache 组织与 Dependency Attention 复用，减少多跳生成的重复 Prefill。 |
| 2026 | [AdaCache: Adaptive Caching and Context Augmentation for Efficient LLM Serving](https://iclr.cc/virtual/2026/poster/10010915) | ICLR 2026 | AdaCache 把缓存感知的部分重计算与自适应检索深度结合用于 RAG serving，在保留生成质量的同时减少长输入的冗余处理 |
| 2026 | [AdapShot: Adaptive Many-Shot In-Context Learning with Semantic-Aware KV Cache Reuse](https://aclanthology.org/2026.acl-long.1990/) | ACL 2026 | 按输出熵调整 ICL shots 并做语义/位置对齐和 RoPE 重编码；作者在 8×910B2 评估，选取 shots 本身改变了上下文，质量数字不是任意前缀语义等价。 |
| 2026 | [CacheSlide: Unlocking Cross Position-Aware KV Cache Reuse for Accelerating LLM Serving](https://www.usenix.org/conference/fast26/presentation/liu-yang) | FAST 2026 | 识别 Agent Prompt 中相对位置不变的可复用片段，用 Chunk Positional Encoding 与修正 Attention 处理位置漂移。 |
| 2026 | [From Prefix Cache to Fusion RAG Cache: Accelerating LLM Inference in Retrieval-Augmented Generation](https://doi.org/10.1145/3786655) | Proc. ACM Manag. Data 2026 (SIGMOD) | 在离线阶段注入跨块上下文、在线选择注意力关键点重算；OpenPangu-1B 的 TriviaQA 只是早期任务质量验证，不能推出 Ascend serving 加速。 |
| 2026 | [HYPIC: Position-Independent Caching for Hybrid-Attention LLM Serving](https://arxiv.org/abs/2607.01299v3) | arXiv 2026 (preprint) | 缓存线性层的逐段状态变换，再组合 recurrent 状态；全注意力层仍做边界选择/修补，不能把递推组合的有效性外推到任意 dense 拼接。作者在 8×H20-3e 实验中报告任务和时延。 |
| 2026 | [KVEraser: Learning to Steer KV Cache for Efficient Localized Context Erasing](https://arxiv.org/abs/2606.17034) | arXiv 2026 (preprint) | 对已缓存对话局部删除执行 Learned KV State Steering，复用未受影响的后缀状态而非全量重 Prefill；报告 1K–32K 上下文的实际延迟与质量权衡。 |
| 2026 | [LazyAttention: Efficient Retrieval-Augmented Generation with Deferred Positional Encoding](https://proceedings.mlr.press/v306/xia26f.html) | ICML 2026 | 将位置编码调整下推到 Attention Kernel，实现零拷贝非前缀 KV 复用。 |
| 2026 | [LRAgent: Efficient KV Cache Sharing for Multi-LoRA LLM Agents](https://proceedings.mlr.press/v306/jeon26b.html) | ICML 2026 | 在不同 LoRA Agent 之间复用底座 KV，仅保存低秩 Adapter 增量，利用 Flash-LoRA-Attention 避免恢复全维物化；TTFT/吞吐和精度均有作者评估。 |
| 2026 | [MAC-Attention: a Match--Amend--Complete scheme for fast and accurate attention computation](https://proceedings.mlsys.org/paper_files/paper/2026/hash/7398289396de403d7d0505ed791e704a-Abstract-Conference.html) | MLSys 2026 | 对相似 Query 的 Attention 结果进行 Match/Amend/Complete 修正与合并，在不丢弃 KV 的情况下复用计算。 |
| 2026 | [MiniPIC: Flexible Position-Independent Caching in <100LOC](https://arxiv.org/abs/2606.13126) | arXiv 2026 (preprint) | vLLM 缓存未旋转 Key，算 Attention 时才应用对应 RoPE，并增加 Span Separator/Prompt Depend 等用户 KV 复用原语；在 2WikiMultihopQA 实测 Prefill 吞吐/TTFT。 |
| 2026 | [Models Take Notes at Prefill: KV Cache Can Be Editable and Composable](https://arxiv.org/abs/2606.17107) | arXiv 2026 (preprint) | 将 Prefill KV 解释为可编辑、可 RoPE 重定位的结构化 Notes，利用 Append-only Erratum 和预编译 Segment 复用，提供可执行 KV Editing/Composition 实现及在线 vLLM P90 TTFT、跨模型质量对照；极端收益须结合所选重算基线理解。 |
| 2026 | [RelayCaching: Accelerating LLM Collaboration via Decoding KV Cache Reuse](https://proceedings.mlr.press/v306/geng26a.html) | ICML 2026 | 跨 Agent 重用前一阶段 Decode KV，并局部修正 Prefill 差异。 |
| 2026 | [SpecCache: Speculative KV Cache Reuse for Efficient RAG Serving](https://aclanthology.org/2026.acl-long.859/) | ACL 2026 | 以轻量 Draft Model 深层隐状态选出需重算的 RAG KV Token，在近似 Cache Reuse 中权衡 TTFT、吞吐与答案质量；论文报告实测推理效率，需核验评测部署范围。 |
| 2026 | [SubGCache: Accelerating Graph-based RAG with Subgraph-level KV Cache](https://doi.org/10.1609/aaai.v40i41.40827) | AAAI 2026 (full paper) | 用 Graph RAG 子图 Embedding 聚类并为代表子图预计算 KV，跨相似检索子图复用以减少重复 Prefill；作者在三个数据集、多个 LLM 上报告最高 6.68× **TTFT 降低**并比较生成质量。这里复用的是相似而非完全相同的上下文，**APPROXIMATE_QUALITY_CHECKED**；该效果不证明一般 Prompt 的 Exact Prefix 命中、在线 P95、Goodput 或不同检索图的语义等价，基线待严格审计。 |
| 2026 | [TokenDance: Scaling Multi-Agent LLM Serving via Collective KV Cache Sharing](https://arxiv.org/abs/2604.03143) | arXiv 2026 (preprint) | 抓住多 Agent Round 的 All-Gather 输出模式，以跨 Agent Collective KV Reuse 和 Master-Mirror 稀疏 Delta 消除重复 Prefix；GenerativeAgents/AgentSociety 测量并发 Agent、KV 容量与 Prefill。 |
| 2026 | [CacheSmith: Accurate RAG Serving under Latency SLOs with Adaptive KV Reuse](https://arxiv.org/abs/2610.18925) | arXiv 2026-10-13 (preprint) | RAG Chunk KV 的跨 Chunk Attention 缺失通过 **WarmUp/Probe/Patch** 可调重计算修复；按 Batch Budget/Deadline 和质量预测动态分配覆盖率。作者以 **vLLM 0.10.2** 在 RTX PRO 6000 96GB (1×/2×)、Llama-3.1-8B/Qwen3-32B、EPYC 9554 与 PCIe5 NVMe，分别对照 CacheBlend / EPIC / ProphetKV / FusionRAG、Full Reuse / Full Prefill / BestStatic，报告 4 任务 × 多到达率中 **Quality-gated SLO Attainment 最多提升 27.5%（作者表述，非未经确认的百分点）**。**Query/Context signal 采用作者自行编写的未优化 Triton Kernel，可能对其他方法不利；作者实现未独立发布/复现，Chunk 预计算数据可能高达数百 GB，不是严格数值等价**。(KEEP_STRICT; REAL_GPU_AUTHOR_REPORTED; APPROXIMATE_QUALITY_CHECKED; ARTIFACT_UNVERIFIED) |
| 2026 | [RaReCache: Bridging the Gap in Cross-Model KV Cache Reuse via Rank Disagreement-based Selective Recomputation](https://arxiv.org/abs/2610.11358) | arXiv 2026 (preprint) | 在不同规模的同族模型间用 Linear KV Mapping 加 Rank-disagreement 定位关键 Tokens，仅对部分位置由大模型重新 Prefill；作者 Qwen3/Llama 实机在线实验。**APPROXIMATE_QUALITY / MODEL_PAIR_SPECIFIC / SELECTIVE_RECOMPUTE**：23× 参数差情况下仅重算 30% 保留部分任务 95–99% 目标精度，不是精确 Cache 等价或无损提升。 |
| 2026 | [Budgeted KV-Cache Repair for Evolving Contexts](https://arxiv.org/abs/2610.17338) | arXiv 2026 (preprint; Oct 12) | 对 Agent Context 删改后的被污染 KV 后缀，按 Semantic Unit 的 Relevance 分配部分 Recompute Budget，通过 Layer-packed Executor 合并不连续位置的刷新；五种模型和四类 Multi-hop QA 下，5% 后缀预算达到接近 Full Recompute 的任务质量，作者报告 Executor 相对逐 Interval 刷新最多 16.1×。**APPROXIMATE_BEHAVIOR / TASK_QUALITY_NOT_EXACT_KV_EQUIVALENCE**；16.1× 是 Refresh Executor 而非端到端 Serving。（KEEP_STRICT；NOT_REPRODUCED） |
| 2026 | [LatentRemedy: Efficient Remedy for Non-Prefix KV Cache Reuse in Multi-Agent Systems](https://arxiv.org/abs/2610.18014) | arXiv 2026 (preprint; Oct 13; [code](https://github.com/chenzhwsysu57/kvreuse)) | 跨冲突 Agent 复用非 Prefix KV 时，基于目标前缀隐藏状态生成少量 Task-conditioned Latent Tokens，对已污染 Cache 做语义校正，MLP 由 Full-prefill Distillation 训练；作者报告冲突任务质量优于 Selective Recomputation/Offset Calibration，同时长 Cache 的 TTFT 接近直接复用。**TRAINED_ADAPTER / MODEL_OUTPUT_NOT_EQUIVALENT / USER_TASK_DEPENDENT**，不是无损跨模型缓存共享。（KEEP_ADJACENT；AUTHOR_CODE；NOT_REPRODUCED） |
| 2026 | [A3: Attention-Aware Accurate KV Cache Fusion for Fast Large Language Model Serving](https://aclanthology.org/2026.emnlp-main.113/) | EMNLP 2026 Main (ACL Anthology) | 长 Context/RAG Chunk 直接复用旧 KV 时遗漏本轮问题的因果条件；A3 根据 Query-relevant Chunk 选择性 **Recompute/Fuse 预计算 KV**，避免均匀重算与错误位置更新。作者多个任务/模型对照五方法报告 **TTFT 最多约 2× 加快**，同时有相竞争的任务质量。**APPROXIMATE_CACHE_FUSION / QUERY_DEPENDENT / NOT_STRICT_OUTPUT_EQUIVALENCE / NO_INDEPENDENT_REPRODUCTION**；不能当作任意 Prompt 的无损 Prefix Reuse。（KEEP_STRICT） |
| 2026 | [DARIC: A Position-Independent KV Cache Reuse System with Distribution-Aware Recomputation](https://arxiv.org/abs/2611.09109) | arXiv 2026 (Nov 6 preprint; author states SIGMOD 2027 accepted, proceedings unverified) | 利用跨 Chunk Attention Distribution 选择性 **Partial Recomputation**，并以 **Redis Radix Index + GPU/Host/Disk Offload + vLLM Connector** 集成带位置偏移的 PIC KV 复用。作者 **4×H20 96GiB、vLLM0.11.0、Mistral7B/Qwen3-32B/Llama3.3-70B 等、LongBench/Function-call/SWE-bench Agentic、同步与异步** 对 Full Recompute、Full Reuse、CacheBlend 和 EPIC，控制每 Chunk 预算并报告 Quality/TTFT/Input Throughput。**PIC 改变数值/质量，不是 Exact Prefix Cache；基线 CacheBlend 在部分模型需加大重算预算；REAL_GPU / AUTHOR_REPORTED / NOT_REPRODUCED**。（KEEP_STRICT） |
| 2026 | [CacheWeave: Learning to Recompute for Efficient Position-Independent KV Caching](https://arxiv.org/abs/2611.01735) | arXiv 2026 | **PIC Backbone Adaptation → Oracle-trained Block Selector → GPU Resident Selection/Partial Recompute**，通过 Shared+Private KV Blocks 避免独立 Chunk 计算造成不可恢复的跨 Chunk Attention Loss。作者在 **Qwen3-4B/32B、Gemma4-12B、HotpotQA/MuSiQue/2Wiki 与 Agent 任务** 报相对 CacheBlend/ProphetKV 质量优势、32-token Block TTFT 改善，峰值 SLO Goodput 最高 **7.8×**；**必须训练/适配 Backbone 和 Selector，5% Recompute Budget 下仍相对 Full Prefill 有 Quality Loss，非原权重直接 Drop-in 或 Lossless Cache**。**KEEP_PREPRINT_EVIDENCED / REAL_SERVING_AUTHOR_REPORTED / QUALITY_CHANGED / NOT_REPRODUCED**。 |
| 2026 | [Using Span Queries to Optimize Cache and Attention Locality](https://proceedings.mlsys.org/paper_files/paper/2026/hash/f5d77f1e501e0496377d8b68c8e81a48-Abstract-Conference.html) | MLSys 2026 | 以显式输入 span 依赖与同级可交换契约支持重排和非前缀复用，CIDRA 管理复用后的 RoPE；改变的是 API/依赖合同，不能对任意 causal prompt 重排。 |

#### P3 Keep sessions and workflow state between calls

保留时间、工具回流、显存/主机驻留与业务语义相互约束；整条轨迹达标和单次 TTFT 不同。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Rethinking KV Cache Eviction for Agentic LLM Serving](https://arxiv.org/abs/2611.00391) | arXiv 2026 (Nov issue, submitted Oct 30) | Penelope 用历史头部优先驱逐和存活后缀连接管理跨调用状态；决策对象是可复用生命周期，不是改变 live attention 的 KV 表示。按会话 SLO/重算和同模型复用条件判断。 |
| 2026 | [Intent-Aware Caching for Efficient LLM Serving](https://arxiv.org/abs/2611.09715) | arXiv 2026 (preprint, Nov 6) | 估计意图和条件回流时间来保留可精确复用的状态，在 radix 状态压力下改变保留顺序；不是对活跃 attention KV 的低比特表示或 token 裁剪。 |
| 2024 | [Cost-Efficient Large Language Model Serving for Multi-turn Conversations with CachedAttention](https://www.usenix.org/conference/atc24/presentation/gao-bin-cost) | USENIX ATC 2024 | CachedAttention 以跨会话分层 KV 持久化、逐层异步预取和 Scheduler-aware Eviction 降低多轮 Prefill 重算。（KEEP_FOUNDATIONAL） |
| 2025 | [Accelerating LLM Serving for Multi-turn Dialogues with Efficient Resource Management](https://doi.org/10.1145/3676641.3716245) | ASPLOS 2025 | FlashGen 面向多轮会话在 GPU/CPU/SSD 三层保留与搬运 KV Cache，并重排请求降低跨轮 Prefill 重计算。 |
| 2025 | [Marconi: Prefix Caching for the Era of Hybrid LLMs](https://proceedings.mlsys.org/paper_files/paper/2025/hash/7c180af017258d239bac6248d1eb26ac-Abstract-Conference.html) | MLSys 2025 | 针对 Attention+SSM 共同维护的状态建立收益感知 Cache Admission/Eviction。 |
| 2025 | [Stateful Large Language Model Serving with Pensieve](https://doi.org/10.1145/3689031.3696086) | EuroSys 2025 | 面向会话延续的状态管理与复用，避免每轮请求重复加载/重算上下文。 |
| 2025 | [TokenCake: A KV-Cache-centric Serving Framework for LLM-based Multi-Agent Applications](https://arxiv.org/abs/2510.18586) | arXiv 2025 (updated 2026; NOT 2027 proceedings) | 以 Agent DAG 的 Critical Path/Tool-call Stalls 驱动 KV Spatial Partition、Event-triggered Offload 与预测性 Upload；在多 Agent Workload 和公开 vLLM Integration 比较 JCT 与显存利用率。 |
| 2026 | [CacheWise: Understanding Workloads and Optimizing KVCache Management for Efficiently Serving LLM Coding Agents](https://arxiv.org/abs/2606.16824) | arXiv 2026 (preprint) | CacheWise 针对 Coding Agent **LLM↔Tool 长会话**采集真实 Session Trace，使用 Prefix-aware Scheduling 与 Tool-call Metadata 预测下一次 KV Reuse，进行 Reuse-aware Eviction（vLLM 实现）。作者报告 KV Eviction 减少 **2–2.6×**、完整 Agent **Session Completion Time 最多 3.5× 改善**；**AGENT_TRACE_SPECIFIC / SESSION_METRIC_NOT_TPOT / AUTHOR_REPORTED / NOT_REPRODUCED**，不代表单次 Decode Kernel 提速。 |
| 2026 | [EpiCache: Episodic KV Cache Management for Long-Term Conversation on Resource-Constrained Environments](https://proceedings.mlr.press/v306/kim26ag.html) | ICML 2026 | Block-wise Prefill 限制多轮长对话的峰值 KV Cache，按 Topic Episode 进行缓存驱逐；报告准确率、峰值显存和延迟，非生产 vLLM Goodput 证据。 |
| 2026 | [KEEP: A KV-Cache-Centric Memory Management System for Efficient Embodied Planning](https://arxiv.org/abs/2602.23592) | arXiv 2026 (preprint) | 对 Embodied Planning 的静态/动态记忆分组缓存 KV，以 Multi-hop 局部重算和 Layer-balanced Loading 避免失效/流水失衡；有代码和 ALFRED 真实推理实验，对比 CacheBlend 的 TTFT 与任务成功率。 |
| 2026 | [VLMCache: Efficient On-Device Vision-Language Model Inference](https://doi.org/10.1145/3745756.3809243) | MobiSys 2026 | 将稳定视觉区域编码为可复用 KV Prefix，对动态前景重算后以 Isolate-then-fuse 保留 Attention 与位置一致性。（KEEP_ADJACENT） |
| 2026 | [Efficient Serving for Dynamic Agent Workflows with Prediction-based KV-Cache Management (PBKV)](https://arxiv.org/abs/2605.06472) | NeurIPS 2026 (author-confirmed; proceedings pending) | 对动态 Agent DAG 融合历史调用与当前上下文预测后续 Agent Invocation，估计 Prefix KV 再用概率并保守地 Evict/Prefetch；作者在三种 Workflows 评测，相比 LRU 最高 1.85×、相比静态工作流的 KVFlow 最高 1.26×（**不同对比负载，不能混称**）。公开可复现 Serving 代码与 Ascend 收益未核验。(KEEP_STRICT; AUTHOR_REPORTED; ARTIFACT_UNVERIFIED) |
| 2026 | [Cache Engineering for Agents (AKV)](https://arxiv.org/abs/2610.28577) | arXiv 2026-10-20 (preprint) | **Cache Engineering Contract**：Agent 执行逻辑轨迹不变，主动 `drop` 已失去价值的历史 KV、`repos` 调整保留 Key 的位置编码；同一 Token Prefix 在不同操作历史下可对应**不同 KV State**，因此 SGLang Engine 使用 Operation-aware Radix Tree + Drop-aware Eviction + Segment-batch Restoration。公开 [AKV Agent & Serving 源码](https://github.com/thu-nics/AKV)，作者用 **SGLang v0.5.20 / 8×A800 BF16 / GPT-OSS-120B（Prefill TP4 + Decode TP4）** 测量 SWE-bench Verified：峰值配置时 AKV Concurrency=14 对比 Standard=12，**P95 Request Latency 1.51× 较低、Output Throughput 1.18×**；Agent Bench 平均准确率 +1.7 points、估算 API-equivalent Cost −27.7% 均来自**策略与 KV 表示改变**，不是严格 Exact-Output / 相同并发下的透明 Serving 加速。需核 Repos 的 Position Semantics 和版本移植。(KEEP_STRICT; REAL_GPU_AUTHOR_REPORTED; PUBLIC_ARTIFACT; APPROXIMATE_MODEL_BEHAVIOR; DIFFERENT_OPTIMAL_CONCURRENCY) |
| 2026 | [MORTIS: Compiler-Guided KV-Cache Management for LLM Agent Programs](https://arxiv.org/abs/2611.08638) | arXiv 2026 (Nov 5 preprint, cs.OS) | **Jac/byLLM Typed LLM Call Program** 的静态数据流/变量生命周期分析产出 Agent Descriptor + Workflow Automaton；跨 Call-site **Re-layout Prompt Components** 暴露 Prefix Share，再以 **PLANNED / UNCLASSIFIED / TRANSIENT / RETIRED Cache Bands** 和 Arrival-time 预测执行 Retain/Evict/Prefetch。作者在 **SGLang0.5.10.post1、1×A40、Qwen3-32B-AWQ、GPU15GB + CPU25GB KV Pool** 的 HoVer/HumanEval/BFCL/FinanceBench 四种 Agent、混合负载中对 SGLang/CacheScout/Continuum/KVFlow/Static Adapter 报 **geomean JCT 1.45×、Prompt-token Throughput 1.49×**。**仅适用于可由 Typed Call 编译并允许语义安全 Prompt 重排的 Agent 程序，部分低负载收益来自 Layout 非 Eviction，不能推广到任意 API Agent Prompt**。**REAL_GPU / PROGRAM_SEMANTICS_CONTRACT / AUTHOR_REPORTED / NOT_REPRODUCED**。（KEEP_STRICT） |

### Eviction, Compression & Quantization (60)

#### C1 Size the retained working set

一次分类永久丢弃与可召回机制不同；长输出分布漂移时回访旧信息。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [SideQuest: Model-Driven KV Cache Management for Long-Horizon Agentic Workloads](https://proceedings.colm.cc/paper_files/paper/2026/file/ed4c38fe7899d3653acf39b2102af8ba-Paper-Conference.pdf) | COLM 2026 | 在辅助推理线程对长程浏览 Agent 的工具响应做 KV 驱逐，改变保留的信息，不是精确 prefix 命中；作者以 LoRA 适配的决策模型及任务质量评估支撑。 |
| 2026 | [RoCoKV: Accelerating LLM Inference Serving through Uncertainty and Redundancy Aware KV Cache Compression](https://arxiv.org/abs/2611.25433) | arXiv 2026 (preprint) | 面向长推理 Chain 中不确定性与重复 Token 联合选择 KV 保留项，并将压缩流程融合进 vLLM/Paged KV 解码路径；作者在所测 R1 Distill 配置中报告吞吐增益并有精度检查。**压缩有近似语义风险，不等于无损原始 KV 复用**。（KEEP_PREPRINT_EVIDENCED; REAL_GPU; APPROXIMATE_KV） |
| 2023 | [H2O: Heavy-Hitter Oracle for Efficient Generative Inference of Large Language Models](https://proceedings.neurips.cc/paper_files/paper/2023/hash/6ceefa7b15572587b78ecfcebb2827f8-Abstract-Conference.html) | NeurIPS 2023 | 基于注意力重尾分布识别 Heavy-Hitter KV，并与 Recent Token 构建高效保留策略。（KEEP_FOUNDATIONAL） |
| 2024 | [ArkVale: Efficient Generative LLM Inference with Recallable Key-Value Eviction](https://proceedings.neurips.cc/paper_files/paper/2024/hash/cd4b49379efac6e84186a3ffce108c37-Abstract-Conference.html) | NeurIPS 2024 | 把 KV 驱逐做成可召回的两级结构：由注意力分数与近期性共同决定哪些 KV 常驻显存，被换出的部分以低精度副本留在低成本存储，需要时按需重建，从而在长上下文生成中同时压住显存占用与重算开销。 |
| 2024 | [Efficient Streaming Language Models with Attention Sinks](https://openreview.net/forum?id=NG7sS51zVF) | ICLR 2024 | Attention Sinks + 滑动窗口缓存使长流式生成无需反复重计算完整上下文。（KEEP_FOUNDATIONAL） |
| 2024 | [Keyformer: KV Cache reduction through key tokens selection for Efficient Generative Inference](https://proceedings.mlsys.org/paper_files/paper/2024/hash/48fecef47b19fe501d27d338b6d52582-Abstract-Conference.html) | MLSys 2024 | 以关键 Token 选择压缩 KV 访存；同时评估生成性能与质量，属于近似状态保留而非精确缓存。 |
| 2024 | [SnapKV: LLM Knows What You are Looking for Before Generation](https://proceedings.neurips.cc/paper_files/paper/2024/hash/28ab418242603e0f7323e54185d19bde-Abstract-Conference.html) | NeurIPS 2024 | 通过观察窗口中的 Head-specific 重要位置，压缩未来 Decode 要保留的 KV。（KEEP_FOUNDATIONAL） |
| 2025 | [ChunkKV: Semantic-Preserving KV Cache Compression for Efficient Long-Context LLM Inference](https://proceedings.neurips.cc/paper_files/paper/2025/hash/2987f911151b39cd3a1761e212319e8e-Abstract-Conference.html) | NeurIPS 2025 | 以语义完整 Chunk 作为 KV 保留单元，并复用跨层保留索引。 |
| 2025 | [EVICPRESS: Joint KV-Cache Compression and Eviction for Efficient LLM Serving](https://arxiv.org/abs/2512.14946) | arXiv 2025 (preprint) | 使用联合 Delay/Quality Utility 决定每条 KV Cache 的 Compress/Evict 与 DRAM/SSD Placement，并在 12 数据集、5 模型上对照同精度下的 TTFT；不是仅测压缩率。 |
| 2025 | [PyramidKV: Dynamic KV Cache Compression based on Pyramidal Information Funneling](https://www.microsoft.com/en-us/research/publication/pyramidkv-dynamic-kv-cache-compression-based-on-pyramidal-information-funneling/) | COLM 2025 | 以分层信息汇聚规律分配不同层的 KV Budget，避免统一保留比例的低效。 |
| 2025 | [RefreshKV: Updating Small KV Cache During Long-form Generation](https://aclanthology.org/2025.acl-long.1211/) | ACL 2025 | 保留完整 backing KV 周期性刷新小型活跃子集，避免长输出持续使用过时选择；作者 A100 结果须区分每步活跃访问字节与总存储容量。 |
| 2025 | [SmallKV: Small Model Assisted Compensation of KV Cache Compression for Efficient LLM Inference](https://papers.neurips.cc/paper_files/paper/2025/hash/45790132b9f91b5787232e1cbe0712fc-Abstract-Conference.html) | NeurIPS 2025 | 利用小模型 Attention 估计补偿大模型 KV Eviction 的 Saliency Shift 与边缘信息损失，并报告长序列质量与真实吞吐基线对照。 |
| 2026 | [BeaconKV: Key-Value Cache Compression Guided by Beacon Queries for Efficient Large Reasoning Model Inference](https://proceedings.mlr.press/v306/kim26af.html) | ICML 2026 (PMLR 306) | 长 CoT 的 Thought Revisiting Tokens 会回访远历史；用少量代表性 **Beacon Queries** 近似预测未来重访位置，而非仅按当前 Query Attention Score 裁剪 KV。作者在四种 LRM 与推理任务中报告最多 5.8× KV 容量降低、4.3× 吞吐提升（**不同任务/配置下的最高值**）；质量为近似保持，不是逐 Token 无损等价或任何 Serving 负载的通用增益。（AUTHOR_REPORTED；APPROXIMATE_KV；NOT_REPRODUCED） |
| 2026 | [Cache What Lasts: Token Retention for Memory-Bounded KV Cache in LLMs](https://proceedings.iclr.cc/paper_files/paper/2026/hash/c3887741ee4e655494770be95303383f-Abstract-Conference.html) | ICLR 2026 | TRIM-KV 以蒸馏得到的逐 Token Retention Gate 和时间衰减分数管理容量受限 KV Cache；作者评测长推理/长上下文质量，尚不能据此声称生产 Serving Goodput 提升。 |
| 2026 | [ContrastKV: Robust KV Cache Eviction via Contrastive Signal Fusion for Multi-Query Generalization](https://aclanthology.org/2026.acl-long.417/) | ACL 2026 | 面向同一知识库多 Query 的 Prefix KV Eviction，融合语义/结构对比信号和跨 Head/Layer 的 Score，在 20% KV 预算下报告质量保留与 Decode Latency；未核实在线 vLLM 工作负载。 |
| 2026 | [CriticalKV: Optimizing KV Cache Eviction from an Output Perturbation Perspective](https://proceedings.mlr.press/v306/feng26j.html) | ICML 2026 | 以 Attention Output Perturbation 约束修正仅按 Attention Weight 选择 KV 的不足；正式出版题名 CriticalKV，作者评估多种 Eviction 基线，非 Serving 端到端认证。 |
| 2026 | [DefensiveKV: Taming the Fragility of KV Cache Eviction in LLM Inference](https://openreview.net/forum?id=nJgS06sX3O) | ICLR 2026 | 针对固定重要 KV 子集的 **Stability Assumption** 可能被极端注意力分布破坏：在 **CriticalKV/Ada-CriticalKV** 的 Value-norm 辅助评分上，将均值聚合替换为 Worst-case Defensive Aggregation，并扩展 Layer-wise Budget（Layer-DefensiveKV）。作者在 **20% KV Budget** 上报告相对所测最强基线的**答案质量损失减少 2.3× / 4.3×**，**不是 Serving Latency 加速**。与 [ICML 2026 CriticalKV](https://proceedings.mlr.press/v306/feng26j.html) 是**不同增量机制的两篇正式论文**，虽有作者/代码复用；[官方实现](https://github.com/FFY0/DefensiveKV) 基于 NVIDIA KVPRESS。**G0_CONFIRMED / EVICTION_QUALITY_ONLY / NOT_VLLM_E2E / NOT_REPRODUCED**。（KEEP_ADJACENT） |
| 2026 | [FlexiCache: Leveraging Temporal Stability of Attention Heads for Efficient KV Cache Management](https://proceedings.mlsys.org/paper_files/paper/2026/hash/94bcb01789fccf15afe2764d8fe0f40e-Abstract-Conference.html) | MLSys 2026 | FlexiCache 利用 attention head 重要性的时间稳定性动态管理 KV cache，减少长上下文生成中不必要的保留和加载 |
| 2026 | [ForesightKV: Optimizing KV Cache Eviction for Reasoning Models by Learning Long-Term Contribution](https://proceedings.mlr.press/v306/dong26h.html) | ICML 2026 | 将 Future Attention Utility 蒸馏为排序策略，再用 GRPO 优化 Reasoning KV Eviction；代码公开，AIME 准确率评测与在线并发 Serving Goodput 应分开解读。 |
| 2026 | [IndexMem: Learned KV-Cache Eviction with Latent Memory for Long-Context LLM Inference](https://proceedings.mlr.press/v306/yang26p.html) | ICML 2026 | 学习 KV 重要性并以潜空间记忆补偿淘汰后的信息丢失。 |
| 2026 | [LookaheadKV: Fast and Accurate KV Cache Eviction by Glimpsing into the Future without Generation](https://proceedings.iclr.cc/paper_files/paper/2026/hash/746222c1871d3fa7a94bdacabc34e26c-Abstract-Conference.html) | ICLR 2026 | 通过轻量预测未来 Token 重要性决定缓存淘汰，无需试生成。 |
| 2026 | [OBCache: Optimal Brain KV Cache Pruning for Efficient Long-Context LLM Inference](https://icml.cc/virtual/2026/poster/62607) | ICML 2026 | OBCache（ICML 2026）把 optimal brain 的剪枝思想迁移到 KV cache，按其重要性评估并剪除低贡献的 KV 条目，在长上下文推理中同时削减 KV 显存与 attention 计算量，并尽量保持生成质量 |
| 2026 | [Predicting Future Utility: Global Combinatorial Optimization for Task-Agnostic KV Cache Eviction](https://proceedings.mlr.press/v306/tang26i.html) | ICML 2026 (PMLR 306) | LU-KV 针对不同 Attention Heads 的长期效用差异，用凸包松弛与贪心优化分配 KV Budget，并通过离线 Profiling/在线预算查表结合 SnapKV、KeyDiff、EA；作者报告 LongBench/RULER 的缓存、精度和延迟权衡。正式论文身份已核对；Serving Goodput 与 Baseline 公平性仍待严格复审。 |
| 2026 | [ReST-KV: Robust KV Cache Eviction with Layer-wise Output Reconstruction and Spatial-Temporal Smoothing](https://proceedings.iclr.cc/paper_files/paper/2026/hash/8be9c134bb193d8bd3827d4df8488228-Abstract-Conference.html) | ICLR 2026 | 优化 KV 驱逐后 Layer Output Reconstruction Error，并以时空平滑稳定选择；作者报告长上下文质量及 128K Decode Latency，完整 vLLM 端到端路径待审。 |
| 2026 | [TriAttention: Efficient Long Reasoning with Trigonometric KV Compression](https://proceedings.mlr.press/v306/mao26e.html) | ICML 2026 | 利用三角结构筛选长 Reasoning Trace 的高价值 KV。 |
| 2025 | [DuoAttention: Efficient Long-Context LLM Inference with Retrieval and Streaming Heads](https://proceedings.iclr.cc/paper_files/paper/2025/hash/5c1ddd2e59df46fd2aa85c833b1b36ed-Abstract-Conference.html) | ICLR 2025 | 通过优化辨别 Retrieval Heads 与 Streaming Heads，仅为前者保留完整 KV，后者存 Sink+Recent 常量窗口；[作者代码](https://github.com/mit-han-lab/duo-attention) + A100，MHA/GQA Cache Memory 最高 2.55×/1.67× 降低，Decode 最高 2.18×/1.50×；LongBench/NIAH 质量权衡，**非 Dense Attention 数值/输出完全等价**。属于重要混合 Head KV 机制，不重复 QServe 首页锚点。（KEEP_STRICT; ICLR_PROCEEDINGS; REAL_A100; PUBLIC_CODE; APPROXIMATE_QUALITY_CHECKED） |
| 2026 | [DropKV: Decoupling Residual-Output Perturbation for Near-Optimal KV-Cache Eviction](https://arxiv.org/abs/2610.22130) | arXiv 2026 (preprint; Oct 15; conference-track identity not inferred) | 通过独立 Token 的 Residual-output Perturbation Scoring 将联合 Eviction 近似问题可解化，在论文 Cone Condition 下给出近似保证；融合 Triton Scorer 避免全 Attention Matrix 物化。作者报告 Scoring Kernel 19.8× 与**匹配 Batch Prefill** 最多 9.9% E2E 改善，RULER/LongBench 同预算质量对照；**APPROXIMATE_KV_EVICTION / NOT_FULL_ONLINE_SERVING_9.9PCT**。（KEEP_STRICT；NOT_REPRODUCED） |
| 2026 | [KV Admission: Learning What to Write for Efficient Long-Context LLM Inference](https://aclanthology.org/2026.emnlp-main.1063/) | EMNLP 2026 Main (ACL Anthology; [code](https://github.com/EMCLab-Sinica/WG-KV)) | 将 KV 管理前移至 **Admission 而非事后 Selection/Eviction**：WG-KV 学习预测 Token 在写入 Cache 前的长期价值，拒绝低效 Token，同时保留小型 Global KV 与 Sliding Local Cache，以减小长上下文 Prefill/Decode 带宽和容量。**TRAINED_WRITE_GATE / MODEL_BEHAVIOR_APPROXIMATE / NO_LOSSLESS_KV_EQUIVALENCE / NOT_REPRODUCED**；正式论文声明真实推理性能收益但官方摘要无足够统一倍数，未写虚构 speedup。（KEEP_STRICT） |
| 2026 | [MomentKV: Closing the Directional Gap in KV Cache Eviction for Long-Context Inference](https://arxiv.org/abs/2606.01563) | arXiv 2026 | 从 **Evicted KV 的 Mean/Key–Value Covariance** 修正 Evicted Set 对 Attention Output 的方向影响：非仅 Attention Mass 最小化，而在缓存预算内控制 Missing-value Direction Error。作者在 **Llama3.1-8B/Qwen3-4B、LongBench/RULER** 报多个 Budget 的质量改进；**Output Correction 为一阶近似，尚非已验证 vLLM Page Lifecycle/Serving Goodput，也不能宣称精确输出**。**KEEP_PREPRINT_EXPLORE / QUALITY_MODEL / NO_E2E_SERVING / NOT_REPRODUCED**。 |

#### C2 Encode the retained state cheaply

先分清 KV 格式、残差、量化尺度、设备反量化和真正读/传字节；压缩比不能代表端到端收益。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Memory-Efficient Speculative Decoding with Quantized Draft KV Cache](https://arxiv.org/abs/2611.20565) | arXiv 2026 (preprint) | 仅量化 draft KV、保留 BF16 target 验证；区分质量/显存收益与实际 kernel。附录 E 的 packed 端到端原型在所测短上下文落后 BF16 投机，是低比特并不会自动转成实测加速的反例。 |
| 2024 | [KIVI: A Tuning-Free Asymmetric 2bit Quantization for KV Cache](https://proceedings.mlr.press/v235/liu24bz.html) | ICML 2024 | 根据 K/V 分布差异实行 Key 按通道和 Value 按 Token 量化，低精度保留推理状态。（KEEP_FOUNDATIONAL） |
| 2024 | [KVQuant: Towards 10 Million Context Length LLM Inference with KV Cache Quantization](https://proceedings.neurips.cc/paper_files/paper/2024/hash/028fcbcf85435d39a40c4d61b42c99a4-Abstract-Conference.html) | NeurIPS 2024 | 针对 KV Outlier 和分布设计非均匀低比特量化，加速极长上下文 Decode。（KEEP_FOUNDATIONAL） |
| 2024 | [MiniCache: KV Cache Compression in Depth Dimension for Large Language Models](https://proceedings.neurips.cc/paper_files/paper/2024/hash/fd0705710bf01b88a60a3d479ea341d9-Abstract-Conference.html) | NeurIPS 2024 | 将相邻层状态做归一化后的球面插值，结合幅值与差异 token 例外；4-bit 是互补配置。比较压缩后容量、高批吞吐和质量，不误写成低秩或严格等价。 |
| 2025 | [HACK: Homomorphic Acceleration via Compression of the Key-Value Cache for Disaggregated LLM Inference](https://arxiv.org/abs/2502.03589) | arXiv 2025; **[ATC 2026 accepted paper](https://atc.sigops.org/2026/schedule.html)** (proceedings pending) | 在低位宽压缩的 KV 表示上执行 Attention 所需计算，减少 P/D 跨节点 KV 传输、解压缩与额外访存。**ATC 官方日程确认正式题名仍为 HACK**，不是 HKVQ；仅更新既有文献元数据，不新增第二条；会议版本实验边界尚待最终 PDF 审核。 |
| 2025 | [SALS: Sparse Attention in Latent Space for KV Cache Compression](https://proceedings.neurips.cc/paper_files/paper/2025/hash/00a0ebcad584c59dbc439c2af8793638-Abstract-Conference.html) | NeurIPS 2025 | 在 RoPE 友好潜空间实现稀疏 KV 表示以减少缓存恢复计算。 |
| 2026 | [Channel-Aware Mixed-Precision Quantization for Efficient Long-Context Inference](https://proceedings.iclr.cc/paper_files/paper/2026/hash/55f5aa8d997a8071d0651e0009ec49a2-Abstract-Conference.html) | ICLR 2026 | ChanMix 通过敏感度驱动的逐 Channel Bit Reallocation 支持 2-bit KV 量化与 Triton Kernel，作者报告更高 Batch/更长 Context；需核质量和设备边界。 |
| 2026 | [FreqKV: Key-Value Compression in Frequency Domain for Context Window Extension](https://iclr.cc/virtual/2026/poster/10006748) | ICLR 2026 | 依据上下文信息集中在低频分量的频域观察，放弃 token 淘汰而在频域迭代压缩不断增长的 KV cache，方法无参数且与架构无关；仅需 8K 长度上的极少训练即可把 LLaMA-2-7B 上下文窗口扩到 256K 并保持困惑度稳定。 （REQUIRES_FINETUNING / MODEL_CHANGED；上下文扩展需要训练/权重更新，并非任意模型即插即用的无损 Serving 优化。） |
| 2026 | [Joint Encoding of KV-Cache Blocks for Scalable LLM Serving](https://arxiv.org/abs/2601.03067) | arXiv 2026 (preprint) | 跨请求或片段为相似 KV block 建共享表示，采用标准布局回填；作者端到端吞吐用单机、100 请求的构造用例，并非对精确 prefix 复用的等价性证明。 |
| 2026 | [KeepKV: Achieving Periodic Lossless KV Cache Compression for Efficient LLM Inference](https://doi.org/10.1609/aaai.v40i39.40611) | AAAI 2026 | 把 KV 淘汰改为自适应合并：以 Electoral Votes 机制挑选合并对象并保持注意力分布一致，单步压缩无损、多步有误差界，周期性执行避免累计偏差。 （APPROXIMATE_QUALITY_CHECKED；单步声称无损而多步仅有误差界，不应理解为 token 输出完全一致。） |
| 2026 | [Kitty: Accurate and Efficient 2-bit KV Cache Quantization with Dynamic Channel-wise Precision Boost](https://proceedings.mlsys.org/paper_files/paper/2026/hash/e4d8d1b5120be349d3fff8878650cf45-Abstract-Conference.html) | MLSys 2026 | 量化敏感 KV 通道动态保留高精度，使用分页低精度布局与 Triton Kernel。 |
| 2026 | [KV Cache Transform Coding for Compact Storage in LLM Inference](https://openreview.net/pdf?id=aNVKROYpLB) | ICLR 2026 | KVTC 用 PCA 去相关、分配量化精度和熵编码压缩可复用状态；附录 H 测 TTFT 与复用上下文时延，不等于在线达标率。压缩编码和解码的额外成本都要计入。 |
| 2026 | [PackKV: Reducing KV Cache Memory Footprint through LLM-Aware Lossy Compression](https://doi.org/10.1109/IPDPS65963.2026.00057) | IPDPS 2026 (full paper) | 对长上下文 KV 用有损自适应压缩，融合解压与 CUDA GEMV，论文 A100/RTX Pro 6000 Kernel 实测相较 **cuBLAS GEMV** 报告 K/V 平均 +75.7%/+171.7% *Kernel Throughput*，并报告相对其他 Quantization 的压缩与精度权衡。作者 [Artifact](https://github.com/BoJiang03/PackKV) 提供 CUDA Extensions、Benchmark 和 Evaluation，依赖 CUDA 12.8/13.0、特定 torch/FlashAttention 且适配 SM80/120；**未证明 vLLM/SGLang Online TTFT/Goodput 增益**。 |
| 2026 | [PatternKV: Flattening KV Representation Expands Quantization Headroom](https://proceedings.mlr.press/v306/zhang26ci.html) | ICML 2026 | 调整 KV 数值分布以提高低比特缓存量化可行性。 |
| 2026 | [PM-KVQ: Progressive Mixed-precision KV Cache Quantization for Long-CoT LLMs](https://proceedings.iclr.cc/paper_files/paper/2026/hash/afb8caec018d3c8f6ef8b81fa52386fe-Abstract-Conference.html) | ICLR 2026 | 渐进降低长 CoT KV 精度，按块敏感度分配 bit 并校准；§4.3 的真实 CUDA engine 对 FP16 允许不同可装入 batch，相对同为 2-bit 的 KIVI 仍略慢。不要把 fake-quant 质量测试当成 kernel 加速。 |
| 2026 | [RaBitQCache: Rotated Binary Quantization for KVCache in Long Context LLM Inference](https://proceedings.mlr.press/v306/li26al.html) | ICML 2026 | 随机旋转二值量化与二值-INT4 算法加速 KV 重要性预估。 |
| 2026 | [STAR-KV: Low-Rank KV Cache Compression via Soft Thresholding for Adaptive Rank Control](https://proceedings.mlr.press/v306/bhatnagar26a.html) | ICML 2026 | 通过 Soft Threshold 自适应 Rank、K/V 不对称低秩与混合量化压缩 KV；提供 Triton Kernel，并报告 Attention 与整体 Generation Throughput。 |
| 2026 | [ThinKV: Thought-Adaptive KV Cache Compression for Efficient Reasoning Models](https://iclr.cc/virtual/2026/poster/10009980) | ICLR 2026 | ThinKV 结合思维感知低比特量化与渐进式 KV 淘汰并配 PagedAttention 扩展 kernel，官方评测仅保留不到 5% 原缓存却取得至多 5.8× 更高吞吐 |
| 2026 | [VecInfer: Efficient LLM Inference with Low-Bit KV Cache via Outlier-Suppressed Vector Quantization](https://aclanthology.org/2026.acl-long.1454/) | ACL 2026 | 采用 Smooth/Hadamard 抑制 K 的异常值提升低 Bit Codebook 利用率，并设计 CUDA Fused Dequant–Attention Kernel；论文在 Llama-3.1-8B 196K 上报告 2-bit 单批完整推理延迟收益与质量，仍需独立复现。 |
| 2026 | [BasisKV: Value Latents for Communication and Key Routing](https://arxiv.org/abs/2611.02583) | arXiv 2026 (Nov 2 preprint) | TP Attention Output 先投影至 **Low-rank Value Latent** 再 AllGather/重建，复用 Latent+Key Residual 预测 Sparse KV Pages；被选 Key 再计算 Exact QK，但 Value 压缩/页选择并不逐位等价。作者在 **8×NVIDIA L40S 48GiB PCIe4（无 NVLink）、vLLM/PyNccl、4K Prompt+128 Decode、TP8** 报最高 **1.42× End-to-end**；在单卡 L40S 128K Sparse Decode 报 **1.25× Full Decode**（与前者不同实验），部分质量任务有退化。[Code](https://github.com/alexz949/BasisKV)。**REAL_GPU / QUALITY_CHANGING_LOW_RANK / SOURCE_PDF_CHECKED / NOT_REPRODUCED**。（KEEP_STRICT） |
| 2026 | [LowRAM: Low-Rank Keys and Amortised Values for Composable KV Cache Compression at Test-Time](https://arxiv.org/abs/2611.07025) | arXiv 2026 | 识别 Attention Head 中 **V 可从 K 预测**的相关性，用 Test-time Per-head Predictor+稀疏 Residual 保留 Value，组合 **Cross-layer Low-rank Key** 和按需 Reconstruct。作者报告 **4× KV Compression** 下可最高 **5× Peak Decode Throughput**，与 Quant/Eviction 组合最高 26.9×（质量非无损）；**Test-time Fitting/Meta Init 带额外 Prefill 成本，结果依赖模型/长序列，不能把 Peak Throughput 当任意 SLO Goodput**。**KEEP_PREPRINT_EXPLORE / MODEL_ADAPTATION / QUALITY_SCOPED / NOT_REPRODUCED**。 |
| 2025 | [SwiftKV: Fast Prefill-Optimized Inference with Knowledge-Preserving Model Transformation](https://aclanthology.org/2025.emnlp-main.1306/) | EMNLP 2025 | 训练/蒸馏后的模型以较浅层状态创建较后层 prefill KV，可再结合跨层共享；属于修改架构/权重的近似计算削减，不是分页替换。 |

#### C3 Recover quality or change the workload contract

压缩后带验证的路径与重新训练、改变生成、视频/语音时域工作不同。把正确性、质量和性能指标一起看。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [VeriCache: Turning Lossy KV Cache into Lossless LLM Inference](https://arxiv.org/abs/2605.17613) | arXiv 2026 (preprint) | 用压缩 KV 生成草稿，完整 KV 和目标验证负责输出约束；lossless 属性来自完整验证合同、不是压缩字节。数据搬运能否覆盖验证取决于 workload 和接受情况。 |
| 2026 | [FAFO: Lossy KV Cache Compression for Lossless Inference Acceleration via Draftless Fumble Decoding](https://proceedings.mlr.press/v306/le26g.html) | ICML 2026 | 结合有损 KV 压缩与 Draftless 验证恢复无损生成分布。 |
| 2026 | [FAST-AR: Fast Autoregressive Video Diffusion and World Models with Temporal Cache Compression and Sparse Attention](https://proceedings.mlr.press/v306/samuel26a.html) | ICML 2026 | **Training-free Video/World-Model Inference Optimization**：TempCache 按帧间时间对应压缩增长的 KV；AnnCA 通过近邻索引选择 Cross-Attention Prompt Token；AnnSA 对 Self-Attention 做语义稀疏检索。作者在所测视频 AR Diffusion/World Models 报告最高 **5–10× E2E 推理加速**及长 Rollout 中近稳定的 KV/显存占用与视觉质量；**VIDEO_DIFFUSION_ONLY / NOT_EXISTING_TEXT_LLM / AUTHOR_REPORTED / NOT_REPRODUCED**。这种缓存/检索机制是相邻系统参考，不是 vLLM 文本服务通用收益。（KEEP_ADJACENT） |
| 2026 | [HybridKV: Hybrid KV Cache Compression for Efficient Multimodal Large Language Model Inference](https://aclanthology.org/2026.acl-long.594/) | ACL 2026 | 在 Qwen2.5-VL 上区分静态/动态注意力 Head，分配不同 KV Budget 与 Text-prior Pruning/Chunk Retrieval；作者报告 VLM KV 显存及 Decode Latency，不是纯文本 Serving。（KEEP_ADJACENT） |
| 2026 | [SkipKV: Selective Skipping of KV Generation and Storage for Efficient Inference with Large Reasoning Models](https://proceedings.mlsys.org/paper_files/paper/2026/hash/45c1f6a8cbf2da59ebf2c802b4f742cd-Abstract-Conference.html) | MLSys 2026 | SkipKV 以句子级冗余评分进行 KV 存储淘汰，并用隐空间自适应 steering 跳过冗余句生成，再通过按 prefill 长度重排提升多 batch 的有效 KV 预算 |
| 2026 | [V-Rex: Real-Time Streaming Video LLM Acceleration via Dynamic KV Cache Retrieval](https://doi.org/10.1109/HPCA68181.2026.11408603) | HPCA 2026 | 长视频逐步读取视觉 KV，依据时空相似性聚类以及按 head 选择活跃片段。其 FPS 为 DRAMSim3/MQSim 参与的自定义加速器周期仿真，不是已部署硬件结果；不同于文本生成的精确 KV。 |
| 2026 | [MURMUR: Efficient Long-Context ASR Inference with Hierarchical Chunking](https://arxiv.org/abs/2606.01483) | arXiv 2026 (author manuscript) | 最新稿面向长语音识别，分层切块与格式感知投机；对比 single pass 的逐录音时延及各数据集 WER/CER。不是文本 Serving 中 live KV 驱逐的证据，不沿用早期稿的块内 KV 策略。 |
| 2026 | [VisCache: Visual KV Cache Pruning for Efficient Vision Large Language Model Inference](https://aclanthology.org/2026.emnlp-main.1196/) | EMNLP 2026 Main (ACL Anthology) | 先按关键帧选择，再在不同层分配视觉 KV 预算；论文中的 VLLM 指视觉语言模型，不是 vLLM 引擎，属于多模态信息筛选与质量取舍。 |
| 2026 | [HERALD: High-Throughput Block Diffusion LLM Serving via CPU-GPU Cooperative KV Cache Retrieval](https://arxiv.org/abs/2606.21633v3) | arXiv 2026 (preprint) | block diffusion 场景：CPU SIMD 侧一次选取历史，在同一块的多轮 denoising 中复用，配合两条数据搬运/计算流。v3 在 H100 上覆盖四个 block dLLM；不外推到 AR 同步步进。 |

### Sparse KV Retrieval (20)

#### S1 Choose what to retrieve under an accuracy budget

按 Q/索引选择少量历史并读回，须支付索引开销并验证遗漏造成的质量变化。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Twindex: Index Cache Offloading with Coarse-to-Fine Selection for Long-Context Sparse-Attention Serving](https://arxiv.org/abs/2611.25078) | arXiv 2026 (Nov preprint) | 将稀疏 Attention Index Cache 视为独立 HBM 驻留瓶颈，Index State 压缩+CPU Host Tiering/Prefetch；真实 GPU 长上下文多模型测量，需对照 KV-only Offload、检索精度和模型输出质量；**论文首页声明公开代码待内部审核，当前未提供可直接复现 Artifact**。（KEEP_PREPRINT_EVIDENCED; PRIMARY_MANUSCRIPT_CHECKED; AUTHOR_REPORTED; NOT_REPRODUCED） |
| 2026 | [Sparse Attention as a Range Searching Problem: Towards an Inference-Efficient Index for KV Cache (Louver)](https://arxiv.org/abs/2605.06763) | NeurIPS 2026 (author-verified; proceedings pending) | 将逐步变化的 KV Attention Threshold 选择转为半空间 Range Search，借助可更新索引保证 **超过指定 score 阈值的 Key 无漏召回**，并通过 CPU/GPU Kernel 查询；**不等于与 Dense Attention 输出逐位相同**。作者在 RTX 5090、Threadripper 上报告真实 Attention Latency/LongBench/RULER，公开 [Index、CUDA Kernel、CPU Offload、复现实验](https://github.com/UIC-InDeXLab/Louver)。索引额外元数据/选择阈值成本需算入，非现成 vLLM-Ascend E2E。（KEEP_STRICT; REAL_GPU_CPU; THRESHOLD_RECALL_ONLY; PUBLIC_CODE） |
| 2024 | [ALISA: Accelerating Large Language Model Inference via Sparsity-Aware KV Caching](https://dl.acm.org/doi/10.1109/ISCA59077.2024.00077) | ISCA 2024 | 把注意力稀疏性与 KV 缓存分配联动：按层与 token 的动态稀疏度预测结果分配缓存预算，只保留真正会被激活的 KV，并做稀疏感知的加载与调度，在长上下文下同时降低显存压力与被浪费的带宽。 |
| 2025 | [PQCache: Product Quantization-based KVCache for Long Context LLM Inference](https://arxiv.org/abs/2407.12820v2) | PACMMOD / SIGMOD 2025 | 在 prefill 构建逐层逐头的 PQ Key 索引，用近似候选定位并读回所选 KV；低比特索引不等于低比特 Value cache。报告给定模型与检索预算下的质量和时延。 |
| 2024 | [Quest: Query-Aware Sparsity for Efficient Long-Context LLM Inference](https://proceedings.mlr.press/v235/tang24l.html) | ICML 2024 | 按当前 Query 粗筛 KV Page 再精确算 Attention，降低长上下文 Decode 访存量。（KEEP_FOUNDATIONAL） |
| 2025 | [RocketKV: Accelerating Long-Context LLM Inference via Two-Stage KV Cache Compression](https://proceedings.mlr.press/v267/behnam25a.html) | ICML 2025 | 先永久裁剪 KV 再作细粒度 Query-aware 稀疏访问，提供可执行的长上下文 Decode 加速。 |
| 2026 | [LouisKV: Efficient KV Cache Retrieval for Long Input-Output Sequences](https://proceedings.iclr.cc/paper_files/paper/2026/hash/6b241c515433caae3051266668d808b7-Abstract-Conference.html) | ICLR 2026 | 使用语义边界触发长输入长输出的 KV 检索与换入。 |
| 2026 | [Probe-and-Fetch: Dynamic KV Cache Pruning for Accelerated Long-Context Inference in Web-Scale AI Search](https://doi.org/10.1145/3774904.3792794) | The Web Conference 2026 | 复用推测解码的 draft 模型在起草 token 时顺带探测大模型所需的最显著 KV 条目，再异步从内存抓取这些稀疏条目，把探测开销藏在起草过程里。 |
| 2026 | [RetroInfer: A Vector Storage Engine for Scalable Long-Context LLM Inference](https://doi.org/10.14778/3796195.3796212) | PVLDB 2026 | 向量 wave index 与 Wave Buffer 协同读回选中 KV，避免对全部历史执行计算，并对部分未选贡献做近似。验证包含 CPU/NUMA 主机层和 A100；不能把近似 benchmark 质量写成 dense token 等价。 |
| 2026 | [Self-Indexing KVCache: Predicting Sparse Attention from Compressed Keys](https://doi.org/10.1609/aaai.v40i33.39988) | AAAI 2026 | 以符号式 1-bit 向量量化让压缩后的 key 本身充当索引，无需外部索引结构或学习型预测器即可选出稀疏 token；自定义 CUDA kernel 与 FlashAttention 集成。 |
| 2026 | [SpeContext: Enabling Efficient Long-context Reasoning with Speculative Context Sparsity in LLMs](https://doi.org/10.1145/3779212.3790224) | ASPLOS 2026 | 以 Distilled Retrieval Head 预测原模型关注的长上下文 KV，异步预取和 Elastic KV Residency 重叠 GPU 计算；在云端和边缘实机评估准确率/吞吐/显存折中。 |
| 2026 | [Seer: Efficient KV Cache Management for LLM Acceleration via Mitigating Semantic Search Inefficiency](https://aclanthology.org/2026.emnlp-main.1852/) | EMNLP 2026 Main ([code](https://github.com/Acaciasama/Seer)) | Semantic-space KV Centroid（离线训练）对 Token Importance 做粗粒度近似，再以 Product Quantization+Asymmetric Distance LUT 降低实际 Sparse Retrieval 访存/Index Cost；作者报告理论 Attention Bandwidth 可降 40×、**32K Context Attention 最高 5.57×、相同测试中 E2E 最高 2×** 对照 Full Attention。**OFFLINE_TRAINED_CENTROIDS / APPROXIMATE_RETRIEVAL / THEORY_BANDWIDTH_NOT_MEASURED_TRAFFIC / NOT_REPRODUCED**，不能把 40× 当 E2E。（KEEP_STRICT） |

#### S2 Supply a live sparse read without stalling

关注可调度布局、Host/SSD 读取和 native sparse 已选择的集合；无损仅相对于同一原生选集。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Unifying Sparse Attention with Hierarchical Memory for Scalable Long-Context LLM Serving (SPIN)](https://arxiv.org/abs/2604.26837) | arXiv 2026 (preprint) | 以统一 KV Partition 和两级 Metadata 兼容多种 Sparse Attention Granularity，GPU-friendly Bucketed LRU 自适应 HBM Budget 并削减 PCIe 小块搬运；在 vLLM 和三种 Sparse Attention 路径实测吞吐、TTFT、TPOT。 |
| 2025 | [AlayaDB: The Data Foundation for Efficient and Effective Long-context LLM Inference](https://doi.org/10.1145/3722212.3724428) | SIGMOD 2025 Companion | 把 KV 纳入数据库式检索与预算控制。作者稿的 decode TPOT 对照使用已构建索引；不是冷启动或完整在线吞吐结果。会议身份是 SIGMOD Companion。 |
| 2026 | [ECHO: Efficient KV Cache Offloading with Lossless Prefetching for Serving Native Sparse Attention LLMs](https://www.usenix.org/conference/osdi26/presentation/liu-guangda) | OSDI 2026 | 在原生稀疏注意力路径上提前加载即将被原 selector 消费的 KV，预测漏取时按精确选集补回。作者 DeepSeek-V3.2-Exp/H20 结果的“无损”仅对所选原生稀疏路径，不等于 dense 或 A2 实测。 |
| 2026 | [FreeKV: Boosting KV Cache Retrieval for Efficient LLM Inference](https://iclr.cc/virtual/2026/poster/10006722) | ICLR 2026 | FreeKV 以推测式检索、CPU/GPU 混合布局与双缓冲流式传输把 KV 选择移出关键路径，报告最高 13× 加速且质量近无损 |
| 2026 | [OPKV: A High-Throughput Plugin-Driven Framework for Recallable Sparsity in Paged KV Cache Systems](https://openreview.net/forum?id=EB5bgzv4qA) | MLSys 2026 | OPKV 为 paged KV cache 提供可插拔稀疏召回框架，使不同稀疏策略能在高吞吐 serving runtime 中复用同一数据通路 |
| 2026 | [UlaCache: Unified Logical Addressing for Sparse LLM Serving](https://arxiv.org/abs/2610.29820v2) | arXiv 2026 (preprint; Oct 22 announcement) | 统一逻辑 KV 地址与 CPU/GPU、TP/DPA 物理放置。v2 的 MTP-on 最高吞吐相对 HiSparse 为 1.59×/1.93×，对应 8×H200 和 8×B300、不同可准入 batch；不是固定 batch 延迟。 |
| 2026 | [IceCache: Memory-Efficient KV-cache Management for Long-Sequence LLMs](https://proceedings.iclr.cc/paper_files/paper/2026/hash/94de1ef32f1b564b885720ab89fd95af-Abstract-Conference.html) | ICLR 2026 | 以相似度索引组织 host KV pages，按查询选取并流水化搬入；是近似稀疏检索和物理布局协同，而不是精确分页 allocator。 |

#### S3 Reduce prefill work without changing decode inference claims

Query-oriented sparse prefill 给 TTFT 的收益，不证明活跃 decode 恢复、更少外部 I/O 或精确 dense 等价。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [QuoKA: Query-Oriented KV Selection for Efficient LLM Prefill](https://iclr.cc/virtual/2026/poster/10008892) | ICLR 2026 | QuoKA 在分块 prefill 中用面向 query 的稀疏 attention，只评估 88% 更少的 KV 对即把 TTFT 降低 3×、GPU attention 快 5×、CPU attention 快近 7× |

### Offloading & Tiered Storage (30)

#### O1 Restore reusable state on the first-token path

比较恢复、部分重算、直接重算；相同命中率也可以产生不同 I/O 粒度或端点争用。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Range: Decoupling KV-Cache Reuse Granularity from Storage Work](https://arxiv.org/abs/2610.21241) | arXiv 2026 (preprint) | SSD KV 读取中采用 **Byte Stripes + Physical Lease + Batched GPU Transfer Bank**，使读取开销由物理 Bytes/Batch 决定、而非逻辑 KV Object 数；在 vLLM+LMCache、固定 6GiB 和对象数扩大 32× 下，作者报告 TTFT 1.79–1.80s，而 tuned LMCache 2.12–3.01s，**相同 Bytes 控制变量实验**。无可核实公开 Artifact，CPU/GPU/SSD 栈版本对现代部署外推需再审。（KEEP_STRICT; REAL_GPU_AUTHOR_ONLY; G4_NO_PUBLIC_CODE） |
| 2025 | [AdaptCache: KV Cache Native Storage Hierarchy for Low-Delay and High-Quality Language Model Serving](https://www.microsoft.com/en-us/research/publication/adaptcache-kv-cache-native-storage-hierarchy-for-low-delay-and-high-quality-language-model-serving/) | SOSP BigMem Workshop 2025 | 以每条 KV Entry 的有损压缩算法、压缩率和 DRAM/SSD 分层放置联合优化缓存 Load Delay 与生成质量；三类任务报告固定质量下延迟改善，明确仅为 Workshop。 |
| 2025 | [Fast State Restoration in LLM Serving with HCache](https://doi.org/10.1145/3689031.3696072) | EuroSys 2025 | 以中间激活恢复状态，配合无 Bubble 调度与分块存储平衡计算/I/O。 |
| 2025 | [IMPRESS: An Importance-Informed Multi-Tier Prefix KV Storage System for Large Language Model Inference](https://www.usenix.org/conference/fast25/presentation/chen-weijian-impress) | FAST 2025 | 多级 prefix KV 存储：利用重要 token 下标在注意力头间高度相似的特点高效识别重要 KV，磁盘上只加载重要前缀 KV，TTFT 最高降 2.8 倍。 |
| 2026 | [Bidaw: Enhancing Key-Value Caching for Interactive LLM Serving via Bidirectional Computation–Storage Awareness](https://www.usenix.org/conference/fast26/presentation/hu-shipeng) | FAST 2026 | 让 KV 加载延迟参与 Serving 排队，并用生成响应预测 Host/SSD 层次缓存重用和驱逐。 |
| 2026 | [CacheFlow: Efficient LLM Serving with 3D-Parallel KV Cache Restoration](https://arxiv.org/abs/2604.25080) | arXiv 2026 (preprint) | 对 KV Restore 统一 Token/Layer/GPU 三维计算-I/O 并行，加入 Batch-aware 双指针资源调度；论文报告多模型、负载与硬件 TTFT 对照。 |
| 2026 | [MatKV: Trading Compute for Flash Storage in LLM Inference](https://doi.org/10.1109/ICDE65706.2026.00071) | ICDE 2026 | 离线物化 RAG 文档 KV 到 SSD，在推理时读取替代重复 Prefill，并将 KV 加载与 Decode 重叠；提供真实 GPU/Flash 设备测量与开源实现，需关注上下文拼接正确性。 |
| 2026 | [Tutti: Making SSD-Backed KV Cache Practical for Long-Context LLM Serving](https://arxiv.org/abs/2605.03375) | arXiv 2026 (preprint) | 以 GPU-native KV Object Store、GPU io_uring 和 Slack-aware I/O Scheduling 避开 SSD KV Restore 的 CPU 小 I/O 控制路径，已集成 vLLM 并开源，实测对 GDS-enabled SSD LMCache 的 TTFT、QPS 和 GPU Stall。 |
| 2026 | [KVStream: Adaptive Parallel Storage Management for KV Caching in Large-Scale LLM Serving](https://arxiv.org/abs/2610.31827) | arXiv 2026 (preprint; submitted Oct 22) | 让本地 NVMe 与已挂载的 Parallel File System/Cloud Storage 同时争用 KV Chunk 读取，按各层动态可用带宽分派而非静态分流；将 Writes 延后到 Forward 后并在多 Tier 复制。在 LMCache 四模型/六数据集、最多 128 GPU 作者实测下，检索效率处在 Aggregate-bandwidth Bound 的 5% 内，Offline Throughput 最高 1.49×、Burst Mean TTFT 最多降低 6.1×。改善依赖跨存储 Tier 与 Burst，缓存全命中场景没有收益；**REAL_MULTINODE_AUTHOR_REPORT / NOT_REPRODUCED**。（KEEP_STRICT） |
| 2026 | [FlatCake: A Flat KVCache Storage Architecture for LLM Serving](https://arxiv.org/abs/2610.38355v2) | arXiv 2026 (preprint; submitted Oct 28) | 扁平不可变层级布局将 DRAM/SSD 队列分离，连续 session KV 通过 GDS 分层进入有界 GPU buffer。v2 §5 使用 B200 主机中的 4 张卡、512 GiB DRAM 与 2 TiB SSD 预算；低负载与基线接近，不能将 v1 的设备/预算或数字套到 v2。 |
| 2026 | [Recompute or Restore? Host-Tier KV for Multi-Model Agent Workflows on a Static-Graph NPU Serving Stack](https://arxiv.org/abs/2611.15126) | arXiv 2026 (Nov 11 preprint) | 用 **Rebellions ATOM+ / vllm-rbln 0.10.2（不是 Ascend）** 公共 KV Copy 接口建立同步 Host-DRAM Tier，并冻结 Scheduler-aware Event Model，定量判断 Agent Prefix 重新 Prefill 与 Host Restore 的临界条件。双模型 Planner/Executor 工作流中两组过载条件 SLO 达标率 **22.8→100% / 9.4→99.8%**；常规负载 Fork **P99 反而增 16–18%**。更接近 **有边界的 KV 系统实测与预测模型** 而非原创新型异步 Tiering，**不直接迁移到 910B2**。**REAL_NON_ASCEND_NPU / AUTHOR_REPORTED**。（KEEP_PREPRINT_EXPLORE） |

#### O2 Feed live decode history or move attention near storage

同一个 live working set 比较各步实际暴露的数据搬运、索引、质量和最慢 rank。共用缓存不等于每步无计算代价。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [TideCache: Efficient Hybrid LLM Serving with Transparent Cache Management and Layer-Wise Streaming](https://arxiv.org/abs/2611.26619) | arXiv 2026 (preprint) | 为混合 Global Attention/Bounded Recurrent Layer 统一管理 GPU/Host Cache Pool，分层流式恢复已共享 Prefix 并与 Decode Pipeline 重叠；作者 SGLang/GB300 GH200 场景报告优于 HiCache 的部分 TTFT/TPOT 指标。**混合模型、统一内存硬件与测试负载依赖性强**。（KEEP_PREPRINT_EVIDENCED; REAL_GPU; AUTHOR_REPORTED） |
| 2024 | [InfiniGen: Efficient Generative Inference of Large Language Models with Dynamic KV Cache Management](https://www.usenix.org/conference/osdi24/presentation/lee) | OSDI 2024 | 预测关键 KV 项并按需预取，避免长上下文 Offloading 的全量回传。（KEEP_FOUNDATIONAL） |
| 2025 | [InstAttention: In-Storage Attention Offloading for Cost-Effective Long-Context LLM Inference](https://doi.org/10.1109/HPCA61900.2025.00113) | HPCA 2025 | 把 Decode Attention 与 KV 存储下沉到计算型 SSD，优化 GPU–存储 P2P 传输以减少 PCIe 往返。 |
| 2025 | [ShadowKV: KV Cache in Shadows for High-Throughput Long-Context LLM Inference](https://proceedings.mlr.press/v267/sun25b.html) | ICML 2025 | 保留低秩 Key/索引在 GPU，Value Offload 到 CPU 并按 Query 稀疏取回 KV，平衡长上下文质量与吞吐。 |
| 2026 | [A Cost-Effective Near-Storage Processing Solution for Offline Inference of Long-Context LLMs (HILOS)](https://doi.org/10.1145/3779212.3790119) | ASPLOS 2026 | 在 16 块真实 SmartSSD 上把长上下文 Attention 下沉到 Near-Storage，协同 X-cache 和延迟 KV Writeback；论文提供 HLS 与端到端推理部署/基线复现代码。 |
| 2026 | [Dual-Blade: Dual-Path NVMe-Direct KV-Cache Offloading for Edge LLM Inference](https://doi.org/10.1109/2575-8411.2026.00065) | ICDCS 2026 | 按内存压力将 KV 映射至 Linux Page Cache 或 NVMe 直接 LBA 路径，同时 Pipeline SSD I/O 与 GPU DMA；论文报告真实边缘 GPU+NVMe Prefill/Decode 延迟，需审查正确性与缓存污染。 |
| 2026 | [HeteroCache: A Dynamic Retrieval Approach to Heterogeneous KV Cache Compression for Long-Context LLM Inference](https://aclanthology.org/2026.acl-long.1999/) | ACL 2026 | 按注意力 Head 的时间漂移和跨 Head 相似性分配 KV 容量，使用代表 Head 触发异步分层历史 KV Retrieval 以隐藏 I/O；有公开代码和长上下文实测。 |
| 2026 | [KVDrive: A Holistic Multi-Tier KV Cache Management System for Long-Context LLM Inference](https://doi.org/10.1145/3802077) | PACMMOD 2026 | 联合管理 GPU/DRAM/SSD KV 驻留、注意力访问模式与跨层 I/O Pipeline，避免稀疏访问被缓存传输阻塞。 |
| 2026 | [KVSwap: Disk-aware KV Cache Offloading for Long-Context On-device Inference](https://arxiv.org/abs/2511.11907) | MobiSys 2026 | 以磁盘友好的 KV 布局和元数据预测选择性预取，重叠存储读写与设备长上下文 Decode。 |
| 2026 | [No Buffer, No Bottleneck: Efficient Zero-Copy KV Cache Offloading for Long-Context LLMs](https://www.usenix.org/conference/osdi26/presentation/luo) | OSDI 2026 | DirectKV 利用 NVLink-C2C 让 GPU 在 attention 中直接访问 CPU 驻留 KV，省去 GPU staging buffer；该结果不外推至 PCIe 或 Ascend。 |
| 2026 | [OrbitFlow: SLO-Aware Long-Context LLM Serving with Fine-Grained KV Cache Reconfiguration](https://doi.org/10.14778/3796195.3796214) | PVLDB 2026 | 用轻量 ILP 动态决定每个请求在 GPU 上保留哪些 Layer KV，运行时反馈更新 Offloading 计划以满足 TPOT SLO。 |
| 2026 | [Scaling Attention Beyond GPUs for LLM Inference](https://doi.org/10.1145/3806645.3807596) | HPDC 2026 | Beyond 使用 GPU 最近 KV 上的 Dense Attention 与 CPU 重要历史 KV 上的 Sparse Attention 并发执行，再以 LogSumExp 合并，减少 PCIe 搬运并扩大 Batch/Context；实机 CPU–GPU 系统。 |
| 2026 | [SolidAttention: Low-Latency SSD-based Serving on Memory-Constrained PCs](https://www.usenix.org/conference/fast26/presentation/zheng) | FAST 2026 | 对稀疏 Attention 的 KV 访问按大块写入 SSD 并做时序局部性预测预取，重叠 Attention 与 SSD I/O。 |
| 2026 | [SparseServe: Unlocking Parallelism for Dynamic Sparse Attention in Long-Context LLM Serving](https://arxiv.org/abs/2509.24626) | ICS 2026 | 针对动态稀疏 Attention 实现碎片感知 KV 传输、Working-set-aware Batch 和分层 Prefill，缓解 HBM 容量瓶颈。 |
| 2026 | [FlashOffloading: Low-Latency KV Cache Offloading for Long-Context LLM Serving](https://arxiv.org/abs/2611.07542) | arXiv 2026 (Nov 5 preprint) | Layerwise Prefill DRAM Offload + Decode Rolling HBM Hot Cache 和 CopySFA Kernel 内 H2D/Attention Overlap；作者在 **32 Ascend 910C（64 dies）、GLM-5.2/MTP3、vLLM-Ascend PD 集群** 报告 Prefill/Decode 吞吐最高 1.38×/1.91×，Decode 受 30ms TPOT 限制。**910C 实机不等于 910B2 兼容；AUTHOR_REPORTED / NOT_REPRODUCED**。（KEEP_STRICT） |

#### O3 Retain idle state without stalls or wear

Agent 回流不及时或不回来时，预取移走了谁的带宽，保留消耗多少 DRAM byte-seconds 或 SSD 持久化预算？

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [TripleKV: Predict, Prefetch, Protect -- KV Cache Management for AI Agents](https://arxiv.org/abs/2611.25112) | arXiv 2026 (preprint) | 依据 Agent Tool 回返时间预测 SSD→Host KV 预取，并保护高再用价值 Cache，降低 Agent 重入后的阻塞 SSD 读取；作者 vLLM 分层 SSD/Host/Device 测试报告 P95 TTFT 最高 -49%。需对比错误预测与预取占带宽的代价。（KEEP_PREPRINT_EVIDENCED; REAL_ENGINE; AUTHOR_REPORTED） |
| 2026 | [Idleness is Relative: Exploiting Tool-Call Idle Windows for Offloading in Agentic Systems with MORI](https://arxiv.org/abs/2606.00866v2) | arXiv 2026 (preprint) | 针对工具调用导致的会话闲置，联合 HBM/DRAM 准入和后台卸载；v2 §6 的最高并发 trace replay 中，吞吐均值改善与 P90 TTFT 下降分指标报告，fit-in-cache 场景收益很小。不是任意在线工具预测的结果。 |
| 2026 | [Gandalf: Flash Shall Not Die! Increasing Flash Storage Lifetime for KV Cache Offloading in LLM Serving](https://arxiv.org/abs/2610.30791) | arXiv 2026 (preprint) | 利用 Hybrid 模型 Full-attention KV 与 Linear-state 不同的未来重用特点，对 DRAM→SSD Admission 施加写入寿命约束；作者 Claude Code 等 Trace 驱动实验报告平均估算 SSD Lifetime 7.3×。**TRACE_DRIVEN_ENDURANCE_ESTIMATE / NO_LONG_TERM_SSD_WEAROUT_TEST / CACHE_MISS_TRADEOFF**，不是实测物理 SSD 使用寿命。 |
| 2026 | [HiState: Hierarchical Prefix Cache Management for Hybrid LLM Serving in Agentic Workloads](https://arxiv.org/abs/2610.41508) | arXiv 2026 (preprint; Oct 30 submission, Nov 2 listing) | 在 Hybrid Attention/Recurrent LLM 的 Agent 回溯上下文中，将历史 recurrent checkpoints 分级驻留 SSD，优先让可复用 KV 留在快速存储；自适应 checkpoint interval + unified eviction 避免 checkpoint 膨胀。基于 vLLM/Qwen3.5-9B/H100 与两组 Coding-Agent Trace Replay，对比 vLLM-Marconi/SGLang-HiCache 的 p99 TTFT；**真实硬件、Trace Replay、作者报告、未独立复现；暂无核实公开代码**。（KEEP_STRICT; REAL_GPU_TRACE_REPLAY; NOT_REPRODUCED） |

### Distributed KV Sharing & Transfer (18)

#### D1 Reuse state across replicas and model variants

同模型独立副本的 prefix，一致模型变体或学习后的跨模型共享，分别核查等价条件。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2025 | [LMCache: An Efficient KV Cache Layer for Enterprise-Scale LLM Inference](https://arxiv.org/abs/2510.09665) | arXiv 2025 (technical report) | 为 vLLM/SGLang 提供可共享的外部 KV Layer，支持跨引擎缓存移动、分层驻留、P/D Disaggregation 与可编排控制 API。（KEEP_FOUNDATIONAL） |
| 2026 | [DroidSpeak: KV Cache Sharing Across Fine-tuned Model Variants](https://www.usenix.org/conference/nsdi26/presentation/liu-yuhan) | NSDI 2026 | 同底座不同微调模型间选择性复用并重算受影响的层；不是任意模型相同 token 的精确 KV 互通。 |
| 2026 | [ICaRus: Identical Cache Reuse for Efficient Multi-Model Inference](https://iclr.cc/virtual/2026/poster/10007206) | ICLR 2026 | 通过冻结公共 encoder 与微调 decoder 让特化模型有意生成可共享的 KV；不同 checkpoint 自然可互换不是该方法的前提或结论。 |
| 2026 | [PrefillShare: A Shared Prefill Module for KV Reuse in Multi-LLM Disaggregated Serving](https://arxiv.org/abs/2602.12029) | arXiv 2026 (preprint) | 训练共享 prefill 模块以及可接受其输出的模型，以复用处理；属于模型/运行时协同，不能对现有模型权重仅装一个 connector。 |
| 2026 | [Nebula: Distributed Position-Independent Caching for LLM Serving](https://arxiv.org/abs/2611.09474) | arXiv 2026 (Nov 6 preprint) | **SGLang+Dynamo+NIXL** 将非前缀 Position-independent Cache Segment 跨节点管理，利用 Event-driven Cache View、Ghost-hit PC/PIC Budget 和 Cost-aware Prefill Placement；作者 **2×4 H20-3e、7P1D、四个 RAG/Agent Workload** 报告平均 Median TTFT 降低 61.4%。**PIC 质量/位置约束不能省略；REAL_GPU_RDMA / AUTHOR_REPORTED / NOT_REPRODUCED**。（KEEP_STRICT） |
| 2026 | [PTStore (Prefix Tensor Store): Distributed Prefix Caching and Replication for High Throughput Inference Serving](https://arxiv.org/abs/2607.22648) | arXiv 2026 | 跨缓存节点复制热门 prefix 以降低单 owner 压力。§6 有 distributed/non-replicating EvoStore 对照；旧 vLLM 栈中短输入仍可能由本机 prefix 复用获益，不可把 headline 外推到主线。 |

#### D2 Place and move state for an active request

固定 P/D 拓扑时，分开测网络数据面、压缩计算、预约与异常；对手是否同 layout 和预算。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2024 | [CacheGen: KV Cache Compression and Streaming for Fast Large Language Model Serving](https://doi.org/10.1145/3651890.3672274) | SIGCOMM 2024 | 基于上下文传输的 KV Cache 压缩与流式发送，优化远端缓存加载关键路径。（KEEP_FOUNDATIONAL） |
| 2025 | [FlowKV: A Disaggregated Inference Framework with Low-Latency KV Cache Transfer and Load-Aware Scheduling](https://arxiv.org/abs/2504.03775) | arXiv 2025 (preprint) | 将分散 KV Page 组织为少量传输段并联合负载感知的 P/D 实例分配，减轻传输碎片。 |
| 2025 | [TraCT: Disaggregated LLM Serving with CXL Shared Memory KV Cache at Rack-Scale](https://arxiv.org/abs/2512.18194) | arXiv 2025 (preprint) | 以跨主机 CXL Shared Memory 取代网络 RDMA 作为 P/D KV Transfer 与 Prefix Cache，补上跨机 Lock/Consistency/Shared Directory；Dynamo 原型及论文和技术报告均提供真实 Serving 测量。 |
| 2026 | [CXL-SpecKV: A Disaggregated FPGA Speculative KV-Cache for Datacenter LLM Serving](https://doi.org/10.1145/3748173.3779188) | FPGA 2026 | 将 CXL 远端 KV Pool、预测式 Cache Prefetch 与 FPGA 压缩/解压整合到 LLM 服务路径，提供硬件 RTL/Driver 代码及论文性能对照。 |
| 2026 | [Efficient Remote KV Cache Reuse with GPU-native Video Codec](https://doi.org/10.1145/3789240.3829120) | SIGCOMM 2026 | 复用 GPU Video Codec 压缩并传输远端 KV Cache，在解码端快速还原以降低跨节点 Cache 加载开销。 |
| 2026 | [ITME: Inference Tiered Memory Expansion with Disaggregated CXL-Hybrid Memories](https://arxiv.org/abs/2606.12556) | arXiv 2026 (preprint) | 利用 CXL Hybrid Memory 将模型权重和 Prefix KV 映射到跨节点 Byte-addressable Memory 层；报告 SK hynix CMM 与 PCIe Gen5 设备测量及 FPGA 功能原型。 |
| 2026 | [KVServe: Service-Aware KV Cache Compression for Communication-Efficient Disaggregated LLM Serving](https://doi.org/10.1145/3789240.3829139) | SIGCOMM 2026 | 按网络/服务 SLO 与质量损失预算自适应选择 KV Compression 及远端复用策略。 |
| 2026 | [SAC: Disaggregated KV Cache System for Sparse Attention LLMs with CXL](https://arxiv.org/abs/2606.19746) | arXiv 2026 (preprint) | 通过 CXL KV 布局与稀疏 attention 协同访问共享状态。H20 证据来自冷填充或事先装满 cache 的分开测试，不等于动态混合到达下的 SLO。 |
| 2026 | [SmartGen: Seamless Disaggregated LLM Inference with Selective KV Cache Transfer](https://arxiv.org/abs/2607.28150) | arXiv 2026 (preprint) | 面向租赁云实例中受限的 P/D 节点带宽，SmartGen 用 **Profile-based 重要 KV 主动推送 → Decode 端本地/远端并行按需读取 → 后台 Speculative Transfer 补齐全量 KV** 三条路径，把首轮完整 KV 传输延后而非永久丢弃；作者在 Llama-3.1/Qwen3/Phi-4 等长上下文测试报告 **Time-to-second-token 最多降低 4.3×**，后续 Decode 与精度接近全量传输。**NETWORK_CONSTRAINED / STST_NOT_TTFT / AUTHOR_REPORTED / NOT_REPRODUCED**；不能外推任何链路及总 Session Goodput。 |
| 2026 | [SwiftCache: Efficient LLM Serving for Multi-turn Conversations with Heterogeneous KV Cache Sharing](https://arxiv.org/abs/2606.16135) | arXiv 2026 (preprint) | 异构模型 worker 借用同一服务器上同伴空闲的 HBM 容量来放自己的 KV；不交换模型状态语义。4×H20/NVLink 的负载对照不能推出跨主机互通。 |
| 2026 | [Beyond Compression Ratio: High-Throughput KV Compression for Disaggregated LLM Serving](https://arxiv.org/abs/2611.04382) | arXiv 2026 (preprint; author claims NPC 2026 acceptance) | **FastKVComp** 将 KV Distribution Transform + Low-bit Quantization 通过 TileLang Fused，配合 LC 可搜索 Lossless Codec 降低高带宽 P/D Compress/Decompress Critical Path；**2×RTX5090 Host-staged NCCL SHM PCIe Gen5** 和 **RTX PRO6000→H100 200Gb/s IB** 真实 Llama3.1/Qwen2.5 8K–20K Context/50 Requests 测 JCT/Output Throughput；相对 Raw Transfer 本地吞吐 +1.83–2.04×、跨节点 +44.2–62.6%，**编码+解码开销/带宽依赖、非普通单卡 Decode 加速**。**REAL_GPU_NETWORK / AUTHOR_REPORTED / NOT_REPRODUCED**。（KEEP_STRICT） |
| 2026 | [ReKV: Overlapping Quantized KV Transfer and Suffix Recomputation](https://arxiv.org/abs/2611.08770) | arXiv 2026 | 在 P/D Disaggregation 中寻找 **Quantized Prefix KV Transfer + BF16 Boundary Hidden State + Decode-side Contiguous Layer Suffix Recompute** 的最优切点，使传输与重算重叠。作者在 **跨节点双 H100、512/2048/8192 Prompt，30次计时** 的 **模型形状匹配但权重/输入为 Synthetic 的 Pipeline** 报 8K Q8 Handoff 相对 BF16 **2.36–3.65×**；**真实模型权重的 BF16 重算单独实验**只证明 First-token-return **1.16–1.63×**，不是在线 E2E Goodput。低比特 Prefix 有 Quality Constraint，带宽变化影响 Cut。**KEEP_PREPRINT_EXPLORE / REAL_GPU_SYNTHETIC_HANDoFF / SEPARATE_REAL_WEIGHTS / NOT_REPRODUCED**。 |

### Paging & Cache Allocation (7)

#### A1 Map physical pages without blocking growth

把虚拟地址、物理页、分配粒度、碎片、引用和 I/O 注册分开度量。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2024 | [vTensor: Flexible Virtual Tensor Management for Efficient LLM Serving](https://arxiv.org/abs/2407.15309) | arXiv 2024 (preprint) | 基于 GPU 虚拟内存管理把张量抽象为可动态映射的 vTensor：计算与显存整理解耦，按需扩展或回收物理页以消除分页碎片，并用 CPU-GPU 异构路径维护映射表；作者报告较 vLLM 平均 1.86× 提速、多轮对话最高 2.42×。 |
| 2025 | [DiffKV: Differentiated Memory Management for Large Language Models with Parallel KV Compaction](https://doi.org/10.1145/3731569.3764810) | SOSP 2025 | 按 KV 类型、Head 与 Token 非均匀分配缓存预算，并行压缩和布局整理减少 Cache Compaction 关键路径。 |
| 2025 | [Jenga: Effective Memory Management for Serving LLM with Heterogeneity](https://doi.org/10.1145/3731569.3764823) | SOSP 2025 | 统一管理 Hybrid LLM 的异构推理状态及跨请求缓存驻留，适配 Attention/SSM 等不同内存需求。 |
| 2026 | [ConServe: Contiguity-Preserving Memory Management for Multi-Turn LLM Serving](https://doi.org/10.1109/ISCA66397.2026.00075) | ISCA 2026 | 按会话讨论多轮 KV 的连续性及动态增长；保留 ISCA 原始题录，暂不写论文全文未核实的 CUDA ABI 或性能比较。 |
| 2026 | [ELORA: Efficient LoRA and KV Cache Management for Multi-LoRA LLM Serving](https://2026.hpca-conf.org/details/hpca-2026-main-conference/13/ELORA-Efficient-LoRA-and-KV-Cache-Management-for-Multi-LoRA-LLM-Serving) | HPCA 2026 | 统一缓存管理器协调 LoRA Adapter 与 KV 驻留及替换。 |

#### A2 Fit other data and stage device reads

共享空间的参数、租户与活跃 KV 竞争 HBM；设备内 HBM→L2 预取则是访问路径优化。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2025 | [Oneiros: KV Cache Optimization through Parameter Remapping for Multi-tenant LLM Serving](https://doi.org/10.1145/3772052.3772215) | SoCC 2025 | 借助 GH200 相干路径将部分静态模型参数映射到主机，让活跃 KV 留在设备；不属于动态 KV 换入换出，收益依赖互联和共置负载。 |
| 2026 | [Accelerating LLM Inference Throughput via Asynchronous KV Cache Prefetching](https://doi.org/10.1609/aaai.v40i25.39224) | AAAI 2026 (full paper) | Hopper device-only 异步预取将 HBM 中的历史 KV block 提前搬入 L2，重叠 attention 计算；不是 CPU/SSD 恢复。论文 H20 对比具体 kernel 与 batch/liveness 组合，L2 溢出边界仍需检查。 |

**Cross-topic boundary:** [Stream2LLM](runtime-scheduling.md) handles arriving inputs and incremental-prefill decisions. [BidKV](runtime-scheduling.md) ranks active requests under KV pressure, not cached-prefix eviction or pool routing.
