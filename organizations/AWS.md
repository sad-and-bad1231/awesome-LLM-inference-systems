# AWS

[← Organizations](README.md) · [分段选桶实验](global-engineering.md#多命中一页哪一维反而变大) · [专题对照](../topics/runtime-scheduling/industry.md)

## Trainium 上什么时候退回完整预填充

查 [vLLM Neuron 配套表](https://github.com/vllm-project/vllm-neuron/blob/v0.32.0.1.4.0/README.md#L136-L142)，这里用 Trn2/Trn3、插件 `0.32.0.1.4.0` 和 Neuron SDK 2.34.1。**先看执行器，再看命中率。** 在 [V1 执行器](https://github.com/vllm-project/vllm-neuron/blob/v0.32.0.1.4.0/vllm_neuron/vllm/worker/neuron_model_runner.py#L5574-L5591) 中，配置了 KV 分段桶也可能得到 `kv_segment_size=0`。

用 [`segmented_prefill_supports_q_len`](https://github.com/vllm-project/vllm-neuron/blob/v0.32.0.1.4.0/vllm_neuron/utils/bucket_utils.py#L489-L527) 试两个显式查询桶。64 返回假，128 返回真。前者走完整预填充，后者才会按已有 KV 长度选段。这里传入本步调度的查询长度，勿把单条请求的原始后缀直接当作填充后的执行形状。

<a name="official-amazon-owned-model-family-coverage-2026-10-24"></a>

## Amazon-owned model families and runtime interfaces

**Portfolio authorities:** [Amazon Nova family](https://aws.amazon.com/nova/models/), [Nova 2 official documentation](https://docs.aws.amazon.com/nova/latest/nova2-userguide/), [Bedrock provider/model list](https://docs.aws.amazon.com/bedrock/latest/userguide/model-cards.html).

| AWS-owned model family | First-party variants / inference impact | Source |
|---|---|---|
| Ergo-1.0 | Bedrock serves it via US or global cross-Region inference profiles, not a single in-Region endpoint. Record profile and client location; a Region name alone does not pin execution. | [Ergo model card](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-ergo-1-0.html) |
| Nova 2 | **Nova 2 Lite**, **Nova 2 Sonic / 2.5 Sonic**, **Nova Multimodal Embeddings**: multimodal 1M-context, low-latency voice and retrieval workloads | [Nova 2 docs](https://docs.aws.amazon.com/nova/latest/nova2-userguide/) · [Nova models](https://aws.amazon.com/nova/models/) |
| Nova 1 | **Nova Premier, Pro, Lite, Micro**, **Nova Canvas / Reel** older text/visual/creative workload families | [Nova first-generation docs](https://docs.aws.amazon.com/nova/latest/userguide/) |
| Titan | **Titan text/multimodal embedding** and other documented first-party Bedrock model endpoints | [Bedrock provider registry](https://docs.aws.amazon.com/bedrock/latest/userguide/model-cards.html) |

**Ergo outside Bedrock.** The [Amazon FMR checkpoint](https://huggingface.co/Amazon-FMR/Ergo) is a 1.1T MoE with 55B active parameters and a 1M context. Its published MXFP4, MXFP8 and BF16 downloads are approximately 626 GB, 1.17 TB and 2.22 TB, respectively. Those are artifact sizes; live memory additionally depends on sharding, KV, activations and runtime allocation. In the [December 1 limited preview](https://www.aboutamazon.com/news/aws/aws-trainium3sr-ai-inference-chip), Trainium3 performs prefill and the SRAM chip in Trainium3SR handles decode. Amazon's peak Ergo output rate refers to that pairing. The Bedrock profile alone does not identify it.

**Ownership and evidence:** Bedrock's full catalog is multi-vendor; Claude, Llama, Qwen and DeepSeek hosted there should be indexed under their respective authors, not as Amazon-developed model architecture.

**When is an audio turn committed?** The [Nova Sonic event stream](https://docs.aws.amazon.com/nova/latest/nova2-userguide/sonic-output-events.html) labels planned assistant text `SPECULATIVE` and later transcribes spoken content as `FINAL`. On [barge-in](https://docs.aws.amazon.com/nova/latest/nova2-userguide/sonic-barge-in.html), drop queued audio from the interrupted turn. Time the first sample played and the last sample heard after interruption, not just the first text event. These stages describe the public protocol, not a draft-token verification algorithm.

## Selected first-party architecture and execution sources

| Project / service | Role | Official source |
|---|---|---|
| **SGLang-Neuron 0.2.0** | [The plugin](https://github.com/sgl-project/sglang-neuron/blob/v0.2.0/README.md#L11-L39) lists Trn3 LLM recipes, including GLM-5.2 with optional [async MTP](https://github.com/sgl-project/sglang-neuron/blob/v0.2.0/docs/model-recipes/glm52.md#L209-L227) and Kimi-K3 with DSPARK. | [Neuron SDK 2.34.1, Dec 17](https://github.com/aws-neuron/aws-neuron-sdk/blob/v2.34.1/release-notes/components/sglang-plugin.rst#L11-L29) adds Trn3 Gen2 UltraServers and extends diffusion coverage to Trn3. This plugin remains in public preview. |
| **vLLM Neuron: separate GA plugin** | The [compatibility matrix](https://github.com/vllm-project/vllm-neuron/blob/v0.32.0.1.4.0/README.md#L138-L145) distinguishes the maintained NxD Inference route (`0.5.3`, vLLM 0.16, includes Inf2) from native `0.32.0.1.4.0` (vLLM 0.32.0, SDK 2.34.1, Trn2/Trn3, no NxDI dependency). | [The previous 0.32.0.1.3.0 release](https://awsdocs-neuron.readthedocs-hosted.com/en/v2.34.1/release-notes/components/vllm-neuron.html) added CPU KV offload and 512/1024-sequence Trn3 GPT-OSS decode megakernel variants. These are compiled shapes, not measured concurrency under a latency SLO. |
| **AWS Neuron** | Compile/runtime software stack for Inferentia and Trainium accelerators, including LLM inference. | [Developer documentation](https://awsdocs-neuron.readthedocs-hosted.com/en/latest/) |
| **NeuronX Distributed** | Model parallel and distributed execution utilities for Neuron devices; also supports training. | [GitHub](https://github.com/aws-neuron/neuronx-distributed) |
| **DJL Serving** | Java-based deep-learning model server with LLM deployment/inference examples; not exclusively AWS hardware. | [GitHub](https://github.com/deepjavalibrary/djl-serving) |
| **Amazon Bedrock** | Managed foundation-model inference API; exposes deployment/service capabilities but not low-level proprietary kernel internals. | [AWS documentation](https://docs.aws.amazon.com/bedrock/latest/userguide/what-is-bedrock.html) |

### What scales across instances?

- **Production replica.** [Amazon's Rufus deployment](https://aws.amazon.com/blogs/machine-learning/how-amazon-scaled-rufus-by-building-multi-node-inference-using-aws-trainium-chips-and-vllm/) served Prime Day traffic on Trn1. ECS deploys and scales a leader running Triton Inference Server and vLLM together with follower workers as **one replica**. Count healthy groups separately from instance count.
- **Preview recipe.** [SGLang-Neuron Kimi-K3](https://github.com/sgl-project/sglang-neuron/blob/v0.2.0/docs/model-recipes/kimi-k3.md#L139-L179) pairs one Trn3 prefill node with one decode server spanning **two** nodes. NIXL transfers MLA stripes, KDA state and drafter context. [The stripe map](https://github.com/sgl-project/sglang-neuron/blob/v0.2.0/sglang_neuron/disaggregation/dcp_stripes.py#L60-L76) requires DCP to span attention TP on both sides and the decode degree to be a larger multiple (16 → 32 here). The authors checked received bytes on hardware. That check leaves client latency open.
- **Batch capacity.** On that decode server, [DSPARK](https://github.com/sgl-project/sglang-neuron/blob/v0.2.0/sglang_neuron/models/kimi_k3/decode/spec_worker.py#L696-L713) with three proposals uses four verification rows per request and four requests per DP group. Seven proposals use eight rows and two requests. Both fill 16 rows. Compare accepted tokens per step **and** completed requests at fixed offered load.

### How much of a host offload budget stores KV?

In the [native Neuron guide](https://github.com/vllm-project/vllm-neuron/blob/v0.32.0.1.4.0/docs/guides/how-to-cpu-kv-offloading.md#L117-L134), `cpu_bytes_to_use` is **per DP engine**, not per rank. With 64 GiB across eight ranks, the staging buffers in async mode take 8 × 512 MiB, leaving 60 GiB before block rounding. Four such engines sharing a host request 256 GiB, not 64. The [connector](https://github.com/vllm-project/vllm-neuron/blob/v0.32.0.1.4.0/vllm_neuron/vllm/kv_connector/neuron_offloading_connector.py#L2198-L2244) rejects a positive budget no larger than staging and supports one block per chunk.

The [native size shortcut](https://github.com/vllm-project/vllm-neuron/blob/v0.32.0.1.4.0/vllm_neuron/vllm/platform.py#L3102-L3145) sets `recompute` when creating a new transfer config. An explicit config can instead retain vLLM's `fail` default. When combining offload with NIXL, the failure policy covers both. Correlate `kv_offload_load_failures` with bytes loaded, recomputation and failed requests; otherwise a retry cost can disappear from the surviving requests’ TTFT.

**Control on 910B2.** The [fixed platform](../topics/README.md#固定实验平台) also uses vLLM 0.32.0. [Ascend 0.32.0rc1](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/distributed/kv_transfer/__init__.py#L57-L72) keeps the upstream scheduler but registers NPU workers for CPU and tiered offload. The [experimental `kv_transfer_params.max_load_tokens=0`](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/docs/features/kv_offloading_usage.md#L25-L47) disables external loads for one request. Device prefix reuse and [stores remain possible](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/tests/v1/kv_connector/unit/offloading_connector/test_scheduler.py#L3279-L3316). Measure NPU staging separately.

### Does a speculative decoding comparison keep the same runner?

With native 0.32.0.1.4.0, [the platform expands the offload shortcut before selecting the runner](https://github.com/vllm-project/vllm-neuron/blob/v0.32.0.1.4.0/vllm_neuron/vllm/platform.py#L1680-L1688). A dense full-attention DFlash configuration otherwise eligible for V2 [falls back to V1 with KV transfer](https://github.com/vllm-project/vllm-neuron/blob/v0.32.0.1.4.0/vllm_neuron/vllm/model_runner_v2_policy.py#L242-L279) under automatic selection. [MTP has no V1 fallback](https://github.com/vllm-project/vllm-neuron/blob/v0.32.0.1.4.0/vllm_neuron/vllm/model_runner_v2_policy.py#L893-L918). Separately, [automatic host offload](https://github.com/vllm-project/vllm-neuron/blob/v0.32.0.1.4.0/vllm_neuron/vllm/kv_connector/neuron_offloading_connector.py#L355-L401) selects synchronous copies with speculation. [Forcing async fails](https://github.com/vllm-project/vllm-neuron/blob/v0.32.0.1.4.0/vllm_neuron/vllm/kv_connector/neuron_offloading_connector.py#L2886-L2891) because a target readback cannot confirm the draft graph finished. Recompute staging at 8 MiB per rank in sync mode.

[AWS's separate fused-draft experiment, Figs. 3–5](https://aws.amazon.com/blogs/machine-learning/accelerating-decode-heavy-llm-inference-with-speculative-decoding-on-aws-trainium-and-vllm/) compared Qwen3-32B alone with a Qwen3-1.7B drafter, seven proposals and temperature zero on Trn2.48xlarge. Repetitive prompts benefited. Open-ended prompts stayed near 45 ms per token in both arms and TTFT barely changed. The roughly 15 ms figure is for speculative repetition, so dividing 45 by 15 mixes workloads.

### What does the GPT-OSS decode kernel replace?

In [SGLang-Neuron 0.2.0](https://github.com/sgl-project/sglang-neuron/blob/v0.2.0/docs/model-recipes/gpt-oss.md#L126-L173), GPT-OSS-120B at TP128/DP16 with DP attention and EP128 runs every decoder layer in one kernel call. A second kernel handles the final norm, LM head and greedy selection. The server rejects other samplers and logprobs. Each sliding/full layer pair shares a KV allocation while exposing separate pages for P/D transfer.

The [128-rank runtime](https://github.com/sgl-project/sglang-neuron/blob/v0.2.0/sglang_neuron/models/gpt_oss/giga/runtime.py#L4-L16) batches host metadata because every step waits for the last rank's launch. Hold the sampler, sequence lengths and graph bucket fixed. Measure compilation separately. AWS's [NKI CPU simulator](https://awsdocs-neuron.readthedocs-hosted.com/en/v2.34.0/nki/guides/nki_simulator.html) checks outputs but omits instruction latency, scheduling and physical SBUF/PSUM limits.
