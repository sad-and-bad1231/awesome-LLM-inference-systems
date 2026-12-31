# Microsoft

[← Organizations](README.md) · [投机计数对照](global-engineering.md#投机解码计数) · [专题对照](../topics/decoding-acceleration/industry.md)

## 用验证日志区分匹配和提交

在 [ONNX Runtime GenAI v0.20.0](https://github.com/microsoft/onnxruntime-genai/releases/tag/v0.20.0) 的 Engine 贪心路径中，用合成输入设置 `ORT_GENAI_TRACE_SPECULATIVE=1`。查 [`verify` 记录](https://github.com/microsoft/onnxruntime-genai/blob/v0.20.0/src/engine/scheduled_requests.cpp#L588-L614)里的 `proposed`、`argmax_prefix`、`accepted` 和 `evaluated`。日志还含 token ID。

让 3 个候选全部匹配，但第一个普通 token 恰好完成停止串。[事务提交](https://github.com/microsoft/onnxruntime-genai/blob/v0.20.0/src/engine/request.cpp#L715-L786)先撤回暂存的候选，再逐个追加。此时四项应为 `3 / 3 / 1 / 1`。移除停止串且没有其他终止条件时，四项均为 3。差异发生在提交阶段，不能据此判断验证内核少算了两行。

<a name="official-microsoft-owned-model-family-crosswalk-2026-10-24"></a>

## Microsoft-owned models and inference costs

**Authority:** [Microsoft Phi official models](https://azure.microsoft.com/en-us/products/phi), [official Phi-4 collection](https://huggingface.co/collections/microsoft/phi-4).

| Microsoft model family | Workload / low-level relevance | Primary source |
|---|---|---|
| Aion Instruct 2.3B | On-device decoder combining full and sliding attention. Public BF16 weights are distinct from the [Windows rollout plan](https://devblogs.microsoft.com/foundry-on-windows/aion-instruct-local-ai-windows-gpu/), which targets Insiders before retail availability. | [Aion model card](https://huggingface.co/microsoft/Aion-1.0-Instruct-2.3B/blob/c29e95f3e7ad3df7f539aba7c362d3f654091563/README.md) |
| MAI Code 2 / Flash | Sparse MoE decoders with vision encoders and adjustable reasoning effort. Match effort, modality and generated length before comparing latency. | [Model card, pp. 1–2](https://microsoft.ai/pdf/MAI-Code-2-And-MAI-Code-2-Flash-Model-Card.pdf) |
| MAI Image 2.7 / Flash, MAI Realtime 1, MAI Decision 1.1 | The [Ignite announcement](https://microsoft.ai/news/microsoft-ignite-2026/) separates image endpoints in Foundry, speech-to-speech in MAI Labs and Decision for routing; these have different latency and deployment contracts. MAI Code 2 Flash entered Copilot alongside a limited Foundry preview at launch. | [First-party launch](https://microsoft.ai/news/microsoft-ignite-2026/) |
| MAI Transcribe 2.5 | Microsoft's time to process an hour of audio measures file transcription, not streaming time to first word. Match diarization and error criteria. | [Dec 3 report and measurement notes](https://microsoft.ai/news/mai-transcribe-2-5/) |
| Phi-4 | Phi-4 dense 14B; Phi-4-reasoning / reasoning-plus | [Microsoft Phi-4 collection](https://huggingface.co/collections/microsoft/phi-4) |
| Phi-4 mini | Phi-4-mini / mini-reasoning / mini-flash-reasoning; memory- and token-throughput-constrained deployments | [Microsoft Phi-4 collection](https://huggingface.co/collections/microsoft/phi-4) |
| Phi-4 multimodal | Phi-4-multimodal text/image/audio inputs; separate modal preprocessing/kernel path | [Microsoft Phi-4 collection](https://huggingface.co/collections/microsoft/phi-4) |
| Phi-3.5 / Phi-3 / Phi-2 / Phi-1.x | Historical family lineage and varying deployment budgets | [Microsoft Phi overview](https://azure.microsoft.com/en-us/products/phi) |

Azure Foundry **hosts other providers'** models, including OpenAI and Meta; these are not Microsoft-authored Phi families. DeepSpeed/ONNX Runtime remain software, not separately named foundation checkpoints.

**What could sliding attention save in Aion?** The [configuration](https://huggingface.co/microsoft/Aion-1.0-Instruct-2.3B/blob/c29e95f3e7ad3df7f539aba7c362d3f654091563/config.json) has 21 sliding layers (2,048 positions) and seven full layers. At 32,768 tokens, one sequence with BF16 K/V needs `2 × 8 KV heads × 128 × 2 bytes` per position per layer. Retaining exactly those windows gives **1,064 MiB** of payload versus **3,584 MiB** if all 28 layers retain the full context. The [reference forward](https://huggingface.co/microsoft/Aion-1.0-Instruct-2.3B/blob/c29e95f3e7ad3df7f539aba7c362d3f654091563/modeling_aion_instruct.py#L398-L434) creates a configured dynamic cache and separate masks. The estimate assumes physical truncation and excludes temporary prefill tensors and allocator overhead; masking alone does not reclaim bytes.

## Systems and technical work

| Work | Inference relevance | Primary source |
|---|---|---|
| **DeepSpeed Inference** | Transformer inference optimization, GPU parallelism and kernel-level acceleration; DeepSpeed itself also targets training. | [GitHub](https://github.com/deepspeedai/DeepSpeed) |
| **DeepSpeed-MII / FastGen** | Deployable generative inference with continuous batching, blocked KV caches and SplitFuse techniques. | [Official project](https://www.microsoft.com/en-us/research/project/deepspeed/deepspeed-mii/) · [GitHub](https://github.com/deepspeedai/DeepSpeed-MII) |
| **Splitwise** (ISCA 2024) | Split Prefill and Decode phases across suitable resource pools; joint latency and cost considerations. | [Microsoft Research](https://www.microsoft.com/en-us/research/publication/splitwise-efficient-generative-llm-inference-using-phase-splitting/) |
| **vAttention** (ASPLOS 2025) | GPU virtual-memory approach to dynamic KV allocation without paged attention kernels. | [Publisher](https://doi.org/10.1145/3669940.3707256) |

### Which Copilot workload actually ran on Maia?

Microsoft [reported in October](https://blogs.microsoft.com/blog/2026/10/12/microsoft-to-expand-azure-maia-system-to-multi-gigawatt-deployments/) that Maia 200 served Microsoft Copilot production traffic. It listed GitHub Copilot and Foundry as subsequent rollouts. The [FY2026 annual report](https://www.microsoft.com/investor/reports/ar26/) discusses Maia 300 efficiency, while the rollout announcement puts deployment in 2027. Neither source identifies the backend for a given public trace or establishes that ONNX Runtime GenAI served it.

## Trace and cache reading paths

- [Azure Public Dataset](https://github.com/Azure/AzurePublicDataset/blob/77ed9f007086c68a9780a2091a1259523fef508d/README.md) separates older code/conversation and multimodal request traces from the [2026 Copilot coding-agent sessions](https://github.com/Azure/AzurePublicDataset/blob/77ed9f007086c68a9780a2091a1259523fef508d/GitHubCopilotCodingAgentDataset2026.md). The latter has LLM/tool timing and cached-token counts, not prompts, tool outputs or a KV block map. In the [June 1–7 non-enterprise sample](https://github.com/Azure/AzurePublicDataset/blob/77ed9f007086c68a9780a2091a1259523fef508d/GitHubCopilotCodingAgentDataset2026.md#L48-L70), 540.95B cached prompt tokens divided by 631.4B prompt tokens gives **85.7% by token volume**. To measure the fraction of the 9.3M calls with any reuse, count calls with a positive cached count instead.
- [vAttention’s original implementation](https://github.com/microsoft/vattention/blob/71a0e91aa46ff8fa985bcca3327efe0ab9929a39/README.md#using-smaller-page-sizes) is a Sarathi-Serve fork. Its A100 64–256 KiB experiments require the project UVM modification; the 2 MiB route does not.
- [ONNX Runtime GenAI’s standard cache factory](https://github.com/microsoft/onnxruntime-genai/blob/8367065fe6778ea1e77fa075cfaa7315af7989b8/src/models/io/kv_cache.cpp#L63-L97) gates shared, windowed, regular and low-bit paths. [Dynamic batching’s paged path](https://github.com/microsoft/onnxruntime-genai/blob/8367065fe6778ea1e77fa075cfaa7315af7989b8/src/engine/paged_key_value_cache.cpp#L268-L319) budgets K, V and optional scales separately. Past/present aliasing is distinct from paging, and these development paths are not Azure deployment disclosures.

### How much memory does the draft model take from the target?

[ONNX Runtime GenAI v0.20.0](https://github.com/microsoft/onnxruntime-genai/releases/tag/v0.20.0) supports multiple speculative paths. The [Engine DFlash 2 factory](https://github.com/microsoft/onnxruntime-genai/blob/v0.20.0/src/engine/backend_factory.cpp#L127-L180) requires dynamic batching and an auxiliary target output. Ring storage reserves a fixed pool before automatic target sizing, or deducts its bytes when `num_blocks` is explicit. A full-attention drafter instead adds cost per target block. Measure resident target blocks at the same memory limit before crediting a faster verification loop.

[Target block-table reuse](https://github.com/microsoft/onnxruntime-genai/blob/v0.20.0/src/engine/backend_factory.cpp#L292-L298) additionally requires the matching draft policy and target prefix caching. The [Nemotron Bolt Engine adapter](https://github.com/microsoft/onnxruntime-genai/blob/v0.20.0/src/engine/nemotron_bolt_executor.cpp#L108-L121) has a different contract: greedy decoding only, with non-default penalties, seeds and guidance rejected rather than silently sampled.

**Can the first accepted tree still fit?** [ORT GenAI main](https://github.com/microsoft/onnxruntime-genai/blob/9c6d8a7af1ddb54e5da5e9058ff76568999f34d3/src/engine/backend_factory.cpp#L89-L118) budgets CUDA row-compaction and state-replay descriptors for tree mode, rounding each array separately to 2 MiB allocation units. The [automatic sizing branch](https://github.com/microsoft/onnxruntime-genai/blob/9c6d8a7af1ddb54e5da5e9058ff76568999f34d3/src/engine/backend_factory.cpp#L257-L285) includes this reserve even with graph capture disabled. Explicit `num_blocks` bypasses that adjustment. Compare free memory before and after the first tree commit as well as the target block count.

## Libraries and models

| Project | Role | Official source |
|---|---|---|
| **ONNX Runtime** | Cross-platform inference engine and execution-provider infrastructure. | [GitHub](https://github.com/microsoft/onnxruntime) |
| **BitNet / bitnet.cpp** | Low-bit LLM architectures and CPU-oriented reference inference software. | [GitHub](https://github.com/microsoft/BitNet) |

**Boundary.** The projects above concern local execution or inference architecture; they are not a complete map of Azure's commercial services or Microsoft model releases.
