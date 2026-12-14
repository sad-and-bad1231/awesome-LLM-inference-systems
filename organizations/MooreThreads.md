# Moore Threads

MUSA accelerator software and hardware-backend engineering for LLM inference. It belongs to the industrial inference map as a **device/porting and kernel-stack vendor**, not a foundation-model owner.

[← Organizations](README.md)

## Public software stack

| Code / source | Systems contribution | Boundary |
|---|---|---|
| [vllm-musa](https://github.com/MooreThreads/vllm-musa/blob/d769afe229b6d4737d960618a910f1352fc14b1d/README.md#L20-L55) | The v0.32.0-dev port tracks a [pinned core](https://github.com/MooreThreads/vllm-musa/blob/d769afe229b6d4737d960618a910f1352fc14b1d/third_party/PINS) (`5df63a7`) with MUSA patches, MATE and torch_musa. | Model-specific images (e.g. Qwen3.8-Flash-Next and GLM-5.3-Flash) are maintained separately. A tag is not a support guarantee on the standard release image. |
| [musa-aiter](https://github.com/MooreThreads/musa-aiter) | GPU kernel/tooling interoperability targeted at MUSA hardware and AI inference primitives. | Public repository is evidence of active backend engineering, **not** a validated performance-equivalent ROCm AITER or CUDA deployment. |
| [MATE](https://github.com/MooreThreads/mate) | MUSA AI Tensor Engine implementation in the vendor's public organization. | Read executable sources and support matrix before attributing novel algorithmic mechanisms or end-to-end gains. |
| [Official GitHub organization](https://github.com/MooreThreads) | Central version and ownership index for MUSA compilers, backend libraries and model-runtime integrations. | Source identity does not certify production deployment or reproducibility on unrelated accelerator families. |

<a name="research-reading-angle"></a>

## Why can a shallower pipeline win at decode?

In the [Nemotron-3.5 MTP6 test shape](https://github.com/MooreThreads/vllm-musa/blob/d769afe229b6d4737d960618a910f1352fc14b1d/tests/test_moe_default_config.py#L1-L37), seven token rows route to six experts each. Those 42 assignments spread over 13–41 experts, often leaving just one 16-row tile per expert. Four K-loop stages reserve shared memory that could otherwise admit more resident blocks. The [fused MoE default](https://github.com/MooreThreads/vllm-musa/blob/d769afe229b6d4737d960618a910f1352fc14b1d/vllm_musa/patches/series/01-components/vllm/model_executor/layers/fused_moe/fused_moe.py.patch#L192-L211) tests **M before fan-out**, not 42: at M ≤ 32 it picks one stage on MUSA and four on CUDA in this branch. This is a default, not an override of every tuned kernel.

The [v0.28.0 release measurement](https://github.com/MooreThreads/vllm-musa/releases/tag/v0.28.0) reports **11.635 → 9.563 ms/token** on S5000, one request at a time, 4,096 input / 128 output tokens. The nine measured outputs had identical hashes; TTFT moved **1,648 → 1,678 ms**. Increasing the N tile to 128 alone instead regressed by 8.46% in the patch notes. This isolates a staging trade-off, not a fleet throughput gain.

**Status:** first-party software artifacts; no local performance replication.
