# Technical Topics

[← Home](../README.md) · [Frontiers](../frontiers/README.md) · [Organizations](../organizations/README.md) · [Communities](../communities/README.md)

Eight technical topics connect principles, upstream implementations, engineering developments, industry practice and research literature. Each publication has one primary home; cross-links are encouraged.

The research inventory contains **977 source-curated papers across 44 engineering directions**, plus 30 historical foundations and 4 topic-specific surveys relocated from the homepage. Counts of older review batches are historical.

| Mechanism | Canonical entries | Sub-groups | Start with this question |
|---|---:|---:|---|
| [Kernels & Compilers](kernels-compilers.md) | 137 | 6 | Which kernel actually ran, and what dominates its cost? [Follow the dispatch](kernels-compilers.md#trace-the-dispatch-before-optimizing-a-kernel). |
| [KV Cache & Context Memory](kv-cache-memory.md) | 180 | 6 | When is a prefix hit usable by attention? [Follow one request](kv-cache-memory.md#start-here-follow-one-request). |
| [Decoding Acceleration](decoding-acceleration.md) | 104 | 5 | Which part of draft → verify → commit limits tokens/s? [Find the failing part of the round](decoding-acceleration.md#find-the-paper-by-the-failing-part-of-the-round). |
| [Quantization & Compression](quantization-compression.md) | 53 | 6 | Does a smaller format reduce bytes, or also change arithmetic? [Diagnose the execution path](quantization-compression.md#quantization-diagnosis). |
| [MoE & Sparse Execution](moe-sparse-execution.md) | 91 | 4 | Is the bottleneck placement, activation exchange, expert compute, or history selection? [Diagnose a slow MoE layer](moe-sparse-execution.md#diagnose-a-slow-moe-layer). |
| [Runtime & Scheduling](runtime-scheduling.md) | 166 | 6 | Where does queue, token budget, or execution shape create a stall? [Follow a batch](runtime-scheduling.md#source-lab-follow-a-batch-not-just-the-token-budget). |
| [Distributed & Disaggregated Serving](distributed-serving.md) | 146 | 5 | Which phase owns the state, and who pays for moving it? [Locate the bottleneck](distributed-serving.md#locate-the-bottleneck-before-choosing-a-parallelism-strategy). |
| [Benchmarking & Systems Analysis](benchmarking-analysis.md) | 100 | 6 | Does the benchmark reproduce the target load and report the right latency? [Start with measurement boundaries](benchmarking-analysis.md#overview--principles). |
| **Total** | **977** | **44** | |

## Classification boundaries

The **primary engineering mechanism** determines the one canonical home; workload labels (Agent, multimodal, reasoning, long-context), accelerator vendor, venue, and application domain are cross-cutting attributes rather than extra categories. For borderline studies, use the main technical contribution, not keyword frequency:

| Boundary | Choose the first when… | Choose the second when… |
|---|---|---|
| **KV Cache** vs **Quantization** | The principal problem is cache residency, reuse, eviction, tiering or transfer, even if compression is used. | The principal result is a low-bit representation, error control or executable quantization scheme, including KV precision. |
| **Quantization & Compression** vs **MoE & Sparse Execution** | The change primarily reduces bytes per expert or changes numerical representation/arithmetic. | The change primarily decides which expert executes, where its weights reside, or whether its dispatch/combine is on the critical path. |
| **MoE & Sparse Execution** vs **Distributed Serving** | The bottleneck comes from expert demand skew, physical expert assignment, or routing-specific exchange. | The bottleneck comes from the rank/phase layout, fabric, or handoff contract even without conditional routing. |
| **Kernels & Compilers** vs **MoE & Sparse Execution** | The novelty lies in operator implementation, tiling, code generation or launch/fusion. | The novelty lies in conditional computation, expert placement, sparse execution policy or expert communication. |
| **Runtime & Scheduling** vs **Distributed Serving** | The system decides request ordering, batching, routing, fairness or SLO policy. | The system changes the physical execution layout, parallelism, transport, disaggregation or fleet lifecycle. |
| **Decoding Acceleration** vs **Runtime & Scheduling** | The work changes draft generation, verification, acceptance or non-autoregressive decoding. | The work schedules existing decoding methods dynamically among requests and resources. |
| **Benchmarking & Analysis** vs **optimization categories** | The primary contribution is a workload, measurement method, correctness oracle, analytical model or diagnosis. | The primary contribution is an optimization mechanism evaluated using those tools. |

Hybrid systems may span multiple rows; keep **one full paper entry** under the dominant mechanism and refer to it in prose elsewhere when useful. Do not duplicate bibliography rows to make a category look fuller.

**Execution graphs:** [capture/replay and host–device coordination](runtime-scheduling.md#execution-graphs-and-hostdevice-coordination) is a dedicated engineering route under Runtime. Compiler transformations and fusion stay under Kernels & Compilers; keep one canonical paper home.

## How to use this index

Read a topic in three passes:
1. **Mechanism:** start with the question above and its execution path; identify what work or state changes and where it is on the critical path.
2. **Implementation:** follow the upstream docs and a pinned source path before reading an applicable industry case. Separate source availability, release support, device results and production disclosure.
3. **Evidence:** open the problem group that matches your bottleneck, then check the paper's baseline, workload, hardware, metric and limits. Treat results as author-reported unless independently reproduced.

For a local investigation, pin the **working** engine/backend pair, device, topology and workload before comparing papers with the trace. A newer main can explain a different path, but cannot establish what the installed build ran. When a change affects admission or numerical quality, use a fixed-work comparison to isolate its mechanism and a separate capacity/SLO comparison to price the system gain.

**Cross-topic example.** Suppose a low-bit MoE path shortens expert GEMMs but raises P99 ITL after P/D disaggregation. Start with [quantization](quantization-compression.md#quantization-diagnosis): replay the same routed rows and compare the exposed conversion and grouped-GEMM path, not isolated GEMM time. Then use [MoE](moe-sparse-execution.md#diagnose-a-slow-moe-layer) to check whether the slowest rank is held back by real or padded work, or by the destination traffic matrix. Use [Distributed](distributed-serving.md#locate-the-bottleneck-before-choosing-a-parallelism-strategy) to separate waiting for usable KV from waiting to be scheduled. Split the first post-handoff gap from steady-state ITL; a one-time KV transfer cannot by itself explain a recurring per-step stall.

When editing a topic, preserve the canonical paper home and existing heading anchors. Put stable mechanics and runnable source entry points in the topic; keep dated audits and access-gap receipts in [reviews](../reviews/README.md). Check catalog structure with the process in [CURATION.md](../CURATION.md); a passing catalog check does not prove scientific claims.

[Review receipts and historical inventory](../reviews/README.md).
