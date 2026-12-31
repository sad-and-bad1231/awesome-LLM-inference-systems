# ByteDance / Seed / Volcano Engine

[← Organizations](README.md) · [← Home](../README.md) · [2026-11-13 primary-source audit](../reviews/MINIMAX_BYTEDANCE_PRIMARY_SOURCE_AUDIT_20261113.md) · [接口与计时](china-engineering.md#相似指标计时范围不同) · [专题对照](../topics/moe-sparse-execution/industry.md)

## 分开核对通信库和火山引擎服务

**读代码时先问一块能否装下。** FlashComm 的[计划参考实现](https://github.com/ByteDance-Seed/Triton-distributed/blob/5faca681ba50fd6ac5fc7e99db6b885cdd0add2b/FlashComm/tests/ep/test_ep_chunk_plan.py#L131-L155)逐个尝试合并逻辑块。对每个目标 rank，先将各专家的行数向上对齐，再求和。假设对齐到 128 行，同一 rank 的 128 条路由分成 `128 + 0` 时占 128 行，分成 `127 + 1` 时就占 256 行。用 CPU 单独试参考函数，令接收容量为 128 行，第一块给一个专家 127 行。第二块的 1 行给同一专家只需一步，给另一专家则要两步。这个小例子只测合并逻辑。再看[实际容量检查与压测](#flashcomm-which-bytes-and-which-capacity-are-actually-saved)和[逐字节回归](https://github.com/ByteDance-Seed/Triton-distributed/blob/5faca681ba50fd6ac5fc7e99db6b885cdd0add2b/FlashComm/tests/ep/test_ep_chunk_plan.py#L327-L358)。

**读云文档时先问是谁部署的。** 火山引擎 [ServingKit](https://docs.volcengine.com/docs/vke/servingkit-overview?lang=zh) 明列通过 [EIC](https://docs.volcengine.com/docs/elastic-instant-cache/benefits?lang=zh) 提供分布式 KV 缓存。按命名空间跟踪沉降、回热和驱逐。托管方舟只能从[缓存契约与用量](#does-a-stable-routing-key-prove-a-cache-hit)核对输入复用。两者都不能证明豆包线上使用了这版 FlashComm。

## 1. The technology map

| 要查的问题 | 阅读入口 |
|---|---|
| 模型和推理负载 | [Seed 产品线](#2-seed-model-portfolio--major-lines) · [Seed 2.2 Turbo](https://docs.volcengine.com/docs/ark/coze-seed-2-2-turbo?lang=zh) · [SeedRealtime](https://seed.bytedance.com/en/seedrealtime) |
| 设备与通信 | [源码和适用设备](#3-first-party-systems-and-research--what-deserves-an-entry) · [Triton-distributed](https://github.com/ByteDance-Seed/Triton-distributed) · [FLUX/COMET](https://github.com/bytedance/flux) |
| 部署和接口 | [方舟缓存](#does-a-stable-routing-key-prove-a-cache-hit) · [Volcano Ark](https://docs.volcengine.com/docs/ark/model-list?lang=zh) · [ServingKit](https://docs.volcengine.com/docs/vke/servingkit-overview?lang=en) |

## 2. Seed model portfolio — major lines

[Seed's official portfolio](https://seed.bytedance.com/en/seed_model_portfolio) is the best source for historical release names; [current highlighted models](https://seed.bytedance.com/en/models) and [Volcano Ark API listing](https://docs.volcengine.com/docs/ark/model-list?lang=zh) serve different purposes. Earlier release pages include [Seed2.0](https://seed.bytedance.com/en/seed2) and [Seedream 5.5](https://seed.bytedance.com/en/seedream5_5).

| Family | Development lineage / representative work | Official source |
|---|---|---|
| **General foundation** | Seed1.5/1.6/1.8 → Seed2.0 Pro/Lite/Mini → Seed2.1 Pro/Turbo → [Seed 2.2 Turbo](https://docs.volcengine.com/docs/ark/coze-seed-2-2-turbo?lang=zh). Ark lists `doubao-seed-2-2-turbo-261215` with a 1024K context limit and text, image, video and audio input. | [Portfolio](https://seed.bytedance.com/en/seed_model_portfolio) · [Dec 23 plan listing](https://docs.volcengine.com/docs/ark/agent-plan-enterprise-model-release?lang=zh) |
| **Video generation** | Seedance 2.0 → **Seedance 2.5** with longer-form reference-conditioned generation and editing. | [Official announcement](https://seed.bytedance.com/en/blog/one-take-creation-flexible-referencing-introducing-seedance-2-5) |
| **Image generation** | Seedream 5.0 Pro → **Seedream 5.5 (Nov 9)** for image creation, editing precision and consistency. | [Release](https://seed.bytedance.com/en/blog/more-realistic-images-more-stable-editing-across-100-rounds-introducing-seedream-5-5) |
| **Speech/audio & live interaction** | **Seed Audio 1.0** creates audio content; **SeedRealtime** handles simultaneous hearing/seeing/speaking in full-duplex interaction. | [Seed Audio](https://seed.bytedance.com/en/research) · [SeedRealtime](https://seed.bytedance.com/en/seedrealtime) |
| **Alternative decoding / open research** | **Seed Diffusion Preview** is experimental diffusion-language modeling; **Seed-OSS-36B** is a separately released foundation-model research artifact. | [Portfolio](https://seed.bytedance.com/en/seed_model_portfolio) · [weights](https://huggingface.co/ByteDance-Seed/Seed-OSS-36B-Instruct) |

## 3. First-party systems and research — what deserves an entry

| Workstream | Representative work | What a systems reader should know |
|---|---|---|
| **Parallelism and compute/communication** | [Triton-distributed](https://github.com/ByteDance-Seed/Triton-distributed) · [FLUX/COMET](https://github.com/bytedance/flux) · [TileLink](https://arxiv.org/abs/2503.20313) | ByteDance publishes programmable/fused communication–compute research relevant to MoE and distributed execution. FLUX/COMET's major published use includes **training**; hardware/backend support is version-dependent. |
| **Compiler and inference operators** | [ByteIR](https://github.com/bytedance/byteir) · [ByteTransformer](https://github.com/bytedance/ByteTransformer) | MLIR-based compiler infrastructure and the historical variable-length **BERT encoder** inference library; neither is by itself a current vLLM-style decoder scheduler. |
| **Adjacent systems** | [MegaScale-Omni](https://seed.bytedance.com/en/research) · [VeOmni](https://github.com/ByteDance-Seed/VeOmni) · [Charon](https://arxiv.org/abs/2605.17164) | Training and simulation references only. |
| **Networking / storage-adjacent systems** | [ByteExpress](https://arxiv.org/abs/2610.12815) | Production RDMA transport lessons; the published deployment concerns parameter-server recommendation/search inference, **not** a documented LLM KV-transfer implementation. |
| **Model efficiency and frontier mechanisms** | [UltraMem](https://arxiv.org/abs/2411.12364) · [Seed Diffusion Preview](https://seed.bytedance.com/en/seed_model_portfolio) · [Seed selected publications](https://seed.bytedance.com/en/research) | Sparse memory architectures, alternative decoding and state reuse offer distinct research threads without proving deployment in Doubao/Seed2.1. |
| **Agent workload** | [HarnessDev](https://seed.bytedance.com/en/public_papers) · [S³Gym / Aspire / Chain-of-Experience](https://seed.bytedance.com/en/public_papers) · [EdgeBench](https://seed.bytedance.com/en/research) | Tool interactions change prompt lengths and idle intervals. |
| **Other workloads** | [Seed GR-RL](https://seed.bytedance.com/en/models) · [Seed3D 2.0](https://seed.bytedance.com/en/research) · [Depth Anything 3](https://github.com/ByteDance-Seed/Depth-Anything-3) | Separate from text decoding. |

**Ascend builds.** [Triton-distributed's build notes](https://github.com/ByteDance-Seed/Triton-distributed/blob/5faca681ba50fd6ac5fc7e99db6b885cdd0add2b/README.md#L32-L44) retain Ascend/RDMA on `triton-v3.4`. The Triton 3.7 plugin omits Ascend. Neither the GPU FlashComm benchmark below nor the older branch validates the [fixed 910B2 pair](../topics/README.md#固定实验平台).

**A control for compressed KV.** The Seed team's [phase sensitivity study](https://seed.bytedance.com/en/public_papers/periodic-weak-spots-phase-sensitivity-from-chunked-kv-cache-compression) reports retrieval accuracy gaps of up to 40 percentage points across positions within a compression window in open-weight models. Move the same fact through one full stride at fixed prompt length and report the worst position alongside the mean. The study does not identify Ark's compression policy.

**November 21 first-party manuscript addition (research, not a deployed product claim):** [Twindex](https://arxiv.org/abs/2611.25078) addresses tiered Sparse Attention Index Cache residency on actual long-context GPU workloads. [RSIBench-Infra](https://arxiv.org/abs/2611.24395) (ByteDance Seed/Tsinghua AIR authors) evaluates Agent optimization of **20 training+inference infrastructure tasks** with GPU/Ascend targets and quality-gated OCI-layer submissions. Neither establishes deployment in Doubao/Volcano or a working 910B2 optimization. Full [source review](../reviews/NOVEMBER_2026_HIGH_RECALL_RESWEEP_20261121.md).

### FlashComm: which bytes and which capacity are actually saved?

**Wire traffic.** For hidden size 7,168 the [MXFP8 format](https://github.com/ByteDance-Seed/Triton-distributed/blob/5faca681ba50fd6ac5fc7e99db6b885cdd0add2b/FlashComm/include/flash_comm/quantization/mxfp8.h#L34-L76) sends 7,168 data bytes + 224 scale bytes, padded to 7,424 rather than 14,336 BF16 bytes. The [benchmark](https://github.com/ByteDance-Seed/Triton-distributed/blob/5faca681ba50fd6ac5fc7e99db6b885cdd0add2b/FlashComm/tests/ep/test_mxfp8_dispatch_intranode.py#L446-L475) counts only **deduplicated remote rows** for dispatch. Two top-k experts on the same remote rank need not cost two payloads. Standalone quantization instead counts HBM reads and writes. On four SM90 GPUs, [the published 4,096-token/rank case](https://github.com/ByteDance-Seed/Triton-distributed/blob/5faca681ba50fd6ac5fc7e99db6b885cdd0add2b/docs/flashcomm/index.rst#L149-L172) takes 0.681 ms for separate quantization and dispatch vs 0.598 ms fused; even its end-to-end dispatch measure excludes the rest of inference.

**Receive buffers.** In the [four-rank chunked EP example](https://github.com/ByteDance-Seed/Triton-distributed/blob/5faca681ba50fd6ac5fc7e99db6b885cdd0add2b/docs/flashcomm/index.rst#L204-L210), 1,024 tokens per rank × top-8 can concentrate 32,768 assignments on one rank. The [planner](https://github.com/ByteDance-Seed/Triton-distributed/blob/5faca681ba50fd6ac5fc7e99db6b885cdd0add2b/FlashComm/python/flash_comm/ep/chunk_plan.py#L81-L113) also reserves up to 127 padding rows for each of 64 local experts. A one-chunk capacity of **40,895 fails; 40,896 passes** this shape check.

The example actually budgets **eight** chunks. At 8,192 tokens per rank the [capacity formula](https://github.com/ByteDance-Seed/Triton-distributed/blob/5faca681ba50fd6ac5fc7e99db6b885cdd0add2b/FlashComm/tests/ep/chunked_ep_reference.py#L101-L107) gives the same 270,272 rows as one-shot allocation, and [both benchmark arms](https://github.com/ByteDance-Seed/Triton-distributed/blob/5faca681ba50fd6ac5fc7e99db6b885cdd0add2b/FlashComm/tests/ep/test_ep_chunked_perf.py#L189-L220) receive that limit. Similar active-step times here demonstrate low overhead, not lower peak memory. To test capacity, hold the buffer fixed as total tokens grow and include [planning and layout](https://github.com/ByteDance-Seed/Triton-distributed/blob/5faca681ba50fd6ac5fc7e99db6b885cdd0add2b/FlashComm/tests/ep/test_ep_chunked_perf.py#L342-L371) in the comparison.

## 4. Serving and AI products — ecosystem map, not undocumented internals

Use the [product directory](https://www.bytedance.com/products-services) to identify the client. For reproducible comparisons specify the Ark API, endpoint ID, cache mode and request sequence.

### Does a stable routing key prove a cache hit?

[Ark's context-cache contract](https://docs.volcengine.com/docs/ark/context-cache?lang=zh) distinguishes **affinity** from a **measured read**. On supported models, implicit caching is automatic. `prompt_cache_key` improves affinity but does not prevent rerouting after a failover. In Ark's `doubao-seed-2-1-pro-260915` example, changing the question after a shared prefix moves the Responses counter `usage.input_tokens_details.cached_tokens` from 0 to 1,336. Chat uses `prompt_tokens_details` instead.

**A zero can mean two different things.** In the [API comparison](https://docs.volcengine.com/docs/ark/context-cache?lang=zh), public Batch Chat currently returns a constant zero even when the model supports implicit caching. Exclude those rows from online miss-rate estimates. The guide's 1,336-token observation belongs to Seed 2.1 Pro, even though newer examples use Seed 2.2 Turbo.

**Fixed prefixes.** A non-streaming create with `caching.type=enabled` and `caching.prefix=true` stores at least 256 input tokens and produces zero output tokens. Reuse its response ID on independent requests. A read can hit with writes disabled.

**Can a read succeed without extending the chain?** Under Ark's [Responses session rules](https://docs.volcengine.com/docs/ark/context-cache?lang=zh), let A write a cache entry, then link B to A with `caching.type=disabled`. B can read A but adds nothing to its cache. A disabled C linked to B can still read A. An enabled C pointing directly to uncached B gets HTTP 400. `store=true` preserves the response separately. This service contract leaves the underlying placement and failover mechanism unspecified.

## 5. Reading order

[FlashComm](#flashcomm-which-bytes-and-which-capacity-are-actually-saved) → [专家并行](../topics/moe-sparse-execution/industry.md) · [方舟缓存链](#does-a-stable-routing-key-prove-a-cache-hit) → [前缀复用与交付](../topics/kv-cache-memory/industry.md)。
