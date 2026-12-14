# Huawei

Ascend's publicly available accelerator programming and inference ecosystem. Community-maintained integrations are labeled as such, rather than described as exclusively Huawei-owned.

[← Organizations](README.md) · [← Home](../README.md)

**910B native selection probe:** [CANN’s experimental Quest selector](../topics/kernels-compilers.md#上游与跨平台资料) illustrates page metadata, forced recent pages and a wrapper guard. The benchmark times selection, not sparse attention or the installed serving path.

## Vendor model family (separate from Ascend execution stack)

Huawei Cloud's [Pangu official product portfolio](https://www.huaweicloud.com/product/pangu) lists **five foundation-model classes**: **Pangu LLM**, **vision**, **multimodal**, **prediction**, and **weather**. The latter non-text categories are not automatically LLM autoregressive serving research. This is a company product-family taxonomy, not five verified downloadable checkpoints or evidence that CANN/MindIE/vLLM Ascend all share one codebase.

[Huawei Cloud's release table](https://support.huaweicloud.com/bulletin-maas/bulletin-maas-0001.html) lists hosted **openPangu-2.1-Pro** (2026-11-15, Guiyang, 512K), with prefix continuation, prefix caching and function calls. The [openPangu 2.0 Pro release](https://www.huawei.com/cn/news/2026/7/openpangu) supplies separate evidence for downloadable weights and basic inference code; the hosted 2.1 listing does not establish equivalent artifacts.

**Attribution boundary:** Huawei Pangu models, Huawei CANN/MindIE software, community [vLLM-Ascend](https://github.com/vllm-project/vllm-ascend), and independently owned [TileLang](https://github.com/tile-ai/tilelang) are four different provenance units. Model support requires a precise checkpoint, package and device version.

## November 10, 2026 — community vLLM-Ascend release boundary

[**vLLM-Ascend v0.32.0rc1**](https://docs.vllm.ai/projects/ascend/zh-cn/v0.32.0rc/user_guide/release_notes.html) is a **release candidate**, aligned with upstream **vLLM 0.32.0**, with documented inference integrations for **MiniMax-M3.1-Flash, Qwen3.8-Flash-Next, DeepSeek-V4.1-Flash and GLM-5.3-Flash** across explicitly listed A2/A3/950DT variants. Improvements include KV Pool, disaggregated P/D, PCP/DCP, MTP/DSpark and specific attention/kernel paths—not interchangeable model/hardware support. The pinned release image requires **CANN 9.2.1**, **torch 2.10.0 / torch-npu 2.10.0.post7** and Python 3.12. [Official installation matrix](https://docs.vllm.ai/projects/ascend/zh-cn/v0.32.0rc/getting_started/installation.html) · [community release notes](https://github.com/vllm-project/vllm-ascend/releases).

**Version and provenance.** [v0.30.0 (Oct 26)](https://docs.vllm.ai/projects/ascend/en/v0.30.0/user_guide/release_notes.html) is an earlier stable release. The [eight-topic experiments](../topics/README.md#固定实验平台) pin vLLM `v0.32.0` with vLLM-Ascend `v0.32.0rc1`. The [release matrix](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/community/versioning_policy.md#L20-L26) specifies CANN 9.2.1 and PyTorch 2.10.0 / torch_npu 2.10.0.post7. Confirm the actual model, device and enabled path for each run. The plugin is a community project with multiple contributors.

## Selected first-party architecture and execution sources

| Public work | Inference relevance | Primary source |
|---|---|---|
| **[TorchNPU](https://github.com/Ascend/pytorch)** | PyTorch/Ascend backend plugin with operator dispatch, PrivateUse1 integration, memory management and distributed device execution. **GitHub is an official mirror** of the GitCode upstream. | Match torch, torch-npu, driver and CANN release versions before using with a vLLM Ascend plugin. |
| **Ascend C / CANN** | Ascend device programming and operator toolchain; fundamental kernel/runtime substrate. | [Official source](https://www.hiascend.com/en/software/cann) |
| **MindIE** | Huawei Ascend inference service/deployment software; vendor documentation is the authority for availability and compatibility. | [Official source](https://www.hiascend.com/en/software/mindie) |
| **Ascend ModelZoo** | Ascend-supported model examples and engineering references, some including inference paths. | [Official source](https://github.com/Ascend/ModelZoo-PyTorch) |
| **vLLM Ascend** | Community-maintained hardware plugin for the vLLM ecosystem; collaboration, **not** a Huawei-exclusive project. | [Official source](https://github.com/vllm-project/vllm-ascend) |
| **TileLang Ascend backend** (external ecosystem) | TileAI's public kernel compiler added **Ascend 950** support in Sept 2026, exposing GEMM/Attention examples; **not a Huawei-owned repository**, nor a demonstrated Ascend 910B2 deployment. Included as an important NPU programming direction. | [Maintainer's repository](https://github.com/tile-ai/tilelang) · [DeepSeek TileKernels hardware requirements](https://github.com/deepseek-ai/TileKernels) |

## MindIE Motor: does the highest cache hit win?

[MindIE Motor](https://github.com/Ascend/MindIE-Motor/blob/268d39b0f448f6e6673e7570b224636e49493278/README.md) routes requests across engines. Its [configuration](https://github.com/Ascend/MindIE-Motor/blob/268d39b0f448f6e6673e7570b224636e49493278/docs/zh/user_guide/configuration/config_reference.md#L707-L721) defaults to load balancing. With `kv_cache_affinity` on prefill, the coordinator considers tier-weighted prefix hits. [Sub-block prompts](https://github.com/Ascend/MindIE-Motor/blob/268d39b0f448f6e6673e7570b224636e49493278/motor/coordinator/scheduler/policy/kv_cache_affinity.py#L210-L232) can bypass the Conductor lookup and use zero matches. Selecting that enum for decode still resolves to load balancing; this is not the engine's token scheduler.

| Decision | Consequence |
|---|---|
| [Hit-rate gate](https://github.com/Ascend/MindIE-Motor/blob/268d39b0f448f6e6673e7570b224636e49493278/motor/coordinator/scheduler/policy/kv_cache_affinity.py#L750-L778) | A positive threshold tests the **best** weighted hit count divided by prompt length across candidates. Equality falls back to load balancing. Zero disables this gate. |
| [Unified score](https://github.com/Ascend/MindIE-Motor/blob/268d39b0f448f6e6673e7570b224636e49493278/motor/coordinator/scheduler/policy/kv_cache_affinity.py#L885-L893) | Minimize scaled prefill cost plus weighted load. The longest match need not win. |
| [Load-gated proposal](https://github.com/Ascend/MindIE-Motor/blob/268d39b0f448f6e6673e7570b224636e49493278/motor/coordinator/scheduler/policy/kv_cache_affinity.py#L995-L1007) | **After** the global hit test, retain the N lightest endpoints and rank them by longest weighted prefix, breaking ties by load. The worker proposes; check the scheduler's committed destination. |

For example, let the three candidates in increasing load order hit 0%, 25% and 75% of a prompt after weighting. With a 50% gate and N=2, the **75%** endpoint passes the gate for the set but is excluded by load. The worker proposes **25%**. The [threshold](https://github.com/Ascend/MindIE-Motor/blob/268d39b0f448f6e6673e7570b224636e49493278/docs/zh/user_guide/features/inference_scheduling/kvcache_affinity.md) is not a minimum hit guarantee for the chosen worker, much less a physical data-readiness guarantee.

## Native attention and fusion source paths

| Layer | Source and purpose |
|---|---|
| CANN operator library | [ops-transformer](https://gitcode.com/cann/ops-transformer) · [Sparse Flash Attention source](https://gitcode.com/cann/ops-transformer/tree/master/attention/sparse_flash_attention) · [CATLASS templates](https://gitcode.com/cann/catlass/tree/master). Inspect host tiling, device code and matching release tags. |
| Engine integration | [vLLM-Ascend attention](https://github.com/vllm-project/vllm-ascend/tree/main/vllm_ascend/attention) · [custom ops](https://github.com/vllm-project/vllm-ascend/tree/main/csrc) · [additional config](https://docs.vllm.ai/projects/ascend/en/main/user_guide/configuration/additional_config.html). MLAPO is MLA preprocessing fusion; native operators and engine policies are distinct. |
| External NPU projects | [FlashAttention NPU](https://github.com/MinghuasLab/flash-attention-npu) builds on CATLASS; [FLA-NPU](https://github.com/flashserve/flash-linear-attention-npu) is Tianjin University-led and includes GDN/KDA. Neither is a Huawei-owned repository. |
| Engine feature | [Ascend FA3](https://docs.vllm.ai/projects/ascend/en/main/user_guide/feature_guide/flash_attention.html) addresses training/inference consistency; do not assume that it replaces FIA on every workload or that current main supports older CANN/device combinations. |

A concrete cross-repository example: [vLLM-Ascend #22235](https://github.com/vllm-project/vllm-ascend/pull/22235) connects CANN MsaIndexScore's block-Top-K fusion to MiniMax-M3 on A5. For other implementation and paper paths, see [Attention & Kernel Fusion](../topics/attention-fusion-map.md).
