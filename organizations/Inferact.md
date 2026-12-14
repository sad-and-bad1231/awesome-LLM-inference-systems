# Inferact

[← Organizations](README.md) · [← Open-source systems](../communities/README.md)

Inferact was founded by vLLM maintainers. Its [commercial platform](https://inferact.ai/) distinguishes customer-hosted compute from Inferact Cloud; neither product description specifies the open-source default scheduler or reproduces hosted-engine results.

| Artifact | What to read | Attribution and limits |
|---|---|---|
| vLLM TorchTPU | [Joint launch](https://vllm.ai/blog/2026-10-20-vllm-torchtpu) · [platform and hardware matrix](https://github.com/vllm-project/vllm-torchtpu/blob/4b8c3cb32a8cc26ce5e1d4f6bdbc851eb96be716/README.md#supported-hardware) · [v0.34.0 release](https://github.com/vllm-project/vllm-torchtpu/releases/tag/v0.34.0) | Inferact and Google co-developed the vLLM-project PyTorch backend. It uses standard PyTorch model definitions, TorchTPU compilation and TPU kernels including Pallas. v7x is CI-tested; v6e is supported **without CI**; v5e/v5p are experimental. This is distinct from vLLM JAX. |
| Kimi-K3 TPU megakernel | [Inferact engineering report](https://inferact.ai/news/tpu-megakernels-vllm) · [frozen benchmark guide](https://github.com/vllm-project/vllm-torchtpu/blob/30c9ba966bdf193c1786d29606608c62c8806808/docs/megakernel/agentx.md#points) · [source port and exclusions](https://github.com/vllm-project/vllm-torchtpu/blob/4b8c3cb32a8cc26ce5e1d4f6bdbc851eb96be716/src/vllm_torchtpu/models/kimi_k3/megakernel/README.md#phase-1-scope) | The October nightly uses separate 16-chip v7 prefill and decode slices plus Raiden KV transfer. Its published 408 tok/s/user is **p50 interactivity at concurrency one**; the command fixes mean DSpark acceptance at 3.78 for seven draft tokens. Points 1–6 use synthetic acceptance; 7–9 disable speculation. This demonstrates execution at assumed acceptance, not how many tokens real agent prompts would accept. |

**What moved upstream?** The pinned K3 port contains the decode, sequence-parallel prefill and DSpark programs; its Phase 1 scope explicitly excludes the serving runner, scheduler/platform hooks and connector fixes. Use the benchmark guide’s exact image for its result, not a generic current install. A [partnership announcement](https://inferact.ai/news/google-tpu-partnership) or project-wide CI does not validate every model/parallelism/quantization combination.

## Kimi K3.1 Pro: which DSpark checkpoint and which depth?

The [preview](https://huggingface.co/Inferact/Kimi-K3.1-Pro-DSpark-preview/blob/187f8f6f792d931af93f96c8d2271a084e00280d/README.md) has 2.7B parameters and full causal MLA. [Inferact and Red Hat AI’s replacement](https://huggingface.co/Inferact/Kimi-K3.1-Pro-DSpark/blob/50f5a10c9385fb9a225c534dda8f7a1f5ae87110/README.md) uses 2.5B parameters and 2,048-token sliding-window GQA in each of five layers. This bounds the **draft’s** attention history, not the target’s context or verification cost.

The replacement card evaluates seven proposals with block rejection. On 700 BEAM 1M prompts (826K–1.04M input), it reports **3.421 tokens per draft round including the bonus**; only 9% of verification steps accept position seven. Its launch example sets **five** proposals, and the [llm-d GB300 decode manifest](https://github.com/llm-d/llm-d/blob/b47cd4652ad74b44184abc66682cd346ee5fffcf/guides/models/kimi-k3-1/modelserver/gpu/vllm/base/decode-lws.yaml#L139-L144) sets five with the **preview**. To test a depth change, hold the checkpoint and rejection method fixed and time committed tokens, not just acceptance.
