# Google

A source-scoped map of Google's **inference kernels, TPU-native serving stacks, and agent-assisted infrastructure optimization**, plus publicly documented model architecture. This is not an account of Google's undisclosed Gemini production serving code.

[← Organizations](../README.md#organizations)

## Public Gemini endpoints and downloadable Gemma models

**Authorities:** [Gemini API complete model catalog](https://ai.google.dev/gemini-api/docs/models), [Gemma releases](https://ai.google.dev/gemma/docs/releases), [Gemma 4 model card](https://ai.google.dev/gemma/docs/core/model_card_4). This distinguishes **closed Gemini API IDs** from **downloadable Gemma weights**.

| Publicly listed family | Sub-models and inference implications | Official source |
|---|---|---|
| Gemini 4 | **Argon** (October origin), **Carbon** (Nov 10 broadly available), **Hydrogen** (Nov 12 agent-focused throughput), **Neon** (Nov 18 frontier iteration). These are differentiated closed-model API tiers; names are chemical elements, not disclosed TPU microarchitectures. | [Official API registry](https://ai.google.dev/gemini-api/docs/models) · [Carbon](https://blog.google/innovation-and-ai/models-and-research/gemini-models/gemini-4-carbon-now-available/) · [Hydrogen](https://blog.google/innovation-and-ai/models-and-research/gemini-models/introducing-gemini-4-hydrogen/) · [Neon](https://blog.google/innovation-and-ai/models-and-research/gemini-models/introducing-gemini-4-neon/) |
| Gemini 3 | 3.8 Flash; 3.6 Flash; 3.5 Flash-Lite; 3.1 Flash-Lite and older Pro/Flash preview entries | [Gemini API catalog](https://ai.google.dev/gemini-api/docs/models) |
| Gemini Live / speech | `gemini-4-live` / `gemini-4-live-translate` are WebSocket-only; 3.x speech endpoints include TTS. Dec 10 added `gemini-transcribe-1` via Interactions / generateContent and `gemini-transcribe-live-1` via Live API; compare those endpoints using different file and streaming metrics. | [Gemini API catalog](https://ai.google.dev/gemini-api/docs/models) · [Dec 10 changelog](https://ai.google.dev/gemini-api/docs/changelog#12-10-2026) |
| Gemini 2.5 | 2.5 Pro, Flash, Flash-Lite and audio versions (generation lineage; not new 2026 releases) | [Gemini API catalog](https://ai.google.dev/gemini-api/docs/models) |
| Gemini media and tools | `gemini-nano-banana-3` image generation became GA Dec 8; the Dec 10 changelog says Gemini Omni 1.1 Flash video requests route to 1.2. Lyria, Deep Research, Robotics ER and Embedding remain separate workloads. | [Dec 8 changelog](https://ai.google.dev/gemini-api/docs/changelog#12-08-2026) · [Dec 10 changelog](https://ai.google.dev/gemini-api/docs/changelog#12-10-2026) |
| Gemma 4 | **E2B, E4B, 12B Unified, 26B A4B MoE, 31B Dense**; small-device/per-layer embeddings, attention variants, MTP edition | [Gemma 4 model card](https://ai.google.dev/gemma/docs/core/model_card_4) |
| Other Gemma specializations | Gemma 3/3n, EmbeddingGemma 2, FunctionGemma, TranslateGemma, MedGemma, ShieldGemma | [Gemma release history](https://ai.google.dev/gemma/docs/releases) |

**Model IDs are not immutable benchmark baselines.** The [Gemini catalog](https://ai.google.dev/gemini-api/docs/models) now lists Gemini 4 Live and Live Translate as WebSocket-only and marks Argon deprecated: from **December 15, 2026**, Argon API calls are scheduled to route to Carbon. For a latency comparison, record the resolved model, interface and date. The [Gemma release log](https://ai.google.dev/gemma/docs/releases) separately records CellGemma E4B (December 1); a downloadable specialization is not a new Gemini serving tier.

**One request can decline writes and still read.** The [Dec 11 Gemini 4 announcement](https://ai.google.dev/gemini-api/docs/changelog#12-11-2026) schedules paid writes for **Jan 12, 2027**, not December. Under the [announced cache contract](https://ai.google.dev/gemini-api/docs/caching#opt-out-cache-writes), `cache_control.mode = "off"` suppresses new writes while preserving eligible reads. Interactions does not inherit this setting through `previous_interaction_id`. To compare a cold request with a warm one, vary the actual prefix and inspect usage; switching off writes alone is not a cold control.

### November 2026 model-release chronology and inference boundary

- **Argon** originated before November; **Carbon** was announced in late October and made broadly available for paying API users on **November 10**. Do not date the architecture announcement as its API general availability. [Google release](https://blog.google/innovation-and-ai/models-and-research/gemini-models/gemini-4-carbon-now-available/) · [official model card](https://deepmind.google/models/model-cards/gemini-4-carbon/).
- **Hydrogen** followed on **November 12** with lower-cost, interactive Agent/Code use cases. **Neon** followed on **November 18**, emphasizing top-tier reasoning and professional workloads. Differentiated model tiers shift workload distribution and spend; vendor-reported model quality, output tokens, API response time or price are not a validated internal TPU scheduler improvement. [Hydrogen](https://blog.google/innovation-and-ai/models-and-research/gemini-models/introducing-gemini-4-hydrogen/) · [Neon](https://blog.google/innovation-and-ai/models-and-research/gemini-models/introducing-gemini-4-neon/) · [Neon model card](https://deepmind.google/models/model-cards/gemini-4-neon/).
- **Inference source hierarchy:** prefer [TorchTPU/vLLM-TorchTPU](https://github.com/vllm-project/vllm-torchtpu), TPU Pallas/RaggedPagedAttention and [XLA Serving Engine](https://opensource.googleblog.com/2026/11/supercharging-xla-inference-xla-serving-engine.html) for inspectable execution evidence. Do not assign unpublished Gemini architecture, model parameter count or production-serving source code on the basis of API model branding.

## Foundational techniques and models

| Work | Inference relevance | Primary source |
|---|---|---|
| **Multi-Query Attention (MQA)** (2019) | Sharing key/value heads reduces autoregressive decode KV bandwidth. | [Paper](https://arxiv.org/abs/1911.02150) |
| **Efficiently Scaling Transformer Inference** (MLSys 2023) | TPU parallelism and performance-model-guided latency/throughput engineering. | [MLSys](https://proceedings.mlsys.org/paper_files/paper/2023/hash/c4be71ab8d24cdfb45e3d06dbfca2780-Abstract-mlsys2023.html) |
| **Speculative Decoding** (ICML 2023) | Draft-and-verify decoding while preserving the target distribution. | [PMLR](https://proceedings.mlr.press/v202/leviathan23a.html) |
| **Grouped-Query Attention (GQA)** (EMNLP 2023) | Attention-head grouping trades off decode bandwidth and model quality. | [ACL Anthology](https://aclanthology.org/2023.emnlp-main.298/) |
| **Gemma family** | Open-weight architectures and deployment examples; model design, **not** a disclosed Google production serving stack. | [Official models/docs](https://ai.google.dev/gemma/docs) |

## TPU inference infrastructure and optimization

| Project | Role | Official source |
|---|---|---|
| **TorchTPU (2026)** | Native PyTorch `tpu` backend with ATen ops, XLA/`torch.compile`, distributed collectives and TPU-specific kernel integration; a supported **backend**, not automatic transfer of CUDA kernels. | [Google engineering launch](https://developers.googleblog.com/en/announcing-new-vllm-and-sglang-inference-engines-on-tpu/) · [source](https://github.com/google-pytorch/torch_tpu) |
| **vLLM-TorchTPU / SGLang-TorchTPU** | PyTorch model definitions can reuse engine interfaces without reusing CUDA kernels. The [vLLM plugin matrix](https://github.com/vllm-project/vllm-torchtpu/blob/4b8c3cb32a8cc26ce5e1d4f6bdbc851eb96be716/README.md#L16-L36) validates TPU7x per PR/nightly, lists v6e as supported without CI, and v5e/v5p as experimental without CI; the separately maintained **vLLM JAX** backend serves JAX implementations. | [Joint engineering launch](https://developers.googleblog.com/en/announcing-new-vllm-and-sglang-inference-engines-on-tpu/) · [SGLang packaged pair](https://github.com/sgl-project/sglang-torchtpu/blob/18c0e66d2d3c460f262febc22438fedfae8329b2/README.md#L51-L68) (the TPU release's matching SGLang and plugin wheels, not arbitrary upstream PyPI versions). Use startup compilation and warm serving as separate baselines. |
| **Ragged Paged Attention (2026)** | Pallas/Mosaic TPU kernel for dynamic ragged KV access, fused KV updates and distribution-aware prefill/decode specialization; the authors report real TPU7x kernel measurements. **Kernel/JAX-XLA baseline improvements are not end-to-end engine throughput.** | [Google Research paper page](https://research.google/pubs/ragged-paged-attention-a-high-performance-and-flexible-llm-inference-kernel-for-tpu/) |
| **JetStream (historical)** | TPU serving engine. The maintainers moved core functionality to TPU Inference; read older deployments against their original code rather than attributing newer TorchTPU behavior to JetStream. | [Archival notice](https://github.com/AI-Hypercomputer/JetStream/blob/acd4f5ad50ed2fb38e0e5bd7defd81e34a62706c/README.md#L6-L7) |
| **SAX / SAXML** | Scalable JAX/TPU model-serving platform. | [GitHub](https://github.com/google/saxml) |
| **MaxText** | Open JAX/TPU LLM implementation with generation/inference paths; also a training framework. | [GitHub](https://github.com/AI-Hypercomputer/maxtext) |
| **Gemma.cpp** | Lightweight C++ inference for Gemma on resource-constrained devices. | [GitHub](https://github.com/google/gemma.cpp) |

### Where does a TPU pipeline cross host memory?

In [vLLM-TorchTPU #3529](https://github.com/vllm-project/vllm-torchtpu/pull/3529) (Dec 14 main, after v0.34.0), `pp_slices` groups consecutive stages into TPU slices. [A slice must cover both whole stages and whole hosts](https://github.com/vllm-project/vllm-torchtpu/blob/8d3ec9fcbed5a45c6b8804f395a3a2f9a8ce34f7/src/vllm_torchtpu/distributed/pp_slices.py#L83-L112). For four eight-rank stages on two sixteen-rank hosts, a 2+2 stage cut fits; 1+3 splits a host and fails even though neither stage is split.

Each slice gets its own distributed world. The [buffered path](https://github.com/vllm-project/vllm-torchtpu/blob/8d3ec9fcbed5a45c6b8804f395a3a2f9a8ce34f7/src/vllm_torchtpu/distributed/pp_buffered.py#L380-L421) uses ICI within a slice and [device → host → TCP → host → device](https://github.com/vllm-project/vllm-torchtpu/blob/8d3ec9fcbed5a45c6b8804f395a3a2f9a8ce34f7/src/vllm_torchtpu/distributed/pp_buffered.py#L24-L35) between slices. For that 2+2 cut, only the middle activation hop takes TCP. Measure wait at that boundary, not aggregate ICI bandwidth or KV offload speed.

## November 5–9, 2026: TPU system + state/inference execution (first-party verified)

**Source:** [Google Nov 9 TPU 8tx / 8i Max and serving software release](https://blog.google/innovation-and-ai/infrastructure-and-cloud/global-network/tpu-8i-max-and-8tx/) and [Google Nov 5 XLA Serving Engine open-source launch](https://opensource.googleblog.com/2026/11/supercharging-xla-inference-xla-serving-engine.html). These are **vendor-origin claims**, not independently reproduced. Distinguish released code, announcements and deployment assertions.

| First-party work | Exposed inference mechanism | Claim/evidence boundary |
|---|---|---|
| **TPU 8i Max** (Nov 9 system announcement) | Two TPU 8i dies per package; Google states 2× compute, SRAM and HBM bandwidth versus an 8i; targets context-intensive inference and rack compute density | **Hardware/system configuration, not a new Transformer attention algorithm.** No controlled vLLM/SGLang TPOT/Goodput measurement in this inventory |
| **TPU 8tx** (Nov 9) | 8t-derived secure/confidential model/agent execution with AMD EPYC host and low-latency Boardfly interconnect | Security + topology design, not a published GPU/NPU kernel. Vendor claims up to 2× latency improvement vs 8t under proprietary context; workload not independently controlled |
| **TPU Sync: public implementation** | [Google's native transfer library and tested platforms](https://github.com/google/tpu-sync/blob/9627029330186019cebfed5d322a6c0784a8dd4a/README.md#L18-L44) expose tiled device/host transfers and tiered KV. In the [vLLM TorchTPU offload path](https://github.com/vllm-project/vllm-torchtpu/blob/4b8c3cb32a8cc26ce5e1d4f6bdbc851eb96be716/src/vllm_torchtpu/offload/raiden_store.py#L36-L72), a peer hit lands directly in this worker's HBM without admitting a copy to its local host cache: a later HBM miss can require the same transfer again. | [Google's measurements](https://cloud.google.com/blog/topics/ai-infrastructure/introducing-tpu-sync-fast-kv-cache-and-weight-transfer-on-tpu) separate aggregate bidirectional host bandwidth (up to 223 GB/s on an Ironwood host) from TTFT on cache-heavy serving workloads. [Raw DMA, H2H and full cross-host D2D runners](https://github.com/google/tpu-sync/blob/9627029330186019cebfed5d322a6c0784a8dd4a/examples/microbenchmarks/README.md#L5-L23) measure different paths. The network-only H2H ceiling needs no TPU; it is not application KV readiness or a 910B2 result. |
| **Agent Compute Engine** (Nov 9 announcement) | Auto-suspends idle agent sessions and moves their working state off accelerators during Tool-call/user wait; addresses long-lived session KV residency and cluster waste | **Vendor-described software mechanism**; no source commit/algorithmic scheduler or controlled SLO/p95 efficiency experiment established here |
| **TPU Agent Suite (preview)** (Nov 9) | Coding-tool integrations for TPU onboarding, bottleneck diagnosis, natural-language-driven kernel autotuning | **Preview implementation claim**, not an independently evaluated Kernel Agent or proof of agent recursive self-improvement |
| **Cloud Pathways / GKE dynamic slicing** (Nov 9) | Google DeepMind Pathways multihost orchestration and optical slicing/resharding can alter cluster scheduling and recovery | Managed infrastructure and vendor-reported start/recovery wins, not direct LLM token throughput comparisons |
| **XLA Serving Engine (XSE)** (Nov 5; [open repository](https://github.com/openxla/xla-serving)) | **StableHLO export → serialized SavedModel → C++/PJRT runtime**, Python-free execution and pluggable deployment | Google's **2–5× throughput vs optimized Python** comes from **short one-shot, mostly non-LLM tasks**. Official limitation says autoregressive long-context LLM should use **vLLM/SGLang**, rather than treating XSE as their replacement |

**Trace the transfer, not the marketing tier.** Pin [TPU Sync's published last-known-good revision](https://github.com/google/tpu-sync/blob/9627029330186019cebfed5d322a6c0784a8dd4a/lkg.version) and the independent engine commit. Compare a local-host hit, repeated peer hit and cold re-prefill using the same tokens and topology; record bytes on each hop, readiness at first use, and TTFT. A hit in a directory or high wire throughput does not establish lower user latency. TPU Sync and XSE have inspectable public code; the Agent Compute Engine entry above describes the announced service, not its internal scheduler.

## Distributed serving topology: Google contributors to llm-d

| Engineering source | Executed contribution | Attribution / validation limit |
|---|---|---|
| [Topology as an End-to-End Contract](https://llm-d.ai/blog/topology-as-an-end-to-end-contract) (2026-10-29; Google engineers, llm-d project) | Treat **GPU ↔ NIC ↔ RoCE rail ↔ Prefill/Decode replica ↔ Router** mapping as a cross-layer constraint. On GKE H200/B200/GB200/GB300, describes RDMA bring-up, topology-aware KV handoff and request pairing. | **Cross-company llm-d engineering**, not proprietary Gemini serving; the reported H200 TTFT benefit came from a two-node benchmark and a **prototype** rail-locality scorer, not automatically the shipped router policy. |
| [llm-d project](https://github.com/llm-d/llm-d) | Google Cloud is a founding collaborator on the Kubernetes-native control plane with Red Hat, IBM Research, CoreWeave and NVIDIA. | A shared open-source organization; do not claim every component was Google-authored. |

**Engineering insight:** a correct RDMA topology is not enough: the allocator must preserve GPU/NIC affinity, transport must confirm real RDMA instead of TCP fallback, and routing must choose feasible P/D pairs. Evaluate topology and queueing jointly rather than attributing network improvements to a kernel.

## Algorithm discovery / RSI-adjacent infrastructure research

| Public work | Executed mechanism and evidence | Boundary / research implication |
|---|---|---|
| **[AlphaEvolve](https://deepmind.google/blog/alphaevolve-a-gemini-powered-coding-agent-for-designing-advanced-algorithms/)** (DeepMind, 2025) | Gemini-backed code candidate generation + programmatic evaluators + evolutionary search for algorithms; Google reports use in TPU circuit-design optimization and infrastructure heuristics. | **Algorithm/code evolution, not demonstrated recursive weight/model self-improvement**, nor direct evidence of autonomously evolving vLLM/SGLang production engines. |
| **[AlphaEvolve infrastructure follow-up](https://deepmind.google/blog/alphaevolve-impact/)** (2026) | First-party report describes TPU design and cache policy improvements; [Google Cloud GA announcement](https://blog.google/innovation-and-ai/infrastructure-and-cloud/google-cloud/alphaevolve-on-cloud/) documents a customer-accessible algorithm optimization service. | A deployed algorithm optimizer is evidence of optimization *capability* and operational investment; absence of matched-budget, held-out inference-engine experiments prevents an RSI-on-serving claim. |

**Research crosswalk:** [Autonomous inference-engine evolution](../frontiers/README.md#autonomous-inference-engine-evolution-separate-engine-evolution-from-rsi) is the relevant frontier. Google demonstrates a strong **general-purpose evaluator-guided optimization loop**, while [SEIS](https://arxiv.org/abs/2610.04646) and [Together Compiler](https://www.together.ai/blog/together-compiler-continual-compilation-for-ai-inference) are closer to explicit **inference-engine** evolution. Do not conflate the three.

**Boundary.** Selected Google-authored first-party and explicitly credited partner projects, not all Google Cloud managed model endpoints or Google's unpublished Gemini serving architecture. TPU benchmarks are specific to model, hardware, backend, shapes and baseline; **no independent reproduction claimed here**.
