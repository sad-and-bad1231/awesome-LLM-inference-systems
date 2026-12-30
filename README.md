# Awesome LLM Inference Systems

A curated, engineering-first map of LLM inference systems: principles, research literature, upstream implementations, industrial systems and emerging execution paradigms.

The [topic index](topics/README.md) lists papers, foundations and focused surveys by the problem they address. Reported performance belongs to the cited source unless an independent reproduction is identified.

## Surveys — start here

**4 global surveys** covering LLM inference and serving. Specialized surveys are part of their technical topics.

| Lens | Survey | Publication | Scope |
|---|---|---|---|
| Serving: algorithms → systems | [Towards Efficient Generative Large Language Model Serving: A Survey from Algorithms to Systems](https://arxiv.org/abs/2312.15234) | arXiv 2023; revised 2025 | CMU/Purdue 等团队，研究解码算法到部署体系结构的完整 Serving 脉络；不覆盖所有 2026 工作。 |
| Hardware / full-stack | [Full Stack Optimization of Transformer Inference: a Survey](https://arxiv.org/abs/2302.14017) | arXiv 2023 | UC Berkeley 团队；算子分析、Mapping、专用加速器与 Gemmini 案例；不限于 LLM Serving。 |
| Resource efficiency | [Resource-efficient Algorithms and Systems of Foundation Models: A Survey](https://doi.org/10.1145/3706418) | ACM Computing Surveys 2025 | PKU/BUPT；覆盖跨计算、存储和部署的优化；包含训练、ViT 和 Diffusion。 |
| Inference architecture | [A Survey of LLM Inference Systems](https://arxiv.org/abs/2506.21901) | arXiv 2025 (preprint) | 清华团队；从 Kernel、Batching、KV 到多副本、P/D 分离和 Serverless；未标为已审稿。 |

## Technical Topics

**[固定实验平台](topics/README.md#固定实验平台)** · vLLM `v0.32.0` + vLLM-Ascend `v0.32.0rc1`。在同一版本组合内隔离机制变化，论文结果保留原实验条件。

[进入技术专题](topics/README.md) · [八组企业与上游实践](topics/README.md#同一问题企业和上游分别改了哪一层) · [跨专题诊断](topics/README.md#跨专题的六个判断) · [离线比较器](CURATION.md#离线同题比较)

| Topic | Focus |
|---|---|
| [Kernels & Compilers](topics/kernels-compilers.md) | Attention, GEMM, fusion, compilers and kernel agents |
| [KV Cache & Context Memory](topics/kv-cache-memory.md) | KV allocation, reuse, compression, offload and transfer |
| [Decoding Acceleration](topics/decoding-acceleration.md) | Speculative decoding, parallel verification and non-AR generation |
| [Quantization & Compression](topics/quantization-compression.md) | Weight, activation, KV and state precision |
| [MoE & Sparse Execution](topics/moe-sparse-execution.md) | Expert routing, placement and conditional computation |
| [Runtime & Scheduling](topics/runtime-scheduling.md) | Batching, routing, SLOs and runtime control |
| [Distributed & Disaggregated Serving](topics/distributed-serving.md) | Parallelism, disaggregation, communication and fleet execution |
| [Benchmarking & Systems Analysis](topics/benchmarking-analysis.md) | Workloads, performance models, profiling and correctness |

[Complete topic index](topics/README.md)

## Emerging Frontiers

[Frontiers](frontiers/README.md) covers agent-native inference, autonomous inference-engine evolution, diffusion-language-model serving, [decisions over shared evidence](frontiers/README.md#serving-decisions-over-shared-evidence) and real-time multimodal / interactive inference. Concrete mechanisms are cross-linked to their topic homes.

## Organizations

[49 organization profiles](organizations/README.md) cover model architectures, inference infrastructure, hardware and production engineering in China and the United States.

## Research Labs & Open-Source Communities

[2026 社区年鉴](communities/README.md#2026-社区年鉴) · [98 source repositories](communities/README.md#open-source-systems--grouped-by-execution-boundary) · [Research labs and communities](communities/README.md#research-source-directory--stable-roles)

<a name="curation-policy"></a>

## Contributing

Start with the [curation policy](CURATION.md) for admission, paper cards, engineering evidence and checks. Past decisions and unresolved cases are in the [review index](reviews/README.md).
