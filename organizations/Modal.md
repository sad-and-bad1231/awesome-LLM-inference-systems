# Modal

A first-party **inference implementation and deployment systems** signal. Unlike a pure model API catalog, Modal publishes detailed engineering work on existing engines and kernels.

[← Organizations](README.md)

## Public technical sources

| Work | Inference mechanism | Evidence boundary |
|---|---|---|
| [FA4 paged attention](https://modal.com/blog/flash-attention-4-faster) · merged [FA4 #1999](https://github.com/Dao-AILab/flash-attention/pull/1999) and [#2104](https://github.com/Dao-AILab/flash-attention/pull/2104) | First support non-tile-sized pages, then distribute page-address calculation across load threads and exchange addresses by warp shuffle. Smaller pages can now serve short shared prefixes without rebuilding the algorithm around large pages. | In #2104’s SM100 BF16 forward benchmark (batch 32, query 1, KV 65,536, one split), page size 1 went from 1,851 to 771 µs; page size 128 went from 816 to 819 µs. This is a shape-specific attention result, not a 2.4× server gain. |
| [Decagon voice-agent case study](https://modal.com/blog/achieve-sota-specdec) | Modal fine-tuned a DFlash drafter on synthetic examples matching the output grammar and checked out-of-distribution acceptance. The target remains autoregressive; the draft proposes multiple tokens in parallel. | One inference subsystem: about 100 ms off a roughly 290 ms p50 baseline that **already used speculation**. This is neither a no-speculation comparison nor whole-call mouth-to-ear latency. |
| [Rubin die-local MoE](https://modal.com/blog/reprogramming-rubin) (2026-12-08) | Split each routed expert’s weights across the two dies and dispatch each compute block near its weights; the proposed [SGLang verify path](https://github.com/sgl-project/sglang/pull/52972) requires the [one-rank DeepGEMM kernel](https://github.com/sgl-project/DeepGEMM/pull/166). | Both PRs were **open and opt-in** on Dec 14. On Kimi K3.1 Pro, TP8 across eight VR200s, the 80–160-token verify step ran 4–5% faster with 2–4% less energy; those are per-step measurements, not end-to-end request gains. |

**Separate the kernel from placement.** In [DeepGEMM #166’s VR200 comparison](https://github.com/sgl-project/DeepGEMM/pull/166), the one-rank path with ordinary pages beat tuned trtllm-gen only at 235 rows among the measured shapes. With pages local to the consuming die, the measured gain ranged from 1.7% at 5 rows to 23.6% at 235. EP8 still distributes experts; “one rank” describes computation on the experts already owned by one rank, not elimination of token dispatch. Without that API the proposed SGLang integration keeps the stock path.

<a name="reading-angle"></a>

## When is recomputing a prefix cheaper than waiting?

In [Modal’s Kimi K2.6 production study](https://modal.com/blog/trillion-tokens-trillion-parameters), mapping a session to one replica assumed serial turns. Concurrent branches sharing an ID overloaded a single worker even when aggregate arrival rate was unchanged. The router places new sessions using running requests and KV utilization, keeps affinity, then spills a session above its load threshold. Scale-up favors placing new sessions on cold replicas rather than moving all warm ones.

To isolate the benefit, hold arrivals and prefixes fixed and vary parallel branches per session. Report queue time and tail TTFT alongside repeated prefill tokens. Duplicating some KV can win if the avoided queue is longer than the extra prefill.

**Status:** kernel PRs and operator case studies above; [managed endpoint features](https://modal.com/products/inference) alone do not identify the deployed kernel.
