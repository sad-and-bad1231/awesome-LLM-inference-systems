# Anthropic

Anthropic publishes **model-family tradeoffs and serving API behavior**, but comparatively little public detail about its internal inference kernels or scheduler. This distinction is intentional.

[← Organizations](../README.md#organizations)

## Claude model families (catalog checked 2026-12-11)

The [Claude Platform model overview](https://platform.claude.com/docs/en/models/overview) is the authority for active models, platform-specific IDs, retirement schedules and caching/effort specifications.

| Claude API family | Model ID / access at this check | Why it matters for a comparison |
|---|---|---|
| Fable / Opus | `claude-fable-5-2` · `claude-opus-5-5` | Adaptive thinking is always on; their documented default effort differs (high / medium). |
| Sonnet / Haiku | `claude-sonnet-5-5` · `claude-haiku-5-5` | Both support adaptive thinking. Record the effort and generated length before comparing response latency across tiers. |
| Mythos | **Mythos 5.2** is restricted. | [Anthropic's release](https://www.anthropic.com/claude-fable-and-mythos-5-2) identifies it as the same underlying model as Fable 5.2 with different access/safeguards. Older catalog entries do not by themselves establish retirement. |

**Systems evidence rule:** context, pricing, caching, Batch, reasoning effort and latency expose a model's **client-visible execution contract** only. Claude scheduler, attention kernels and cluster topology remain undocumented; no inference-system claims from API menus.

**November 9 vendor-source update.** [Anthropic Fable/Mythos 5.2](https://www.anthropic.com/claude-fable-and-mythos-5-2) reports output generation **up to 30% faster** than 5.1 and optional **up to 2.5× fast mode** with different API pricing. These figures are **provider-reported**, not controlled same-model/same-hardware TTFT or Goodput; the deployment kernel/scheduler/KV implementation is not public. Check [official model docs](https://platform.claude.com/docs/en/models/overview) for current endpoint IDs.

## Models and observable inference characteristics

| Work | Inference relevance | Official source |
|---|---|---|
| **Claude 3: Haiku / Sonnet / Opus** | A documented family spanning different latency, cost and capability profiles; no public disclosure of implementation-level serving internals. | [Official announcement](https://www.anthropic.com/news/claude-3-family) |
| **Claude 3 Haiku** | Latency/throughput-oriented model option; reported product performance is not independently reproduced here. | [Official announcement](https://www.anthropic.com/news/claude-3-haiku) |
| **Extended / adaptive thinking** | Variable reasoning-token workloads relevant to latency and serving budget, **not** a documented inference acceleration algorithm. | [Platform documentation](https://platform.claude.com/docs/en/build-with-claude/extended-thinking) |

## Public API infrastructure

| Feature | Meaning for systems readers | Official source |
|---|---|---|
| **Prompt caching** | The Claude API checks the prefix in `tools → system → messages` order. Fable 5.2 and Opus/Sonnet/Haiku 5.5 require at least 512 tokens; a shorter marked prefix is processed normally without a cache write. Amazon Bedrock has its own model limits. | [Cache rules and platform scope](https://platform.claude.com/docs/en/build-with-claude/prompt-caching) |
| **Message Batches** | Equal prefixes in one batch do not guarantee reuse: work can start concurrently or out of order. In interactive traffic, a new entry can be read once the first response starts, not as soon as its request is sent. | [Batch behavior and cache timing](https://platform.claude.com/docs/en/build-with-claude/prompt-caching) · [Batches API](https://platform.claude.com/docs/en/build-with-claude/batch-processing) |

**Read the counters before attributing a latency change.** On the Claude API, total input is `input_tokens + cache_creation_input_tokens + cache_read_input_tokens`; a write is not a read. Replay once after the first response starts with the same tools and breakpoint, comparing TTFT separately from read tokens. The default five-minute lifetime runs from request start, not response completion, so a long generation consumes part of the window. The [cache docs](https://platform.claude.com/docs/en/build-with-claude/prompt-caching) describe in-memory KV representations and hashes, not the tensor layout, hardware or routing algorithm.
