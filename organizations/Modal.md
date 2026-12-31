# Modal

从 [Rubin MoE 提案的设备和布局检查](https://github.com/sgl-project/sglang/blob/e09e4a39ddf7195a1cc718453bd69c9fd52cf756/python/sglang/srt/layers/moe/k3_die_local_moe.py#L78-L118)倒推能否复现。即使开启开关，SM 版本、专家形状或任一权重的放置条件不满足，都会得到不适用的原因。先记录实际进入的内核，再比较能耗。下表区分已合入的 FA4 修改和实验分支。

[← Organizations](README.md) · [稀疏执行](../topics/moe-sparse-execution/industry.md)

## Public technical sources

| Work | Inference mechanism | Evidence boundary |
|---|---|---|
| [FA4 paged attention](https://modal.com/blog/flash-attention-4-faster) · merged [FA4 #1999](https://github.com/Dao-AILab/flash-attention/pull/1999) and [#2104](https://github.com/Dao-AILab/flash-attention/pull/2104) | First support non-tile-sized pages, then distribute page-address calculation across load threads and exchange addresses by warp shuffle. Smaller pages can now serve short shared prefixes without rebuilding the algorithm around large pages. | In #2104’s SM100 BF16 forward benchmark (batch 32, query 1, KV 65,536, one split), page size 1 went from 1,851 to 771 µs; page size 128 went from 816 to 819 µs. This is a shape-specific attention result, not a 2.4× server gain. |
| [Decagon voice-agent case study](https://modal.com/blog/achieve-sota-specdec) | Modal fine-tuned a DFlash drafter on synthetic examples matching the output grammar and checked out-of-distribution acceptance. The target remains autoregressive; the draft proposes multiple tokens in parallel. | One inference subsystem: about 100 ms off a roughly 290 ms p50 baseline that **already used speculation**. This is neither a no-speculation comparison nor whole-call mouth-to-ear latency. |
| [Rubin die-local MoE](https://modal.com/blog/reprogramming-rubin) (2026-12-08) | Split each routed expert’s weights across the two dies and dispatch each compute block near its weights. The proposed [SGLang verify path](https://github.com/sgl-project/sglang/pull/52972) requires the [one-rank DeepGEMM kernel](https://github.com/sgl-project/DeepGEMM/pull/166). | On Jan 1 (Beijing time) both were **open**, targeting SGLang `main` and DeepGEMM `dev` respectively. On Kimi K3.1 Pro, TP8 across eight VR200s, the 80–160-token verify step ran 4–5% faster with 2–4% less energy per step. End-to-end request gains remain unmeasured in that comparison. |

**Separate the kernel from placement.** In [DeepGEMM #166’s VR200 comparison](https://github.com/sgl-project/DeepGEMM/pull/166), the one-rank path with ordinary pages beat tuned trtllm-gen only at 235 rows among the measured shapes. With pages local to the consuming die, the measured gain ranged from 1.7% at 5 rows to 23.6% at 235. EP8 still distributes experts. “One rank” describes computation on locally owned experts. Token dispatch still runs. The [proposed dispatcher](https://github.com/sgl-project/sglang/blob/e09e4a39ddf7195a1cc718453bd69c9fd52cf756/python/sglang/srt/layers/moe/k3_die_local_moe.py#L23-L75) requires `SGLANG_K3_ROUTED_MOE_DEEPGEMM`, a target verification forward and a row count in the selected table. [Layer checks](https://github.com/sgl-project/sglang/blob/e09e4a39ddf7195a1cc718453bd69c9fd52cf756/python/sglang/srt/layers/moe/k3_die_local_moe.py#L78-L118) retain the default path for a missing kernel API, unsupported shape or GPU. A single request can therefore run both paths as its verification batch changes. Count eligible and executed rows before applying a per-call gain to a trace.

<a name="reading-angle"></a>

## When is recomputing a prefix cheaper than waiting?

In [Modal’s Kimi K2.6 production study](https://modal.com/blog/trillion-tokens-trillion-parameters), mapping a session to one replica assumed serial turns. Concurrent branches sharing an ID overloaded a single worker even when aggregate arrival rate was unchanged. The router places new sessions using running requests and KV utilization, keeps affinity, then spills a session above its load threshold. Scale-up favors placing new sessions on cold replicas rather than moving all warm ones.

To isolate the benefit, hold arrivals and prefixes fixed and vary parallel branches per session. Report queue time and tail TTFT alongside repeated prefill tokens. Duplicating some KV can win if the avoided queue is longer than the extra prefill.

**Status:** kernel PRs and operator case studies above; [managed endpoint features](https://modal.com/products/inference) alone do not identify the deployed kernel.
