# Inferact

[← Organizations](README.md) · [← Open-source systems](../communities/README.md)

Inferact was founded by vLLM maintainers. Its [commercial platform](https://inferact.ai/) distinguishes customer-hosted compute from Inferact Cloud; neither product description specifies the open-source default scheduler or reproduces hosted-engine results.

| Artifact | What to read | Attribution and limits |
|---|---|---|
| vLLM TorchTPU | [Joint launch](https://vllm.ai/blog/2026-10-20-vllm-torchtpu) · [platform and hardware matrix](https://github.com/vllm-project/vllm-torchtpu/blob/4b8c3cb32a8cc26ce5e1d4f6bdbc851eb96be716/README.md#supported-hardware) · [v0.34.0 release](https://github.com/vllm-project/vllm-torchtpu/releases/tag/v0.34.0) | Inferact and Google co-developed the vLLM-project PyTorch backend. It uses standard PyTorch model definitions, TorchTPU compilation and TPU kernels including Pallas. v7x is CI-tested; v6e is supported **without CI**; v5e/v5p are experimental. This is distinct from vLLM JAX. |
| Kimi-K3 TPU megakernel | [Inferact engineering report](https://inferact.ai/news/tpu-megakernels-vllm) · [frozen benchmark guide](https://github.com/vllm-project/vllm-torchtpu/blob/30c9ba966bdf193c1786d29606608c62c8806808/docs/megakernel/agentx.md#points) · [source port and exclusions](https://github.com/vllm-project/vllm-torchtpu/blob/4b8c3cb32a8cc26ce5e1d4f6bdbc851eb96be716/src/vllm_torchtpu/models/kimi_k3/megakernel/README.md#phase-1-scope) | The October nightly uses separate 16-chip v7 prefill and decode slices plus Raiden KV transfer. Its published 408 tok/s/user is **p50 interactivity at concurrency one**; the command fixes mean DSpark acceptance at 3.78 for seven draft tokens. Points 1–6 use synthetic acceptance; 7–9 disable speculation. This demonstrates execution at assumed acceptance, not how many tokens real agent prompts would accept. |

**What moved upstream?** The pinned K3 port contains the decode, sequence-parallel prefill and DSpark programs; its Phase 1 scope explicitly excludes the serving runner, scheduler/platform hooks and connector fixes. Use the benchmark guide’s exact image for its result, not a generic current install. A [partnership announcement](https://inferact.ai/news/google-tpu-partnership) or project-wide CI does not validate every model/parallelism/quantization combination.
