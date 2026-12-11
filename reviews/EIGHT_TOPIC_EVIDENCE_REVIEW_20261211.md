# Eight-topic evidence review · 2026-12-11 UTC

[Technical topics](../topics/README.md) · [Frontier](../frontiers/README.md) · [U.S. organization profiles](../organizations/README.md#united-states)

The review considered all 977 dated records. For 945 we obtained the matching proceedings or an independently identified full author manuscript. Evidence for the other 32 is limited; a structured card based on an artifact, talk or publisher abstract is not a full-text verification. The 30 foundations and 4 surveys are separate. InstAttention's [coauthor links the earlier InstInfer manuscript to the HPCA paper](https://github.com/lastweek/lastweek.github.io/blob/4912b5b515acab31e3ea28093f09d6be44184e71/index.html#L4449); detailed results remain attributed to the earlier manuscript, not the camera-ready. Source review does not reproduce accelerator benchmarks.

| Topic | Matching full texts checked | Remaining body-access gaps |
|---|---:|---|
| [Quantization](../topics/quantization-compression.md) | 51 / 53 | LILo; High-Throughput Non-Uniformly Quantized 3-bit LLM Inference |
| [Distributed](../topics/distributed-serving.md) | 139 / 146 | Consumer-grade GPU feasibility; WindServe; MIDAS; AdaGen; ShadowLLM; LIA; EdgeTP |
| [MoE](../topics/moe-sparse-execution.md) | 88 / 91 | Diff-MoE; MoE-APEX; oFFN |
| [KV](../topics/kv-cache-memory.md) | 177 / 180 | DepCache; FlashGen; ConServe |
| [Runtime](../topics/runtime-scheduling.md) | 159 / 166 | Laser; BYSTANDER; SANDHI; LEGO; Phase-aware Peak Power Reduction; Act Before It’s Too Late; Omnia |
| [Decode](../topics/decoding-acceleration.md) | 104 / 104 | None |
| [Kernel](../topics/kernels-compilers.md) | 131 / 137 | FlashServe; QIGen; Taming Dynamic Diffusion; Morphable Kernels; Theseus; Triton-Sanitizer |
| [Workload](../topics/benchmarking-analysis.md) | 96 / 100 | Importance of Workload Choice; ByteDance cloud-native characterization; Beyond Throughput; Tenstorrent characterization |

## Compare work and waits

- Quantization: record bytes resident, bytes read and matrix arithmetic separately. Match admitted work before measuring capacity.
- MoE and distributed: separate expert placement, padded work, inter-rank exchange, and consumer admission. Transport completion alone is not a usable serving slot.
- KV and Runtime: separate logical hit, allocation, physical readiness, transfer failure, and re-admission. Check active versus deferred receive when investigating cancellation.
- Decode: distinguish a scheduled draft, verified rows, accepted tokens and stream delivery; match the actual backend and graph shape.
- Kernel and Workload: isolate operator, producer–consumer chain, request, and session. Match offered load and determine what a replay actually preserves.

Current main and released stacks are different evidence. Source paths within each topic pin relevant code; a newer CPU/GPU/NPU branch does not determine what an installed v0.23/A2 stack ran. Keep published vendor reports, open implementations, and production inference measurements separate.
