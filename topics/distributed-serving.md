# Distributed & Disaggregated Serving

[← Topics](README.md) · [← Home](../README.md)

**拆开预填充和解码以后，在哪里预留空间，什么时候才允许读取 KV？**

| 阅读层 | 分布式与分离式服务 |
|---|---|
| [工业实现](distributed-serving/industry.md) | 沿上游源码找入口、选择条件与回退，再核对企业公开的实现。 |
| [组织与固定平台](distributed-serving/platform.md) | 按请求对齐预留、传输、就绪与准入，把交接间隙与稳态 ITL 分开。 |
| [研究问题与论文](distributed-serving/papers/README.md) | 沿 7 个分册查同题对照、原始证据与外推边界。 |

[固定平台实验](distributed-serving/platform.md#固定平台实验) · [同题对照](distributed-serving/papers/README.md#同题对照) · [问题速查](distributed-serving/papers/README.md#问题速查) · [上游](distributed-serving/industry.md#open-source-ecosystem) · [企业实践](distributed-serving/industry.md#industry-practice--engineering-developments)

## 旧链接索引

原有书签可从这里转到对应原文。

**工业实现**

- <a name="overview--principles"></a>[Overview & principles](distributed-serving/industry.md#overview--principles)
- <a name="locate-the-bottleneck-before-choosing-a-parallelism-strategy"></a>[Locate the bottleneck before choosing a parallelism strategy](distributed-serving/industry.md#locate-the-bottleneck-before-choosing-a-parallelism-strategy)
- <a name="open-source-ecosystem"></a>[Open-source ecosystem](distributed-serving/industry.md#open-source-ecosystem)
- <a name="上游与跨平台资料"></a>[上游与跨平台资料](distributed-serving/industry.md#上游与跨平台资料)
- <a name="follow-a-request-through-pd-route-reserve-transfer-admit"></a>[Follow a request through P/D: route, reserve, transfer, admit](distributed-serving/industry.md#follow-a-request-through-pd-route-reserve-transfer-admit)
- <a name="three-source-checks-group-membership-reservation-and-usable-state"></a>[Three source checks: group membership, reservation, and usable state](distributed-serving/industry.md#three-source-checks-group-membership-reservation-and-usable-state)
- <a name="切完上下文每个-rank-真有两段-query-可算吗"></a>[切完上下文，每个 rank 真有两段 query 可算吗？](distributed-serving/industry.md#切完上下文每个-rank-真有两段-query-可算吗)
- <a name="同叫-mooncake谁发起少传哪一块什么时候能释放"></a>[同叫 Mooncake，谁发起、少传哪一块、什么时候能释放？](distributed-serving/industry.md#同叫-mooncake谁发起少传哪一块什么时候能释放)
- <a name="industry-practice--engineering-developments"></a>[Industry practice & engineering developments](distributed-serving/industry.md#industry-practice--engineering-developments)
- <a name="what-is-open-and-which-part-of-serving-does-it-cover"></a>[What is open, and which part of serving does it cover?](distributed-serving/industry.md#what-is-open-and-which-part-of-serving-does-it-cover)
- <a name="deepseek-production-topology-parallelism-traffic-and-fleet-lifecycle"></a>[DeepSeek production topology: parallelism, traffic and fleet lifecycle](distributed-serving/industry.md#deepseek-production-topology-parallelism-traffic-and-fleet-lifecycle)
- <a name="多轮请求跑得更快是放行时机变了还是选对了副本"></a>[多轮请求跑得更快，是放行时机变了，还是选对了副本？](distributed-serving/industry.md#多轮请求跑得更快是放行时机变了还是选对了副本)

**组织与固定平台**

- <a name="固定平台实验"></a>[固定平台实验](distributed-serving/platform.md#固定平台实验)
- <a name="组织资源--公开-mod"></a>[组织资源 · 公开 MOD](distributed-serving/platform.md#组织资源--公开-mod)
- <a name="a-single-host-experiment-that-separates-bandwidth-from-capacity"></a>[A single-host experiment that separates bandwidth from capacity](distributed-serving/platform.md#a-single-host-experiment-that-separates-bandwidth-from-capacity)

**研究问题与论文**

- <a name="research-directions-5"></a>[Research directions (5)](distributed-serving/papers/README.md#research-directions-5)
- <a name="同题对照"></a>[同题对照](distributed-serving/papers/README.md#同题对照)
- <a name="问题速查"></a>[问题速查](distributed-serving/papers/README.md#问题速查)
- <a name="papers-146"></a><a name="papers-144"></a><a name="papers-150"></a><a name="papers-151"></a><a name="papers-152"></a><a name="papers-157"></a><a name="papers-163"></a><a name="papers-165"></a>[Papers (165)](distributed-serving/papers/README.md#papers-165)
- <a name="foundations"></a>[Foundations](distributed-serving/papers/README.md#foundations)
- <a name="surveys"></a>[Surveys](distributed-serving/papers/README.md#surveys)

**Parallelism & Scale-Up**

- <a name="parallelism--scale-up-29"></a><a name="parallelism--scale-up-26"></a><a name="parallelism--scale-up-27"></a>[Parallelism & Scale-Up (27)](distributed-serving/papers/01-parallelism.md#parallelism--scale-up-27)
- <a name="distribute-long-context-attention-and-manage-sequence-shards"></a>[Distribute long-context attention and manage sequence shards](distributed-serving/papers/01-parallelism.md#distribute-long-context-attention-and-manage-sequence-shards)
- <a name="如何沿序列切分长上下文并动态调节分片"></a>[如何沿序列切分长上下文并动态调节分片？](distributed-serving/papers/01-parallelism.md#如何沿序列切分长上下文并动态调节分片)
- <a name="keep-pipeline-stages-and-microbatches-busy"></a>[Keep pipeline stages and microbatches busy](distributed-serving/papers/01-parallelism.md#keep-pipeline-stages-and-microbatches-busy)
- <a name="流水线微批如何减少阶段空泡"></a>[流水线微批如何减少阶段空泡？](distributed-serving/papers/01-parallelism.md#流水线微批如何减少阶段空泡)
- <a name="change-parallel-layouts-without-paying-a-full-restart"></a>[Change parallel layouts without paying a full restart](distributed-serving/papers/01-parallelism.md#change-parallel-layouts-without-paying-a-full-restart)
- <a name="怎样在线切换并行布局而不做完整重启"></a>[怎样在线切换并行布局而不做完整重启？](distributed-serving/papers/01-parallelism.md#怎样在线切换并行布局而不做完整重启)
- <a name="reduce-tp-communication-or-map-execution-onto-the-fabric"></a>[Reduce TP communication or map execution onto the fabric](distributed-serving/papers/01-parallelism.md#reduce-tp-communication-or-map-execution-onto-the-fabric)
- <a name="如何减少张量并行通信或匹配互连"></a>[如何减少张量并行通信或匹配互连？](distributed-serving/papers/01-parallelism.md#如何减少张量并行通信或匹配互连)
- <a name="pipeline-streaming-video-across-devices"></a>[Pipeline streaming video across devices](distributed-serving/papers/01-parallelism.md#pipeline-streaming-video-across-devices)
- <a name="transfer-engineering-lessons-from-deployments-and-composed-workloads"></a><a name="真实部署和组合工作负载改变了哪些并行假设"></a><a name="视频流水提高帧率时首帧也会更早吗"></a>[视频流水提高帧率时，首帧也会更早吗？](distributed-serving/papers/01-parallelism.md#视频流水提高帧率时首帧也会更早吗)

**Disaggregated Compute Stages · 1/2**

- <a name="disaggregated-compute-stages-33"></a><a name="disaggregated-compute-stages-34"></a><a name="disaggregated-compute-stages-38"></a><a name="disaggregated-compute-stages-41"></a><a name="disaggregated-compute-stages-42"></a>[Disaggregated Compute Stages (42)](distributed-serving/papers/02-disaggregation-1.md#disaggregated-compute-stages-42)
- <a name="isolate-prefill-and-decode-without-freezing-capacity"></a>[Isolate prefill and decode without freezing capacity](distributed-serving/papers/02-disaggregation-1.md#isolate-prefill-and-decode-without-freezing-capacity)
- <a name="跨池路由怎样平衡隔离和-kv-交接"></a>[跨池路由怎样平衡隔离和 KV 交接？](distributed-serving/papers/02-disaggregation-1.md#跨池路由怎样平衡隔离和-kv-交接)
- <a name="同设备或可切换实例如何隔离不同阶段"></a>[同设备或可切换实例如何隔离不同阶段？](distributed-serving/papers/02-disaggregation-1.md#同设备或可切换实例如何隔离不同阶段)
- <a name="separate-attention-from-expert-or-other-compute"></a>[Separate attention from expert or other compute](distributed-serving/papers/02-disaggregation-1.md#separate-attention-from-expert-or-other-compute)
- <a name="attention-与专家分开后如何聚合和流水"></a>[attention 与专家分开后如何聚合和流水？](distributed-serving/papers/02-disaggregation-1.md#attention-与专家分开后如何聚合和流水)
- <a name="attention-能否单独调度以及利用率怎样估算"></a>[attention 能否单独调度以及利用率怎样估算？](distributed-serving/papers/02-disaggregation-1.md#attention-能否单独调度以及利用率怎样估算)
- <a name="keep-a-multi-turn-session-near-its-usable-state"></a>[Keep a multi-turn session near its usable state](distributed-serving/papers/02-disaggregation-1.md#keep-a-multi-turn-session-near-its-usable-state)
- <a name="多轮请求该跟随原状态还是搬迁"></a>[多轮请求该跟随原状态还是搬迁？](distributed-serving/papers/02-disaggregation-1.md#多轮请求该跟随原状态还是搬迁)
- <a name="跨智能体交接怎样修复不兼容的-kv"></a>[跨智能体交接怎样修复不兼容的 KV？](distributed-serving/papers/02-disaggregation-1.md#跨智能体交接怎样修复不兼容的-kv)
- <a name="share-workers-across-models-adapters-or-cold-weights"></a>[Share workers across models, adapters or cold weights](distributed-serving/papers/02-disaggregation-1.md#share-workers-across-models-adapters-or-cold-weights)
- <a name="多模型和-lora-如何共用阶段资源"></a>[多模型和 LoRA 如何共用阶段资源？](distributed-serving/papers/02-disaggregation-1.md#多模型和-lora-如何共用阶段资源)

**Disaggregated Compute Stages · 2/2**

- <a name="separate-encoders-and-modality-specific-generation-stages"></a>[Separate encoders and modality-specific generation stages](distributed-serving/papers/02-disaggregation-2.md#separate-encoders-and-modality-specific-generation-stages)
- <a name="编码和生成分别需要多少副本与并发"></a>[编码和生成分别需要多少副本与并发？](distributed-serving/papers/02-disaggregation-2.md#编码和生成分别需要多少副本与并发)
- <a name="如何表达多模态阶段图并传递中间结果"></a>[如何表达多模态阶段图并传递中间结果？](distributed-serving/papers/02-disaggregation-2.md#如何表达多模态阶段图并传递中间结果)
- <a name="map-speculative-or-diffusion-work-onto-stages"></a>[Map speculative or diffusion work onto stages](distributed-serving/papers/02-disaggregation-2.md#map-speculative-or-diffusion-work-onto-stages)
- <a name="如何把投机或扩散的工作放到不同阶段"></a>[如何把投机或扩散的工作放到不同阶段？](distributed-serving/papers/02-disaggregation-2.md#如何把投机或扩散的工作放到不同阶段)

**KV Transfer & Communication**

- <a name="kv-transfer--communication-27"></a><a name="kv-transfer--communication-28"></a><a name="kv-transfer--communication-32"></a><a name="kv-transfer--communication-33"></a>[KV Transfer & Communication (33)](distributed-serving/papers/03-transfer.md#kv-transfer--communication-33)
- <a name="pd-交接前缀恢复与迁移"></a>[P/D 交接、前缀恢复与迁移](distributed-serving/papers/03-transfer.md#pd-交接前缀恢复与迁移)
- <a name="怎样缩短交接迁移与前缀恢复的暴露等待"></a>[怎样缩短交接、迁移与前缀恢复的暴露等待？](distributed-serving/papers/03-transfer.md#怎样缩短交接迁移与前缀恢复的暴露等待)
- <a name="远端显存与活跃-kv-访问"></a>[远端显存与活跃 KV 访问](distributed-serving/papers/03-transfer.md#远端显存与活跃-kv-访问)
- <a name="远端显存能否支撑活跃历史的逐步读取"></a>[远端显存能否支撑活跃历史的逐步读取？](distributed-serving/papers/03-transfer.md#远端显存能否支撑活跃历史的逐步读取)
- <a name="传输原语网卡与-pcie-容量"></a>[传输原语、网卡与 PCIe 容量](distributed-serving/papers/03-transfer.md#传输原语网卡与-pcie-容量)
- <a name="传输原语网卡还是-pcie-先饱和"></a>[传输原语、网卡还是 PCIe 先饱和？](distributed-serving/papers/03-transfer.md#传输原语网卡还是-pcie-先饱和)
- <a name="collective算子重叠与网络聚合"></a>[Collective、算子重叠与网络聚合](distributed-serving/papers/03-transfer.md#collective算子重叠与网络聚合)
- <a name="集合通信怎样传达就绪并缩短同步"></a>[集合通信怎样传达就绪并缩短同步？](distributed-serving/papers/03-transfer.md#集合通信怎样传达就绪并缩短同步)
- <a name="能否通过融合改序或网络聚合隐藏通信"></a>[能否通过融合、改序或网络聚合隐藏通信？](distributed-serving/papers/03-transfer.md#能否通过融合改序或网络聚合隐藏通信)

**Fleet Scaling & Reliability · 1/2**

- <a name="fleet-scaling--reliability-30"></a><a name="fleet-scaling--reliability-31"></a><a name="fleet-scaling--reliability-32"></a><a name="fleet-scaling--reliability-33"></a>[Fleet Scaling & Reliability (33)](distributed-serving/papers/04-fleet-1.md#fleet-scaling--reliability-33)
- <a name="权重执行图与副本冷启动"></a>[权重、执行图与副本冷启动](distributed-serving/papers/04-fleet-1.md#权重执行图与副本冷启动)
- <a name="怎样让权重与执行图尽快进入可服务状态"></a>[怎样让权重与执行图尽快进入可服务状态？](distributed-serving/papers/04-fleet-1.md#怎样让权重与执行图尽快进入可服务状态)
- <a name="集群容量放置与成本控制"></a>[集群容量、放置与成本控制](distributed-serving/papers/04-fleet-1.md#集群容量放置与成本控制)
- <a name="集群怎样按成本功耗和资源可用性放置请求"></a>[集群怎样按成本、功耗和资源可用性放置请求？](distributed-serving/papers/04-fleet-1.md#集群怎样按成本功耗和资源可用性放置请求)
- <a name="请求连续性迁移和局部故障"></a>[请求连续性、迁移和局部故障](distributed-serving/papers/04-fleet-1.md#请求连续性迁移和局部故障)
- <a name="如何保存和迁移已提交的请求状态"></a>[如何保存和迁移已提交的请求状态？](distributed-serving/papers/04-fleet-1.md#如何保存和迁移已提交的请求状态)
- <a name="如何缩短进程恢复与备用实例接管时间"></a>[如何缩短进程恢复与备用实例接管时间？](distributed-serving/papers/04-fleet-1.md#如何缩短进程恢复与备用实例接管时间)
- <a name="部分-rank-故障后怎样修复通信和并行组"></a>[部分 rank 故障后怎样修复通信和并行组？](distributed-serving/papers/04-fleet-1.md#部分-rank-故障后怎样修复通信和并行组)

**Fleet Scaling & Reliability · 2/2**

- <a name="相邻系统agent-外部状态与-rl-权重分发"></a>[相邻系统：Agent 外部状态与 RL 权重分发](distributed-serving/papers/04-fleet-2.md#相邻系统agent-外部状态与-rl-权重分发)
- <a name="外部环境状态和策略权重怎样在集群中流动"></a>[外部环境状态和策略权重怎样在集群中流动？](distributed-serving/papers/04-fleet-2.md#外部环境状态和策略权重怎样在集群中流动)

**Heterogeneous & Edge Serving**

- <a name="heterogeneous--edge-serving-27"></a><a name="heterogeneous--edge-serving-28"></a><a name="heterogeneous--edge-serving-29"></a><a name="heterogeneous--edge-serving-30"></a>[Heterogeneous & Edge Serving (30)](distributed-serving/papers/05-heterogeneous.md#heterogeneous--edge-serving-30)
- <a name="异构集群放置pd-配比与跨芯片-kv-交接"></a>[异构集群放置、P/D 配比与跨芯片 KV 交接](distributed-serving/papers/05-heterogeneous.md#异构集群放置pd-配比与跨芯片-kv-交接)
- <a name="异构芯片怎样匹配阶段与-kv-布局"></a>[异构芯片怎样匹配阶段与 KV 布局？](distributed-serving/papers/05-heterogeneous.md#异构芯片怎样匹配阶段与-kv-布局)
- <a name="端侧内存不足时的-cpugpu-联合执行"></a>[端侧内存不足时的 CPU/GPU 联合执行](distributed-serving/papers/05-heterogeneous.md#端侧内存不足时的-cpugpu-联合执行)
- <a name="cpu-分担哪些计算才能覆盖数据传输"></a>[CPU 分担哪些计算才能覆盖数据传输？](distributed-serving/papers/05-heterogeneous.md#cpu-分担哪些计算才能覆盖数据传输)
- <a name="按神经元层张量还是页安排驻留"></a>[按神经元、层、张量还是页安排驻留？](distributed-serving/papers/05-heterogeneous.md#按神经元层张量还是页安排驻留)
- <a name="边云协作与移动-soc-运行时"></a>[边云协作与移动 SoC 运行时](distributed-serving/papers/05-heterogeneous.md#边云协作与移动-soc-运行时)
- <a name="移动-soc-如何按硬件状态决定执行路径"></a>[移动 SoC 如何按硬件状态决定执行路径？](distributed-serving/papers/05-heterogeneous.md#移动-soc-如何按硬件状态决定执行路径)
- <a name="多设备协作如何处理提案通信和共享历史"></a>[多设备协作如何处理提案、通信和共享历史？](distributed-serving/papers/05-heterogeneous.md#多设备协作如何处理提案通信和共享历史)
- <a name="非常规硬件与算子级分片"></a>[非常规硬件与算子级分片](distributed-serving/papers/05-heterogeneous.md#非常规硬件与算子级分片)
- <a name="非常规硬件如何切分算子与解码工作"></a>[非常规硬件如何切分算子与解码工作？](distributed-serving/papers/05-heterogeneous.md#非常规硬件如何切分算子与解码工作)
