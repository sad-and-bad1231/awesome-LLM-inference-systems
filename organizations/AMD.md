# AMD

**ROCm inference execution**, with emphasis on reusable GPU kernels and their connection to serving engines.

[← Organizations](../README.md#organizations)

| Project | Role | Official source |
|---|---|---|
| **ROCm / HIP** | Open accelerator software stack and GPU programming interface. | [ROCm](https://github.com/ROCm/ROCm) |
| **AITER** | Optimized Attention/MLA, MoE, GEMM and normalization kernels integrated with LLM serving frameworks. | [GitHub](https://github.com/ROCm/aiter) |
| **Composable Kernel** | GEMM and attention building blocks. The former standalone project is a read-only development mirror. | [Maintained monorepo source](https://github.com/ROCm/rocm-libraries/tree/501bdfa8439e8347f7b99d97a822197ceed0b15a/projects/composablekernel) |
| **hipBLASLt** | Matrix-multiplication API with selectable layouts, datatypes and algorithms; the old standalone repository is deprecated. | [Maintained monorepo source](https://github.com/ROCm/rocm-libraries/tree/501bdfa8439e8347f7b99d97a822197ceed0b15a/projects/hipblaslt) |
| **vLLM on ROCm** | Distinguish AMD's downstream changes from the upstream release. vLLM publishes its own ROCm serving images; the older `rocm/vllm` images are deprecated. | [Upstream installation and images](https://github.com/vllm-project/vllm/blob/e0a4fb81bee6a1a225607fe989cfba6f6e5df06c/docs/getting_started/installation/gpu.rocm.inc.md#L365-L417) · [ROCm fork](https://github.com/ROCm/vllm) |

**Boundary.** The focus is AMD-maintained tooling rather than papers by unaffiliated researchers benchmarking AMD GPUs. Reported operator speedups are vendor claims, not independently verified here.

## Current inference communication and runtime artifacts (source checked 2026-11-04)

| Source | Executed mechanism | Boundary |
|---|---|---|
| [ATOM](https://github.com/ROCm/ATOM) | AMD's AITER-based model inference runtime, including piecewise compile, P/D separation, TP/DP/EP and two-batch compute/communication overlap. | **AMD ROCm stack**; feature compatibility and metrics must use a pinned Instinct GPU and release. |
| [MORI](https://github.com/ROCm/mori) | Composable MORI-EP expert dispatch, MORI-IO P/D KV RDMA transfer, MORI-SHMEM and collective communication/IR integration. | Distinguish transfer/collective microbenchmarks from end-to-end Goodput, and RDMA vs fallback transport. |

**November 6 first-party inference planning signal:** [ROCm InferaSim](https://rocm.blogs.amd.com/software-tools-optimization/inferasim/README.html) ([preprint](https://arxiv.org/abs/2611.04032)) uses measured MI355X kernel/engine anchors, transfer laws and Discrete-event Simulation to project Model/Batch/P-D/Precision/SLO choices. AMD reports **11 anchors, 9.1 GPU-hours** versus **226 measured configurations, 204 GPU-hours**. **Predicted throughput is not an observed deployment throughput**; validation error, hardware topology and version scope matter. Indexed once under [Benchmarking/Simulation](../topics/benchmarking-analysis.md).

**November 18, 2026 native decode engineering:** the [vLLM FlyDSL MonoKernels technical post](https://vllm.ai/blog/2026-11-18-flydsl-monokernels) demonstrates persistent per-layer/staged decoder programs, data-ready mailboxes and reduction placement on **specific AMD Instinct GPUs and supported model paths** (including DeepSeek V4.1 Flash). The project reports selected lower-batch TPOT improvements; this is **upstream vLLM community code with AMD collaborators**, not solely AMD-owned ATOM and not an Ascend 910B2 port. For complementary communication research see [KIWI](https://arxiv.org/abs/2611.23848), authored for GPU-initiated EP including AMD platforms, but do not attribute it to an AMD-owned library without proof.

**Where the bytes travel.** [ATOM's wide-EP path](https://github.com/ROCm/ATOM/blob/7ef49c05b8b2bfd5bdbc8bf6754c5a32dd536139/docs/distributed_guide.md#L738-L765) selects the MoRI kernel by topology: two nodes of four GPUs are not one eight-GPU node. The guide labels ATOM's multi-node DP/EP route hardware-unvalidated. By contrast, [AMD's SGLang recipe](https://rocm.docs.amd.com/projects/ai-ecosystem/en/latest/inference/distributed/sglang-mori-recipe.html) documents DeepSeek-R1 on three 8×MI355X nodes (1 prefill, 2 decode); its sample benchmark is illustrative, not validation of ATOM. In the [MoRI EP microbenchmark](https://github.com/ROCm/mori/blob/6f32f6683d9ba348132694db699c28e5e1577da0/docs/MORI-EP-BENCHMARK.md#L80-L105), the RDMA numerator counts each distinct destination node per token, **including the local one** for algorithmic bandwidth. That local share does not cross the NIC; neither bandwidth measure is serving goodput.

**November 17–18, 2026 source update:** [ROCm 10.2 release](https://rocm.blogs.amd.com/ecosystems-and-partners/rocm-10.2-blog/README.html) includes supported inference runtime/toolchain changes; [AITER–Inductor integration](https://rocm.blogs.amd.com/software-tools-optimization/inductor-aiter-conversion/README.html) supplies kernel codegen measurements, not universal token-serving Goodput nor native Ascend support. [Evidence receipt](../reviews/NOVEMBER_2026_HIGH_RECALL_RESWEEP_20261121.md).
