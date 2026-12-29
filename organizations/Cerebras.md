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
| **[Gimlet Cloud deployment](https://www.cerebras.ai/blog/gimlet-labs-deploys-ultrafast-inference-cluster-powered-by-nvidia-and-cerebras-into-production)** (Dec 16) | Gimlet runs GB300 NVL72 prefill and CS-3 decode in a joint lab serving production traffic. Gimlet software coordinates the service. | The Muse Spark Open announcement separates a peak of 1,600 tokens/s per user from 6× throughput versus homogeneous Cerebras. It gives no matched load curve or confirmation of the reference design’s Dynamo routing path. |

<a name="why-it-belongs-here"></a>

## Why divide by layers rather than aggregate SRAM?

[Cerebras’s worked Kimi K3 example](https://www.cerebras.ai/blog/how-we-deploy-trillion-parameter-frontier-models-on-cerebras) assumes 4-bit weights, 8-bit KV, 256k tokens per request and about 16 GB of weights per layer. A 44 GB wafer fits two linear-attention layers with bounded recurrent state, but the example assigns only one full-attention layer so the rest can hold growing KV. The resulting **ceil(69 / 2) + 24 = 59 wafers** is a capacity estimate, not a measured deployment count.

Weights remain stationary and activations cross pipeline stages. Different requests occupy successive stages concurrently. Adding up free SRAM over all wafers overstates usable KV if a full-attention stage fills first. Increase context at fixed weights to expose that bottleneck; the number of stages is not a GPU-style batch size.

**Which layers consume the extra space?** The [Inkling 2 Small preview](https://www.cerebras.ai/blog/inkling-2) gives a peak token rate. Cerebras’s [Dec 14 implementation note](https://www.cerebras.ai/blog/inkling-2-small-unique-attention-optimized-on-cerebras) gives a different planning quantity. At 262,000 tokens, eight global layers retain 2,096,000 token positions in total, while 40 windowed layers retain only 40,960 at a window of 1,024. Growing context adds KV only to the eight global layers after the windows fill. The roughly sixfold reduction versus 48 global layers counts positions across layers. It cannot predict concurrency without the per-wafer placement and remaining SRAM.

**Status:** company-owned hardware and first-party architectural disclosures; no independent local reproduction.
