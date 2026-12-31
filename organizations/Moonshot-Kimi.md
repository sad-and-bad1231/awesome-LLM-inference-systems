# Moonshot AI / Kimi

[← Organizations](README.md) · [← Home](../README.md) · [2026-11-13 source audit](../reviews/KIMI_ZHIPU_PRIMARY_SOURCE_AUDIT_20261113.md) · [缓存与状态交接](china-engineering.md#路由与状态交接) · [专题对照](../topics/kv-cache-memory/industry.md)

## 先分清传输超时和计算状态

[Mooncake 项目说明](https://github.com/kvcache-ai/Mooncake/blob/f80ed5ab61e302d9ba1d61930204de4c0587cdd8/README.md#L30-L31)列出 Kimi 与月之暗面的关系。排查 Store 读回慢时，先确认客户端语言和提交。下表对照 Rust 批量传输的两种等待策略。

| 代码 | 仍在等待时发生什么 |
|---|---|
| [v0.3.14](https://github.com/kvcache-ai/Mooncake/blob/v0.3.14/mooncake-store-rs/crates/mooncake-store-client/src/transport.rs#L1985-L1999) 和 [v0.3.15-pre2](https://github.com/kvcache-ai/Mooncake/blob/v0.3.15-pre2/mooncake-store-rs/crates/mooncake-store-client/src/transport.rs#L1987-L2001) | 分开检查总截止时间和无进展超时，未退出则休眠 2 ms。 |
| [主线 `f80ed5a`](https://github.com/kvcache-ai/Mooncake/blob/f80ed5ab61e302d9ba1d61930204de4c0587cdd8/mooncake-store-rs/crates/mooncake-store-client/src/transport.rs#L1988-L2024) | 退避时取轮询间隔和两个剩余预算中的最小值。[用例](https://github.com/kvcache-ai/Mooncake/blob/f80ed5ab61e302d9ba1d61930204de4c0587cdd8/mooncake-store-rs/crates/mooncake-store-client/src/transport.rs#L2176-L2203)把任一预算设为 750 µs，前六次等待共 630 µs，最后只等 120 µs。 |

这段代码能解释轮询间隔，不能还原 Kimi 线上配置。若字节已经到齐但结果不同，另查 [KDA 分块间的状态与精度](#what-has-to-survive-a-kda-chunk-boundary)。

## 1. The technology map

| Layer | Main work | Why it matters |
|---|---|---|
| **Foundation models** | [Kimi k1.5](https://github.com/MoonshotAI/Kimi-k1.5) · [K2](https://github.com/MoonshotAI/Kimi-K2) · [K2.5](https://github.com/MoonshotAI/Kimi-K2.5) · [K3](https://github.com/MoonshotAI/Kimi-K3) · [K3.1 Pro](https://huggingface.co/moonshotai/Kimi-K3.1-Pro) | Open-model evolution from reasoning and agentic MoE to 1M-context, native vision and sparse/hybrid attention. |
| **Attention and architecture research** | [MoBA](https://github.com/MoonshotAI/MoBA) · [Kimi Linear](https://github.com/MoonshotAI/Kimi-Linear) · [KDA/FlashKDA](https://github.com/MoonshotAI/FlashKDA) · [AttnRes](https://github.com/MoonshotAI/Attention-Residuals) | Block-sparse selection, recurrent attention state, residual propagation and long-context execution. |
| **Multimodal and verifiable reasoning** | [Kimi-VL](https://github.com/MoonshotAI/Kimi-VL) · [Kimi-Audio](https://github.com/MoonshotAI/Kimi-Audio) · [Kimina-Prover](https://github.com/MoonshotAI/Kimina-Prover-Preview) | Image/audio understanding, speech-to-speech and Lean-style formal mathematical reasoning. |
| **Training / RL research** | [Moonlight / Muon](https://github.com/MoonshotAI/Moonlight) · [Kimi k1.5](https://github.com/MoonshotAI/Kimi-k1.5) · [K2.5 agent swarm](https://github.com/MoonshotAI/Kimi-K2.5) | Scalable optimization, reinforcement learning and parallel agentic workflows—not online decoding kernels. |
| **Inference infrastructure** | [Mooncake](https://github.com/kvcache-ai/Mooncake) · [MoonEP](https://github.com/MoonshotAI/MoonEP) · [FlashKDA](https://github.com/MoonshotAI/FlashKDA) · [Checkpoint Engine](https://github.com/MoonshotAI/checkpoint-engine) | Distributed KV transfer/storage, MoE expert balancing, KDA kernels and weight refresh across RL rollout engines. |
| **Agent and developer ecosystem** | [Kimi Code](https://github.com/MoonshotAI/kimi-code) · [Agent SDK](https://github.com/MoonshotAI/kimi-agent-sdk) · [Kimi Researcher](https://github.com/MoonshotAI/Kimi-Researcher) · [Kimi Code models](https://www.kimi.com/code/docs/en/kimi-code/models) | Coding, research and long-horizon workflows; separate **agent harnesses** from the model-serving engine. |
| **Evaluation / tooling** | [WorldVQA](https://github.com/MoonshotAI/WorldVQA) · [PerceptionBench](https://github.com/MoonshotAI/PerceptionBench) · [CombiBench](https://github.com/MoonshotAI/CombiBench) · [Vendor Verifier](https://github.com/MoonshotAI/Kimi-Vendor-Verifier) | Multimodal/math evaluation and vendor precision monitoring, not evidence of kernel speedups. |

## November 5, 2026 — Hosted Agents is an application-execution contract

[**Kimi Hosted Agents**](https://www.kimi.com/news/kimi-hosted-agents) publishes a managed, continuously running **Agent Harness** with dedicated execution sandboxes, session/context lifecycle management, tool access, permission/audit controls and optional [Kimi Inference Hook](https://www.kimi.com/news/kimi-hosted-agents) for pre-inference enterprise safety checks. The Hook was announced as **restricted to verified enterprise users**, not general public runtime code. This is a useful **Agent-native serving demand signal** (long-lived sessions, agent/tool suspension/resume and security-side blocking), **not** a new Mooncake KV-eviction algorithm, a benchmarked Kimi model decoder, or a released low-level SGLang/vLLM replacement.

## 2. Model lineage and current service names

| Model family / identity | Main contribution | Source |
|---|---|---|
| **Kimi k1.5 → K2** | Long-reasoning RL lineage; K2 introduces very large sparse MoE and agentic code/tool execution. | [k1.5](https://github.com/MoonshotAI/Kimi-k1.5) · [K2](https://github.com/MoonshotAI/Kimi-K2) |
| **Kimi K2.5** | Native visual-language agent model, continued multimodal pretraining from K2, and publicly described Agent Swarm-style parallel task execution. | [K2.5 technical repository](https://github.com/MoonshotAI/Kimi-K2.5) |
| **Kimi K3** | 2.8T total / 104B activated MoE; 69 Kimi Delta Attention (KDA) + 24 Gated MLA layers, AttnRes and 1M context. Recurrent state and standard KV caches are different runtime concerns. | [K3 architecture / weights](https://github.com/MoonshotAI/Kimi-K3) |
| **Kimi K3.1 Pro** | October service model with [November 4 public weights](https://huggingface.co/moonshotai/Kimi-K3.1-Pro); 24 MLA layers add DSA sparse indexers while KDA layers remain. Upstream vLLM documents sparse MLA and recurrent-state execution. | [Model card](https://huggingface.co/moonshotai/Kimi-K3.1-Pro) · [vLLM Nov 4 analysis](https://vllm.ai/blog/2026-11-04-kimi-k31-pro) |
| **Kimi-VL / Kimi-Audio / Kimina-Prover** | Specialized vision-language, audio conversation and verifiable mathematical reasoning research, separate from API deployment tiers. | [VL](https://github.com/MoonshotAI/Kimi-VL) · [Audio](https://github.com/MoonshotAI/Kimi-Audio) · [Prover](https://github.com/MoonshotAI/Kimina-Prover-Preview) |

**Kimi Code on Dec 30.** The [model table](https://www.kimi.com/code/docs/en/kimi-code/models) lists seven IDs, including `k3.2-flash` with image/video input and up to 1M context. The [provider's API guide](https://www.kimi.com/resources/kimi-k3-2-flash-pricing) instead names `kimi-k3.2-flash`. The Code table still marks `k3` and `k3-256k` as retiring. The two K2 aliases are scheduled to retire Jan 12, 2027. The provider also schedules removal of its mistyped-ID fallback on Dec 31. Until then an invalid ID can silently select K2.8 Preview without thinking. Check the resolved model before comparing latencies. This catalog establishes hosted access, independently of the [K3.1 Pro weights](https://huggingface.co/moonshotai/Kimi-K3.1-Pro/blob/c51ef0766d2cef8b78c972f97710245f9866c939/README.md).

## 3. Research directions beyond the flagship

- **Long-context computation:** [MoBA](https://github.com/MoonshotAI/MoBA) investigates Mixture of Block Attention; [Kimi Linear](https://github.com/MoonshotAI/Kimi-Linear) studies hybrid recurrent/attention execution; [Attention Residuals](https://github.com/MoonshotAI/Attention-Residuals) changes residual-stream propagation. These are **model research**, not three independent serving engines.
- **Multimodal foundations:** [Kimi-VL](https://github.com/MoonshotAI/Kimi-VL) and [Kimi-Audio](https://github.com/MoonshotAI/Kimi-Audio) provide model weights/research and evaluation artifacts. [WorldVQA](https://github.com/MoonshotAI/WorldVQA) and [PerceptionBench](https://github.com/MoonshotAI/PerceptionBench) help separate perception and reasoning benchmarks.
- **Mathematical reasoning and training:** [Kimina-Prover](https://github.com/MoonshotAI/Kimina-Prover-Preview) explores proof-oriented RL; [Moonlight/Muon](https://github.com/MoonshotAI/Moonlight) is training-optimizer research. Their published results should not be presented as decode kernel throughput.

## 4. Public inference and serving infrastructure

| Implementation | Actual technical role | Boundary |
|---|---|---|
| **[Mooncake](https://github.com/kvcache-ai/Mooncake)** | KV-centric disaggregated LLM serving with a Transfer Engine and distributed KV/cache storage; maintained under kvcache-ai. | KV between serving workers is not the KDA model's per-layer recurrent state; community project ownership should be attributed accurately. |
| **[MoonEP](https://github.com/MoonshotAI/MoonEP)** | Expert Parallelism (EP) communication library using dynamic redundant experts and direct token placement to mitigate routing imbalance. | Project benchmarks are hardware/workload specific; not a promise of perfect balance in every runtime or NPU. |
| **[FlashKDA](https://github.com/MoonshotAI/FlashKDA)** | CUTLASS-based KDA kernels used as an optional Flash Linear Attention backend. | README's CUDA SM90+/CUDA version requirements do not establish Ascend 910B2/CANN compatibility. |
| **[Checkpoint Engine](https://github.com/MoonshotAI/checkpoint-engine)** | Lightweight in-place model-weight update middleware for multi-GPU RL/rollout inference, with broadcast and P2P modes and SGLang integration. | Bridges training and rollout deployments; **not** a general KV-cache scheduler. |
| **[Kimi Vendor Verifier](https://github.com/MoonshotAI/Kimi-Vendor-Verifier)** · [moonpalace](https://github.com/MoonshotAI/moonpalace) | Model API numerical correctness monitoring and service debugging. | Reliability/verification tooling—not an inference speed result. |

**K3.1 deployment nuance:** the [vLLM technical post](https://vllm.ai/blog/2026-11-04-kimi-k31-pro) describes handling *packed MLA latent states, sparse index keys and KDA recurrent states* alongside specialized sparse-decode kernels. Its reported 1.69× TTFT comparison at 340K context was on **8× GB300**, not a matched Ascend result. Do not infer general GPU/Ascend compatibility or attribute upstream engine innovations solely to Moonshot.

**Which memory limit applies after preemption?** In the community [950DT high-throughput recipe](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/recipes/overlays/moonshotai/Kimi-K3.1-Pro.yaml#L113-L126) with four Prefill and eight Decode hosts, [Mooncake moves Prefill KV](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/recipes/overlays/moonshotai/Kimi-K3.1-Pro.yaml#L314-L321). PreemptOffloadConnector separately retains evicted Decode state with 4 GiB per rank, or 32 GiB on an eight-rank host. The container's `300g` shared-memory limit does not enlarge that budget. A [different 4+4 recipe](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/recipes/overlays/moonshotai/Kimi-K3.1-Pro.yaml#L1012-L1021) uses 40 GB of DRAM per MemCache LocalService plus local SSD. Record which connector restored a request before counting a prefix hit.

### What has to survive a KDA chunk boundary?

The [FlashKDA forward contract](https://github.com/MoonshotAI/FlashKDA/blob/b8a96a6db49e785ba0ee103e9d87d2588ffcc4f2/README.md#L92-L109) accepts packed queries with batch dimension one, but `cu_seqlens` describing N sequences still requires **N independent states** if state is carried. Each head stores a 128 × 128 matrix in V-before-K order: 32 KiB in BF16 or 64 KiB in FP32, per sequence per layer, excluding convolution state. That cost grows with active sequences, unlike the sparse MLA pages that grow with history.

The [CUDA binding](https://github.com/MoonshotAI/FlashKDA/blob/b8a96a6db49e785ba0ee103e9d87d2588ffcc4f2/csrc/flash_kda.cpp#L56-L79) requires matching input/output state dtypes; [TMA descriptors](https://github.com/MoonshotAI/FlashKDA/blob/b8a96a6db49e785ba0ee103e9d87d2588ffcc4f2/csrc/smxx/fwd_launch.cu#L118-L140) select the corresponding storage path. To isolate a state-handoff bug, compare one-shot prefill with a split at a non-aligned position, carrying each sequence's final state into its own next chunk. Compare the state as well as the output. This is a kernel-level check, not a claim about every hosted Kimi backend.

**A different check for API parity.** The [Kimi Vendor Verifier](https://github.com/MoonshotAI/Kimi-Vendor-Verifier/blob/28399351e21dfb5ed94d509c7fb1874b1fea7d20/README.md#L7-L17) reports task quality separately. Its [streaming prompt-count fixture](https://github.com/MoonshotAI/Kimi-Vendor-Verifier/blob/28399351e21dfb5ed94d509c7fb1874b1fea7d20/tests/prompt_tokens/test_prompt_tokens.py#L1-L9) accepts [expected through expected + 3](https://github.com/MoonshotAI/Kimi-Vendor-Verifier/blob/28399351e21dfb5ed94d509c7fb1874b1fea7d20/tests/prompt_tokens/test_prompt_tokens.py#L172-L191), not ±3. Passing that bound neither demonstrates identical token IDs nor proves prefix reuse.

## 5. Products, organization context and reading path

[Kimi](https://www.kimi.com/) is Moonshot's consumer/knowledge-work assistant; [Kimi Code](https://github.com/MoonshotAI/kimi-code) supplies a public terminal coding agent and [Agent SDK](https://github.com/MoonshotAI/kimi-agent-sdk) enables agent integrations. The [Kimi API/model documentation](https://www.kimi.com/code/docs/en/kimi-code/models) describes externally accessible model versions and service tiers. Agent code, model weights and provider runtimes are separate artifacts.

**Suggested overview:** [official research catalog](https://github.com/MoonshotAI/.github/blob/main/profile/README.md) → k1.5/K2/K2.5/K3/K3.1 → MoBA/Kimi Linear/AttnRes → Mooncake/MoonEP/FlashKDA/Checkpoint Engine → Kimi Code and API products. The goal is to understand the organization, not prematurely deep-dive one operator.
