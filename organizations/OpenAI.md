# OpenAI

Only **publicly documented inference-relevant model designs, execution tooling and interfaces** are listed. Public API availability does not disclose OpenAI's internal serving architecture.

[← Organizations](../README.md#organizations)

## Model families and the public API (catalog checked 2026-12-11)

**Authority:** [OpenAI API model catalog](https://developers.openai.com/api/docs/models/all). These are **published product/model interfaces**, not a public specification of internal training, attention architecture or serving engines.

| Family | Named first-party models / inference relevance | Source |
|---|---|---|
| GPT-6 | The catalog highlights **GPT-6.2 Astra / Sol, GPT-6.1 Terra, and GPT-6 Luna**; earlier GPT-6 entries are listed separately. An API model ID tells you which interface you requested, not the underlying hardware or decoding algorithm. | [Model catalog](https://developers.openai.com/api/docs/models/all) · [API changelog](https://developers.openai.com/api/docs/changelog) |
| GPT-5.x | Prior GPT-5.6 Sol / Terra / Luna and GPT-5.x entries remain useful when comparing dated runs; use the endpoint page, not the family name, to establish availability. | [Model catalog](https://developers.openai.com/api/docs/models/all) |
| gpt-oss | **gpt-oss-120b; gpt-oss-20b** open-weight MoE; code/backends and checkpoint-level evidence distinct from closed GPT-6 internals | [Official model repository](https://github.com/openai/gpt-oss) |
| GPT-Image | GPT-Image-2.6 Sunburst / Flare and 2.5 variants have their own generation interface; GPT-Image-2 is marked deprecated. Image generation is not a text-decode benchmark. | [Model catalog](https://developers.openai.com/api/docs/models/all) |
| GPT-Live / Realtime / Audio | GPT-Live-1.1 and GPT-Realtime-2.1 serve interactive audio; GPT-Live-1 and GPT-Realtime-2 are marked deprecated. Audio turn latency is not text tokens/s. | [Model catalog](https://developers.openai.com/api/docs/models/all) |
| Embeddings and specialized | text-embedding-3-large/small, GPT-5.6 Cyber, GPT-Rosalind and task-specific models | [Official model catalog](https://developers.openai.com/api/docs/models/all) |

**Coverage limit:** the API supports many exact dated model strings and deprecations; the canonical model page is the complete live **endpoint registry**. Do not present consumer marketing names, alias IDs, publicly downloaded checkpoints or unpublished internal serving stacks as equivalent.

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

### When a cache hit still bills uncached input

For GPT-5.6 and later, prefix caching starts at **1,024 visible input tokens**; eligible boundaries, not every matching token, determine reported reuse. On GPT-6.2 Responses, top-level `instructions` follows `input` and is charged as uncached even on a hit. Put a stable policy in the first developer message if you want to reuse it across calls. [Prompt caching: model differences](https://developers.openai.com/api/docs/guides/prompt-caching)

To distinguish a changed prefix from a longer uncached suffix, compare against a completed response with `prompt_cache_options.comparison_response_id`; check `usage.input_tokens_details.cached_tokens` for the actual credited tokens. A diagnostic hit does not make the new suffix free or reveal which worker served the request. [Cache diagnostics](https://developers.openai.com/api/docs/guides/prompt-caching/diagnostics)
