# 运行时与调度 · 研究问题与论文

[← 专题入口](../../runtime-scheduling.md) · [工业实现](../industry.md) · [组织与固定平台](../platform.md)

[同题对照](#同题对照) · [问题速查](#问题速查) · [分册目录](#papers-190)

## Research directions (6)

先按调度器能改变的范围找问题。单个请求迟迟没有首字，分开查入口排队、选副本和引擎内混批。多个租户一起超时，再查阶段分工、抢占和功率约束。工具调用会把同一任务多次送回队列，需从任务提交计到最后一次有效回复。

| Direction | Papers | What to work on |
|---|---:|---|
| [Batching, Queues & SLOs](01-batching-1.md#batching-queues--slos-56) | 56 | 首字、最慢一步与整批截止期谁先违约？分开测入队顺序、每步预算和图回退。 |
| [Routing & Load Balancing](02-routing.md#routing--load-balancing-24) | 24 | 热副本省下的重算能否抵消排队？同时核对当前请求和后继请求的等待。 |
| [P/D Allocation & Autoscaling](03-autoscaling.md#pd-allocation--autoscaling-25) | 25 | 失衡持续多久才值得换角色？比较借用空档、改变分工和扩容就绪的时间。 |
| [Preemption & Multi-Tenancy](04-preemption.md#preemption--multi-tenancy-29) | 29 | 腾出一页显存或一段计算时间，会把恢复开销转给哪个租户？ |
| [Power & Energy Efficiency](05-energy.md#power--energy-efficiency-12) | 12 | 功率峰值、整批电量与达标输出能耗是否同向？把限额窗口外的排空也计入。 |
| [Agent & Workflow Serving](06-agent-1.md#agent--workflow-serving-44) | 44 | 一次调用提速后，工作流能否更早完成？跟踪工具等待、回返、任务成功率与入口排队。 |
| **Total** | **190** | |

## 同题对照

沿到达、入队、首次执行、逐步发射、外部等待和最终完成记录时间。固定到达流与资源，分别看达标请求数、每租户最差等待和每个工作流完成时间。改变排队顺序可能只是在用户之间转移延迟。

**前沿问题 · 提前给工具回流留资源，何时会挤压正在解码的请求？** [Pythia](06-agent-2.md#工具回返如何影响任务放置与执行顺序)预测回返，[RampMeter](06-agent-2.md#突发结束后为什么仍会反复重算)挡住新会话，[Cardea](06-agent-2.md#如何限制活跃会话避免缓存拥塞扩散)在分支展开前限制任务数。固定总工作量，改变工具返回的集中程度和预测偏差。同时量入口等待、在途请求最长解码间隔和整任务成功率。若延迟只移到入口，缩短任务时限就会暴露差异。另见[程序状态与工具等待](../../../frontiers/papers/agent.md#agent-native-inference-systems)。

**从上游到企业实现**

| [上游决策点（独立快照）](../industry.md#上游与跨平台资料) | [企业公开证据与适用边界](../industry.md#industry-practice--engineering-developments) |
|---|---|
| [vLLM](https://github.com/vllm-project/vllm/blob/cc5391ef5811f1f7efe7629a073b7f995bc43739/vllm/v1/core/sched/scheduler.py#L744-L793)V1 按待计算 token 推进，[分配与抢占](https://github.com/vllm-project/vllm/blob/cc5391ef5811f1f7efe7629a073b7f995bc43739/vllm/v1/core/sched/scheduler.py#L934-L1028)还要满足真实 KV 容量。留有 token 预算也可能没有可分配块。 | [百度](https://github.com/PaddlePaddle/FastDeploy/blob/d923caf15e1eb0da8e2efd75b0152e65cefeeddd/fastdeploy/golang_router/internal/scheduler/handler/prefill_cache_aware.go#L57-L132) FastDeploy 的路由看的是估计位置，[RTP-LLM 历史实现](../../../organizations/Qwen-Alibaba.md#rtp-llm--reports-and-historical-code)在解码端还要处理取消并完成拷贝。两套实现分别说明选中和就绪，需单独记录命中后等待。 |

**重点问题** · 点击论文简称进入对应小组。中栏数字沿用作者实验，右栏的[验证范围](../../README.md#验证范围)针对[固定平台](../platform.md#固定平台实验)，均为实验建议。

| 小问题与论文 | 已经验证到哪一步 | 结论边界与固定平台验证 |
|---|---|---|
| **优先救首 token 还是避免中途停顿？**<br>[Andes](01-batching-1.md#如何分配逐步余量避免断流) · [Queue Management for SLO-Oriented Large Language Model Serving](01-batching-1.md#如何把截止期或服务率化为队列优先级) | Andes 在 BurstGPT 派生突发下，相对 vLLM 的阅读缓冲 QoE 最高为 4.7×。QLM 的 50×A100 单模型实验按分档 P99 TTFT 验收，交互流 0.5K req/s 时比 vLLM/EDF 多 20% 吞吐。 | 重放同一输出时间线，逐请求检查首字、最长间隔和饥饿。两种目标会给同一条时间线不同评分。<br>**本版观测** · 按四请求对照只改阈值 0→224，固定到达流、输出长度和 stream_interval。核实同一步的运行数、等待数和各请求获批量。分长短报 TTFT、最长非空事件间隔和 TPOT（首末输出时差除以 N−1，N=1 另列）。同窗联合达标请求数除以窗口秒数，拒绝和失败计入到达数，重试按原请求去重。 |
| **缓存热了为什么还要等？**<br>[XGrammar](01-batching-2.md#分词约束和主机处理何时进入关键路径) · [Delta Tokenizer](01-batching-2.md#分词约束和主机处理何时进入关键路径) · [Taking Tokenization off the Host for Agentic LLM Serving](01-batching-2.md#分词约束和主机处理何时进入关键路径) | Delta Tokenizer 暖会话追加 400 字符，100K 时中位 TTFT 136.8→53.7 ms，8K 时 29.1→29.2 ms。GraphTok 在 99% 复用下平均 TTFT 改善 2.06–2.43×，分词本身为 1.76–1.91×，还改变了首次反解路径。XGrammar 作用于生成时的 mask。 | 分开量输入分词和逐步约束。若短提示仍慢，回查排队、图回退与同步，避免继续调前缀缓存。<br>**本版观测** · 锁住前缀命中长度，分开记录分词结束、引擎入队、语法就绪与首次执行。启用约束还需控制输出长度，防止把生成差异归给前端。 |
| **命中最多的副本一定最早出字吗？**<br>[Preble](02-routing.md#如何同时计入缓存位置就绪和队列) · [Simple Is Better](02-routing.md#如何同时计入缓存位置就绪和队列) · [Minimizing Queueing Externality](02-routing.md#如何同时计入缓存位置就绪和队列) | Preble 对轮转且实例内共享前缀的 SGLang，平均整请求延迟改善 1.5–14.5×，未单列首字倍率。LMetric 在 ChatBot(Qwen) 上固定负载项为 batch size，将 `1 − 命中率` 换成未缓存 token 数，P95 TTFT 降低 42.8%。换到 ToolAgent，LMetric 对 llm-d 的平均 TTFT 高 10%，TPOT 却低 30%。 | 比较少做的 prefill 与多等的排队。保留相同缓存内容，只切换路由，观察热点副本的活跃 decode。<br>**代理实验** · 两个同配置副本每次对照前分别恢复相同的热、冷初态，交换副本角色复测。固定到达和输入 ID，用无共享前缀的背景请求加重热副本排队。逐次核对命中、排队和首字，未出现交点就报告已测范围。 |
| **应固定拆池还是随负载换角色？**<br>[Libra](03-autoscaling.md#何时允许两个阶段临时共用容量) · [FluidPD](03-autoscaling.md#何时允许两个阶段临时共用容量) | Libra 对 vLLM 共置、分离的达标生成 token/s 最高各增 91%、61%。FluidPD 按请求计联合达标率。分阶段 ShareGPT 40 RPS 时最佳静态到动态为 45.0%→92.8%。混合 Azure 50 RPS 时动态 58.8%，优于起始 4P4D 的 1.6%，低于调过的 6P2D 的 73.9%。 | 按流量相位持续时间计入在途排空、迁移和权重重分片。M4 Forge 把切换成本纳入预测，仍要看预测错误时的尾部。<br>**额外条件** · 需要能改变角色的部署控制器。在相同阶段配比下，计入切换期间未完成请求、重建状态与恢复到稳态的时间，静态分离只提供参照。 |
| **多租户高吞吐能保证公平吗？**<br>[Fairness in Serving Large Language Models](01-batching-1.md#如何把截止期或服务率化为队列优先级) · [Punica](04-preemption.md#适配器冷加载与跨租户合批如何兼顾) | Punica 在 8×A100 上跨 LoRA 达到 441–446 tok/s，同 adapter 的旧 vLLM 底座对照为 457。VTC 约束同时持续积压租户的累计服务差。跨 adapter 吞吐不能回答谁先获准入场。 | 租户没有请求在等、也没有请求在跑时，服务量为零不算饥饿。<br>**本版观测** · 固定总到达率和请求长度分布，按租户记录入队、准入和已处理的输入/输出 token。仅在双方始终有请求排队的区间比较加权服务量；间歇流另报回流后的等待。 |
| **省电费与压峰值是否同一策略？**<br>[throttLL’eM](05-energy.md#怎样在保障输出节奏的同时减少整批能耗) · [Beyond Utilization](05-energy.md#怎样分别控制峰值功率和单位有效输出能耗) | throttLL’eM 联合调频与扩缩容，零预测误差时对固定 TP4 的 Triton 节能 43.8%。Beyond Utilization 的 EnerTune 在低负载用 8 卡，对照用 9–12 卡。两组都应分开算减少设备和降低单卡功率的贡献。 | 累计焦耳看积分，供电容量看同窗峰值。削峰可能拉长执行，需同步报超时和完成量。<br>**额外条件** · 需要对齐时间的整机或机架功率计以及供电、储能和计费参数。先对同一曲线积分并取窗口峰值，再分开估算电费与供电容量。 |
| **引擎需要知道应用的哪些依赖？**<br>[Parrot](06-agent-1.md#引擎需要应用暴露哪些因果依赖) · [Pie](06-agent-1.md#引擎需要应用暴露哪些因果依赖) | Parrot 在四应用混合下对不共享前缀的基线可承载 12× 请求率，关掉应用亲和调度仍有 3×。Pie 对从客户端编排的同一 ReACT 流程，在 L4、1B、八次外部 I/O 下延迟最多低 15%，少于两次交互时差异消失。 | 分别关闭前缀共享和外部调用重叠。程序中不在关键路径上的分支变快，用户未必早拿到答案。<br>**代理实验** · 外部重放同一依赖图，对照串行与独立分支并发。分别统计占用的执行槽和关键链完成时刻，不据此断言引擎能自动识别依赖。 |
| **工具返回后应优化哪一段？**<br>[Pythia](06-agent-2.md#工具回返如何影响任务放置与执行顺序) · [SmoothAgent](06-agent-2.md#如何在等待期间提前做下游工作) · [ORAS](06-agent-2.md#工具回返如何影响任务放置与执行顺序) | Pythia 换用测试模型后，峰值并发下平均 JCT 改善 1.38–2.9×，25.5× 仅指研究工作流中分解步骤的 TTFT。SmoothAgent 的 11.9× 只对应摘要和重新预填的转换点。ORAS 等待 KV 时起草，长上下文的逐层验证会抵消部分收益。 | 保留真实工具时延和错误重试，分别报局部恢复、整任务时长与成功率。摘要改变状态时还要验后续决策。<br>**代理实验** · 冻结程序依赖、输入历史、工具耗时和缓存预算，只改放行时刻的集中度。分开记工具完成至放行、入引擎至首次执行、命中与补算。对齐活跃解码最长停顿和程序完成时间。闭环另报前驱输出分叉、未完成会话与未触发轮次。 |

### 问题速查

括号为论文数。每篇只在一个小问题下完整收录，跨问题对照沿用同一条目。

- **Batching, Queues & SLOs** · [如何分配逐步余量避免断流？](01-batching-1.md#如何分配逐步余量避免断流)（5） · [如何把截止期或服务率化为队列优先级？](01-batching-1.md#如何把截止期或服务率化为队列优先级)（5） · [长度未知时怎样估计未来占用？](01-batching-1.md#长度未知时怎样估计未来占用)（5） · [怎样在优先短作业时保护老请求？](01-batching-1.md#怎样在优先短作业时保护老请求)（2） · [如何切分 prompt 和批预算减少相互阻塞？](01-batching-2.md#如何切分-prompt-和批预算减少相互阻塞)（8） · [在线与离线请求如何共享空档并守住各自时限？](01-batching-2.md#在线与离线请求如何共享空档并守住各自时限)（2） · [在层边界或批之间让出执行权能省多少等待？](01-batching-2.md#在层边界或批之间让出执行权能省多少等待)（3） · [分词、约束和主机处理何时进入关键路径？](01-batching-2.md#分词约束和主机处理何时进入关键路径)（4） · [音频与有状态生成怎样按就绪时间推进？](01-batching-2.md#音频与有状态生成怎样按就绪时间推进)（3） · [去噪或循环深度变化时如何重组批次？](01-batching-2.md#去噪或循环深度变化时如何重组批次)（4） · [怎样通过重排共享输入或公共祖先？](01-batching-3.md#怎样通过重排共享输入或公共祖先)（5） · [怎样按缓存占用与长度形成可执行批？](01-batching-3.md#怎样按缓存占用与长度形成可执行批)（5） · [离线、多阶段和迭代任务如何协调资源？](01-batching-3.md#离线多阶段和迭代任务如何协调资源)（5）
- **Routing & Load Balancing** · [怎样纠正在途工作与容量失衡？](02-routing.md#怎样纠正在途工作与容量失衡)（6） · [如何同时计入缓存位置、就绪和队列？](02-routing.md#如何同时计入缓存位置就绪和队列)（7） · [怎样用请求状态预测副本执行成本？](02-routing.md#怎样用请求状态预测副本执行成本)（3） · [多模型与级联如何权衡质量和拥塞？](02-routing.md#多模型与级联如何权衡质量和拥塞)（5） · [跨节点与地域如何使用不完整的全局信息？](02-routing.md#跨节点与地域如何使用不完整的全局信息)（3）
- **P/D Allocation & Autoscaling** · [何时允许两个阶段临时共用容量？](03-autoscaling.md#何时允许两个阶段临时共用容量)（4） · [怎样分配设备内部执行资源？](03-autoscaling.md#怎样分配设备内部执行资源)（4） · [请求形状与硬件差异怎样影响阶段放置？](03-autoscaling.md#请求形状与硬件差异怎样影响阶段放置)（4） · [怎样跟随流量扩缩并回收闲置资源？](03-autoscaling.md#怎样跟随流量扩缩并回收闲置资源)（4） · [怎样用画像或搜索确定部署组合？](03-autoscaling.md#怎样用画像或搜索确定部署组合)（5） · [成本、隔离和功耗约束怎样进入容量决策？](03-autoscaling.md#成本隔离和功耗约束怎样进入容量决策)（4）
- **Preemption & Multi-Tenancy** · [资源紧张时暂停谁、保留什么、如何恢复？](04-preemption.md#资源紧张时暂停谁保留什么如何恢复)（4） · [适配器冷加载与跨租户合批如何兼顾？](04-preemption.md#适配器冷加载与跨租户合批如何兼顾)（4） · [多模型怎样共享常驻参数和显存？](04-preemption.md#多模型怎样共享常驻参数和显存)（6） · [允许替换、降精度或共享组件时如何守住质量？](04-preemption.md#允许替换降精度或共享组件时如何守住质量)（4） · [后台工作在哪个边界让出设备才能保住前台时限？](04-preemption.md#后台工作在哪个边界让出设备才能保住前台时限)（5） · [推理每步还能容纳多少训练工作？](04-preemption.md#推理每步还能容纳多少训练工作)（3） · [怎样分配异构算力和带宽避免干扰？](04-preemption.md#怎样分配异构算力和带宽避免干扰)（3）
- **Power & Energy Efficiency** · [怎样分别控制峰值功率和单位有效输出能耗？](05-energy.md#怎样分别控制峰值功率和单位有效输出能耗)（3） · [怎样在保障输出节奏的同时减少整批能耗？](05-energy.md#怎样在保障输出节奏的同时减少整批能耗)（5） · [移动端如何在热限制下维持时延和质量？](05-energy.md#移动端如何在热限制下维持时延和质量)（4）
- **Agent & Workflow Serving** · [引擎需要应用暴露哪些因果依赖？](06-agent-1.md#引擎需要应用暴露哪些因果依赖)（4） · [怎样对整个程序调度、预测后继并保障公平？](06-agent-1.md#怎样对整个程序调度预测后继并保障公平)（7） · [如何在等待期间提前做下游工作？](06-agent-2.md#如何在等待期间提前做下游工作)（5） · [工具回返如何影响任务放置与执行顺序？](06-agent-2.md#工具回返如何影响任务放置与执行顺序)（6） · [突发结束后为什么仍会反复重算？](06-agent-2.md#突发结束后为什么仍会反复重算)（4） · [如何限制活跃会话避免缓存拥塞扩散？](06-agent-2.md#如何限制活跃会话避免缓存拥塞扩散)（6） · [检索、重排与生成怎样共享资源并守住答案质量？](06-agent-2.md#检索重排与生成怎样共享资源并守住答案质量)（6） · [工作流与模型池如何一起适应负载变化？](06-agent-2.md#工作流与模型池如何一起适应负载变化)（2） · [端侧动作、语音和持续变化输入如何改变调度？](06-agent-3.md#端侧动作语音和持续变化输入如何改变调度)（4）

<a name="papers-166"></a>

<a name="papers-177"></a>

<a name="papers-188"></a>

## Papers (190)

- [Batching, Queues & SLOs · 1/3](01-batching-1.md)（17 篇）
- [Batching, Queues & SLOs · 2/3](01-batching-2.md)（24 篇）
- [Batching, Queues & SLOs · 3/3](01-batching-3.md)（15 篇）
- [Routing & Load Balancing](02-routing.md)（24 篇）
- [P/D Allocation & Autoscaling](03-autoscaling.md)（25 篇）
- [Preemption & Multi-Tenancy](04-preemption.md)（29 篇）
- [Power & Energy Efficiency](05-energy.md)（12 篇）
- [Agent & Workflow Serving · 1/3](06-agent-1.md)（11 篇）
- [Agent & Workflow Serving · 2/3](06-agent-2.md)（29 篇）
- [Agent & Workflow Serving · 3/3](06-agent-3.md)（4 篇）

## Foundations

这些论文的“调度”作用在不同对象上：Orca / Sarathi-Serve / FastServe 决定**本轮谁运行、运行多少**；Llumnix 在请求已生成后迁移状态；SGLang 利用程序分支的共享前缀；AlpaServe / S-LoRA / Prism 解决模型、adapter 与显存如何共驻。选对照时先固定对象：请求重排不等于缩短 kernel，迁移 KV 不等于搬模型权重，SLO 下能承接更多请求也不等于单请求更快。

| Paper | Venue | Representative affiliations | Why it matters |
|---|---|---|---|
| [Orca: A Distributed Serving System for Transformer-Based Generative Models](https://www.usenix.org/conference/osdi22/presentation/yu) | OSDI 2022 | Seoul National University · FriendliAI | **[problem]** 变长自回归请求在 request-level batch 要等最晚退出的请求，新到请求也进不来。<br>**[gap]** 静态合批不能回收先退出的槽位，attention 的不同有效长度也不能单纯合并。<br>**[approach]** 每一迭代重排队，只合批适合合并的算子，attention 按请求处理。<br>**[evidence]** OSDI 图 10，GPT-3 175B 配置在中位「每条请求的端到端时延 ÷ 输出 token 数」约 190 ms 时，Orca 为 6.81 req/s，FasterTransformer 为 0.185 req/s。<br>**[takeaway]** 36.9× 是在相同归一化请求时延下比较承载的请求率；190 ms 不是实测流式 ITL，历史对手也不具备今天引擎的连续合批。 [全文](https://www.usenix.org/system/files/osdi22-yu.pdf) |
| [AlpaServe: Statistical Multiplexing with Model Parallelism for Deep Learning Serving](https://www.usenix.org/conference/osdi23/presentation/li-zhouhan) | OSDI 2023 | UC Berkeley · Peking University · collaborators | **[problem]** 各模型突发时间不同，把 GPU 固定分给单模型造成一处排队而另一处闲着。<br>**[gap]** 仅按单请求代价选择模型复制，看不到多模型合并容量缓冲突发的收益。<br>**[approach]** 选择模型并行和放置改变每组可驻留的模型数，用 SLO 模拟和集群验证找平衡。<br>**[evidence]** OSDI 定稿 §6.1 表 2，8 节点共 64×V100 的实机用于验证模拟器，例如 SLO 尺度 5× 时AlpaServe 实测 97.6% 达标、模拟 97.9%；数天长轨迹和超过试验床规模的配置主要用模拟。<br>**[takeaway]** 研究对象是共驻 BERT 与 GShard-MoE 等模型的请求波动，不是生成中途的 KV 抢占：分片引入的通信能否抵消排队，要在相同模型组合和 SLO 下比较。 [全文](https://www.usenix.org/system/files/osdi23-li-zhuohan.pdf) |
| [Taming Throughput-Latency Tradeoff in LLM Inference with Sarathi-Serve](https://www.usenix.org/conference/osdi24/presentation/agrawal) | OSDI 2024 | Georgia Tech · Microsoft Research | **[problem]** 完整长 prefill 插进混批会拖累同批输出和流水。<br>**[gap]** 完全 decode 优先又会让 prefill 饥饿或延迟过高。<br>**[approach]** 受预算的 prefill chunks 与已有 decode 混批，把 step 形状做平整并减少停顿。<br>**[evidence]** §5.1，Yi-34B、双 A100、openchat_sharegpt4 的 Poisson 到达下，严格 P99 TBT 约束时 Sarathi-Serve 可承载 vLLM 的 3.7× 请求率；论文的严格/宽松门槛分别是无 Prefill 干扰时参考 Decode 步耗时的 5×／25×。<br>**[takeaway]** 这是在给定流式尾延迟下提高可承载负载，不是 Prefill 本身更快；应同时量 TTFT，排除只是把 Decode 的等待转给 Prefill。 [全文](https://www.usenix.org/system/files/osdi24-agrawal.pdf) |
| [Llumnix: Dynamic Scheduling for Large Language Model Serving](https://www.usenix.org/conference/osdi24/presentation/sun-biao) | OSDI 2024 | Alibaba Group | **[problem]** 生成长度未知使相同模型副本在接入后仍可能失衡，一个副本反复抢占时另一个有空余。<br>**[gap]** 一次性放置无法重新分摊在途请求，直接暂停重算损失已算历史。<br>**[approach]** 跨副本在线迁移，源端执行时复制大部分 KV，到切换时再补差量。<br>**[evidence]** §6 图 11 的 16 个 LLaMA-7B 实例，对照是按 GPU 内存负载改过的 INFaaS++：通过迁移缓解碎片化，P99 Prefill 最多改善 15×；较少抢占使 P99 Decode 最多改善 2×。<br>**[takeaway]** 迁移收益依赖互连、目标余量和可迁移状态，两个峰值不是同一指标。 [全文](https://www.usenix.org/system/files/osdi24-sun-biao.pdf) |
| [SGLang: Efficient Execution of Structured Language Model Programs](https://proceedings.neurips.cc/paper_files/paper/2024/hash/724be4472168f31ba1c9ac630f15dec8-Abstract-Conference.html) | NeurIPS 2024 | Stanford · UC Berkeley · collaborators | **[problem]** 多步生成程序在分支与结构化输出处重复 prefill 或逐 token 解析约束。<br>**[gap]** 单请求接口看不到程序内共享，独立约束解码也难跳过确定片段。<br>**[approach]** 程序执行层对接 RadixAttention 前缀复用，压缩状态机跨越确定片段。<br>**[evidence]** NeurIPS 定稿的结构化程序实验在 A10G/A100 环境最高报 6.4× 吞吐；对照 vLLM 明确选用了尚无实验性 RadixAttention 的早期版本（实验节脚注 3），结构化输出的加速另有压缩 FSM 贡献。<br>**[takeaway]** 复核新引擎不能用这 6.4× 当基准：先匹配 prefix cache、约束解码和程序并发，再分别看命中 prompt token 占比、首 token 等待和生成段成本。 [全文](https://proceedings.neurips.cc/paper_files/paper/2024/file/724be4472168f31ba1c9ac630f15dec8-Paper-Conference.pdf) |
| [S-LoRA: Serving Thousands of Concurrent LoRA Adapters](https://proceedings.mlsys.org/paper_files/paper/2024/hash/906419cd502575b617cc489a1a696a67-Abstract-Conference.html) | MLSys 2024 | UC Berkeley · Stanford · SJTU | **[problem]** 同底座数千个 LoRA 若各自长期常驻会迅速用完设备内存。<br>**[gap]** 按 adapter 隔离执行丢失 batching 机会，固定权重池也空转。<br>**[approach]** 底座只驻留一份，对 LoRA 与 KV 统一分页并用异构 batch kernel 支持不同 rank。<br>**[evidence]** MLSys 定稿 §7.2 表 3，单 A100 80GB、Llama-7B、rank 8，5 个 adapter 时 S-LoRA／vLLM-packed 为 8.05／2.04 req/s；100 个时后者 OOM，前者为 7.99，2000 个时前者仍为 7.61 req/s。<br>**[takeaway]** vLLM-packed 是将每个 adapter 并入底座后分别启动 worker的旧式对照，而不是今天的原生 multi-LoRA；adapter 库大小也不是一次 forward 的活跃种类数。 [全文](https://proceedings.mlsys.org/paper_files/paper/2024/file/906419cd502575b617cc489a1a696a67-Paper-Conference.pdf) |
| [Prism: Cost-Efficient Multi-LLM Serving via GPU Memory Ballooning](https://www.usenix.org/conference/osdi26/presentation/yu-shan) | OSDI 2026 | UCLA · UC Berkeley · Harvard · collaborators | **[problem]** 多模型负载随时间变化，固定独占切分造成 HBM 和计算闲置。<br>**[gap]** 只做空间共置或只做时间轮转无法同时适应不同模型 KV 需求和突发。<br>**[approach]** 用 memory ballooning 快速调整设备内存，以两级调度结合空间和时间共享。<br>**[evidence]** §7.4 Fig. 11 的 Company A 用同一在线流量镜像到两个等配集群，作者报告数周平均每 GPU token 吞吐 3.89 倍且尾延迟不变。<br>**[takeaway]** Company A 是镜像生产请求而不是同一集群先后异流量的对比；Company B 按公开输入/输出单价核算的是每 GPU 收入，不能与吞吐合并成同一个加速比。 [全文](https://www.usenix.org/system/files/osdi26-yu-shan.pdf) |
| [FastServe: Iteration-Level Preemptive Scheduling for Large Language Model Inference](https://www.usenix.org/conference/nsdi26/presentation/wu-bingyang) | NSDI 2026 | Peking University · collaborators | **[problem]** 忙时输出较长的任务在 FCFS 下可能挡住后来的短任务。<br>**[gap]** 整请求级抢占会丢历史或等大块状态搬运，也不能在生成中及时释放槽。<br>**[approach]** 用 skip-join MLFQ 在迭代边界抢占，按紧急度迁移 KV 并重叠后台搬运。<br>**[evidence]** NSDI 定稿图 11 的 ShareGPT/OPT 对照，在相同平均归一化请求时延下可承载 vLLM v0.6.1 的 2.1–6.1× 负载；对同后端 FastServe-FCFS 为 2–4×，但该对照同时关掉了抢占调度和主动换页。<br>**[takeaway]** 度量是每项任务的（排队+执行）端到端时延除以输出长度，再对请求取均值，并非真实 token 间隔；跨引擎还混入 C++ 路径和算子融合，分看队列与换页要读图 16、17。 [全文](https://www.usenix.org/system/files/nsdi26-wu-bingyang.pdf) |
