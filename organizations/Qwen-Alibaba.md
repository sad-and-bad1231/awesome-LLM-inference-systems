# Alibaba Group / Qwen

**A compact map of Alibaba's public AI-system work:** Qwen models → inference/serving → agent harnesses → training/RL → edge runtimes and the chip/cloud substrate.

[← Organizations](README.md) · [← Home](../README.md) · [Detailed source audit and evidence boundaries](../reviews/ALIBABA_PRIMARY_SOURCE_AUDIT_20261112.md)

## 1. The technology map

| Layer | Main work | What to understand |
|---|---|---|
| **Models** | [Qwen3.5–3.8](https://github.com/QwenLM/Qwen3.8) · [Flash-Next](https://github.com/QwenLM/Qwen3.8-Flash-Next) · [Qwen4-35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B) · [Qwen4-Max (Nov 16)](https://qwen.ai/blog/qwen4-max) · [earlier Preview](https://www.alibabacloud.com/help/en/model-studio/qwen4-max-preview) | Hybrid GDN/attention, QSA, MoE, multimodal and long-context execution contracts. |
| **Inference engines** | [RTP-LLM report](https://arxiv.org/abs/2611.00967) · [BladeLLM deployment](https://www.alibabacloud.com/help/en/pai/deploy-an-llm/) | Distinct engines. Original RTP-LLM repository unavailable at the Dec 30 check. |
| **Serving / KV** | [InferX](https://www.alibabacloud.com/help/en/pai/inferx-overview) · [FlashKV](https://www.alibabacloud.com/help/en/pai/inferx-kv-cache) · [Tair KVCache](https://github.com/alibaba/tair-kvcache) | Routing, shared multi-tier KV, global metadata management and trace simulation. |
| **Systems research** | [LMetric](https://www.usenix.org/conference/osdi26/presentation/zhang-dingyan) · [ServeGen](https://github.com/alibaba/ServeGen) · [EPIC](https://doi.org/10.1145/3789240.3829201) · [RollArt](https://www.usenix.org/conference/osdi26/presentation/gao) · [MCP Gateway](https://atc.sigops.org/2026/accepted.html) | Request routing, production workloads, MoE communication, agentic RL and tool-access infrastructure. |
| **Agent stack** | [AgentScope 2.0](https://github.com/agentscope-ai/agentscope) · [Qwen-Agent](https://github.com/QwenLM/Qwen-Agent) · [Mobile-Agent / GUI-Owl](https://github.com/X-PLUG/MobileAgent) · [ToolCUA](https://github.com/X-PLUG/ToolCUA) · [AgentCore](https://www.alibabacloud.com/help/en/agentcore/agentcore-product-overview) | Agent harness, tool use/planning, GUI agents, enterprise lifecycle management. |
| **Training / RL** | [PAI-Megatron-Patch](https://github.com/alibaba/Pai-Megatron-Patch) · [ChatLearn](https://github.com/alibaba/ChatLearn) · [ROLL](https://github.com/alibaba/ROLL) · [ROCK](https://github.com/alibaba/ROCK) · [ms-swift](https://github.com/modelscope/ms-swift) | Pretraining, post-training, distributed rollout, agent environments and fine-tuning. |
| **Compiler / kernels** | [BladeDISC](https://github.com/alibaba/BladeDISC) · [EasyDist](https://github.com/alibaba/easydist) · [AAAI KV prefetch](https://github.com/alibaba/vllm_xformers_prefetch) | Dynamic-shape compilation, parallelization, memory/compute overlap; EPIC covers MoE communication. |
| **Edge inference** | [MNN](https://github.com/alibaba/MNN) · [MNN-Pocket](https://arxiv.org/abs/2611.12311) · [Walle](https://www.usenix.org/conference/osdi22/presentation/lv) | Cross-platform on-device LLM inference and device-cloud execution. |
| **Chip / cloud substrate** | [Zhenwu V900 and AI roadmap](https://www.alibabagroup.com/en-US/document-2041268239081668608) · [Agentic Cloud](https://www.alibabacloud.com/blog/603589) | AI accelerator, supernode/network/storage, AI-native and agent-native cloud services. |

Trace Qwen4-35B-A3B from released weights to a specific backend below. Alibaba also describes two serving engines, manages FlashKV through PAI and publishes Tair KVCache separately.

## 2. Qwen: model architecture that changes execution

- [Qwen official repositories](https://github.com/QwenLM) are the entry point for model implementations and open weights. Qwen3 includes dense and MoE variants, reasoning modes, coding and multimodal families.
- [Qwen3-Next / Qwen3.5–3.8](https://github.com/QwenLM/Qwen3.8) develops a hybrid **Gated DeltaNet (GDN) recurrent state + attention** architecture. This creates two different state-management paths: recurrent state and conventional attention KV.
- [Qwen3.8-Flash-Next](https://github.com/QwenLM/Qwen3.8-Flash-Next) previewed the Qwen4 design: **GDN + Qwen Sparse Attention (QSA)**, Gated Residual, N-gram Embedding and asynchronous host-memory prefetch. It is explicitly a preview of the architecture direction for Qwen4, **not the Qwen4 release itself**.
- [Qwen3.8-Max and Qwen3.8-Omni](https://github.com/QwenLM/Qwen3.8) extend the current flagship and multimodal families; the [Model Studio catalog](https://www.alibabacloud.com/help/en/model-studio/models) is the current API-family inventory.
- **[Qwen-AgentWorld-35B-A3B](https://github.com/QwenLM/Qwen-AgentWorld)** (June 2026) is a language world model for simulating agent environments across MCP, Search, Terminal, SWE, Android, Web and OS; [AgentWorldBench](https://huggingface.co/datasets/Qwen/AgentWorldBench) provides paired real-environment observations. This is agent training/evaluation infrastructure, not a serving engine.
- **[Qwen4-Max (official release, Nov 16, 2026)](https://qwen.ai/blog/qwen4-max):** The Qwen Team reports a **2.4T-parameter backbone, 71B activated/token plus 328B N-gram embedding parameters**, 1M context and native visual support. This is an API/model architecture milestone, not a public Qwen4-Max open-weight or published RTP-LLM/BladeLLM kernel benchmark. The company reports task-level token-efficiency and API cost improvements, which must **not** be equated with isolated serving-engine throughput. Qwen4-Max-Preview is a preceding November 11 API stage, not a separate paper.
- **[Qwen4-Max-Preview](https://www.alibabacloud.com/help/en/model-studio/qwen4-max-preview)** was a Nov 11–25 API preview. The [Dec 4 open release](https://github.com/QwenLM/Qwen4/blob/a2d8b7b6ebc9500b13725877f2cefacae5e72e25/README.md#L50) is **Qwen4-35B-A3B**, not Max; see also the [official FP8 checkpoint](https://huggingface.co/Qwen/Qwen4-35B-A3B-FP8). The [model card](https://huggingface.co/Qwen/Qwen4-35B-A3B/blob/c93e56b88723044caa5fb44d752795e41f7a0cc8/README.md) records a Dec 7 **MTP-only** revision. Pin the checkpoint as well as the engine before comparing acceptance: the backbone can be unchanged while the drafter changes.
- Alibaba's [September 2026 roadmap](https://www.alibabagroup.com/en-US/document-2041268239081668608) also names Qwen4.5 and Qwen5 as future generations, with a stated scale ambition up to 5–10T parameters. Treat this as a roadmap, not a released architecture or available checkpoint.
- [Qwen3-Coder](https://github.com/QwenLM/Qwen3-Coder), [Qwen3-VL](https://github.com/QwenLM/Qwen3-VL) and [Qwen3-Omni](https://github.com/QwenLM/Qwen3-Omni) matter because long coding sessions and streaming multimodal inputs create different serving workloads from ordinary text chat.
- Historical context: [M6](https://arxiv.org/abs/2103.00823) and [OFA](https://proceedings.mlr.press/v162/wang22al.html) are earlier DAMO multimodal/pretraining work; useful lineage, but not today's online inference runtime.

### Qwen4-35B-A3B: which rows run which attention path?

The [model inventory](https://huggingface.co/Qwen/Qwen4-35B-A3B/blob/c93e56b88723044caa5fb44d752795e41f7a0cc8/README.md#model-overview) lists 20B n-gram embedding and 2B MTP parameters **in addition to** the 35B backbone (3B active). The [checkpoint configuration](https://huggingface.co/Qwen/Qwen4-35B-A3B/blob/c93e56b88723044caa5fb44d752795e41f7a0cc8/config.json) marks 30 of 40 backbone layers as `linear_attention` and ten as `full_attention`. The latter name does **not** imply a dense scan: [QSA](https://docs.sglang.io/cookbook/autoregressive/Qwen/Qwen4-35B-A3B) uses an indexer (compression ratio 4; 512 blocks, or 2,048 tokens). Keep the GDN recurrent state, attention KV, and compressed index keys separate when estimating memory.

- **Mixed batches.** On the [Ascend standard metadata path](https://github.com/vllm-project/vllm-ascend/blob/86e5d7adc9ba54365cc85911362d20ca76275571/vllm_ascend/models/qwen4_exp/qsa.py#L1400-L1435), a prefill row can trigger a request plan (for C8, prefill union must be enabled). The [dispatcher](https://github.com/vllm-project/vllm-ascend/blob/86e5d7adc9ba54365cc85911362d20ca76275571/vllm_ascend/models/qwen4_exp/attention_dispatch.py#L211-L255) sends adjacent prefill requests through a union path and decode spans through regular block-sparse attention. Capture, full PCP graph and HiSparse have separate handling. One batch label does not identify every row's kernel.
- **Storage versus execution precision.** For [MXFP8 C8 union prefill](https://github.com/vllm-project/vllm-ascend/blob/86e5d7adc9ba54365cc85911362d20ca76275571/vllm_ascend/models/qwen4_exp/qsa.py#L1112-L1140), current K/V and cached pages materialize a step-local BF16 working set. Account for those temporary bytes separately from persistent cache capacity.
- **Checkpoint and image pairing.** The [Ascend guide](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/docs/source/tutorials/models/Qwen4-35B-A3B.md#L11-L15) dates initial support to v0.34.0rc1. Its [current examples](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/docs/source/tutorials/models/Qwen4-35B-A3B.md#L25-L38) require matching allocator and weight revisions. The initial images take legacy W4A8. With the unified QSA allocator, the examples use updated W4A8 on A2, W4A8C8 on A3 and W4A8C8-MXFP on 950DT. The [A2 example](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/docs/source/tutorials/models/Qwen4-35B-A3B.md#L193-L204) offloads n-gram embeddings to CPU. On 950DT both [colocated](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/docs/source/tutorials/models/Qwen4-35B-A3B.md#L311-L317) and [split](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/docs/source/tutorials/models/Qwen4-35B-A3B.md#L672-L684) examples use MXFP8 KV and BF16 recurrent state, but MTP depth changes from three to two. Pin it before attributing a latency change to disaggregation.
- **Can one prefill export an intermediate recurrent state?** [Ascend main #29041](https://github.com/vllm-project/vllm-ascend/pull/29041) tested TP1 on A5. The [opt-in path](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/ops/gdn_checkpoint.py#L19-L77) needs the fused chunk32 kernel and an eligible eager, non-pooled Mooncake V2 producer. If any layer cannot export, the scheduler can still split the step. The PR lacks a paired same-card timing baseline. Keep this separate from A2 and the [fixed v0.32 pair](../topics/README.md#固定实验平台).
- **Which variants run on other accelerators?** [Core's Qwen4 recipe](https://github.com/vllm-project/vllm/blob/37b2451dfbb028753125338cc8659343f488a291/recipes/models/Qwen/Qwen4-35B-A3B.yaml#L486-L489) pairs Zhenwu M890 with BF16 or FP8 at TP1, and 810E with BF16 at TP2 plus expert parallelism. Hygon BW1100 uses a [SlimQuant W8A8 conversion](https://github.com/vllm-project/vllm/blob/37b2451dfbb028753125338cc8659343f488a291/recipes/models/Qwen/Qwen4-35B-A3B.yaml#L201-L214) or, on the 144 GB variant, official FP8. With speculation enabled, [PPU asks for three drafts and HCU for two](https://github.com/vllm-project/vllm/blob/37b2451dfbb028753125338cc8659343f488a291/recipes/models/Qwen/Qwen4-35B-A3B.yaml#L81-L98).

**Regional hosted releases.** The [Model Studio Singapore release list](https://www.alibabacloud.com/help/en/model-studio/newly-released-models) includes the Dec 7–8 additions `qwen3.8-omni-flash`, `qwen-image-3.0-pro`, `wan3.0-video` / `wan3.0-video-prime`, `qwen-audio-3.1-understanding` and `qwen3.7-text-embedding`. Dec 15 adds DeepSeek-V4.1-Flash-1214 and Dec 25 adds two `mindlab/macaron-v1.1` variants. Listing a model establishes regional availability without identifying its inference engine.

## 3. Inference engines and the PAI platform

<a name="rtp-llm--open-source-production-inference-engine"></a>

### RTP-LLM — reports and historical code

Alibaba's [May report](https://arxiv.org/abs/2605.29639) and [October follow-up](https://arxiv.org/abs/2611.00967) describe the same engine, from model loading and P/D transfer to operating across model generations. Alibaba's [ACK walkthrough](https://help.aliyun.com/en/ack/cloud-native-ai-suite/use-cases/use-rtp-llm-to-deploy-qwen-model-inference-service-based-on-ack) pairs RTP-LLM with Qwen1.5-4B-Chat on A10 or T4. That example predates Qwen4.

The original `alibaba/rtp-llm` repository and pinned TCP source returned 404 on Dec 30. A [third-party copy at the original commit](https://github.com/macrogrants/alibaba-rtp-llm/blob/efb58012fff299698b13dea3d86b8d7884536d69/rtp_llm/cpp/cache/connector/p2p/transfer/tcp/TcpTransferService.cc#L123-L137) preserves the decode worker's timeout, cancellation and copy checks. Use it for historical inspection only. Current distribution and deployment remain unverified.

### BladeLLM — PAI's in-house inference engine

[PAI deployment guide](https://www.alibabacloud.com/help/en/pai/deploy-an-llm/) · [PAI acceleration overview](https://www.alibabacloud.com/help/en/pai/ai-acceleration-1/) · [Qwen2.5-1M technical report](https://qianwen-res.oss-cn-beijing.aliyuncs.com/Qwen2.5-1M/Qwen2_5_1M_Technical_Report.pdf)

PAI describes BladeLLM as its high-performance LLM inference engine, with model-specific optimization, quantization, batching, GPU-memory management and asynchronous/distributed execution. The Qwen2.5-1M report says its API service is powered by BladeLLM and discusses long-sequence prefill/decode optimizations.

**Boundary:** BladeLLM is distinct from RTP-LLM. The public evidence used here is product documentation and technical reports; no public BladeLLM engine repository was identified. Do not infer source-level behavior from the product description.

### PAI deployment and managed serving

- [PAI-EAS LLM deployment](https://www.alibabacloud.com/help/en/pai/deploy-an-llm/) is the managed deployment/service layer. It can expose different engines, including vLLM, SGLang and BladeLLM.
- [InferX](https://www.alibabacloud.com/help/en/pai/inferx-overview) documents inference orchestration such as routing, P/D coordination, cache-aware scheduling and model warm-up.

Keep the **engine**, **deployment platform** and **managed cache service** as separate layers.

## 4. KV infrastructure: Tair KVCache and FlashKV

### Tair KVCache — open-source global cache management and simulation

[Repository](https://github.com/alibaba/tair-kvcache) · [Architecture guide](https://github.com/alibaba/tair-kvcache/blob/main/docs/design/module_architecture.md) · [Chinese README](https://github.com/alibaba/tair-kvcache/blob/main/README_zh.md)

Two components are especially useful:

- **Tair KVCache Manager (KVCM):** a global metadata manager. It supports prefix / sliding-window / hybrid-attention matching, cache-location indexing, two-phase writes, capacity control, eviction, garbage collection and tier migration.
- **Tair KVCache HiSim:** a CPU-based inference simulator that replays workload traces to estimate TTFT, TPOT and throughput without occupying GPUs.

A positive match identifies where to read. The engine still transfers payloads. [Main's lookup timer](https://github.com/alibaba/tair-kvcache/blob/36f1a3b12abf7ba920dcf7adfac20de4c47b3bbb/src/master/manager/meta_searcher.cc#L870-L909) measures overlapping host projection callbacks by wall-clock union, so summing worker durations overstates that phase.

**慢写会在哪一层拖住读请求？** 截至 2026-12-31，服务端 [#640](https://github.com/alibaba/tair-kvcache/pull/640) 已合入 `main`。[调度逻辑](https://github.com/alibaba/tair-kvcache/blob/457e2906d4dd2de6a59652551369b5820c076031/docs/design/service_request_dispatch.md#L1-L32)允许两条队列共享空闲线程，各自限容。可与[其他系统的状态交接](china-engineering.md#路由与状态交接)对读。

下表对应 `release/kvcm_v10`。#617 后来改为回移 #640，最终关闭未合入。表中保留的是旧版固定双池方案及作者当时报告的结果，不能据此推断新版效果。#620 已合入，客户端默认仍共享连接。

| 队列与状态 | 隔离方式 | 作者结果与复核条件 |
|---|---|---|
| [Server #617](https://github.com/alibaba/tair-kvcache/pull/617) 关闭未合入 | A [dedicated worker pool](https://github.com/alibaba/tair-kvcache/blob/1f486b9a48f4a9c7596399f48758b566c468579f/kv_cache_manager/service/service_request_pools.h#L23-L33) for location, length and metadata queries over HTTP and gRPC. | Under write saturation the authors saw 4,800 shared-pool requests rejected and 9,600 isolated matches succeed across two runs. The same PR also [changes logging](https://github.com/alibaba/tair-kvcache/commit/1f486b9a48f4a9c7596399f48758b566c468579f). A blocked synchronous console can still stall reads. |
| [C++ client #620](https://github.com/alibaba/tair-kvcache/pull/620) 已合入 | Optional [gRPC connections and timeout](https://github.com/alibaba/tair-kvcache/blob/aee5e760b29fd09f3e32952c61bd98aed01ae214/kv_cache_manager/client/src/internal/config/meta_channel_config.h#L62-L74). The [method set](https://github.com/alibaba/tair-kvcache/blob/aee5e760b29fd09f3e32952c61bd98aed01ae214/kv_cache_manager/client/src/internal/stub/grpc_stub.cc#L151-L160) adds backend and host queries but omits `GetCacheMeta`. | In a lossless write-burst simulation, a separate connection reduced Match p99 from 397.8 to 44.1 ms. In the intermittent-read test, large-read p99 rose from 14.87 to 21.90 ms. |

Trace both queues for the same RPC. A client can fall back to a ready shared connection, and a server worker pool cannot remove client contention. Both proposals measure metadata calls. Neither times KV delivery or TTFT.

### FlashKV — PAI's managed cluster-wide KV cache service

[Official documentation](https://www.alibabacloud.com/help/en/pai/inferx-kv-cache)

FlashKV shares prefix KV across service replicas and uses memory, disk and remote-storage tiers. It is a cache service used alongside an inference engine, **not an inference engine itself**.

**Do not conflate them:** Tair KVCache is a public codebase with KVCM and HiSim; FlashKV is documented as a PAI managed service. The sources reviewed here do not establish that both expose the same implementation.

## 5. Production LLM systems research

These works reveal how Alibaba studies real serving systems beyond model architecture.

| Work | Venue | Main question | Entry point |
|---|---|---|---|
| **LMetric / Simple Is Better** | OSDI 2026 | Combine KV reuse opportunity and instance load for request routing without a tuned linear weight. | [Paper](https://www.usenix.org/conference/osdi26/presentation/zhang-dingyan) |
| **ServeGen** | NSDI 2026 | Generate realistic online workloads from billions of production requests across 12 models. | [Paper](https://www.usenix.org/conference/nsdi26/presentation/xiang-servegen) · [code and traces](https://github.com/alibaba/ServeGen) |
| **ACDC / Batched in Back** | SOSP 2026 | Characterize and optimize offline batch inference; a different problem from online TTFT/TPOT serving. | [Paper](https://doi.org/10.1145/3830418.3843877) · [offline traces](https://github.com/alibaba/ServeGen/tree/main/data/offline) |
| **Model-as-a-Service in the Wild (xMaaS)** | ATC 2026 | Analyze production LLM clusters, model/application diversity, GPU allocation and P/D imbalance. | [Paper and trace](https://github.com/alibaba/clusterdata/tree/master/cluster-trace-v2026-maas) |
| **StriaTrace** | OSDI 2026 | Low-overhead tracing and diagnosis for production LLM inference anomalies. | [Paper](https://www.usenix.org/conference/osdi26/presentation/wu-haonan) |
| **EPIC / Balancing and Beyond** | SIGCOMM 2026 | MoE Expert Parallelism: balance expert compute and NIC traffic, adapt transport to topology, and overlap communication. | [Paper DOI](https://doi.org/10.1145/3789240.3829201) · [accepted-paper list](https://conferences.sigcomm.org/sigcomm/2026/accepted/) |
| **Chorus** | ATC 2026 | GPU–CPU cooperative serving for length-skewed decode. | [Accepted paper](https://atc.sigops.org/2026/accepted.html) |
| **CacheFS** | ATC 2026 | Peer-to-peer cooperative caching for model-weight distribution; **weight cache, not KV cache**. | [Accepted paper](https://atc.sigops.org/2026/accepted.html) |
| **Axon** | ATC 2026 | Asynchronous global KV-aware scheduling across instances for agentic workloads. | [Accepted paper](https://atc.sigops.org/2026/accepted.html) |
| **Asynchronous KV Cache Prefetching** | AAAI 2026 | Overlap attention compute with Hopper L2 prefetch to hide KV memory latency. | [Paper](https://doi.org/10.1609/aaai.v40i25.39224) · [code](https://github.com/alibaba/vllm_xformers_prefetch) |
| **Scaling LLM Agent Tool Access: The MCP Gateway** | ATC 2026 | Manage and scale tool access for LLM agents; adjacent to serving infrastructure rather than a model execution engine. | [Accepted paper and authors](https://atc.sigops.org/2026/accepted.html) |

**How to read the list:** LMetric is request routing; ServeGen/ACDC/xMaaS are workload and production evidence; EPIC is MoE communication; Chorus is CPU–GPU decode cooperation; CacheFS is weight distribution; Axon is distributed KV-aware scheduling; StriaTrace is observability. They solve different layers and should not be collapsed into one “Alibaba inference engine”.

The AAAI prefetch paper is already in our canonical [KV Cache & Context Memory](../topics/kv-cache-memory.md) list. LMetric, ServeGen, ACDC, xMaaS and StriaTrace are also already indexed. **EPIC, Chorus, CacheFS and Axon are conference-accepted papers but still require our strict source/method/artifact review before canonical admission.**

[Heterogeneity at Hyperscale (OSDI 2026)](https://www.usenix.org/conference/osdi26/presentation/li-suyi) is another useful adjacent work on heterogeneous GPU-cluster resource management; it is cluster scheduling, not an LLM request scheduler.

## 6. Agent frameworks, GUI agents and enterprise harness

- **[AgentScope 2.0](https://github.com/agentscope-ai/agentscope)** — Tongyi Lab's open-source agent framework, repositioned as a general-purpose **Agent Harness** in the Nov 11, 2026 [first-party article](https://www.alibabacloud.com/blog/from-agent-framework-to-agent-harness-a-new-positioning-for-the-open-source-agentscope-project_603759). Focus: long-horizon task orchestration, tool execution, service-side coordination and isolated sandbox execution.
- **[AgentScope Java 2.0](https://github.com/agentscope-ai/agentscope-java)** — Java counterpart for distributed enterprise agents, with event streaming, permissions, workspace/sandbox, multi-agent orchestration and production deployment. The Python and Java repositories are distinct implementations under the AgentScope ecosystem.
- **[Spring AI Alibaba](https://github.com/alibaba/spring-ai-alibaba)** — Alibaba's Java agent framework and graph runtime, with workflow orchestration, context engineering, HITL, MCP/A2A and an Admin platform for visual development/observability. Treat it as an enterprise application framework, not an LLM inference engine.
- **[Qwen-Agent](https://github.com/QwenLM/Qwen-Agent)** — Qwen's tool-use, planning and RAG application framework; includes the [DeepPlanning benchmark](https://qwenlm.github.io/Qwen-Agent/en/benchmarks/deepplanning/). It is an application/agent framework, not the RTP-LLM engine.
- **[Mobile-Agent / GUI-Owl 1.5](https://github.com/X-PLUG/MobileAgent)** — Tongyi Lab's cross-platform GUI agent line for desktop, mobile and browser interaction; [GUI-Owl 1.5 report](https://arxiv.org/abs/2602.16855). **[ToolCUA](https://github.com/X-PLUG/ToolCUA)** (May 2026) adds GUI/tool path selection with trajectory synthesis and online Agentic RL; [paper](https://arxiv.org/abs/2605.12481). [UI-S1](https://arxiv.org/abs/2509.11543) was accepted to ACL 2026 main.
- **[AgentCore](https://www.alibabacloud.com/help/en/agentcore/agentcore-product-overview)** — Alibaba Cloud's managed agent build/run/governance platform; [Agent Security Center](https://www.alibabacloud.com/help/en/asc/product-overview/what-is-the-agent-security-center) covers lifecycle security and compliance. These are product services, not public agent-runtime source.
- **[Agent Context / Context Engine](https://www.alibabagroup.com/en-US/document-2041268239081668608)** — enterprise context and long-term memory service in Alibaba Cloud's 2026 full-stack roadmap.

## 7. Edge, training, RL and developer ecosystem

- **[MNN](https://github.com/alibaba/MNN) / [MNN-LLM](https://github.com/alibaba/MNN/tree/master/transformers):** cross-platform inference runtime for mobile, PC and IoT. [Walle (OSDI 2022)](https://www.usenix.org/conference/osdi22/presentation/lv) is the earlier device-cloud collaborative ML system built around MNN.
- **[MNN-Pocket-0.3B](https://arxiv.org/abs/2611.12311):** Nov 2026 mobile-native model/runtime co-design; 32K context and INT4 package. Keep its phone throughput separate from cloud-serving measurements.
- **[PAI-Megatron-Patch](https://github.com/alibaba/Pai-Megatron-Patch):** Alibaba Cloud's Megatron-based LLM/VLM pretraining, SFT, RL and checkpoint-conversion toolkit.
- **[ChatLearn](https://github.com/alibaba/ChatLearn):** distributed alignment/RL orchestration, integrating Megatron/FSDP training with vLLM/SGLang rollout.
- **[ROLL](https://github.com/alibaba/ROLL) + [ROCK](https://github.com/alibaba/ROCK):** ROLL is a multi-role distributed RL training library; ROCK manages isolated, scalable environments for agentic RL.
- **[Let It Flow: Agentic Crafting on Rock and Roll](https://arxiv.org/abs/2512.24873)** (technical report) presents the Agentic Learning Ecosystem (ALE): ROLL for post-training, ROCK for environment management, iFlow CLI for agent execution, and the ROME agentic model trained on interaction trajectories. Keep it as an ecosystem report, distinct from the OSDI RollArt systems paper.
- **RollArt (OSDI 2026):** disaggregates multi-task agentic RL across compute-optimized GPUs, bandwidth-optimized GPUs, CPU environments and serverless reward evaluation. The authors report 1.31–2.05× training-time reduction and a 3,000+ GPU Alibaba deployment. [Paper](https://www.usenix.org/conference/osdi26/presentation/gao). This is **RL training infrastructure**, not online inference serving.
- **[ms-swift](https://github.com/modelscope/ms-swift):** ModelScope community's broad training/fine-tuning, RL, inference, evaluation, quantization and deployment toolkit. It is an ecosystem project, not an Alibaba-only inference engine.
- **[EasyDist](https://github.com/alibaba/easydist) + [BladeDISC](https://github.com/alibaba/BladeDISC):** supporting parallelization and compiler lines; useful infrastructure context, but not current standalone LLM serving engines.

## 8. Full-stack AI infrastructure roadmap

Alibaba's September 2026 Apsara roadmap connects four layers:

- **Compute.** T-Head announced [Zhenwu V900](https://www.alibabagroup.com/en-US/document-2041268239081668608) with FP8/FP4 support alongside the Yitian CPU roadmap. Alibaba's [November filing](https://www.hkexnews.hk/listedco/listconews/sehk/2026/1119/2026111900873.pdf#page=5) schedules commercial release for Q1 2027. The M890 and 810E recipes above cannot validate the V900.
- **AI Native Cloud:** PAI for model training/inference, plus CPFS and high-performance networking as data and cluster substrate.
- **Agent Native Cloud:** [AgentCore](https://www.alibabacloud.com/help/en/agentcore/agentcore-product-overview) and Agent Security Center for agent build/run/governance/security.
- **Context Engine:** Agent Context and OpenLake for enterprise context, memory and multimodal data access.

The same announcement reports Qwen3.8-Max iterative optimization experiments (33 automated cycles). This is a useful **RSI-on-model-development** signal, but it is not evidence of recursive self-improvement inside an inference engine. [Full-stack announcement](https://www.alibabagroup.com/en-US/document-2041268239081668608).


## 9. Suggested overview order

1. **Model and architecture:** [Qwen3.8-Flash-Next](https://github.com/QwenLM/Qwen3.8-Flash-Next) and the [Qwen4-35B-A3B execution path](#qwen4-35b-a3b-which-rows-run-which-attention-path).
2. **Inference and serving:** RTP-LLM, BladeLLM, InferX, FlashKV and Tair KVCache.
3. **Production systems research:** LMetric, ServeGen, ACDC, xMaaS, EPIC and StriaTrace.
4. **Agent stack:** AgentScope 2.0, Qwen-Agent, GUI-Owl/ToolCUA and AgentCore.
5. **Training and RL:** PAI-Megatron-Patch, ChatLearn, ROLL/RollArt and ROCK.
6. **Adjacent infrastructure:** MNN, BladeDISC/EasyDist and the T-Head/Agentic Cloud roadmap.

**Evidence boundary:** first-party code, co-authored papers, product documentation and author-reported benchmarks are labeled separately in the [detailed audit](../reviews/ALIBABA_PRIMARY_SOURCE_AUDIT_20261112.md). A product description is not source-code evidence; an accepted paper is not automatically a canonical admission; author-reported performance is not independent reproduction.
