# Anthropic

用 [Claude 的前缀回查规则](https://platform.claude.com/docs/en/build-with-claude/prompt-caching#how-automatic-prefix-checking-works)设计相邻两次请求。先在第 15 个位置写入，随后分别只在第 34、35 个位置设置断点。假设没有其他写入且缓存仍有效，前者能查到第 15 个位置，后者最远到第 16 个。用返回的缓存读取量确认，勿从 API 推断服务端页大小。

[← Organizations](README.md) · [缓存与内存](../topics/kv-cache-memory/industry.md)

<a name="claude-model-families-catalog-checked-2026-12-11"></a>

<a name="claude-model-families-catalog-checked-2026-12-14"></a>

## Claude model families (catalog checked 2026-12-30)

The [Claude Platform model overview](https://platform.claude.com/docs/en/models/overview) is the authority for active models, platform-specific IDs, retirement schedules and caching/effort specifications.

| Claude API family | Model ID / access at this check | Why it matters for a comparison |
|---|---|---|
| Fable / Opus | `claude-fable-5-2` · `claude-opus-5-6` | Adaptive thinking is always on; their documented default effort differs (high / medium). |
| Sonnet / Haiku | `claude-sonnet-5-6` · `claude-haiku-5-5` | Both default to medium effort. Sonnet 5.6 always uses adaptive thinking. |
| Mythos | **Mythos 5.2** is restricted. | [Anthropic's release](https://www.anthropic.com/claude-fable-and-mythos-5-2) identifies it as the same underlying model as Fable 5.2 with different access/safeguards. Older catalog entries do not by themselves establish retirement. |

**Production disclosure.** Anthropic's [prospectus, “Multi-Chip Compute Approach,” p. 142](https://www.sec.gov/Archives/edgar/data/2130357/000162828026074944/anthropicpbc-424b4.htm) states that Claude trains and serves natively on AWS Trainium, Google TPUs, NVIDIA GPUs and AMD GPUs. Anthropic describes its own orchestration layer for price and performance. The filing gives no per-request placement rule, KV layout or model-to-chip mapping. An API model ID alone cannot resolve those details.

**Keep the streaming clock comparable.** The [December 21 release notes](https://platform.claude.com/docs/en/release-notes/overview#december-21-2026) and [Python SDK 2.25.0 model IDs](https://github.com/anthropics/anthropic-sdk-python/blob/v2.25.0/src/anthropic/types/model_param.py#L8-L18) distinguish Opus and Sonnet 5.6 from 5.5. Sonnet's default effort changed from high to medium. Both 5.6 models send thinking summaries after reasoning ends. Fix effort explicitly and record time to first summary, first answer text and completion separately. A later summary alone cannot establish a slower first model step.

**November 9 vendor-source update.** [Anthropic Fable/Mythos 5.2](https://www.anthropic.com/claude-fable-and-mythos-5-2) reports output generation **up to 30% faster** than 5.1 and optional **up to 2.5× fast mode** with different API pricing. These figures are **provider-reported**, not controlled same-model/same-hardware TTFT or Goodput; the deployment kernel/scheduler/KV implementation is not public. Check [official model docs](https://platform.claude.com/docs/en/models/overview) for current endpoint IDs.

## Models and observable inference characteristics

| Work | Inference relevance | Official source |
|---|---|---|
| **Claude 3: Haiku / Sonnet / Opus** | A documented family spanning different latency, cost and capability profiles; no public disclosure of implementation-level serving internals. | [Official announcement](https://www.anthropic.com/news/claude-3-family) |
| **Claude 3 Haiku** | Latency/throughput-oriented model option; reported product performance is not independently reproduced here. | [Official announcement](https://www.anthropic.com/news/claude-3-haiku) |
| **Extended / adaptive thinking** | Variable reasoning-token workloads relevant to latency and serving budget, **not** a documented inference acceleration algorithm. | [Platform documentation](https://platform.claude.com/docs/en/build-with-claude/extended-thinking) |

## Who owns a slow tool call?

The [December 9 Messages API change](https://platform.claude.com/docs/en/release-notes/overview) lets an application acknowledge a call with `tool_result.status = "running"` and send the final result later. Claude can do independent work meanwhile. If it calls the declared wait tool, **the application** owns the wait and the next request. The API reconstructs pending work from conversation history; it does not hold an inference connection open or time the wait. Check `capabilities.async_tools.supported` before replay. [Protocol and platform support](https://platform.claude.com/docs/en/agents-and-tools/tool-use/async-tools)

The [SDK's result contract](https://github.com/anthropics/anthropic-sdk-python/blob/v2.25.0/src/anthropic/types/tool_result_block_param.py#L38-L47) limits `running` to directly invoked custom tools with `wait_20261101` declared. Code-execution calls are excluded, and `status` and `is_error` are mutually exclusive.

For two runs with identical tool latencies, compare how much of the wait overlaps useful model work. Join each result to its original call and measure until the final answer; summing tool time and model time double-counts overlap.

## Public API infrastructure

| Feature | Meaning for systems readers | Official source |
|---|---|---|
| **Prompt caching** | The Claude API checks the prefix in `tools → system → messages` order. Fable 5.2 and Opus/Sonnet 5.6 and 5.5, and Haiku 5.5 require at least 512 tokens; a shorter marked prefix is processed normally without a cache write. Amazon Bedrock has its own model limits. | [Cache rules and platform scope](https://platform.claude.com/docs/en/build-with-claude/prompt-caching) |
| **Message Batches** | Equal prefixes in one batch do not guarantee reuse: work can start concurrently or out of order. In interactive traffic, a new entry can be read once the first response starts, not as soon as its request is sent. | [Batch behavior and cache timing](https://platform.claude.com/docs/en/build-with-claude/prompt-caching) · [Batches API](https://platform.claude.com/docs/en/build-with-claude/batch-processing) |

**A stable prefix can fall outside the search.** If the only previous write ends at block 15 and the next breakpoint is at 35, the 20-position lookup covers 35 through 16. A second breakpoint at 15 reaches that entry. Count positions, not raw JSON blocks: on the Claude API consecutive `tool_use` blocks count as one, as do consecutive `tool_result` blocks. A wide parallel fan-out alone need not cause a miss. [Lookback example](https://platform.claude.com/docs/en/build-with-claude/prompt-caching#how-automatic-prefix-checking-works)

**Read the counters before attributing a latency change.** On the Claude API, total input is `input_tokens + cache_creation_input_tokens + cache_read_input_tokens`; a write is not a read. Replay once after the first response starts with the same tools and breakpoint, comparing TTFT separately from read tokens. The default five-minute lifetime runs from request start, not response completion, so a long generation consumes part of the window. The [cache docs](https://platform.claude.com/docs/en/build-with-claude/prompt-caching) describe in-memory KV representations and hashes, not the tensor layout, hardware or routing algorithm.
