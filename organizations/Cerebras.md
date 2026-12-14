# Cerebras

First-party **wafer-scale inference hardware and systems execution** signals. Models provided as hosted endpoints are not necessarily Cerebras-designed or trained.

[← Organizations](README.md)

## Hardware–runtime co-design

| Work | System relevance | Evidence boundary |
|---|---|---|
| **[CS-4 / Nexus](https://www.cerebras.ai/blog/introducing-cerebras-cs-4)** (2026-08-18) | Fourth-generation wafer-scale inference system combining three wafer-scale engines with a redesigned rack/power/cooling/I/O architecture; targets interactive token generation at scale. | Product architecture and **vendor-reported performance**, not independent apples-to-apples comparison against GPU servers. Claimed maximum speedups are conditional on models, precision and deployment. |
| **[Hot Chips 2026 technical overview](https://www.cerebras.ai/blog/ultrafast-frontier-inference-cerebras-deep-dive-at-hot-chips-2026)** | Public discussion of CS-4 packaging, system architecture, inference scalability and a forward roadmap. | **Engineering conference presentation**, not evidence that every projected future generation is shipping. |
| **[GPU prefill + CS-3 decode](https://www.cerebras.ai/blog/cerebras-launches-disaggregated-inference)** (Nov 17) | AMD Instinct GPUs prefill; KV Portal passes request state to CS-3 decode over RDMA. On the Nov 14 shared gpt-oss-120b endpoint, Cerebras reports **5× token throughput per megawatt** after the split versus CS-3-only, at unchanged generation speed. | Production before/after on one service. Not 5× faster generation, not per-request TTFT, and not a CS-4 result. |
| **[NVIDIA integration](https://www.cerebras.ai/press-release/cerebras-and-nvidia-collaborate-to-accelerate-agentic-inference)** (Dec 1) | The reference design uses GB300 NVL72 for prefill, CS-3 for decode, Dynamo for routing and scheduling, and GPU-hosted KVPortal for transfer over RoCE. | The announcement says Cerebras Cloud is implementing this design. It is **not** the AMD deployment above; Rubin with CS-4/CS-5 is on the 2027 roadmap. |

<a name="why-it-belongs-here"></a>

## Why divide by layers rather than aggregate SRAM?

[Cerebras’s worked Kimi K3 example](https://www.cerebras.ai/blog/how-we-deploy-trillion-parameter-frontier-models-on-cerebras) assumes 4-bit weights, 8-bit KV, 256k tokens per request and about 16 GB of weights per layer. A 44 GB wafer fits two linear-attention layers with bounded recurrent state, but the example assigns only one full-attention layer so the rest can hold growing KV. The resulting **ceil(69 / 2) + 24 = 59 wafers** is a capacity estimate, not a measured deployment count.

Weights remain stationary and activations cross pipeline stages. Different requests occupy successive stages concurrently. Adding up free SRAM over all wafers overstates usable KV if a full-attention stage fills first. Increase context at fixed weights to expose that bottleneck; the number of stages is not a GPU-style batch size.

**Model boundary.** [Inkling 2 Small, Dec 11](https://www.cerebras.ai/blog/inkling-2) is a hosted Thinking Machines Lab preview. Its advertised peak generation rate does not identify its wafer mapping, prefill hardware or sustained throughput at a fixed user latency.

**Status:** company-owned hardware and first-party architectural disclosures; no independent local reproduction.
