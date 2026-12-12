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

## 按问题找论文

从 **235 个小问题** 进入 977 篇原条目。上层保留 44 个方向和 154 个阅读组。每个问题先给一段同题辨析，再列 1–7 篇论文。**61 组重点对照**把容易混用的实验条件放在同一行，附上游入口与企业证据。要看完整证据，点论文简称回到小组，再看论文标题和证据栏的原始链接。

| 专题与小问题索引 | 小问题 | 研究与落地 | 从一个具体问题开始 |
|---|---:|---|---|
| [算子与编译](kernels-compilers.md#问题速查) | 30 | [9 组对照](kernels-compilers.md#同题对照) | 短 query 为什么吃不满卡？ |
| [KV 与上下文](kv-cache-memory.md#问题速查) | 44 | [7 组对照](kv-cache-memory.md#同题对照) | 主机命中值得保留吗？ |
| [解码加速](decoding-acceleration.md#问题速查) | 25 | [8 组对照](decoding-acceleration.md#同题对照) | 训练改进能否落到目标引擎？ |
| [量化与压缩](quantization-compression.md#问题速查) | 17 | [7 组对照](quantization-compression.md#同题对照) | W4/W3 是校准好还是装卡少？ |
| [MoE 与稀疏执行](moe-sparse-execution.md#问题速查) | 26 | [6 组对照](moe-sparse-execution.md#同题对照) | 交换变快和通信被遮住有什么区别？ |
| [运行时与调度](runtime-scheduling.md#问题速查) | 39 | [8 组对照](runtime-scheduling.md#同题对照) | 优先救首 token 还是避免中途停顿？ |
| [分布式与分离式服务](distributed-serving.md#问题速查) | 31 | [8 组对照](distributed-serving.md#同题对照) | 长上下文能放下后，吞吐就会上升吗？ |
| [评测与系统分析](benchmarking-analysis.md#问题速查) | 23 | [8 组对照](benchmarking-analysis.md#同题对照) | 相同 RPS 能复现缓存压力吗？ |

### 跨专题的六个判断

下列算例只解释判断方法，均为假设值。不同论文的峰值不相乘，也不据此推断企业采用了某篇论文。

| 现场现象 | 先看什么，再看什么 | 何时需要改变判断 |
|---|---|---|
| 前缀命中增加，首字却变慢 | [KV 修补和恢复](kv-cache-memory.md#同题对照) → [路由与前端](runtime-scheduling.md#同题对照) → [评测时钟](benchmarking-analysis.md#同题对照) | 命中省 40 ms，额外排队 25 ms、未被覆盖的读回 20 ms，则仍慢 5 ms。先查状态有效性，再比可用时间。若实发后的 TTFT 变短，检查客户端限流前的积压。 |
| 接受长度变高，服务吞吐下降 | [树与预算](decoding-acceleration.md#同题对照) → [专家交换](moe-sparse-execution.md#同题对照) → [有效输出](benchmarking-analysis.md#同题对照) | 平均提交 3→4 token，轮时 12→18 ms，每秒提交 250→222。重放同一棵树，区分验证填充与专家并集膨胀。单请求获益时还需检查被挤出的请求。 |
| 显存省了一半，逐步时延不变 | [表示与计算](quantization-compression.md#同题对照) → [解包与融合](kernels-compilers.md#同题对照) → [每步活跃页](kv-cache-memory.md#同题对照) | 先固定 batch，记录实际读字节与转换时间。若只有扩大 batch 后吞吐才升，结论落在容量。若稀疏读的活跃页已封顶，继续压冷页通常不会等比降低 TPOT。 |
| P/D 拆开后首字快，第二个 token 卡住 | [状态交接](distributed-serving.md#同题对照) → [阶段分配](runtime-scheduling.md#同题对照) → [联合达标](benchmarking-analysis.md#同题对照) | 记录首字发自哪端、D 端预留、最后所需页就绪和首次解码。若 100 个请求中首字和间隔各有 95 个达标，交集可能只有 90 个，不能直接报 95% 联合达标。 |
| 工具调用变多，GPU 利用率下跌 | [程序依赖](runtime-scheduling.md#问题速查) → [等待时保留状态](kv-cache-memory.md#问题速查) → [工作流归因](benchmarking-analysis.md#问题速查) | 按会话分开外部阻塞、可提前执行和已就绪排队。两个并行工具各耗 3 秒和 5 秒，若无额外依赖，汇合等待为 5 秒。优化较短分支可能毫无收益。 |
| 自动生成的算子跑分快，引擎没有收益 | [算子替换](kernels-compilers.md#同题对照) → [正确性门槛](benchmarking-analysis.md#同题对照) → [运行时形状](runtime-scheduling.md#问题速查) | 先核对实际 dispatch、隐藏形状、批不变性、回退和整步占比。单核占原时长 20%，即使快 4 倍，其余不变，整步最多约 1.18 倍。 |

### 同一问题，企业和上游分别改了哪一层

从左侧进入论文对照，点机构名称查看仓内档案及其第一方出处。这里比较公开处理方式，未据相似机制推断合作关系或生产采用。

| 工程问题 | 一条公开路径 | 另一条公开路径 | 不能跳过的验证 |
|---|---|---|---|
| [算子由谁选中](kernels-compilers.md#同题对照) | [AMD](../organizations/AMD.md) 的 ATOM 以 AITER 为基础，编译集成决定可生成哪些核。 | [DeepSeek](../organizations/DeepSeek.md) 的 DeepInfer 在模型分支按布局决定是否走融合，下一投影还有输入格式要求。 | 固定真实 shape 和后端，记录编译结果、实际命中率及整段投影时间。库里有实现并不证明服务走到了它。 |
| [缓存命中能观察到什么](kv-cache-memory.md#同题对照) | [Anthropic](../organizations/Anthropic.md) 分开报写入与读取，批内并发请求未必赶得上复用。 | [OpenAI](../organizations/OpenAI.md) 用已计入的 cached tokens 观察前缀复用，新增后缀仍有成本。 | 按各自 API 定义重建输入总量。计费命中、TTFT 和物理页驻留是三类证据，接口无法定位服务副本。 |
| [投机加速在哪一层成立](decoding-acceleration.md#同题对照) | [Google](../organizations/Google.md) 的经典工作给出保持目标分布的草拟和验证方法。 | [MiniMax](../organizations/MiniMax.md) M4 在策略演化期间用实际拒绝位置训练草稿，DeepInfer 另将验证预算放进设备路径。 | 分布保证、连续接受长度、每轮耗时分别核查。算法证明无法代替指定负载的线上吞吐。 |
| [低位权重如何变成执行](quantization-compression.md#同题对照) | [腾讯](../organizations/Tencent.md) 的 AngelSlim 提供 PTQ、QAT、蒸馏与部署工具。 | [华为](../organizations/Huawei.md) 相关的 ModelSlim 导出、vLLM-Ascend 装载和 CANN 算子各有支持边界。 | 对照相同层的导出表示、加载后的权重布局及实际乘法类型。工具能导出不代表设备原生执行。 |
| [专家通信算到哪里结束](moe-sparse-execution.md#同题对照) | [DeepSeek](../organizations/DeepSeek.md) 公开了不同互连上的 DeepEP 实现，dispatch 与 combine 有明确的缓冲区接口。 | [MiniMax](../organizations/MiniMax.md) M4 披露在分离专家池前聚合微批并用 INT8 combine。 | 统一每 rank 的远端字节、聚合等待和收尾时间。更快的裸传输可能需要更长的等批时间。 |
| [请求应该发到哪一台](runtime-scheduling.md#同题对照) | [百度](../organizations/Baidu.md) FastDeploy 将路由、引擎内资源分配和缓存传输拆到不同组件。 | [阿里](../organizations/Qwen-Alibaba.md) RTP-LLM 有可追查的开放实现，BladeLLM 与 PAI-EAS 分属引擎和托管层。 | 同一托管产品可以承载不同引擎。要记录运行版本、实例选择、准入和复制完成时刻。 |
| [分离后如何交付状态](distributed-serving.md#同题对照) | [月之暗面相关的 Mooncake](../organizations/Moonshot-Kimi.md) 提供传输与分布式 KV 存储。 | [华为](../organizations/Huawei.md) xDeepServe 披露解码侧容量检查、接收完成和预填侧释放顺序。 | 比较相同所有权生命周期。共享存储的命中和一次活跃请求交接不能合并统计，MoE 激活走另一条路径。 |
| [怎样选下一组集群配置](benchmarking-analysis.md#同题对照) | [字节跳动](../organizations/ByteDance.md) 相关的 Charon 以算子依赖和通信模拟候选方案。 | [NVIDIA](../organizations/NVIDIA.md) 的 Dynamo、TensorRT-LLM 与配套性能工具分别涉及调度、引擎和估计。 | 固定未参与校准的到达流和硬件实际版本，比较推荐排序和真实联合达标率。模拟误差不能替代部署验收。 |

### 证据怎么读

- **能直接比较**的首选是同一论文、同一测试床里只改变一项机制的消融。跨论文若模型、精度、输入与生成长度、并发、硬件、基线或统计窗口不同，只比较机制与适用条件。结果均沿用原条目的来源，未独立复现实验。
- **研究、上游与生产各回答一层问题。** 论文支持指定条件下的实验或推导。代码支持某版本存在一条实现路径，还要查设备、模型、开关和回退。企业报告仅支持披露过的环境。服务 API、离线测试和生产流量不可互相替代。
- **记录形式与全文状态分开看。** 955 篇有五段记录，22 篇为简述。参见[本次对照核验](../reviews/QUESTION_COMPARISONS_20261212.md)。按[上次全文审核](../reviews/EIGHT_TOPIC_EVIDENCE_REVIEW_20261211.md)，32 篇全文待核或待重核，含全部 22 篇简述和 10 篇五段记录。本次补齐 DepCache 和 FlashGen 的标记。其摘要、制品和旧定位可供追查，暂不据其做性能排名。其余条目也应按证据栏核对版本。

[离线比较器生成方式](../CURATION.md#离线同题比较) · [企业档案](../organizations/README.md) · [上游项目](../communities/README.md)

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
