# Modal

A first-party **inference implementation and deployment systems** signal. Unlike a pure model API catalog, Modal publishes detailed engineering work on existing engines and kernels.

[← Organizations](README.md)

## Public technical sources

| Work | Inference mechanism | Evidence boundary |
|---|---|---|
| [FA4 paged attention](https://modal.com/blog/flash-attention-4-faster) · merged [FA4 #1999](https://github.com/Dao-AILab/flash-attention/pull/1999) and [#2104](https://github.com/Dao-AILab/flash-attention/pull/2104) | First support non-tile-sized pages, then distribute page-address calculation across load threads and exchange addresses by warp shuffle. Smaller pages can now serve short shared prefixes without rebuilding the algorithm around large pages. | In #2104’s SM100 BF16 forward benchmark (batch 32, query 1, KV 65,536, one split), page size 1 went from 1,851 to 771 µs; page size 128 went from 816 to 819 µs. This is a shape-specific attention result, not a 2.4× server gain. |
| [Decagon voice-agent case study](https://modal.com/blog/achieve-sota-specdec) | Modal fine-tuned a DFlash drafter on synthetic examples matching the output grammar and checked out-of-distribution acceptance. The target remains autoregressive; the draft proposes multiple tokens in parallel. | One inference subsystem: about 100 ms off a roughly 290 ms p50 baseline that **already used speculation**. This is neither a no-speculation comparison nor whole-call mouth-to-ear latency. |
| [Rubin die-local MoE](https://modal.com/blog/reprogramming-rubin) (2026-12-08) | Split each routed expert’s weights across the two dies and dispatch each compute block near its weights; the proposed [SGLang verify path](https://github.com/sgl-project/sglang/pull/52972) requires the [one-rank DeepGEMM kernel](https://github.com/sgl-project/DeepGEMM/pull/166). | Both PRs were **open and opt-in** on Dec 11. On Kimi K3.1 Pro, TP8 across eight VR200s, the 80–160-token verify step ran 4–5% faster with 2–4% less energy; those are per-step measurements, not end-to-end request gains. |

## Reading angle

Important at the **kernel → engine → deployment** boundary: small isolated kernel gains may not survive engine composition, while speculation and request shape often dominate observed interactive latency. Require correctness against reference outputs, matched workloads and P95 TTFT/TPOT versus serving throughput.

**Status:** kernel PRs and operator case studies above; [managed endpoint features](https://modal.com/products/inference) alone do not identify the deployed kernel.
