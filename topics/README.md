# Technical Topics

[← Home](../README.md) · [Frontiers](../frontiers/README.md) · [Organizations](../organizations/README.md) · [Communities](../communities/README.md)

Eight technical topics connect principles, upstream implementations, engineering developments, industry practice and research literature. Each publication has one primary home; cross-links are encouraged.

The research inventory contains **1171 source-curated papers across 44 engineering directions and 267 questions**, plus 31 historical foundations and 4 topic-specific surveys relocated from the homepage. Counts of older review batches are historical.

| Mechanism | Canonical entries | Sub-groups | Start with this question |
|---|---:|---:|---|
| [Kernels & Compilers](kernels-compilers.md) | 159 | 6 | Which kernel actually ran, and what dominates its cost? [Follow the dispatch](kernels-compilers.md#trace-the-dispatch-before-optimizing-a-kernel). |
| [KV Cache & Context Memory](kv-cache-memory.md) | 206 | 6 | When is a prefix hit usable by attention? [Follow one request](kv-cache-memory.md#start-here-follow-one-request). |
| [Decoding Acceleration](decoding-acceleration.md) | 141 | 5 | Which part of draft → verify → commit limits tokens/s? [Find the failing part of the round](decoding-acceleration.md#find-the-paper-by-the-failing-part-of-the-round). |
| [Quantization & Compression](quantization-compression.md) | 74 | 6 | Does a smaller format reduce bytes, or also change arithmetic? [Diagnose the execution path](quantization-compression.md#quantization-diagnosis). |
| [MoE & Sparse Execution](moe-sparse-execution.md) | 113 | 4 | Is the bottleneck placement, activation exchange, expert compute, or history selection? [Diagnose a slow MoE layer](moe-sparse-execution.md#diagnose-a-slow-moe-layer). |
| [Runtime & Scheduling](runtime-scheduling.md) | 188 | 6 | Where does queue, token budget, or execution shape create a stall? [Follow a batch](runtime-scheduling.md#source-lab-follow-a-batch-not-just-the-token-budget). |
| [Distributed & Disaggregated Serving](distributed-serving.md) | 163 | 5 | Which phase owns the state, and who pays for moving it? [Locate the bottleneck](distributed-serving.md#locate-the-bottleneck-before-choosing-a-parallelism-strategy). |
| [Benchmarking & Systems Analysis](benchmarking-analysis.md) | 127 | 6 | Does the benchmark reproduce the target load and report the right latency? [Start with measurement boundaries](benchmarking-analysis.md#overview--principles). |
| **Total** | **1171** | **44** | |

## SAGE 剖析入口

[专题目录](https://workbench.sage.org.ai/#/topics)用于追机制、找反例，[负载分析](https://workbench.sage.org.ai/workloads/index.html)用于检查观测单位、数据覆盖和 benchmark 是否代表目标场景。先从对应专题进原论文和源码，再更新 Awesome 的判读与对照；不把分析摘要当成新的原始实验。

| Awesome 问题入口 | SAGE 对应剖析 |
|---|---|
| [Decode](decoding-acceleration.md) | [推测解码](https://workbench.sage.org.ai/#/topics/speculative-decoding) |
| [KV](kv-cache-memory.md) | [KV 复用](https://workbench.sage.org.ai/#/topics/kv-reuse)、[驱逐](https://workbench.sage.org.ai/#/topics/kv-eviction)、[稀疏 KV](https://workbench.sage.org.ai/#/topics/sparse-kv) |
| [量化](quantization-compression.md) | [KV Cache 量化](https://workbench.sage.org.ai/#/topics/kv-quantization)，不代替权重与激活量化的独立证据 |
| [Runtime](runtime-scheduling.md) | [ACLGraph](https://workbench.sage.org.ai/#/topics/aclgraph)、[面向 SLO 的执行](https://workbench.sage.org.ai/#/topics/slo-inference-execution) |
| [Kernel](kernels-compilers.md) | [算子优化](https://workbench.sage.org.ai/#/topics/operator-optimization)、[流水线优化](https://workbench.sage.org.ai/#/topics/pipeline-reordering) |
| [MoE](moe-sparse-execution.md) | [分布式并行](https://workbench.sage.org.ai/#/topics/distributed-parallel-optimization)中的专家计算与通信，另核专家路由与容量 |
| [分布式](distributed-serving.md) | [分布式并行](https://workbench.sage.org.ai/#/topics/distributed-parallel-optimization)、[控制面](https://workbench.sage.org.ai/#/topics/distributed-inference-control-plane)、[P/D 分离](https://workbench.sage.org.ai/#/topics/pd-disaggregation) |
| [Benchmark 与系统分析](benchmarking-analysis.md) | [推理优化定位](https://workbench.sage.org.ai/#/topics/inference-diagnosis)、[SLO 请求回放](https://workbench.sage.org.ai/#/topics/slo-inference-execution)、[负载分析](https://workbench.sage.org.ai/workloads/index.html) |
| [前沿](../frontiers/README.md) | [推理引擎自进化](https://workbench.sage.org.ai/#/topics/rsi) |

### 三层怎么对照

1. **上游资源**解释特定版本怎样执行：官方文档、源码、调用与回退。一个 PR 合并不代表固定实验平台已装上。
2. **组织资源**覆盖 [IntelliStream](https://github.com/intellistream) 和 vLLM-HUST 的公开实现、实验与孵化课题。先看方法与宿主条件，再核对实际触发和负结果。
3. **研究问题**用对应专题的「同题对照／问题速查」检验机制与证据；没有同负载消融时保留为假设，不把 MOD 的局部或历史结果当上游基线。

### vLLM-HUST 公开项目

按问题读各专题的「组织资源」。先从[官网目录](https://vllm-hust.sage.org.ai/plugins.html)或 [SAGE 项目卡](https://workbench.sage.org.ai/#/group-mods)查适配、生命周期和证据，再沿可公开访问的[组织仓库](https://github.com/orgs/vLLM-HUST/repositories)核查代码；私有实现只链接正式公开卡片或报告。表内也收研究原型、负结果和评测工具。安装、路径触发和端到端收益分别核对。

| 入口 | 公开资源 |
| --- | --- |
| 运行基座 | [vLLM](https://github.com/vLLM-HUST/vllm-hust)、[vLLM Ascend](https://github.com/vLLM-HUST/vllm-ascend-hust)、[SGLang](https://github.com/vLLM-HUST/sglang-hust)、[Production Stack](https://github.com/vLLM-HUST/production-stack-hust)、[Triton Ascend](https://github.com/vLLM-HUST/triton-ascend-hust)、[vLLM Metal](https://github.com/vLLM-HUST/vllm-metal-hust) |
| 扩展接入 | [Extension Manager](https://vllm-hust.sage.org.ai/plugins.html#vllm-hust-extension-manager)、[扩展模板](https://github.com/vLLM-HUST/extension-template)、[MOD 模板](https://github.com/vLLM-HUST/vllm-hust-mod-template)、[补丁模板](https://github.com/vLLM-HUST/patch-plugin-template)、[Ascend 环境管理](https://github.com/vLLM-HUST/ascend-runtime-manager) |
| 实验与协作 | [负载与评测](https://github.com/vLLM-HUST/llm-workloads-and-benchmarks)、[组织文档](https://github.com/vLLM-HUST/vllm-hust-docs)、[开发入口](https://github.com/vLLM-HUST/vllm-hust-dev-hub)、[工作台](https://github.com/vLLM-HUST/vllm-hust-workstation)、[推理引擎导读](https://github.com/vLLM-HUST/intro-to-llm-inference-engines) |

多轮 Agent 可以沿 [程序准入](runtime-scheduling.md#组织资源--公开-mod) → [副本与交接](distributed-serving.md#组织资源--公开-mod) → [前缀恢复](kv-cache-memory.md#组织资源--公开-mod) → [任务回放](benchmarking-analysis.md#组织资源--公开-mod) 串读。

## 固定实验平台

**[vLLM `v0.32.0`](https://github.com/vllm-project/vllm/tree/5df63a7203cdb9328d824a27b682e77c7b9928be) + [vLLM-Ascend `v0.32.0rc1`](https://github.com/vllm-project/vllm-ascend/tree/24487f4f48ee99cf45d86d1c504e645549b8c1ef)**。八个专题的本地实验均以这组版本为平台。插件为发布候选版。两组使用同一套软件，只改变一个可识别的机制或配置。论文数字保留作者原环境，企业披露与各自的主线快照用于解释实现，不替代固定平台结果。

[官方兼容矩阵](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/community/versioning_policy.md#L20-L26)列出 Python 3.10–3.12、CANN 9.2.1、PyTorch 2.10.0、torch_npu 2.10.0.post7、Triton Ascend 3.6.0.post2 和 Mooncake 0.3.14.rc1。后两项按实际路径记录。该表给出上游配套版本，实际安装包、镜像摘要、驱动与设备型号以实验记录为准。[发布说明](https://github.com/vllm-project/vllm-ascend/blob/24487f4f48ee99cf45d86d1c504e645549b8c1ef/docs/source/user_guide/release_notes.md#L3-L12)列出的模型、精度和硬件组合也要逐项匹配。

| 专题与固定版本入口 | 要验证的假设 |
|---|---|
| [算子与编译](kernels-compilers.md#固定平台实验) | 图档位相同，实际执行的 attention 分支相同吗？ |
| [KV 与上下文](kv-cache-memory.md#固定平台实验) | 前缀命中后，哪个时刻才有可读的状态？ |
| [解码加速](decoding-acceleration.md#固定平台实验) | 每轮多提交的 token 能否抵消验证成本？ |
| [量化与压缩](quantization-compression.md#固定平台实验) | 换权重格式后，linear 里真正执行哪种乘法？ |
| [MoE 与稀疏执行](moe-sparse-execution.md#固定平台实验) | 慢在专家分布，还是当前通信路径的开销？ |
| [运行时与调度](runtime-scheduling.md#固定平台实验) | 调度 token 数相同，为什么设备时间仍不同？ |
| [分布式与分离式服务](distributed-serving.md#固定平台实验) | 相同设备预算下，阶段隔离能否覆盖交接等待？ |
| [评测与系统分析](benchmarking-analysis.md#固定平台实验) | 客户端排队改变了哪个达标指标？ |

### 验证范围

61 组重点对照的末栏都给出一个验证方法。标签说明**该方法能检验什么**，不表示已跑完实验，也不表示框架直接实现了论文。

- **本版观测（20 组）**　模型、设备和配置支持时，用固定版的执行路径、日志或插桩回答一个局部问题。
- **代理实验（18 组）**　改变输入、回放轨迹或计算一个界限，只检验论文成立所需的条件。
- **额外条件（23 组）**　缺少指定权重、算子、硬件、遥测或外部系统就无法验证该主张。逐条说明还缺什么。

### 一次对照要留下什么

1. **实验条件**　写明两份提交、实际软件包及本地修改、模型和 tokenizer 修订、精度、设备拓扑、并行轴、图模式、runner、到达轨迹及缓存冷热。标出唯一计划变化的因素。
2. **执行证据**　分别预热两组，交错重复。先取无采集稳态窗口，再用同条件 trace 定位。保留实际算子、通信、调度和回退路径。若另一个分支随之改变，报告组合效应。
3. **判断依据**　按同一批请求给出质量、失败与未完成数、延迟分布、吞吐、逐请求联合达标吞吐以及多轮波动。区分每请求成本与多装入请求后的容量收益。跨机时先核对钟差，重叠区间只计一次。

## 阅读与对照入口

<a name="按问题找论文"></a>

论文的问题分类、代表工作和同题对照只在各专题内维护，从页首专题表进入。下方只保留跨专题的工程判读，不另建论文问题目录。

### 跨专题的六个判断

下列算例只解释判断方法，均为假设值。不同论文的峰值不相乘，也不据此推断企业采用了某篇论文。

| 现场现象 | 先看什么，再看什么 | 何时需要改变判断 |
|---|---|---|
| 前缀命中增加，首字却变慢 | [KV 修补和恢复](kv-cache-memory.md#同题对照) → [路由与前端](runtime-scheduling.md#同题对照) → [评测时钟](benchmarking-analysis.md#同题对照) | 命中省 40 ms，额外排队 25 ms、未被覆盖的读回 20 ms，则仍慢 5 ms。先查状态有效性，再比可用时间。若实发后的 TTFT 变短，检查客户端限流前的积压。 |
| 接受长度变高，服务吞吐下降 | [树与预算](decoding-acceleration.md#同题对照) → [专家交换](moe-sparse-execution.md#同题对照) → [有效输出](benchmarking-analysis.md#同题对照) | 同一请求平均每轮提交 3→4 token、轮时 12→18 ms，解码速率反而从 250 降到约 222 tok/s。这个比值不是服务吞吐。先按相同验证树比较图填充，再按相同验证行核对专家交换；最后在相同到达流与 SLO 下复核达标请求数。[单 H100 NVL 的 Qwen4 A/B](benchmarking-analysis.md#投机接受率何时无法预测速度)便出现同一并发下吞吐收益变号；负载的接口、思考模式、输出约束也变了，不能从中挑一个当作原因。 |
| 显存省了一半，逐步时延不变 | [表示与计算](quantization-compression.md#同题对照) → [解包与融合](kernels-compilers.md#同题对照) → [每步活跃页](kv-cache-memory.md#同题对照) | 先固定 batch，记录实际读字节与转换时间。若只有扩大 batch 后吞吐才升，结论落在容量。若稀疏读的活跃页已封顶，继续压冷页通常不会等比降低 TPOT。 |
| P/D 拆开后首字快，第二个 token 卡住 | [状态交接](distributed-serving.md#同题对照) → [阶段分配](runtime-scheduling.md#同题对照) → [联合达标](benchmarking-analysis.md#同题对照) | 记录首字发自哪端、D 端预留、最后所需页就绪和首次解码。若 100 个请求中首字和间隔各有 95 个达标，交集可能只有 90 个，不能直接报 95% 联合达标。 |
| 工具调用变多，GPU 利用率下跌 | [程序依赖](runtime-scheduling.md#问题速查) → [等待时保留状态](kv-cache-memory.md#问题速查) → [工作流归因](benchmarking-analysis.md#问题速查) | 按会话分开外部阻塞、可提前执行和已就绪排队。两个并行工具各耗 3 秒和 5 秒，若无额外依赖，汇合等待为 5 秒。优化较短分支可能毫无收益。 |
| 自动生成的算子跑分快，引擎没有收益 | [算子替换](kernels-compilers.md#同题对照) → [正确性门槛](benchmarking-analysis.md#同题对照) → [运行时形状](runtime-scheduling.md#问题速查) | 先核对实际 dispatch、隐藏形状、批不变性、回退和整步占比。单核占原时长 20%，即使快 4 倍，其余不变，整步最多约 1.18 倍。 |

### 同一问题，企业和上游分别改了哪一层

从左侧进入论文对照，点机构名称查看仓内档案及其第一方出处。这里比较公开处理方式，未据相似机制推断合作关系或生产采用。

| 工程问题 | 一条公开路径 | 另一条公开路径 | 不能跳过的验证 |
|---|---|---|---|
| [算子由谁选中](kernels-compilers.md#同题对照) | [AMD](../organizations/AMD.md) 的 ATOM 以 AITER 为基础，编译集成决定可生成哪些核。 | [xLLM](../organizations/JDCloud.md) 的 H3 RainFusion 在 910B2 先验网格、步数与重排容量；仅打开稀疏开关仍可能走 dense。 | 固定真实 shape 和后端，记录编译结果、实际命中率及整段投影时间。库里有实现并不证明服务走到了它。 |
| [缓存命中能观察到什么](kv-cache-memory.md#同题对照) | [Anthropic](../organizations/Anthropic.md) 分开报写入与读取，批内并发请求未必赶得上复用。 | [OpenAI](../organizations/OpenAI.md) 用已计入的 cached tokens 观察前缀复用，新增后缀仍有成本。 | [Claude Messages](https://platform.claude.com/docs/en/build-with-claude/prompt-caching#tracking-cache-performance) 的输入总量是未缓存、写入、读取三项之和；[OpenAI Responses](https://developers.openai.com/api/docs/guides/prompt-caching) 的 `input_tokens` 已含缓存读写；支持 `prompt_cache_options` 的模型将 30 分钟升级到 12 小时的 token 计为写，不计入 `cached_tokens`。计费读比下降不等于更多 KV 重算，也不能定位物理驻留。 |
| [投机加速在哪一层成立](decoding-acceleration.md#同题对照) | [Google](../organizations/Google.md) 的经典工作给出保持目标分布的草拟和验证方法。 | [MiniMax M4](../organizations/MiniMax.md) 用 rollout 实际起草锚点训练草稿（[技术报告 Fig. 27](https://github.com/MiniMax-AI/MiniMax-M4/blob/d9eb072eccf724f68ad96c53d0a57cd887d4843c/docs/MiniMax_M4_Technical_Report.pdf) 比的是 RL 中的接受长度，含 bonus token）；[DeepSeek 的 DeepInfer](../organizations/DeepSeek.md) 则在 [Ascend 设备端](https://github.com/deepseek-ai/DeepInfer/blob/68f0edbe7f273b2465303b014a5b763b0d3643df/deepinfer/model_executor/layers/tilelang_ops/asc/schedule_mtp_varlen.py#L48-L106) 按累乘置信度分配验证预算。两者是不同的系统与杠杆。 | 分布保证、连续接受长度、每轮耗时分别核查。算法证明无法代替指定负载的线上吞吐。 |
| [低位权重如何变成执行](quantization-compression.md#同题对照) | [腾讯](../organizations/Tencent.md) 的 AngelSlim 提供 PTQ、QAT、蒸馏与部署工具。 | [华为](../organizations/Huawei.md) 相关的 ModelSlim 导出、vLLM-Ascend 装载和 CANN 算子各有支持边界。 | 对照相同层的导出表示、加载后的权重布局及实际乘法类型。工具能导出不代表设备原生执行。 |
| [专家通信算到哪里结束](moe-sparse-execution.md#同题对照) | [DeepSeek](../organizations/DeepSeek.md) 公开了不同互连上的 DeepEP 实现，dispatch 与 combine 有明确的缓冲区接口。 | [MiniMax M4](../organizations/MiniMax.md) 让多个 attention rank 的微批进入固定宽度的专家组并用 INT8 combine；[技术报告 §3.3.3、Fig. 12](https://github.com/MiniMax-AI/MiniMax-M4/blob/d9eb072eccf724f68ad96c53d0a57cd887d4843c/docs/MiniMax_M4_Technical_Report.pdf) 的 EP16/EP32 交叉点是归一化模型，不是实测。 | 统一每 rank 的远端字节、聚合等待和收尾时间。更快的裸传输可能需要更长的等批时间。 |
| [请求应该发到哪一台](runtime-scheduling.md#同题对照) | [百度](../organizations/Baidu.md) FastDeploy 将路由、引擎内资源分配和缓存传输拆到不同组件。 | [阿里](../organizations/Qwen-Alibaba.md#rtp-llm--reports-and-historical-code) RTP-LLM 原仓库在 12 月 30 日返回 404，路由与状态管理见[作者报告](https://arxiv.org/abs/2611.00967)。BladeLLM 与 PAI-EAS 分属引擎和托管层。 | 同一托管产品可以承载不同引擎。要记录运行版本、实例选择、准入和复制完成时刻。 |
| [分离后如何交付状态](distributed-serving.md#同题对照) | [Cloudflare 的 Infire](../organizations/Cloudflare.md) 用 Mooncake Transfer Engine 在 P、D 的不同 TP/PP 布局间搬 KV；[Mooncake](../organizations/Moonshot-Kimi.md) 的对象存储是另一个接口。 | [华为](../organizations/Huawei.md) xDeepServe 披露解码侧容量检查、接收完成和预填侧释放顺序。 | 比较相同所有权生命周期。共享存储的命中和一次活跃请求交接不能合并统计，MoE 激活走另一条路径。 |
| [怎样选下一组集群配置](benchmarking-analysis.md#同题对照) | [字节跳动](../organizations/ByteDance.md) 相关的 Charon 以算子依赖和通信模拟候选方案。 | [NVIDIA](../organizations/NVIDIA.md) 的 Dynamo、TensorRT-LLM 与配套性能工具分别涉及调度、引擎和估计。 | 固定未参与校准的到达流和硬件实际版本，比较推荐排序和真实联合达标率。模拟误差不能替代部署验收。 |

### 证据怎么读

- **能直接比较**的首选是同一论文、同一测试床里只改变一项机制的消融。跨论文若模型、精度、输入与生成长度、并发、硬件、基线或统计窗口不同，只比较机制与适用条件。结果均沿用原条目的来源，未独立复现实验。
- **研究、上游与生产各回答一层问题。** 论文支持指定条件下的实验或推导。代码支持某版本存在一条实现路径，还要查设备、模型、开关和回退。企业报告仅支持披露过的环境。服务 API、离线测试和生产流量不可互相替代。
- **记录形式与全文状态分开看。** 1167 篇有五段记录，4 篇为简述。参见[12 月 12 日对照核验](../reviews/QUESTION_COMPARISONS_20261212.md)，该批统计是历史记录。当前 33 篇全文待核或待重核，含全部 4 篇简述和 29 篇五段记录。[上次全文审核](../reviews/EIGHT_TOPIC_EVIDENCE_REVIEW_20261211.md)列出 32 篇，含 DepCache 和 FlashGen。此后另标记 [DiffSpec](decoding-acceleration.md#硬件专家集合视觉历史与输出进度如何改变验证预算)，已核对会议摘要和作者演示，正文的精度、批量与计时范围待核。其摘要、制品和旧定位可供追查，暂不据其做性能排名。Diff-MoE、MoE-APEX 和 oFFN 补成五段记录，全文仍待核。[RoMeo](quantization-compression.md#离群激活该保留高精迁移还是拆分) 和 [JanusQuant](quantization-compression.md#kv-容量下降能否减少每步读取时间) 保留历史五段记录，尚未重新取得论文全文。
- **算子、缓存与解码。** [算子与编译](kernels-compilers.md#papers-159)、[KV 缓存](kv-cache-memory.md#papers-206)和[解码加速](decoding-acceleration.md#papers-141)合计 506 篇均有五段记录。本次据公开制品、摘要或作者演示补全算子 5 篇、缓存 1 篇的记录，三个专题仍分别有 6、3、1 篇全文待核。InstAttention 另有可读前身稿，定稿的结论需单独查证。
- **调度与分布式服务。** [运行时与调度](runtime-scheduling.md#papers-188)和[分布式服务](distributed-serving.md#papers-163)各有 7 篇全文待核或待重核。后者原有的 7 篇简述已依据可查摘要、会议资料或作者制品补成五段，每条都列出仍需查证的问题。此次未新增可读全文。
- **基准测试的补核范围。** [IPDPS 跨加速器能耗研究](benchmarking-analysis.md#如何界定采样窗口与设备能耗边界)与 [Euro-Par 的 Tenstorrent 研究](benchmarking-analysis.md#端侧与异构设备的标称算力能兑现多少)已取得原文，从简述补齐五段。[LMTracer](benchmarking-analysis.md#如何低扰动关联请求主机和设备事件) 本轮仅复核计时内核，历史论文的图表与生产数据仍需复核，单独列出，未改变原有全文标记。

[离线比较器生成方式](../CURATION.md#离线同题比较) · [企业档案](../organizations/README.md) · [98 个上游仓库](../communities/README.md#open-source-systems--grouped-by-execution-boundary)

**ICLR 2027 版本说明。** ICLR 条目的年份保留所读稿件年份，会议栏的 Accept 链接指向该文的 OpenReview 决定。核对时以 forum ID 关联[公开存档的主席决定](https://huggingface.co/datasets/ngocquanofficial/iclr2027-submissions/blob/063d1e8e2404221fee796fbeb90058763265818e/data/decisions.csv.gz)与[投稿记录](https://huggingface.co/datasets/ngocquanofficial/iclr2027-submissions/blob/063d1e8e2404221fee796fbeb90058763265818e/data/papers_full.csv.gz)，只标主会明确录用的条目。实验数字仍来自各行标明的稿件。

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

**Cross-topic example.** Suppose a low-bit MoE path shortens expert GEMMs but raises P99 ITL after P/D disaggregation. Start with [quantization](quantization-compression.md#quantization-diagnosis): replay the same routed rows and compare the exposed conversion and grouped-GEMM path, not isolated GEMM time. Then use [MoE](moe-sparse-execution.md#diagnose-a-slow-moe-layer) to check whether the slowest rank is held back by real or padded work, or by the destination traffic matrix. Use [Distributed](distributed-serving.md#locate-the-bottleneck-before-choosing-a-parallelism-strategy) to separate waiting for usable KV from waiting to be scheduled. Split the first post-handoff gap from steady-state ITL; a one-time KV transfer cannot by itself explain a recurring per-step stall. [Ascend’s synthetic routing counterexample](moe-sparse-execution.md#热点能否解释慢层先做受控路由再恢复真实分布) shows why equal global skew and row count do not fix the per-rank traffic: changing only the source-rank split changes integer assignment.

When editing a topic, preserve the canonical paper home and existing heading anchors. Put stable mechanics and runnable source entry points in the topic; keep dated audits and access-gap receipts in [reviews](../reviews/README.md). Check catalog structure with the process in [CURATION.md](../CURATION.md); a passing catalog check does not prove scientific claims.

[Review receipts and historical inventory](../reviews/README.md).
