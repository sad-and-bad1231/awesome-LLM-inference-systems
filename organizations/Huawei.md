# Huawei

[← Organizations](README.md) · [← Home](../README.md) · [状态交接](china-engineering.md#路由与状态交接) · [专题对照](../topics/runtime-scheduling/industry.md)

## 先查实例选择再查设备执行

**调度到了哪里？** 在 [MindIE Motor 的角色定义](https://github.com/Ascend/MindIE-Motor/blob/0c3b64871da8d589627ed5e728072c7642db1ae5/motor/coordinator/scheduler/runtime/builtin_endpoint_policy.py#L48-L51)中，只有 `ROLE_P` 和 `ROLE_U` 进入亲和候选。即使配置了缓存亲和，[Decode 的回归测试](https://github.com/Ascend/MindIE-Motor/blob/0c3b64871da8d589627ed5e728072c7642db1ae5/tests/coordinator/scheduler/test_kv_cache_affinity.py#L2092-L2112)也要求不调用亲和排序。[亲和策略](https://github.com/ascend/MindIE-Motor/blob/0c3b64871da8d589627ed5e728072c7642db1ae5/motor/coordinator/scheduler/runtime/builtin_endpoint_policy.py#L198-L235)无结果时会区分服务不可用和命中率不足，再转负载均衡。若仍选不出实例，[代码](https://github.com/Ascend/MindIE-Motor/blob/0c3b64871da8d589627ed5e728072c7642db1ae5/motor/coordinator/scheduler/runtime/builtin_endpoint_policy.py#L147-L163)记录 `load_balance_to_round_robin` 并转轮询。[模拟用例](https://github.com/Ascend/MindIE-Motor/blob/0c3b64871da8d589627ed5e728072c7642db1ae5/tests/coordinator/scheduler/test_kv_cache_affinity.py#L2114-L2135)还核对了返回的策略名。记录最终策略与端点，才能解释[高命中副本落选](#mindie-motor-does-the-highest-cache-hit-win)。

**实例跑了什么？** 沿[社区插件的选择函数](#which-part-of-the-community-plugin-runs)找到 attention 类，再到 [op-plugin 与 CANN 的版本分派](china-engineering.md#从固定平台读到生产系统)核对设备和算子包。Motor 的请求路由、引擎的逐步调度和设备选核各有自己的配置。

**910B native selection probe:** [CANN’s experimental Quest selector](../topics/kernels-compilers.md#上游与跨平台资料) illustrates page metadata, forced recent pages and a wrapper guard. The benchmark times selection, not sparse attention or the installed serving path.

## Vendor model family (separate from Ascend execution stack)

Huawei Cloud's [Pangu official product portfolio](https://www.huaweicloud.com/product/pangu) lists **five foundation-model classes**: **Pangu LLM**, **vision**, **multimodal**, **prediction**, and **weather**. The latter non-text categories are not automatically LLM autoregressive serving research. This is a company product-family taxonomy, not five verified downloadable checkpoints or evidence that CANN/MindIE/vLLM Ascend all share one codebase.

[Huawei Cloud's release table](https://support.huaweicloud.com/bulletin-maas/bulletin-maas-0001.html) lists hosted **openPangu-2.1-Pro** (2026-11-15, Guiyang, 512K), with prefix continuation, prefix caching and function calls. The [openPangu 2.0 Pro release](https://www.huawei.com/cn/news/2026/7/openpangu) supplies separate evidence for downloadable weights and basic inference code; the hosted 2.1 listing does not establish equivalent artifacts.

**Attribution boundary:** Huawei Pangu models, Huawei CANN/MindIE software, community [vLLM-Ascend](https://github.com/vllm-project/vllm-ascend), and independently owned [TileLang](https://github.com/tile-ai/tilelang) are four different provenance units. Model support requires a precise checkpoint, package and device version.

## November 10, 2026 — community vLLM-Ascend release boundary

The [fixed platform](../topics/README.md#固定实验平台) pairs vLLM v0.32.0 with Ascend v0.32.0rc1 on **910B2 (A2)**. Its [release notes](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/release_notes.md#L3-L12) list specific MiniMax-M3.1-Flash, Qwen3.8-Flash-Next, DeepSeek-V4.1-Flash and GLM-5.3-Flash integrations. Check each model's device and precision. The [matrix](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/community/versioning_policy.md#L20-L26) specifies CANN 9.2.1, PyTorch 2.10.0 and torch_npu 2.10.0.post7.

### Which part of the community plugin runs?

1. **Resolve the platform.** [Core](https://github.com/vllm-project/vllm/blob/5df63a7203cdb9328d824a27b682e77c7b9928be/vllm/platforms/__init__.py#L266-L280) rejects multiple active out-of-tree platforms. Ascend's [platform entry](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/setup.py#L506-L513) returns [`NPUPlatform`](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/__init__.py#L74-L78). General plugins register connectors, model loaders, profiling and models separately.
2. **Read the resolved configuration.** For an automatic worker, [the hardware profile](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/platform.py#L1481-L1502) supplies the default unless Xlite is enabled and supported. Dynamic load balancing also checks the recompute setting before replacing the scheduler. A registered KV connector can remain unused.
3. **Check the selected attention class.** [The fixed selector](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/vllm_ascend/platform.py#L306-L329) considers MLA, sparsity, compression and context parallelism. With prefill context parallelism (PCP), the selector skips `fa3_v1` and `fa_v1`. In the fallback table, compressed MLA selects `dsa_v1` while sparse uncompressed MLA selects `sfa_v1`. Confirm the actual backend and operator in a trace before attributing a gain to fusion.

**版本核对（2026-12-31 UTC）**　[稳定版 v0.30.0.post2](https://github.com/vllm-project/vllm-ascend/releases/tag/v0.30.0.post2)、本仓固定版和 [v0.35.0rc2 候选版](https://github.com/vllm-project/vllm-ascend/releases/tag/v0.35.0rc2)是三组环境。[配套表](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/docs/source/community/versioning_policy.md#L24-L30)和[更新说明](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/docs/source/user_guide/release_notes.md#L3-L19)显示，rc2 与 [v0.35.0rc1](https://github.com/vllm-project/vllm-ascend/releases/tag/v0.35.0rc1) 均配 vLLM 0.35.0，模型支持范围未变。

- CANN 基础镜像由 [rc1 的 `9.3.0_20261203200000`](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc1/docs/source/community/versioning_policy.md#L24-L28) 升至 `9.3.0_20261222201300`。ops-transformer 单独按 `20261217` 和 A2/A3/A5 选包。
- [Hy4-Flash 的 rc1 示例](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc1/docs/source/tutorials/models/HY4-Flash.md#L9-L13)与 [rc2 示例](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/docs/source/tutorials/models/HY4-Flash.md#L5-L13)均只验证 950DT。对 DeepSeek V4.1 Flash 的 A2 分离部署，[rc1](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc1/docs/source/tutorials/models/DeepSeek-V4.1-Flash.md#L60-L90) 给预填充配置 DP2/TP1/PCP4，[rc2](https://github.com/vllm-project/vllm-ascend/blob/v0.35.0rc2/docs/source/tutorials/models/DeepSeek-V4.1-Flash.md#L55-L67) 改成 DP4/TP1/PCP2。

[Core v0.36.0](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/platforms/__init__.py#L240-L278) and [Core main](https://github.com/vllm-project/vllm/blob/37b2451dfbb028753125338cc8659343f488a291/vllm/platforms/__init__.py#L269-L282) still resolve external platforms. [Ascend main](https://github.com/vllm-project/vllm-ascend/blob/3f890258a62f558a234ab4d8b8c9bd4c1223eb41/vllm_ascend/platform.py#L1221-L1249) also checks the worker profile and scheduler flags. Shared interfaces alone do not certify a new Core/plugin pair.

## Selected first-party architecture and execution sources

| Public work | Inference relevance | Primary source |
|---|---|---|
| **[TorchNPU](https://github.com/Ascend/pytorch)** | PyTorch/Ascend backend plugin with operator dispatch, PrivateUse1 integration, memory management and distributed device execution. **GitHub is an official mirror** of the GitCode upstream. | Match torch, torch-npu, driver and CANN release versions before using with a vLLM Ascend plugin. |
| **Ascend C / CANN** | Ascend device programming and operator toolchain; fundamental kernel/runtime substrate. | [Official source](https://www.hiascend.com/en/software/cann) |
| **MindIE** | Huawei Ascend inference service/deployment software; vendor documentation is the authority for availability and compatibility. | [Official source](https://www.hiascend.com/en/software/mindie) |
| **Ascend ModelZoo** | Model examples, including MindIE. Check device and software requirements per example. | [Ascend’s migration notice](https://gitee.com/ascend/ModelZoo-PyTorch) directs readers to GitCode. The former GitHub mirror returned 404. |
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

### What can CANNBot establish?

Huawei's [2025 annual report, PDF p. 50](https://www-file.huawei.com/dam/asset/view/dec782afd1544f558c32fc76e3141334.pdf#page=50) lists Triton, TileLang and PyPTO as ways to program Ascend. The CANN community publishes [workflow plugins](https://raw.gitcode.com/cann/cannbot/raw/d970a618b8b076e2871cc6bc4d3d8ac15ab8507b/README.md) and [reusable skills](https://raw.gitcode.com/cann/cannbot-skills/raw/20a6a46516044c4cbb4961cd48613eb9f98903e7/docs/feature-list.md) for tasks including KV replacement, precision debugging and `torch_npu` profiling. [CANNBot-DSL 0.8.5](https://raw.gitcode.com/cann/cannbot-dsl/raw/7b0d640508c220c0286ecef732ce694741125784/docs/zh/release-notes/0.8.5.md) adds inter-core `BlockSync`, requires an explicit launch block count and lists CANN SDK 9.2.0 and 9.3.0 as baselines. Those are development tools. The [CANNBot-CAKE evaluation](https://arxiv.org/html/2610.31034v1) measures candidate operators on **950PR**. To claim serving improvement, identify a deployed replacement, verify outputs on held-out shapes and measure requests with that operator active. The benchmark alone cannot establish automatic updates to a live engine or gains on 910B2.
