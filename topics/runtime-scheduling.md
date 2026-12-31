# Runtime & Scheduling

[← Topics](README.md) · [← Home](../README.md)

**同样的调度 token 预算，为什么一次能按时出字，另一次会排队？**

| 阅读层 | 运行时与调度 |
|---|---|
| [工业实现](runtime-scheduling/industry.md) | 沿上游源码找入口、选择条件与回退，再核对企业公开的实现。 |
| [组织与固定平台](runtime-scheduling/platform.md) | 在同一到达序列上对齐入队、调度、图档位和实际出字时间。 |
| [研究问题与论文](runtime-scheduling/papers/README.md) | 沿 10 个分册查同题对照、原始证据与外推边界。 |

[固定平台实验](runtime-scheduling/platform.md#固定平台实验) · [同题对照](runtime-scheduling/papers/README.md#同题对照) · [问题速查](runtime-scheduling/papers/README.md#问题速查) · [上游](runtime-scheduling/industry.md#open-source-ecosystem) · [企业实践](runtime-scheduling/industry.md#industry-practice--engineering-developments)

## 旧链接索引

原有书签可从这里转到对应原文。

**工业实现**

- <a name="overview--principles"></a>[Overview & principles](runtime-scheduling/industry.md#overview--principles)
- <a name="open-source-ecosystem"></a>[Open-source ecosystem](runtime-scheduling/industry.md#open-source-ecosystem)
- <a name="上游与跨平台资料"></a>[上游与跨平台资料](runtime-scheduling/industry.md#上游与跨平台资料)
- <a name="upstream-implementation"></a>[Upstream implementation](runtime-scheduling/industry.md#upstream-implementation)
- <a name="source-lab-follow-a-batch-not-just-the-token-budget"></a>[Source lab: follow a batch, not just the token budget](runtime-scheduling/industry.md#source-lab-follow-a-batch-not-just-the-token-budget)
- <a name="industry-practice--engineering-developments"></a>[Industry practice & engineering developments](runtime-scheduling/industry.md#industry-practice--engineering-developments)
- <a name="execution-graphs-and-hostdevice-coordination"></a>[Execution graphs and host–device coordination](runtime-scheduling/industry.md#execution-graphs-and-hostdevice-coordination)

**组织与固定平台**

- <a name="固定平台实验"></a>[固定平台实验](runtime-scheduling/platform.md#固定平台实验)
- <a name="组织资源--公开-mod"></a>[组织资源 · 公开 MOD](runtime-scheduling/platform.md#组织资源--公开-mod)

**研究问题与论文**

- <a name="research-directions-6"></a>[Research directions (6)](runtime-scheduling/papers/README.md#research-directions-6)
- <a name="同题对照"></a>[同题对照](runtime-scheduling/papers/README.md#同题对照)
- <a name="问题速查"></a>[问题速查](runtime-scheduling/papers/README.md#问题速查)
- <a name="papers-166"></a><a name="papers-177"></a><a name="papers-188"></a><a name="papers-190"></a>[Papers (190)](runtime-scheduling/papers/README.md#papers-190)
- <a name="foundations"></a>[Foundations](runtime-scheduling/papers/README.md#foundations)

**Batching, Queues & SLOs · 1/3**

- <a name="batching-queues--slos-46"></a><a name="batching-queues--slos-49"></a><a name="batching-queues--slos-53"></a><a name="batching-queues--slos-55"></a><a name="batching-queues--slos-56"></a>[Batching, Queues & SLOs (56)](runtime-scheduling/papers/01-batching-1.md#batching-queues--slos-56)
- <a name="b1-queue-delay-deadline-and-starvation"></a>[B1 Queue delay, deadline and starvation](runtime-scheduling/papers/01-batching-1.md#b1-queue-delay-deadline-and-starvation)
- <a name="如何分配逐步余量避免断流"></a>[如何分配逐步余量避免断流？](runtime-scheduling/papers/01-batching-1.md#如何分配逐步余量避免断流)
- <a name="如何把截止期或服务率化为队列优先级"></a>[如何把截止期或服务率化为队列优先级？](runtime-scheduling/papers/01-batching-1.md#如何把截止期或服务率化为队列优先级)
- <a name="长度未知时怎样估计未来占用"></a>[长度未知时怎样估计未来占用？](runtime-scheduling/papers/01-batching-1.md#长度未知时怎样估计未来占用)
- <a name="怎样在优先短作业时保护老请求"></a>[怎样在优先短作业时保护老请求？](runtime-scheduling/papers/01-batching-1.md#怎样在优先短作业时保护老请求)

**Batching, Queues & SLOs · 2/3**

- <a name="b2-step-interference-execution-shape-and-host-gaps"></a>[B2 Step interference, execution shape and host gaps](runtime-scheduling/papers/01-batching-2.md#b2-step-interference-execution-shape-and-host-gaps)
- <a name="如何切分-prompt-和批预算减少相互阻塞"></a>[如何切分 prompt 和批预算减少相互阻塞？](runtime-scheduling/papers/01-batching-2.md#如何切分-prompt-和批预算减少相互阻塞)
- <a name="在线与离线请求如何共享空档并守住各自时限"></a>[在线与离线请求如何共享空档并守住各自时限？](runtime-scheduling/papers/01-batching-2.md#在线与离线请求如何共享空档并守住各自时限)
- <a name="在层边界或批之间让出执行权能省多少等待"></a>[在层边界或批之间让出执行权能省多少等待？](runtime-scheduling/papers/01-batching-2.md#在层边界或批之间让出执行权能省多少等待)
- <a name="分词约束和主机处理何时进入关键路径"></a>[分词、约束和主机处理何时进入关键路径？](runtime-scheduling/papers/01-batching-2.md#分词约束和主机处理何时进入关键路径)
- <a name="音频与有状态生成怎样按就绪时间推进"></a>[音频与有状态生成怎样按就绪时间推进？](runtime-scheduling/papers/01-batching-2.md#音频与有状态生成怎样按就绪时间推进)
- <a name="去噪或循环深度变化时如何重组批次"></a>[去噪或循环深度变化时如何重组批次？](runtime-scheduling/papers/01-batching-2.md#去噪或循环深度变化时如何重组批次)

**Batching, Queues & SLOs · 3/3**

- <a name="b3-batch-formation-locality-and-offline-work"></a>[B3 Batch formation, locality and offline work](runtime-scheduling/papers/01-batching-3.md#b3-batch-formation-locality-and-offline-work)
- <a name="怎样通过重排共享输入或公共祖先"></a>[怎样通过重排共享输入或公共祖先？](runtime-scheduling/papers/01-batching-3.md#怎样通过重排共享输入或公共祖先)
- <a name="怎样按缓存占用与长度形成可执行批"></a>[怎样按缓存占用与长度形成可执行批？](runtime-scheduling/papers/01-batching-3.md#怎样按缓存占用与长度形成可执行批)
- <a name="离线多阶段和迭代任务如何协调资源"></a>[离线、多阶段和迭代任务如何协调资源？](runtime-scheduling/papers/01-batching-3.md#离线多阶段和迭代任务如何协调资源)

**Routing & Load Balancing**

- <a name="routing--load-balancing-20"></a><a name="routing--load-balancing-21"></a><a name="routing--load-balancing-23"></a><a name="routing--load-balancing-24"></a>[Routing & Load Balancing (24)](runtime-scheduling/papers/02-routing.md#routing--load-balancing-24)
- <a name="r1-replica-placement-and-active-decode-imbalance"></a>[R1 Replica placement and active decode imbalance](runtime-scheduling/papers/02-routing.md#r1-replica-placement-and-active-decode-imbalance)
- <a name="怎样纠正在途工作与容量失衡"></a>[怎样纠正在途工作与容量失衡？](runtime-scheduling/papers/02-routing.md#怎样纠正在途工作与容量失衡)
- <a name="如何同时计入缓存位置就绪和队列"></a>[如何同时计入缓存位置、就绪和队列？](runtime-scheduling/papers/02-routing.md#如何同时计入缓存位置就绪和队列)
- <a name="怎样用请求状态预测副本执行成本"></a>[怎样用请求状态预测副本执行成本？](runtime-scheduling/papers/02-routing.md#怎样用请求状态预测副本执行成本)
- <a name="r2-model-choice-cascades-and-cross-region-dispatch"></a>[R2 Model choice, cascades and cross-region dispatch](runtime-scheduling/papers/02-routing.md#r2-model-choice-cascades-and-cross-region-dispatch)
- <a name="多模型与级联如何权衡质量和拥塞"></a>[多模型与级联如何权衡质量和拥塞？](runtime-scheduling/papers/02-routing.md#多模型与级联如何权衡质量和拥塞)
- <a name="跨节点与地域如何使用不完整的全局信息"></a>[跨节点与地域如何使用不完整的全局信息？](runtime-scheduling/papers/02-routing.md#跨节点与地域如何使用不完整的全局信息)

**P/D Allocation & Autoscaling**

- <a name="pd-allocation--autoscaling-24"></a><a name="pd-allocation--autoscaling-25"></a>[P/D Allocation & Autoscaling (25)](runtime-scheduling/papers/03-autoscaling.md#pd-allocation--autoscaling-25)
- <a name="p1-prefilldecode-co-location-interference-and-role-partition"></a>[P1 Prefill/decode co-location, interference and role partition](runtime-scheduling/papers/03-autoscaling.md#p1-prefilldecode-co-location-interference-and-role-partition)
- <a name="何时允许两个阶段临时共用容量"></a>[何时允许两个阶段临时共用容量？](runtime-scheduling/papers/03-autoscaling.md#何时允许两个阶段临时共用容量)
- <a name="怎样分配设备内部执行资源"></a>[怎样分配设备内部执行资源？](runtime-scheduling/papers/03-autoscaling.md#怎样分配设备内部执行资源)
- <a name="请求形状与硬件差异怎样影响阶段放置"></a>[请求形状与硬件差异怎样影响阶段放置？](runtime-scheduling/papers/03-autoscaling.md#请求形状与硬件差异怎样影响阶段放置)
- <a name="p2-fleet-capacity-provisioning-and-scaling"></a>[P2 Fleet capacity, provisioning and scaling](runtime-scheduling/papers/03-autoscaling.md#p2-fleet-capacity-provisioning-and-scaling)
- <a name="怎样跟随流量扩缩并回收闲置资源"></a>[怎样跟随流量扩缩并回收闲置资源？](runtime-scheduling/papers/03-autoscaling.md#怎样跟随流量扩缩并回收闲置资源)
- <a name="怎样用画像或搜索确定部署组合"></a>[怎样用画像或搜索确定部署组合？](runtime-scheduling/papers/03-autoscaling.md#怎样用画像或搜索确定部署组合)
- <a name="成本隔离和功耗约束怎样进入容量决策"></a>[成本、隔离和功耗约束怎样进入容量决策？](runtime-scheduling/papers/03-autoscaling.md#成本隔离和功耗约束怎样进入容量决策)

**Preemption & Multi-Tenancy**

- <a name="preemption--multi-tenancy-32"></a><a name="preemption--multi-tenancy-29"></a>[Preemption & Multi-Tenancy (29)](runtime-scheduling/papers/04-preemption.md#preemption--multi-tenancy-29)
- <a name="m1-yield-evict-or-resume-under-contention"></a>[M1 Yield, evict or resume under contention](runtime-scheduling/papers/04-preemption.md#m1-yield-evict-or-resume-under-contention)
- <a name="资源紧张时暂停谁保留什么如何恢复"></a>[资源紧张时暂停谁、保留什么、如何恢复？](runtime-scheduling/papers/04-preemption.md#资源紧张时暂停谁保留什么如何恢复)
- <a name="m2-keep-the-right-weights-and-adapters-resident"></a>[M2 Keep the right weights and adapters resident](runtime-scheduling/papers/04-preemption.md#m2-keep-the-right-weights-and-adapters-resident)
- <a name="适配器冷加载与跨租户合批如何兼顾"></a>[适配器冷加载与跨租户合批如何兼顾？](runtime-scheduling/papers/04-preemption.md#适配器冷加载与跨租户合批如何兼顾)
- <a name="多模型怎样共享常驻参数和显存"></a>[多模型怎样共享常驻参数和显存？](runtime-scheduling/papers/04-preemption.md#多模型怎样共享常驻参数和显存)
- <a name="允许替换降精度或共享组件时如何守住质量"></a>[允许替换、降精度或共享组件时如何守住质量？](runtime-scheduling/papers/04-preemption.md#允许替换降精度或共享组件时如何守住质量)
- <a name="m3-protect-co-tenants-and-share-heterogeneous-resources"></a>[M3 Protect co-tenants and share heterogeneous resources](runtime-scheduling/papers/04-preemption.md#m3-protect-co-tenants-and-share-heterogeneous-resources)
- <a name="怎样限制低优先级任务对设备的占用"></a><a name="后台工作在哪个边界让出设备才能保住前台时限"></a>[后台工作在哪个边界让出设备才能保住前台时限？](runtime-scheduling/papers/04-preemption.md#后台工作在哪个边界让出设备才能保住前台时限)
- <a name="训练游戏和推理共驻时怎样利用空档"></a><a name="推理每步还能容纳多少训练工作"></a>[推理每步还能容纳多少训练工作？](runtime-scheduling/papers/04-preemption.md#推理每步还能容纳多少训练工作)
- <a name="怎样分配异构算力和带宽避免干扰"></a>[怎样分配异构算力和带宽避免干扰？](runtime-scheduling/papers/04-preemption.md#怎样分配异构算力和带宽避免干扰)

**Power & Energy Efficiency**

- <a name="power--energy-efficiency-11"></a><a name="power--energy-efficiency-13"></a><a name="power--energy-efficiency-12"></a>[Power & Energy Efficiency (12)](runtime-scheduling/papers/05-energy.md#power--energy-efficiency-12)
- <a name="e1-server-accelerator-power-and-energy-under-slo"></a>[E1 Server accelerator power and energy under SLO](runtime-scheduling/papers/05-energy.md#e1-server-accelerator-power-and-energy-under-slo)
- <a name="怎样分别控制峰值功率和单位有效输出能耗"></a>[怎样分别控制峰值功率和单位有效输出能耗？](runtime-scheduling/papers/05-energy.md#怎样分别控制峰值功率和单位有效输出能耗)
- <a name="怎样在保障输出节奏的同时减少整批能耗"></a>[怎样在保障输出节奏的同时减少整批能耗？](runtime-scheduling/papers/05-energy.md#怎样在保障输出节奏的同时减少整批能耗)
- <a name="e2-mobile-clocks-thermal-limits-and-workload-quality"></a>[E2 Mobile clocks, thermal limits and workload quality](runtime-scheduling/papers/05-energy.md#e2-mobile-clocks-thermal-limits-and-workload-quality)
- <a name="移动端如何在热限制下维持时延和质量"></a>[移动端如何在热限制下维持时延和质量？](runtime-scheduling/papers/05-energy.md#移动端如何在热限制下维持时延和质量)

**Agent & Workflow Serving · 1/3**

- <a name="agent--workflow-serving-33"></a><a name="agent--workflow-serving-39"></a><a name="agent--workflow-serving-44"></a>[Agent & Workflow Serving (44)](runtime-scheduling/papers/06-agent-1.md#agent--workflow-serving-44)
- <a name="w1-workflow-dag-api-contract-and-execution-order"></a>[W1 Workflow DAG, API contract and execution order](runtime-scheduling/papers/06-agent-1.md#w1-workflow-dag-api-contract-and-execution-order)
- <a name="引擎需要应用暴露哪些因果依赖"></a>[引擎需要应用暴露哪些因果依赖？](runtime-scheduling/papers/06-agent-1.md#引擎需要应用暴露哪些因果依赖)
- <a name="怎样对整个程序调度预测后继并保障公平"></a>[怎样对整个程序调度、预测后继并保障公平？](runtime-scheduling/papers/06-agent-1.md#怎样对整个程序调度预测后继并保障公平)

**Agent & Workflow Serving · 2/3**

- <a name="w2-tool-return-downstream-readiness-and-session-pressure"></a>[W2 Tool return, downstream readiness and session pressure](runtime-scheduling/papers/06-agent-2.md#w2-tool-return-downstream-readiness-and-session-pressure)
- <a name="如何在等待期间提前做下游工作"></a>[如何在等待期间提前做下游工作？](runtime-scheduling/papers/06-agent-2.md#如何在等待期间提前做下游工作)
- <a name="工具回返如何影响任务放置与执行顺序"></a>[工具回返如何影响任务放置与执行顺序？](runtime-scheduling/papers/06-agent-2.md#工具回返如何影响任务放置与执行顺序)
- <a name="突发结束后为什么仍会反复重算"></a>[突发结束后为什么仍会反复重算？](runtime-scheduling/papers/06-agent-2.md#突发结束后为什么仍会反复重算)
- <a name="如何限制活跃会话避免缓存拥塞扩散"></a>[如何限制活跃会话避免缓存拥塞扩散？](runtime-scheduling/papers/06-agent-2.md#如何限制活跃会话避免缓存拥塞扩散)
- <a name="w3-retrieval-generation-and-quality-constrained-placement"></a>[W3 Retrieval, generation and quality-constrained placement](runtime-scheduling/papers/06-agent-2.md#w3-retrieval-generation-and-quality-constrained-placement)
- <a name="检索重排与生成怎样共享资源并守住答案质量"></a>[检索、重排与生成怎样共享资源并守住答案质量？](runtime-scheduling/papers/06-agent-2.md#检索重排与生成怎样共享资源并守住答案质量)
- <a name="工作流与模型池如何一起适应负载变化"></a>[工作流与模型池如何一起适应负载变化？](runtime-scheduling/papers/06-agent-2.md#工作流与模型池如何一起适应负载变化)

**Agent & Workflow Serving · 3/3**

- <a name="w4-edge-workflow-and-changed-application-state"></a>[W4 Edge workflow and changed application state](runtime-scheduling/papers/06-agent-3.md#w4-edge-workflow-and-changed-application-state)
- <a name="端侧动作语音和持续变化输入如何改变调度"></a>[端侧动作、语音和持续变化输入如何改变调度？](runtime-scheduling/papers/06-agent-3.md#端侧动作语音和持续变化输入如何改变调度)
