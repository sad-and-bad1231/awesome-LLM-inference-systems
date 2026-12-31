# Moore Threads

**先查编译时锁定的核心。** [MUSA 插件 v0.28.0](https://github.com/MooreThreads/vllm-musa/blob/v0.28.0/third_party/PINS#L6-L12)锁定 vLLM `2cf0a69`，[开发快照](https://github.com/MooreThreads/vllm-musa/blob/37623078395a84bb041b9630de020415bddfcb78/third_party/PINS#L6-L16)则锁定本仓固定版 `5df63a7`。后者把[自定义 AllReduce 和 TP 集合通信封装](https://github.com/MooreThreads/vllm-musa/blob/37623078395a84bb041b9630de020415bddfcb78/vllm_musa/platform.py#L870-L884)声明为两个方法。[CPU 检查](china-engineering.md#只用-cpu-做检查)只断言后一个方法的声明。复验下面的历史延迟结果时，保留当时的核心与 MATE 版本。

[← Organizations](README.md) · [插件与核心版本](china-engineering.md#插件改了什么) · [专题对照](../topics/kernels-compilers/industry.md)

## Public software stack

| Code / source | Systems contribution | Boundary |
|---|---|---|
| [vllm-musa](https://github.com/MooreThreads/vllm-musa/blob/2584a1b4b32d0ad96e7ae4c307995d525b913365/README.md#L46-L65) | The v0.32.0-dev port [pins Core v0.32.0](https://github.com/MooreThreads/vllm-musa/blob/2584a1b4b32d0ad96e7ae4c307995d525b913365/third_party/PINS#L8-L16) with MUSA patches, MATE and torch_musa. | [Qwen4-35B-A3B-FP8 and GLM-5.3-Flash images](https://github.com/MooreThreads/vllm-musa/blob/2584a1b4b32d0ad96e7ae4c307995d525b913365/README.md#L21-L27) are listed separately. Sharing a Core commit with the 910B2 experiments does not imply shared kernels. |
| [musa-aiter](https://github.com/MooreThreads/musa-aiter) | GPU kernel/tooling interoperability targeted at MUSA hardware and AI inference primitives. | Public repository is evidence of active backend engineering, **not** a validated performance-equivalent ROCm AITER or CUDA deployment. |
| [MATE](https://github.com/MooreThreads/mate) | MUSA AI Tensor Engine implementation in the vendor's public organization. | Read executable sources and support matrix before attributing novel algorithmic mechanisms or end-to-end gains. |
| [Official GitHub organization](https://github.com/MooreThreads) | Central version and ownership index for MUSA compilers, backend libraries and model-runtime integrations. | Source identity does not certify production deployment or reproducibility on unrelated accelerator families. |

The [2025 annual report, p. 4](https://static.cninfo.com.cn/finalpage/2026-04-27/1225197717.PDF#page=4) describes work on KV management and batching. The [2026 interim report, p. 19](https://static.cninfo.com.cn/finalpage/2026-08-10/1225465335.PDF#page=19) describes heterogeneous P/D deployment. The following source paths establish narrower constraints on specific workloads.

## What reaches the MUSA backend?

- **Qwen prefill.** [#444](https://github.com/MooreThreads/vllm-musa/pull/444) forwards four-token block IDs to MATE 0.2.9 or newer. The [indexer](https://github.com/MooreThreads/vllm-musa/blob/2584a1b4b32d0ad96e7ae4c307995d525b913365/vllm_musa/patches/series/02-models/vllm/models/qwen4_exp/nvidia/indexer_qsa.py.patch#L40-L65) clears the hint on `skip_topk` reuse. The [adapter](https://github.com/MooreThreads/vllm-musa/blob/2584a1b4b32d0ad96e7ae4c307995d525b913365/vllm_musa/v1/attention/ops/qsa_mate.py#L59-L84) falls back to token lists unless the width is `4 × block count + 3`. The same-host serving comparison used **Qwen3.8-Flash-Next-FP8**, TP8 and a 16K prefill budget. The Qwen4-Exp module name alone would misidentify that test.
- **GLM speculation.** On [two eight-S5000 hosts](https://github.com/MooreThreads/vllm-musa/blob/2584a1b4b32d0ad96e7ae4c307995d525b913365/docs/cookbook/glm/glm-5.3-fp8.md#L5-L17), the [GLM-5.3 DFlash2 example](https://github.com/MooreThreads/vllm-musa/blob/2584a1b4b32d0ad96e7ae4c307995d525b913365/docs/cookbook/glm/glm-5.3-fp8.md#L72-L97) requests seven draft tokens. Setting draft KV to `auto` keeps BF16 FlashAttention separate from the target's FP8 MLA cache. The default MTP run requests five.
- **MAGI-2 video.** The [Dec 29 recipe](https://github.com/MooreThreads/vllm-musa/blob/2584a1b4b32d0ad96e7ae4c307995d525b913365/docs/cookbook/magi-2/magi-2.md#L10-L28) uses TP1 and Ulysses degree eight on eight S5000s. Its source-install check used a four-second BF16 request. W4A16 validation belongs to the prebuilt image and a ten-second workload. Hold request duration and packaging fixed for any precision comparison.

<a name="research-reading-angle"></a>

## Why can a shallower pipeline win at decode?

In the [Nemotron-3.5 MTP6 test shape](https://github.com/MooreThreads/vllm-musa/blob/d769afe229b6d4737d960618a910f1352fc14b1d/tests/test_moe_default_config.py#L1-L37), seven token rows route to six experts each. Those 42 assignments spread over 13–41 experts, often leaving just one 16-row tile per expert. Four K-loop stages reserve shared memory that could otherwise admit more resident blocks. The [fused MoE default](https://github.com/MooreThreads/vllm-musa/blob/d769afe229b6d4737d960618a910f1352fc14b1d/vllm_musa/patches/series/01-components/vllm/model_executor/layers/fused_moe/fused_moe.py.patch#L192-L211) tests **M before fan-out**, not 42: at M ≤ 32 it picks one stage on MUSA and four on CUDA in this branch. This is a default, not an override of every tuned kernel.

The [v0.28.0 release measurement](https://github.com/MooreThreads/vllm-musa/releases/tag/v0.28.0) reports **11.635 → 9.563 ms/token** on S5000, one request at a time, 4,096 input / 128 output tokens. The nine measured outputs had identical hashes; TTFT moved **1,648 → 1,678 ms**. Increasing the N tile to 128 alone instead regressed by 8.46% in the patch notes. This isolates a staging trade-off, not a fleet throughput gain.

**Status:** first-party software artifacts; no local performance replication.
