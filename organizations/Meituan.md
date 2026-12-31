# Meituan / LongCat

[← Organizations](README.md) · [← Frontiers](../frontiers/README.md) · [部署条件](china-engineering.md#相似指标计时范围不同) · [专题对照](../topics/distributed-serving/industry.md)

## 从全局页号算出本地页号

在 LongCat-2.0 的 [NPU 分支](https://github.com/meituan-longcat/SGLang-FluentLLM/blob/55d719f3223f697cbeb4a5f31b7071e1892980d0/python/sglang/srt/mem_cache/memory_pool.py#L1413-L1437)中，令 KVP 为 8、最大批量为 4，普通页从 `1 + 4 = 5` 开始。全局页 5 和 13 的偏移分别为 0 和 8，都落在 rank 0，右移三位后再加回 5，本地页号分别为 5 和 6。页 6 则在 rank 1。定位丢页时，同时打印分组、保留区和两种页号。对照[跨层与跨专家复用](#which-state-moves-on-ascend)时要换回各自的模型版本。

Meituan's [2025 annual report, PDF p. 172](https://www.hkexnews.hk/listedco/listconews/sehk/2026/0424/2026042400179.pdf#page=172) identifies LongCat as a foundation for internal AI applications. The public branches below document particular launch configurations. The filing does not identify which branch serves those applications. SGLang remains community-owned.

## First-party engineering evidence

| Artifact / publication | Reusable inference mechanism | What the evidence does **not** establish |
|---|---|---|
| [SGLang-FluentLLM](https://github.com/meituan-longcat/SGLang-FluentLLM) (open code) | Meituan's SGLang-derived engine customizations: fused target/verify/draft CUDA graph, overlap-aware speculative decoding (Eagle/MTP/PLD), layer-wise KV transfer and Decode Radix Tree Cache to reduce P/D traffic. | Fork-specific implementation, **not** automatically merged upstream; GPU CUDA graph path cannot be assumed to run on Ascend. |
| [LongCat-2.0 inference code and deployment](https://tech.meituan.com/2026/07/12/LongCat-2.0-Open-source.html) (2026-07-12) | LSA sparse attention with index reuse, MLA indexer/prolog overlap, KVP-partitioned cache, Super Kernel, weight prefetch, P/D disaggregation and asynchronous EP load balancing on domestic accelerators. | Engineering report + released model/inference artifacts. Vendor performance claims are not independent replication or proof of one universal hardware configuration. |
| [LongCat-2.5](https://tech.meituan.com/2026/11/02/Meituan-LongCat-2.5.html) (2026-11-02) | Reports W4A4 MoE inference with INT4 matrix multiplication, pre-dispatch quantization, compute/communication overlap, and training–prefill–decode numerical consistency for long-context rollout. | The **86% single-card SFT improvement** described in the report is *training* throughput, not online serving speedup; W4A4 equivalence requires per-task quality checks. |
| [LongCat-2.0 model release](https://tech.meituan.com/2026/06/30/LongCat2.0.html) | 1.6T-total sparse MoE with dynamically varying active parameters; 1M-context and long-agent requests create challenging variable-workload serving demand. | Model capability and published scale figures must not be conflated with achieved SLO-correct Goodput. |

<a name="what-to-learn"></a>

## Which state moves on Ascend?

**Across ranks, LongCat-2.0.** Follow the [model deployment split](https://github.com/meituan-longcat/LongCat-2.0/blob/1ac91dad53bc2b1ef7df95abafa6db904fc8bfa1/README.md#L193-L203) to the separate [NPU branch](https://github.com/meituan-longcat/SGLang-FluentLLM/blob/55d719f3223f697cbeb4a5f31b7071e1892980d0/npu_test/ReadMe.md#L1-L26). Its Atlas A2 example uses 64 prefill and 128 decode devices. The [launcher](https://github.com/meituan-longcat/SGLang-FluentLLM/blob/55d719f3223f697cbeb4a5f31b7071e1892980d0/npu_test/flash26b/run_pro_dsa_pp.sh#L110-L115) pairs PP8 prefill with KVP8 / EP128 decode and **disables decode radix caching**. Do not import the GPU fork's cache claims into this run.

[KV page ownership](https://github.com/meituan-longcat/SGLang-FluentLLM/blob/55d719f3223f697cbeb4a5f31b7071e1892980d0/python/sglang/srt/mem_cache/memory_pool.py#L1413-L1437) stripes ordinary pages after reserved blocks. The [distributed indexer](https://github.com/meituan-longcat/SGLang-FluentLLM/blob/55d719f3223f697cbeb4a5f31b7071e1892980d0/python/sglang/srt/layers/attention/dsa/nsa_indexer.py#L850-L914) gathers candidate scores and indices, chooses global winners, masks other ranks' winners locally, then adds initial and recent positions. The all-gathers here move **selection metadata**, not the complete KV payload.

**Which 2.5 tensors use four bits?** The released [LongCat-2.5-W4A4 configuration](https://huggingface.co/meituan-longcat/LongCat-2.5-W4A4/blob/bafc909a5f7308d0663c23f4b05fd32dc2200de8/config.json#L16-L44) pairs dynamic per-token inputs with static per-channel expert weights. The [NPU branch linked by Meituan](https://huggingface.co/meituan-longcat/LongCat-2.5-W4A4/blob/bafc909a5f7308d0663c23f4b05fd32dc2200de8/README.md#L147-L159) gives a [194-device Atlas A2 example](https://github.com/meituan-longcat/SGLang-FluentLLM/blob/790693d2abe6af6925722fef06fefb6d7488a294/npu_test/ReadMe.md#L3-L14) with two devices for the encoder, 64 Prefill devices and 128 Decode devices. Its [launcher](https://github.com/meituan-longcat/SGLang-FluentLLM/blob/790693d2abe6af6925722fef06fefb6d7488a294/npu_test/flash26b/run_pro_w4a4kv8_mm_epd.sh#L99-L116) enables INT4 MoE communication on both sides, **INT8 DSA KV with 672-byte packed rows** and **BF16 index keys**. Prefill enables write-through HiCache while Decode disables radix caching. This [CANN 9.0.0 / PyTorch 2.9.0 example](https://github.com/meituan-longcat/SGLang-FluentLLM/blob/790693d2abe6af6925722fef06fefb6d7488a294/npu_test/ReadMe.md#L34-L47) does not establish the setup for the stress test below.

**Across layers, LongCat-2.5.** In the [rollout and W4A4 report, §§5–6](https://tech.meituan.com/2026/11/02/Meituan-LongCat-2.5.html), an even layer's selection also identifies the next odd layer's working set. The odd layer's full KV stays on the host, so copies can start while the even layer finishes. This depends on index reuse; independent per-layer selection would remove the lookahead. The reported near-doubling concerns **decode KV capacity** at unchanged TPOT, not twice the throughput.

**Across experts.** The same report describes one shared transform before token duplication so the expert network and the INT4 matmuls consume the same packed representation. Its online stress test against W8A8 reports +43.3% prefill and +42.77% decode throughput, with TTFT and TPOT down 15.91% and 19.72%. These compare the whole W4A4 pipeline, not just the dispatch bytes or kernel.

## Is two-step generation the same work in both speech models?

[LongCat-AudioDiT2](https://github.com/meituan-longcat/LongCat-AudioDiT2/blob/9c8410e75de218d8b76eb2433c570822309f5955/README.md#L57-L74) reports 11.46 RTFx for the 2.5B block-AR model and 33.62 for 3.5B NAR on Seed-ZH, one H800 with adapters attached. Both use two-step DMDR. The [synthesis code](https://github.com/meituan-longcat/LongCat-AudioDiT2/blob/9c8410e75de218d8b76eb2433c570822309f5955/src/longcat_audiodit/synthesis.py#L129-L166) budgets blocks and early-stop retries for AR but fixes the target duration for NAR. RTFx measures audio generated per unit time, not first audible output. Model size and quality also differ, so this is not a controlled AR-vs-NAR ablation.

**Evidence status:** official open code + first-party engineering reports; no independent reproduction in this catalogue. Model papers belong once in canonical topic categories after G0–G5 review, not duplicated here.
