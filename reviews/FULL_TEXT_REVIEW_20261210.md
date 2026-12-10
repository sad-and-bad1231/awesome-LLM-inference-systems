# Full-text review checkpoint · 2026-12-10 UTC

[Review index](README.md) · [Technical topics](../topics/README.md) · [Curation policy](../CURATION.md)

This is a dated checkpoint, not a second bibliography. The topic pages remain the source of truth. A five-part paper note links to the source and separates **problem** (scenario and bottleneck), **gap** (the closest baseline's limitation), **approach** (idea and design), **evidence** (experiment and result), and **takeaway** (the lesson and its boundary). A shorter note does not count as full-text reviewed. Publication, source review, and independent reproduction are different checks.

## Coverage at the checkpoint

| Topic | Dated papers with five-part notes | Foundations |
|---|---:|---:|
| [Kernels & Compilers](../topics/kernels-compilers.md) | 131 / 137 | 8 / 8 |
| [KV Cache & Context Memory](../topics/kv-cache-memory.md) | 172 / 180 | 4 / 4 |
| [Decoding Acceleration](../topics/decoding-acceleration.md) | 104 / 104 | 4 / 4 |
| [Quantization & Compression](../topics/quantization-compression.md) | 49 / 53 | 1 / 1 |
| [MoE & Sparse Execution](../topics/moe-sparse-execution.md) | 87 / 91 | — |
| [Runtime & Scheduling](../topics/runtime-scheduling.md) | 153 / 166 | 8 / 8 |
| [Distributed & Disaggregated Serving](../topics/distributed-serving.md) | 139 / 146 | 4 / 4 |
| [Benchmarking & Systems Analysis](../topics/benchmarking-analysis.md) | 94 / 100 | 1 / 1 |
| **Total** | **929 / 977** | **30 / 30** |

Three KV survey notes are separate from those totals. The distributed collectives survey remains a publisher-linked short entry. The global survey table is an orientation aid and is not part of the dated-paper denominator. No hardware benchmark was run for this editorial checkpoint.

## What to read first

- **KV and Runtime:** follow [one request](../topics/kv-cache-memory.md#start-here-follow-one-request) and then [one batch](../topics/runtime-scheduling.md#source-lab-follow-a-batch-not-just-the-token-budget). Track prefix lookup, allocation, physical KV readiness and re-admission separately. A metadata hit is not a ready page.
- **Operator optimization:** [trace the dispatch](../topics/kernels-compilers.md#trace-the-dispatch-before-optimizing-a-kernel), then compare the hardware path, shape and measurement unit. Meld's offline Mini-SGLang throughput does not validate Ascend 910B2; CANNBot-CAKE and ForgeKernel report different SoCs and benchmark conditions.
- **Distributed and workload analysis:** [follow P/D state](../topics/distributed-serving.md#follow-a-request-through-pd-route-reserve-transfer-admit) from reservation to consumer admission, then check [what the benchmark preserves](../topics/benchmarking-analysis.md#overview--principles). Fixed-arrival replay and dependency-aware sessions can produce different queueing and cache pressure even with identical individual prompts.
- **Decoder and precision changes:** read the conditions under which the method changes acceptance, numerical outputs or admitted batch size before comparing speed. A kernel-only gain, offline tokens/s and SLO-qualified goodput are not interchangeable.

## Full-text follow-up list

These entries remain discoverable in their canonical topic. The checkpoint did not verify their complete methods and evaluation from an authoritative full text; available evidence ranges from publisher or program records to author projects or artifacts. Absence of an accessible full text is not a quality judgment. Upgrade the original row when a matching manuscript is verified; do not add a duplicate title or infer experimental conditions from the abstract.

| Topic | Remaining dated entries |
|---|---|
| Kernel (6) | FlashServe (quantized kernel provisioning), QIGen, Taming Dynamic Diffusion (ICS), Morphable Kernels, Theseus, Triton-Sanitizer |
| KV (8) | HotPrefix, DepCache, AdaCache, Accelerating LLM Serving for Multi-turn Dialogues (FlashGen), Probe-and-Fetch, InstAttention, Scaling Attention Beyond GPUs, ConServe |
| Decode (0) | None |
| Quantization (4) | RoMeo, High-Throughput Non-Uniformly Quantized 3-bit LLM Inference, JanusQuant, LILo |
| MoE (4) | StreamEP, Diff-MoE, MoE-APEX, oFFN |
| Runtime (13) | Laser, PKAS, BYSTANDER, dLLM-Serve, BidKV, PEACE, SANDHI, LEGO, Phase-aware Peak Power Reduction (ICS), Quicktopia, EnerTune, Act Before It's Too Late, Omnia |
| Distributed (7) | Consumer-grade GPU feasibility (ICDCS), WindServe, MIDAS, AdaGen, ShadowLLM, LIA, EdgeTP |
| Workload (6) | Importance of Workload Choice, Apple Silicon benchmarking, ByteDance cloud-native characterization (HPCA), Beyond Throughput (IPDPS), Tenstorrent characterization, LMTracer |

Examples of the source boundary: [LMTracer's project](https://llm-profiling.github.io/) documents the probe path and deployed cases, but the [SOSP paper link](https://dl.acm.org/doi/10.1145/3830418.3843871) is separate. [StreamEP's author artifact](https://zenodo.org/records/22100357) is not a full manuscript. Conversely, the [IPADS-hosted Meld paper](https://ipads.sjtu.edu.cn/zh/publications/sosp26-he.pdf) contains the full evaluation and is sufficient to upgrade that canonical row.

## Maintainer check

Run these commands from the repository root on the revision being reviewed:

```bash
python3 -m unittest discover -s tests -p 'test_*.py'
python3 scripts/check_catalog.py
```

Catalog CI checks inventory, local links and other structural rules. It does not prove availability of every external full text or correctness of every scientific claim.
