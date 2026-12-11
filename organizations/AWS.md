# AWS

Selected **cloud inference services and AWS-owned deployment/accelerator software**, rather than every supported model.

[← Organizations](../README.md#organizations)

## Official Amazon-owned model-family coverage (2026-10-24)

**Portfolio authorities:** [Amazon Nova family](https://aws.amazon.com/nova/models/), [Nova 2 official documentation](https://docs.aws.amazon.com/nova/latest/nova2-userguide/), [Bedrock provider/model list](https://docs.aws.amazon.com/bedrock/latest/userguide/model-cards.html).

| AWS-owned model family | First-party variants / inference impact | Source |
|---|---|---|
| Nova 2 | **Nova 2 Lite**, **Nova 2 Sonic / 2.5 Sonic**, **Nova Multimodal Embeddings**: multimodal 1M-context, low-latency voice and retrieval workloads | [Nova 2 docs](https://docs.aws.amazon.com/nova/latest/nova2-userguide/) · [Nova models](https://aws.amazon.com/nova/models/) |
| Nova 1 | **Nova Premier, Pro, Lite, Micro**, **Nova Canvas / Reel** older text/visual/creative workload families | [Nova first-generation docs](https://docs.aws.amazon.com/nova/latest/userguide/) |
| Titan | **Titan text/multimodal embedding** and other documented first-party Bedrock model endpoints | [Bedrock provider registry](https://docs.aws.amazon.com/bedrock/latest/userguide/model-cards.html) |

**Ownership and evidence:** Bedrock's full catalog is multi-vendor; Claude, Llama, Qwen and DeepSeek hosted there should be indexed under their respective authors, not as Amazon-developed model architecture.

## Selected first-party architecture and execution sources

| Project / service | Role | Official source |
|---|---|---|
| **SGLang-Neuron: preview, not all Neuron devices** | [Native SGLang integration](https://github.com/sgl-project/sglang-neuron/blob/4e2432622bfab2c6663d12286a6813ef1a40bfe6/README.md#L3-L23) provides the attention backend, KV pools and compiled graph runner. The preview lists **Trn3 for LLMs**, Trn2.48xlarge for specified diffusion models; its SGLang revision and wheel/container matter. | [AWS versioned release notes](https://awsdocs-neuron.readthedocs-hosted.com/en/v2.34.0/release-notes/components/sglang-plugin.html): SDK 2.34 did **not** update the plugin; v0.1.0 was validated against SDK 2.33.0. A newer SDK label alone does not certify another model or chip. |
| **vLLM Neuron: separate GA plugin** | The [compatibility matrix](https://github.com/vllm-project/vllm-neuron/blob/2c96d444a3be3b1ee7ccfee65d07f0d791e01dbd/README.md#L133-L145) distinguishes the maintained NxD Inference route (`0.5.3`, vLLM 0.16, includes Inf2) from native `0.32.0.1.3.0` (vLLM 0.32.0, SDK 2.34, Trn2/Trn3, no NxDI dependency). | [AWS release, Nov 30](https://awsdocs-neuron.readthedocs-hosted.com/en/v2.34.0/release-notes/components/vllm-neuron.html) adds CPU KV offload and 512/1024-sequence Trn3 GPT-OSS decode megakernel variants. These are compiled shapes, not measured concurrency under a latency SLO. |
| **AWS Neuron** | Compile/runtime software stack for Inferentia and Trainium accelerators, including LLM inference. | [Developer documentation](https://awsdocs-neuron.readthedocs-hosted.com/en/latest/) |
| **NeuronX Distributed** | Model parallel and distributed execution utilities for Neuron devices; also supports training. | [GitHub](https://github.com/aws-neuron/neuronx-distributed) |
| **DJL Serving** | Java-based deep-learning model server with LLM deployment/inference examples; not exclusively AWS hardware. | [GitHub](https://github.com/deepjavalibrary/djl-serving) |
| **Amazon Bedrock** | Managed foundation-model inference API; exposes deployment/service capabilities but not low-level proprietary kernel internals. | [AWS documentation](https://docs.aws.amazon.com/bedrock/latest/userguide/what-is-bedrock.html) |

**What does a “whole decode kernel” actually replace?** In the [SGLang-Neuron GPT-OSS-120B recipe](https://github.com/sgl-project/sglang-neuron/blob/4e2432622bfab2c6663d12286a6813ef1a40bfe6/docs/model-recipes/gpt-oss.md#L138-L173), layer weights are packed together and the sliding/full layer pair shares a KV allocation; layer views still expose the pages used by the P/D transfer. The fused tail returns greedy token IDs, not arbitrary samples or logprobs. The 128-rank [runtime](https://github.com/sgl-project/sglang-neuron/blob/4e2432622bfab2c6663d12286a6813ef1a40bfe6/sglang_neuron/models/gpt_oss/giga/runtime.py#L4-L16) also batches host metadata: the last rank's launch can bound step time even if the device runs one large kernel. Compare modes on the same sampler, input/output lengths and graph bucket; measure compile/startup separately. AWS's [NKI CPU simulator](https://awsdocs-neuron.readthedocs-hosted.com/en/v2.34.0/nki/guides/nki_simulator.html) checks outputs but does **not** model instruction latency, scheduling or physical SBUF/PSUM capacity. Device correctness, device speed and Bedrock service behavior are separate claims.
