# Awesome LLM Inference Systems

从一条请求读懂大语言模型推理系统。沿 **vLLM → vLLM-Ascend** 核实执行与回退，用组织里的公开实现设计对照，最后沿同一个问题查论文证据。SGLang、其他后端与企业案例帮助辨认哪些选择依赖设备、负载或部署方式。

## Technical Topics

**最短工程入口**　[沿 vLLM 与 Ascend 追一次前缀命中](topics/kv-cache-memory/industry.md#start-here-follow-one-request)，用[单卡示例](topics/README.md#先在一张卡上校准前缀命中)算出还需重算几个 token，再查[相同文本更换上下文的对照](topics/kv-cache-memory/papers/README.md#同题对照)。

[八专题目录](topics/README.md) · [八组企业与上游实践](topics/README.md#同一问题企业和上游分别改了哪一层) · [跨专题诊断](topics/README.md#跨专题的六个判断) · [离线阅读与比较](CURATION.md#离线同题比较)

| 专题 | 先问一个执行问题 | 直接进入 |
|---|---|---|
| [算子与编译](topics/kernels-compilers.md) | 请求走到哪个 attention 后端，为什么没有命中融合路径？ | [工业实现](topics/kernels-compilers/industry.md) · [组织与平台](topics/kernels-compilers/platform.md) · [研究问题](topics/kernels-compilers/papers/README.md) |
| [KV 与上下文](topics/kv-cache-memory.md) | 前缀明明命中，为什么还不能交给 attention？ | [工业实现](topics/kv-cache-memory/industry.md) · [组织与平台](topics/kv-cache-memory/platform.md) · [研究问题](topics/kv-cache-memory/papers/README.md) |
| [解码加速](topics/decoding-acceleration.md) | 一轮提议、验证、提交，哪一步吃掉了收益？ | [工业实现](topics/decoding-acceleration/industry.md) · [组织与平台](topics/decoding-acceleration/platform.md) · [研究问题](topics/decoding-acceleration/papers/README.md) |
| [量化与压缩](topics/quantization-compression.md) | 低比特权重减少了访存，实际乘法变了吗？ | [工业实现](topics/quantization-compression/industry.md) · [组织与平台](topics/quantization-compression/platform.md) · [研究问题](topics/quantization-compression/papers/README.md) |
| [MoE 与稀疏执行](topics/moe-sparse-execution.md) | 最慢的 rank 卡在路由、交换、专家计算还是历史状态选择？ | [工业实现](topics/moe-sparse-execution/industry.md) · [组织与平台](topics/moe-sparse-execution/platform.md) · [研究问题](topics/moe-sparse-execution/papers/README.md) |
| [运行时与调度](topics/runtime-scheduling.md) | 一个批次里的等待来自排队、预算还是执行形状？ | [工业实现](topics/runtime-scheduling/industry.md) · [组织与平台](topics/runtime-scheduling/platform.md) · [研究问题](topics/runtime-scheduling/papers/README.md) |
| [分布式与分离式服务](topics/distributed-serving.md) | 谁持有状态，谁承担阶段交接的等待？ | [工业实现](topics/distributed-serving/industry.md) · [组织与平台](topics/distributed-serving/platform.md) · [研究问题](topics/distributed-serving/papers/README.md) |
| [评测与系统分析](topics/benchmarking-analysis.md) | 压测复现了目标流量吗？哪个延迟指标能说明用户体验？ | [工业实现](topics/benchmarking-analysis/industry.md) · [组织与平台](topics/benchmarking-analysis/platform.md) · [研究问题](topics/benchmarking-analysis/papers/README.md) |

**[固定实验平台](topics/README.md#固定实验平台)** · Ascend 910B2 是硬件参照。vLLM `v0.32.0` + vLLM-Ascend `v0.32.0rc1` 是当前可复查的源码组合。更换 CANN、驱动或引擎时记录实际版本，先跑原生基线，再比较改动。论文与企业结果保留原环境。

## Emerging Frontiers

[前沿入口](frontiers/README.md) · [工业实现](frontiers/industry.md) · [组织与平台](frontiers/platform.md) · [研究问题](frontiers/papers/README.md)

当请求跨越工具调用、状态回退、扩散轮次或实时反馈时，先问完成条件是否改变。例如[共享证据上的多个判定](frontiers/papers/shared-evidence.md#serving-decisions-over-shared-evidence)需要检验重排后的独立性。具体论文保留在原技术专题。

## Organizations

[49 个企业档案](organizations/README.md)按公开证据追踪模型、软件栈、硬件和部署。报告只支持披露的环境，部署接口无法说明内部调度细节。

从[中国推理工程索引](organizations/china-engineering.md)，按调度、KV 交接、推测解码、算子和服务接口查 39 家团队的项目与报告。[海外推理工程对照](organizations/global-engineering.md)从 14 家公司的实现与报告核对路由、注意力窗口、执行形状和投机计数。两份索引与企业档案有重叠，分别统计。

## Research Labs & Open-Source Communities

从[全球实验室与开源团队](communities/research-labs.md)查实现与测量脚本。没有设备时，可以[用公开数据复算](communities/research-labs.md#用公开数据复算)请求延迟与权重加载时间。

[推理工程社区地图](communities/engineering-map.md)从结构化输出、共享缓存、集合通信到压测计分，精选 26 个仓库的执行分支和失败用例。可先做[不加载模型的 CPU 复核](communities/engineering-map.md#cpu-复核)。

[2026 社区年鉴](communities/README.md#2026-社区年鉴) · [98 个上游仓库](communities/README.md#open-source-systems--grouped-by-execution-boundary) · [研究组与社区](communities/README.md#research-source-directory--stable-roles) · [组织公开项目](topics/README.md#vllm-hust-公开项目)

<a name="surveys--start-here"></a>

## Surveys — 综述选读

**4 global surveys** covering LLM inference and serving. Specialized surveys are part of their technical topics.

| Lens | Survey | Publication | Scope |
|---|---|---|---|
| Serving: algorithms → systems | [Towards Efficient Generative Large Language Model Serving: A Survey from Algorithms to Systems](https://arxiv.org/abs/2312.15234) | arXiv 2023; revised 2025 | CMU/Purdue 等团队，研究解码算法到部署体系结构的完整 Serving 脉络；不覆盖所有 2026 工作。 |
| Hardware / full-stack | [Full Stack Optimization of Transformer Inference: a Survey](https://arxiv.org/abs/2302.14017) | arXiv 2023 | UC Berkeley 团队；算子分析、Mapping、专用加速器与 Gemmini 案例；不限于 LLM Serving。 |
| Resource efficiency | [Resource-efficient Algorithms and Systems of Foundation Models: A Survey](https://doi.org/10.1145/3706418) | ACM Computing Surveys 2025 | PKU/BUPT；覆盖跨计算、存储和部署的优化；包含训练、ViT 和 Diffusion。 |
| Inference architecture | [A Survey of LLM Inference Systems](https://arxiv.org/abs/2506.21901) | arXiv 2025 (preprint) | 清华团队；从 Kernel、Batching、KV 到多副本、P/D 分离和 Serverless；未标为已审稿。 |

<a name="curation-policy"></a>

## Contributing

[收录与维护规范](CURATION.md)说明机制归属、证据范围、论文五段记录和离线检查。历史取舍与待核条目见[复核记录](reviews/README.md)。
