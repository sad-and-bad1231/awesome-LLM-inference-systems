# Meta

[← Organizations](README.md) · [三种拒绝计数](global-engineering.md#投机解码计数) · [专题对照](../topics/decoding-acceleration/industry.md)

## 投机验证后哪些状态要回退

读 [ExecuTorch 1.7.0](https://github.com/pytorch/executorch/releases/tag/v1.7.0) 的 Muse Glimmer CUDA 批处理。每个请求提议 3 个 token 时，[验证输入](https://github.com/pytorch/executorch/blob/v1.7.0/examples/models/muse-glimmer/runtime/cuda_dflash_executor.cpp#L1410-L1420)有 4 行，首行是锚点。若仅接受第一个提议，[拷贝隐藏状态](https://github.com/pytorch/executorch/blob/v1.7.0/examples/models/muse-glimmer/runtime/cuda_dflash_executor.cpp#L1427-L1451)时只取前 2 行。只有隐藏状态在设备上时，`hidden_rows_d2h` 才加 2。

随后[把目标 KV 写入位置回退到起点加 2](https://github.com/pytorch/executorch/blob/v1.7.0/examples/models/muse-glimmer/runtime/cuda_dflash_executor.cpp#L1452-L1473)。拒绝部分的隐藏状态从未追加，重复裁剪会丢掉有效行。输出中已有纠正 token，下一步才消费它。调试时同时看返回长度、写入位置和拷贝行数。

<a name="official-llama--on-device-model-family-coverage-2026-10-24"></a>

## Llama and Muse model families

| Publicly disclosed family | What to include in the model-engineering map | Primary source |
|---|---|---|
| Llama 4 | **Scout and Maverick** MoE and multimodal model variants, sparse expert execution vs Llama 3 baseline | [Official Llama 4 announcement](https://ai.meta.com/blog/llama-4-multimodal-intelligence/) |
| Llama 3 / 3.1 / 3.2 / 3.3 | Dense/GQA, edge/multimodal sizes, 405B deployment history, documented historical variants | [Official Llama 3.1 release](https://ai.meta.com/blog/meta-llama-3-1/) |
| Open model runtimes | [ExecuTorch](https://github.com/pytorch/executorch), [torchao](https://github.com/pytorch/ao), [xFormers](https://github.com/facebookresearch/xformers), FBGEMM | [First-party GitHub](https://github.com/pytorch/executorch) |

**Hosted Muse.** [Muse Ember 1.1](https://research.meta.ai/blog/muse-ember-1-1) (Dec 8, `muse-ember-1.1`) is available in Muse Code and the Meta Model API. Meta compares estimated **cost per generated token** at 256K context for Ember 1.1 with that at 48K for Ember 1.0; this is not a throughput or KV-size measurement. [Muse Wonder](https://about.fb.com/news/2026/10/introducing-muse-wonder-models/) is a separate hosted line: Wonder via API and Muse Code, Wonder Full initially through Muse Code subscriptions.

**Open Muse is a separate family, not a Llama 5 release.** The [Meta cookbook](https://github.com/meta-models/meta-oss-cookbook/blob/2c1081054b78621f90c90f8867c1c3f14598b2a3/muse-spark/README.md#L12-L30) distinguishes Muse Spark Open's **816B total** from **42B active** parameters. Active parameters help explain token compute; static placement still needs the rest of the experts. Meta lists ~1.65 TB of BF16 weights versus ~537 GB for the mixed NVFP4 publication, before runtime and KV. [Muse Glimmer](https://github.com/meta-models/meta-oss-cookbook/blob/2c1081054b78621f90c90f8867c1c3f14598b2a3/muse-glimmer/README.md#L43-L53) instead has a 30B dense decoder and a separate vision encoder; quantized single-GPU text serving does not establish support for images on every backend.

**Why the deployment recipe is not a quantization A/B.** The [first-party SGLang settings](https://github.com/meta-models/meta-oss-cookbook/blob/2c1081054b78621f90c90f8867c1c3f14598b2a3/muse-spark/inference-server/sglang.md#L69-L94) use MegaMoE for NVFP4 prefill and a separate TRT-LLM MoE path for decode. The commands also enable an external DFlash2 drafter and HiCache. `--hicache-size 200` is **per TP rank**: four NVFP4 ranks reserve 800 GB of host cache, eight BF16 ranks 1.6 TB. Freeze the draft policy and comparable host/device KV budgets before attributing a latency difference to weight format. The recipe is observable; Meta's internal API deployment is not.

### What actually crosses the host boundary in Muse Glimmer verification?

[ExecuTorch v1.6.0](https://github.com/pytorch/executorch/releases/tag/v1.6.0) ships different [DFlash method sets](https://github.com/pytorch/executorch/blob/v1.6.0/examples/models/muse-glimmer/README.md#L120-L135) for CUDA and MLX. CUDA keeps vocabulary-wide probabilities on device. MLX samples on the host. Even on CUDA, the [verifier returns the count, correction and tokens](https://github.com/pytorch/executorch/blob/v1.6.0/examples/models/muse-glimmer/runtime/engine/dflash_session.cpp#L1184-L1231) and copies the committed hidden rows back. A larger accepted prefix can therefore increase hidden-copy bytes even as it reduces the number of rounds.

The v1.6.0 CUDA export supports up to 16 positions, but the runner defaults to four positions including the anchor, not 16 draft tokens. At fixed block width, separate verified rows, committed rows and emitted tokens: [EOS can shorten the committed prefix](https://github.com/pytorch/executorch/blob/v1.6.0/examples/models/muse-glimmer/runtime/engine/dflash_session.cpp#L932-L966) after the copy.

**What changes in the 1.7.0 batching runner?** [Muse Glimmer's DFlash2 exporter](https://github.com/pytorch/executorch/blob/v1.7.0/examples/models/muse-glimmer/export/export_dflash.py#L29-L40) requires off-graph KV. Use a [matching batching worker](https://github.com/pytorch/executorch/blob/v1.7.0/examples/models/muse-glimmer/README.md#L218-L227). For a 16-position export and `--dflash-n-draft 3`, [MLX](https://github.com/pytorch/executorch/blob/v1.7.0/examples/models/muse-glimmer/runtime/mlx_executor.cpp#L249-L257) verifies four positions including the anchor. DFlash2 still runs draft attention and convolution over all 16, while ordinary MLX DFlash can shrink that block to four. The [CUDA batching verifier](https://github.com/pytorch/executorch/blob/v1.7.0/examples/models/muse-glimmer/runtime/cuda_dflash_executor.cpp#L606-L612) accepts 2–15 proposals for this export and zero selects 15. [Hold the exported width fixed](https://github.com/pytorch/executorch/blob/v1.7.0/examples/models/muse-glimmer/README.md#L349-L365) and time draft attention, proposal scoring and verification separately.

## Llama model families

| Work | Inference relevance | Primary source |
|---|---|---|
| **Llama 3** (2024) | GQA in 8B and 70B models, with tokenizer efficiency improvements. | [Meta announcement](https://ai.meta.com/blog/meta-llama-3/) |
| **Llama 3.1** (2024) | 405B deployment and FP8 inference choices; longer-context model serving requirements. | [Meta announcement](https://ai.meta.com/blog/meta-llama-3-1/) |
| **Llama 4** (2025) | The [reference block](https://github.com/meta-llama/llama-models/blob/0e0b8c519242d5833d8c11bffc1232b77ad7f301/models/llama4/model.py#L253-L274) decides MoE vs dense FFN by layer interval, independently of which layers skip RoPE; the [mask path](https://github.com/meta-llama/llama-models/blob/0e0b8c519242d5833d8c11bffc1232b77ad7f301/models/llama4/model.py#L322-L334) uses global attention for NoPE layers, local chunk masking otherwise when configured. A single “local attention + MoE” label cannot predict every layer's KV traffic or all-to-all. | [Meta announcement](https://ai.meta.com/blog/llama-4-multimodal-intelligence/) · [reference checkpoint/memory recipes](https://github.com/meta-llama/llama-models/blob/0e0b8c519242d5833d8c11bffc1232b77ad7f301/README.md#L76-L101) |

## Production inference-system engineering (2025–2026)

| First-party source | Reusable mechanism | Scope and evidence |
|---|---|---|
| [Cap-and-Track: Optimizing LLM Inference Request Dispatch Across Shifting Capacity](https://arxiv.org/abs/2611.24891) (Nov 18, 2026) | Meta's production traffic shaper uses backend **fail-fast Cap refusals** plus feedback-driven **Track** dispatch and durable external priority queues to adapt to changing LLM provider capacity without predicting output-token lengths. | [Production A/B, §6.3 and Appendix A.2](https://arxiv.org/html/2611.24891v1) · Same classifier traffic, prompts and vLLM settings on 39 versus 68 H100s. Five of the 29 cards reflect the baseline's spare margin. At backfill peaks the lowest priority band's median wait grew from about 0.5 to 6.6 hours. This compares the whole dispatch system for asynchronous traffic. [Runtime discussion](../topics/runtime-scheduling.md). |
| [Ads Serving Efficiency Agent](https://engineering.fb.com/2026/12/07/ml-applications/from-domain-expertise-to-ai-agents-scaling-ads-inference-fleet-optimization-at-meta/) (Dec 7) | Production load tests identify whether compute, bandwidth or latency actually limits a deployment. The agent traces the effective autoscaling configuration, proposes thresholds and uses traffic history to size the downscale window. | Ads ranking, not LLM decode. Engineers review before monitored canaries. The reported contribution is about two-thirds of a **capacity-efficiency target**, not two-thirds of the fleet saved. |
| [KernelEvolve](https://engineering.fb.com/2026/04/02/developer-tools/kernelevolve-how-metas-ranking-engineer-agent-optimizes-ai-infrastructure/) (2026-04-02) | Meta's **evaluator-guided kernel optimization agent** searches candidates for GPU/AMD/MTIA/CPU inference and training kernels with operational deployment feedback. | Meta reports **60% ads-model inference throughput** improvement in a specified deployment; this is **not** LLM decoding engine speedup or a verified recursive change to the agent's own model weights. |
| [LLM inference TP/CP/EP engineering](https://engineering.fb.com/2025/10/17/ai-research/scaling-llm-inference-innovations-tensor-parallelism-context-parallelism-expert-parallelism/) (2025) | The team distinguishes Pass-KV from Pass-Q context parallelism; Llama 3 405B prefilled 128K tokens in 3.8 s with CP over 16 nodes. Its separate MoE discussion places decode all-to-all messages at 100 KB–2 MB and describes balancing/routing costs. | The 3.8 s is prefill, not time per generated token; the small-message EP case is a different path, not another latency term to add to that measurement. |
| [Opportunistic inference capacity](https://engineering.fb.com/2026/10/12/ml-applications/turning-opportunistic-ai-inference-capacity-into-better-ads-recommendations/) (2026-10-12) | Exploits idle inference fleet capacity with elasticity controls while guarding baseline request performance. | **Advertising recommendation inference**, not autoregressive text generation; a useful workload elasticity analogue, not canonical LLM-serving performance. |
| [Meta Adaptive Ranking Model](https://engineering.fb.com/2026/03/31/ml-applications/meta-adaptive-ranking-model-bending-the-inference-scaling-curve-to-serve-llm-scale-models-for-ads/) (2026) | Context-aware request-dependent inference complexity / routing for large ads recommender networks. | “LLM-scale” **RecSys** does not mean a causal LLM token decoder; apply as an adjacent systems idea only. |

**November 2026 source addendum:** [Fuse-All MoE Inference Kernel with Load Balancing on TPUs](https://arxiv.org/abs/2611.17857) is authored public research with real TPU experiments; E2E +12–34.5% is **an integrated serving-stack figure**, not isolated single-kernel or confirmed Meta production deployment. [Meta TLX compiler (Nov 10)](https://engineering.fb.com/2026/11/10/open-source/tlx-a-hardware-native-gpu-compiler-for-production-ml/) predominantly addresses production ML/RecSys compiler mapping; not validated causal-LLM decode engine speedup.

**RSI research boundary:** [KernelEvolve](https://engineering.fb.com/2026/04/02/developer-tools/kernelevolve-how-metas-ranking-engineer-agent-optimizes-ai-infrastructure/) is a stronger first-party **production kernel agent** signal than a generic agent coding demo. It belongs beside [autonomous engine evolution](../frontiers/README.md#autonomous-inference-engine-evolution-separate-engine-evolution-from-rsi) but does **not** prove that a full model-serving engine or the optimizer's underlying LLM recursively self-improves.

## Execution

| Project | Role | Official source |
|---|---|---|
| **xFormers** | Efficient Transformer/Attention operators and memory-efficient implementations. | [GitHub](https://github.com/facebookresearch/xformers) |
| **ExecuTorch** | On-device inference runtime for edge and mobile hardware. | [GitHub](https://github.com/pytorch/executorch) |
| **torchao** | Quantization and low-precision tensor techniques relevant to inference execution. | [GitHub](https://github.com/pytorch/ao) |
| **FBGEMM** | High-performance CPU/GPU matrix and embedding operations, including lower-precision computation. | [GitHub](https://github.com/pytorch/FBGEMM) |

**Boundary.** PyTorch ecosystem components are included for their widely used open-source inference capabilities; the page does not claim all PyTorch contributors or each component's work is exclusively Meta's.
