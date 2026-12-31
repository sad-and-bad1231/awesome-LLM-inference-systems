# OpenAI

[← Organizations](README.md) · [窗口边界](global-engineering.md#注意力窗口) · [专题对照](../topics/kernels-compilers/industry.md)

## 用常量输入核对 gpt-oss 注意力

在 [gpt-oss v0.0.9](https://github.com/openai/gpt-oss/releases/tag/v0.0.9) 的 [`sdpa`](https://github.com/openai/gpt-oss/blob/v0.0.9/gpt_oss/torch/model.py#L153-L173) 中，窗口限制历史位置，sink 则在归一化时多占一项。取一个头、一个标量通道，令 Q、K 和 sink 分数均为 0，所有 V 为 1。设 `sliding_window=128`，从位置 0 开始计数。

| 观察位置 | 可见的 V | 期望输出 |
|---|---|---|
| 0 | 仅当前位置 | 1/2 |
| 127 | 0 到 127 | 128/129 |
| 128 | 1 到 128 | 128/129 |

把第 0 个 V 改为 0，位置 127 的输出应减少 1/129，位置 128 不变。若原输出全为 1，先查 softmax 前是否漏拼了 sink。该实验限于公开模型的参考实现，托管 API 的实现未由此披露。

<a name="model-families-and-the-public-api-catalog-checked-2026-12-11"></a>

<a name="model-families-and-the-public-api-catalog-checked-2026-12-14"></a>

## Model families and the public API (catalog checked 2026-12-30)

**Authority:** [OpenAI API model catalog](https://developers.openai.com/api/docs/models/all). These are **published product/model interfaces**, not a public specification of internal training, attention architecture or serving engines.

| Family | Named first-party models / inference relevance | Source |
|---|---|---|
| GPT-6 | The catalog lists **GPT-6.3 Astra, GPT-6.2 Astra / Sol, GPT-6.1 Terra / Sol, and GPT-6 Luna**; earlier GPT-6 entries are listed separately. An API model ID tells you which interface you requested, not the underlying hardware or decoding algorithm. | [Model catalog](https://developers.openai.com/api/docs/models/all) · [API changelog](https://developers.openai.com/api/docs/changelog) |
| GPT-5.x | Prior GPT-5.6 Sol / Terra / Luna and GPT-5.x entries remain useful when comparing dated runs; use the endpoint page, not the family name, to establish availability. | [Model catalog](https://developers.openai.com/api/docs/models/all) |
| gpt-oss | **gpt-oss-120b; gpt-oss-20b** open-weight MoE; code/backends and checkpoint-level evidence distinct from closed GPT-6 internals | [Official model repository](https://github.com/openai/gpt-oss) |
| GPT-Image | GPT-Image-2.6 Sunburst / Flare and 2.5 variants have their own generation interface; GPT-Image-2 is marked deprecated. Image generation is not a text-decode benchmark. | [Model catalog](https://developers.openai.com/api/docs/models/all) |
| GPT-Live / Realtime / Audio | [GPT-Live-1.2](https://developers.openai.com/api/docs/changelog) adds live video to WebRTC voice sessions. Fix `speech_eagerness` and whether delegation includes audio when timing a turn. Live 1.1 and Realtime 2.1 / mini remain separate interfaces. Live 1 and Realtime 2 are marked deprecated. | [Model catalog](https://developers.openai.com/api/docs/models/all) |
| Embeddings and specialized | text-embedding-3-large/small, GPT-6.2 Cyber (approved organizations), GPT-6 Cyber, GPT-5.6 Cyber, GPT-Rosalind and task-specific models | [Official model catalog](https://developers.openai.com/api/docs/models/all) |

**Coverage limit:** the API supports many exact dated model strings and deprecations; the canonical model page is the complete live **endpoint registry**. Do not present consumer marketing names, alias IDs, publicly downloaded checkpoints or unpublished internal serving stacks as equivalent.

### December 11, 2026 — What is one GPT-6.3 Astra turn?

[GPT-6.3 Astra](https://developers.openai.com/api/docs/models/gpt-6.3-astra) is available in Responses and Chat Completions. Two [Responses features](https://developers.openai.com/api/docs/changelog) change how to replay a workload:

- **Video:** `video_read` selects intervals, frame rates and crops. With client reads, the application samples the requested frames and returns them in timestamp order. Reading an interval twice incurs two reads; replaying a previous result adds input but no new read. Record the call sequence and processed frames/audio, not just clip length. [Hosted vs. client reads and cost](https://developers.openai.com/api/docs/guides/tools-video-understanding)
- **Persistent reasoning (beta):** the turn deadline includes background queuing and tool waits. A step already running can finish past the cutoff, but the next step can be refused. Repeating the top-level deadline does not renew it: a late tool result needs a following `configuration_update` in the same input. Report wall time, tool intervals and terminal status separately. A 24-hour window is not 24 hours of device execution. [Deadline semantics](https://developers.openai.com/api/docs/guides/persistent-reasoning)

### November 17, 2026 — GPT-6.2 Astra and Sol

[OpenAI's first-party release](https://openai.com/index/introducing-gpt-6-2-astra-sol/) and [API changelog](https://developers.openai.com/api/docs/changelog) distinguish **Astra** for harder professional/reasoning tasks from **Sol** for lower-cost everyday coding/agents. The release describes higher task success with fewer generated output tokens, computer use and product integration; **it does not publish attention blocks, KV format, speculative drafter, scheduler, compute platform or production token-level cost model**. Separate client-visible throughput/pricing behavior from causal improvements in an undisclosed serving engine. Existing public [gpt-oss](https://github.com/openai/gpt-oss) and [Triton](https://github.com/triton-lang/triton) are distinct open projects, not reverse-engineered GPT-6.2 internals.

## Models and execution

| Work | Inference relevance | Official source |
|---|---|---|
| **gpt-oss (20B / 120B)** | Open-weight MoE reasoning models with documented quantized deployment and reference inference paths. | [Model + reference code](https://github.com/openai/gpt-oss) |
| **Same gpt-oss-120b checkpoint, different execution paths** | Only MoE projection weights are stored in MXFP4. The PyTorch reference expands them to BF16 (example: 4×H100); the Triton route packs expert matrices with block scales and supports a single 80 GB GPU. Its K/V buffers are BF16, not FP4. | [Backend comparison](https://github.com/openai/gpt-oss/blob/277020131d524f06bed5f66b694a92ed7f6e5224/README.md#reference-pytorch-implementation) · [expert matmuls](https://github.com/openai/gpt-oss/blob/277020131d524f06bed5f66b694a92ed7f6e5224/gpt_oss/triton/moe.py#L34-L59) · [KV allocation](https://github.com/openai/gpt-oss/blob/277020131d524f06bed5f66b694a92ed7f6e5224/gpt_oss/triton/model.py#L118-L125) |
| **GPT-4o (2024 release)** | Public low-latency multimodal interaction design and model capabilities; not a published kernel/serving architecture. | [Official announcement](https://openai.com/index/hello-gpt-4o/) |

## Infrastructure and interfaces

| Project | Role | Official source |
|---|---|---|
| **Triton** | GPU kernel language/compiler **originated at OpenAI**; now maintained as a wider open-source ecosystem project. | [GitHub](https://github.com/triton-lang/triton) |
| **Harmony** | Public serialization/conversation format, relevant to inference I/O and tool interaction, **not** a scheduler. | [GitHub](https://github.com/openai/harmony) |
| **tiktoken** | Tokenization library used in input processing and token budgeting. | [GitHub](https://github.com/openai/tiktoken) |

### What did the Etched collaboration measure?

[OpenAI's December 18 report](https://openai.com/index/faster-inference-with-etched/) describes model-assisted optimization **on Etched's architecture**. Separate development time, one kernel's utilization and the speed of a model phase.

| Experiment | Reported comparison | What to check before reuse |
|---|---|---|
| Kimi-K3 Gated MLA | Starting from documentation, 28 hours to reach 97% of the kernel roofline with cosine similarity above 0.999. | The denominator is a compute/bandwidth ceiling. End-to-end utilization remains open. |
| Kimi-K3 2.8T prefill | After 30 hours, 14.2% more throughput per chip over a baseline already optimized by engineers and agents. | Keep prompt shapes and precision fixed. The separate 21.25% gain at concurrency 8 concerns a KDA **decode kernel**. |
| DeepSeek-V3.1 671B decode | Reported gains of 27%, 49% and 116% at concurrency 1, 16 and 256 respectively, each with KL divergence ≤0.015. | The report leaves the traffic mix, tail latency and exact output equivalence unresolved. |

[Etched describes rack validation and traffic simulation](https://www.etched.com/progress/frontier-inference-clusters). These sources do not identify a production GPT endpoint on Etched. OpenAI's own [Jalapeño InferenceX tests](https://openai.com/index/jalapeno-first-results/) used GPT-OSS 120B, DeepSeek R1 and Kimi K2.5. Their power denominator is each chip's published rating (700 W for Jalapeño), distinct from measured sustained chip power (≤550 W in those tests) and wall power for a rack.

### When a cache hit still bills uncached input

For GPT-5.6 and later, prefix caching starts at **1,024 visible input tokens**; eligible boundaries, not every matching token, determine reported reuse. On GPT-6.2 and later in Responses, top-level `instructions` follows `input` and is charged as uncached even on a hit. Put a stable policy in the first developer message if you want to reuse it across calls. [Prompt caching: model differences](https://developers.openai.com/api/docs/guides/prompt-caching)

To distinguish a changed prefix from a longer uncached suffix, compare against a completed response with `prompt_cache_options.comparison_response_id`; check `usage.input_tokens_details.cached_tokens` for the actual credited tokens. A diagnostic hit does not make the new suffix free or reveal which worker served the request. [Cache diagnostics](https://developers.openai.com/api/docs/guides/prompt-caching/diagnostics)

**Same prefix, different charge.** Suppose the first 2,000 tokens have valid 30-minute coverage. Request a 12-hour breakpoint at 5,000: all 5,000 are new 12-hour writes. Reverse the lifetimes and the split is 2,000 reads plus 3,000 short writes. Compare `cached_tokens` and `cache_write_tokens_details` inside `usage.input_tokens_details`; neither billing outcome proves whether KV moved or prefill ran. [Mixed lifetimes and eligibility](https://developers.openai.com/api/docs/guides/prompt-caching)
