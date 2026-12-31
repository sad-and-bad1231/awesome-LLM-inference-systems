# MoE & Sparse Execution

[← Topics](README.md) · [← Home](../README.md)

**一次路由后，最慢的 rank 在等数据、算专家，还是处理填充行？**

| 阅读层 | MoE 与稀疏执行 |
|---|---|
| [工业实现](moe-sparse-execution/industry.md) | 沿上游源码找入口、选择条件与回退，再核对企业公开的实现。 |
| [组织与固定平台](moe-sparse-execution/platform.md) | 固定路由，重算每个 rank 的有效行、补齐行与收发矩阵。 |
| [研究问题与论文](moe-sparse-execution/papers/README.md) | 沿 6 个分册查同题对照、原始证据与外推边界。 |

[固定平台实验](moe-sparse-execution/platform.md#固定平台实验) · [同题对照](moe-sparse-execution/papers/README.md#同题对照) · [问题速查](moe-sparse-execution/papers/README.md#问题速查) · [上游](moe-sparse-execution/industry.md#open-source-ecosystem) · [企业实践](moe-sparse-execution/industry.md#industry-practice--engineering-developments)

## 旧链接索引

原有书签可从这里转到对应原文。

**工业实现**

- <a name="overview--principles"></a>[Overview & principles](moe-sparse-execution/industry.md#overview--principles)
- <a name="diagnose-a-slow-moe-layer"></a>[Diagnose a slow MoE layer](moe-sparse-execution/industry.md#diagnose-a-slow-moe-layer)
- <a name="open-source-ecosystem"></a>[Open-source ecosystem](moe-sparse-execution/industry.md#open-source-ecosystem)
- <a name="上游与跨平台资料"></a>[上游与跨平台资料](moe-sparse-execution/industry.md#上游与跨平台资料)
- <a name="热点能否解释慢层先做受控路由再恢复真实分布"></a>[热点能否解释慢层？先做受控路由，再恢复真实分布](moe-sparse-execution/industry.md#热点能否解释慢层先做受控路由再恢复真实分布)
- <a name="industry-practice--engineering-developments"></a>[Industry practice & engineering developments](moe-sparse-execution/industry.md#industry-practice--engineering-developments)
- <a name="a-measurement-recipe-for-unfamiliar-moe-bottlenecks"></a><a name="from-a-layer-trace-to-a-serving-claim"></a>[From a layer trace to a serving claim](moe-sparse-execution/industry.md#from-a-layer-trace-to-a-serving-claim)

**组织与固定平台**

- <a name="固定平台实验"></a>[固定平台实验](moe-sparse-execution/platform.md#固定平台实验)
- <a name="组织资源--公开-mod"></a>[组织资源 · 公开 MOD](moe-sparse-execution/platform.md#组织资源--公开-mod)

**研究问题与论文**

- <a name="research-directions-4"></a>[Research directions (4)](moe-sparse-execution/papers/README.md#research-directions-4)
- <a name="同题对照"></a>[同题对照](moe-sparse-execution/papers/README.md#同题对照)
- <a name="问题速查"></a>[问题速查](moe-sparse-execution/papers/README.md#问题速查)
- <a name="papers-91"></a><a name="papers-103"></a><a name="papers-113"></a><a name="papers-112"></a>[Papers (112)](moe-sparse-execution/papers/README.md#papers-112)

**Expert Routing & Communication**

- <a name="expert-routing--communication-22"></a><a name="expert-routing--communication-25"></a><a name="expert-routing--communication-26"></a>[Expert Routing & Communication (26)](moe-sparse-execution/papers/01-routing.md#expert-routing--communication-26)
- <a name="transport-topology-copies-and-buffer-layout"></a>[Transport topology, copies and buffer layout](moe-sparse-execution/papers/01-routing.md#transport-topology-copies-and-buffer-layout)
- <a name="传输拓扑与中间拷贝如何影响-dispatch"></a>[传输拓扑与中间拷贝如何影响 dispatch？](moe-sparse-execution/papers/01-routing.md#传输拓扑与中间拷贝如何影响-dispatch)
- <a name="readiness-overlapping-communication-and-tile-scheduling"></a>[Readiness, overlapping communication and tile scheduling](moe-sparse-execution/papers/01-routing.md#readiness-overlapping-communication-and-tile-scheduling)
- <a name="专家何时可以先算回传何时真正完成"></a>[专家何时可以先算、回传何时真正完成？](moe-sparse-execution/papers/01-routing.md#专家何时可以先算回传何时真正完成)
- <a name="grouped-gemm-shape-and-weight-streaming"></a>[Grouped GEMM shape and weight streaming](moe-sparse-execution/papers/01-routing.md#grouped-gemm-shape-and-weight-streaming)
- <a name="如何应对分组矩阵偏斜和权重流量"></a>[如何应对分组矩阵偏斜和权重流量？](moe-sparse-execution/papers/01-routing.md#如何应对分组矩阵偏斜和权重流量)
- <a name="communication-reduced-by-changing-the-model-or-activations"></a>[Communication reduced by changing the model or activations](moe-sparse-execution/papers/01-routing.md#communication-reduced-by-changing-the-model-or-activations)
- <a name="改变激活和连接能省掉哪些通信"></a>[改变激活和连接能省掉哪些通信？](moe-sparse-execution/papers/01-routing.md#改变激活和连接能省掉哪些通信)
- <a name="routing-changes-to-trade-quality-for-less-work"></a>[Routing changes to trade quality for less work](moe-sparse-execution/papers/01-routing.md#routing-changes-to-trade-quality-for-less-work)
- <a name="能否改变路由来换取容量或时延"></a>[能否改变路由来换取容量或时延？](moe-sparse-execution/papers/01-routing.md#能否改变路由来换取容量或时延)

**Placement, Balance & MoE Serving**

- <a name="placement-balance--moe-serving-16"></a><a name="placement-balance--moe-serving-20"></a><a name="placement-balance--moe-serving-27"></a><a name="placement-balance--moe-serving-26"></a>[Placement, Balance & MoE Serving (26)](moe-sparse-execution/papers/02-placement.md#placement-balance--moe-serving-26)
- <a name="replica-budget-and-hardware-aware-placement"></a>[Replica budget and hardware-aware placement](moe-sparse-execution/papers/02-placement.md#replica-budget-and-hardware-aware-placement)
- <a name="如何给热点分副本并匹配物理拓扑"></a>[如何给热点分副本并匹配物理拓扑？](moe-sparse-execution/papers/02-placement.md#如何给热点分副本并匹配物理拓扑)
- <a name="均衡目标该看每步负载还是活跃专家数"></a>[均衡目标该看每步负载还是活跃专家数？](moe-sparse-execution/papers/02-placement.md#均衡目标该看每步负载还是活跃专家数)
- <a name="capacity-planning-across-compute-and-memory-tiers"></a>[Capacity planning across compute and memory tiers](moe-sparse-execution/papers/02-placement.md#capacity-planning-across-compute-and-memory-tiers)
- <a name="容量规划如何联合考虑计算与存储层"></a>[容量规划如何联合考虑计算与存储层？](moe-sparse-execution/papers/02-placement.md#容量规划如何联合考虑计算与存储层)
- <a name="fast-demand-changes-and-live-relocation"></a>[Fast demand changes and live relocation](moe-sparse-execution/papers/02-placement.md#fast-demand-changes-and-live-relocation)
- <a name="用预测还是在途路由决定下一次搬迁"></a>[用预测还是在途路由决定下一次搬迁？](moe-sparse-execution/papers/02-placement.md#用预测还是在途路由决定下一次搬迁)
- <a name="负载已经倾斜时从哪里借权重和算力"></a>[负载已经倾斜时从哪里借权重和算力？](moe-sparse-execution/papers/02-placement.md#负载已经倾斜时从哪里借权重和算力)
- <a name="schedule-requests-and-layers-before-moving-weights"></a>[Schedule requests and layers before moving weights](moe-sparse-execution/papers/02-placement.md#schedule-requests-and-layers-before-moving-weights)
- <a name="能否通过重排请求避免移动专家"></a>[能否通过重排请求避免移动专家？](moe-sparse-execution/papers/02-placement.md#能否通过重排请求避免移动专家)
- <a name="changing-ep-membership-or-the-service-quality-budget"></a><a name="change-ep-membership-without-changing-the-model"></a>[Change EP membership without changing the model](moe-sparse-execution/papers/02-placement.md#change-ep-membership-without-changing-the-model)
- <a name="如何在线调整专家并行组成员"></a>[如何在线调整专家并行组成员？](moe-sparse-execution/papers/02-placement.md#如何在线调整专家并行组成员)

**Expert Offload & Heterogeneous Execution · 1/2**

- <a name="expert-offload--heterogeneous-execution-26"></a><a name="expert-offload--heterogeneous-execution-30"></a><a name="expert-offload--heterogeneous-execution-32"></a>[Expert Offload & Heterogeneous Execution (32)](moe-sparse-execution/papers/03-offload-1.md#expert-offload--heterogeneous-execution-32)
- <a name="cache-and-fetch-the-selected-expert-before-use"></a>[Cache and fetch the selected expert before use](moe-sparse-execution/papers/03-offload-1.md#cache-and-fetch-the-selected-expert-before-use)
- <a name="怎样预判下一批所需专家"></a>[怎样预判下一批所需专家？](moe-sparse-execution/papers/03-offload-1.md#怎样预判下一批所需专家)
- <a name="预取之后该保留哪些专家"></a>[预取之后该保留哪些专家？](moe-sparse-execution/papers/03-offload-1.md#预取之后该保留哪些专家)
- <a name="缺失专家怎样分批搬入并避免阻塞"></a>[缺失专家怎样分批搬入并避免阻塞？](moe-sparse-execution/papers/03-offload-1.md#缺失专家怎样分批搬入并避免阻塞)
- <a name="run-work-where-weights-are-or-overlap-cpu-and-gpu-phases"></a>[Run work where weights are, or overlap CPU and GPU phases](moe-sparse-execution/papers/03-offload-1.md#run-work-where-weights-are-or-overlap-cpu-and-gpu-phases)
- <a name="怎样按设备特性选择专家或子算子落点"></a>[怎样按设备特性选择专家或子算子落点？](moe-sparse-execution/papers/03-offload-1.md#怎样按设备特性选择专家或子算子落点)
- <a name="如何跨批或跨阶段重叠-cpu-与-gpu-工作"></a>[如何跨批或跨阶段重叠 CPU 与 GPU 工作？](moe-sparse-execution/papers/03-offload-1.md#如何跨批或跨阶段重叠-cpu-与-gpu-工作)
- <a name="give-expert-hbm-back-to-kv-and-recurrent-state"></a>[Give expert HBM back to KV and recurrent state](moe-sparse-execution/papers/03-offload-1.md#give-expert-hbm-back-to-kv-and-recurrent-state)
- <a name="如何从常驻专家中让出-kv-与循环状态空间"></a>[如何从常驻专家中让出 KV 与循环状态空间？](moe-sparse-execution/papers/03-offload-1.md#如何从常驻专家中让出-kv-与循环状态空间)

**Expert Offload & Heterogeneous Execution · 2/2**

- <a name="reduce-bytes-with-compression-or-change-the-executed-expert"></a>[Reduce bytes with compression or change the executed expert](moe-sparse-execution/papers/03-offload-2.md#reduce-bytes-with-compression-or-change-the-executed-expert)
- <a name="专家压缩与替代执行各自损失什么"></a>[专家压缩与替代执行各自损失什么？](moe-sparse-execution/papers/03-offload-2.md#专家压缩与替代执行各自损失什么)

**Sparse Attention & Conditional Compute · 1/2**

- <a name="sparse-attention--conditional-compute-28"></a>[Sparse Attention & Conditional Compute (28)](moe-sparse-execution/papers/04-sparse-1.md#sparse-attention--conditional-compute-28)
- <a name="long-prefill-reduce-pairwise-attention-without-paying-it-back-in-selection"></a>[Long prefill: reduce pairwise attention without paying it back in selection](moe-sparse-execution/papers/04-sparse-1.md#long-prefill-reduce-pairwise-attention-without-paying-it-back-in-selection)
- <a name="利用头模式或代理信号如何预选区域"></a>[利用头模式或代理信号如何预选区域？](moe-sparse-execution/papers/04-sparse-1.md#利用头模式或代理信号如何预选区域)
- <a name="如何以低代价筛块或筛-token-并真正跳算"></a>[如何以低代价筛块或筛 token 并真正跳算？](moe-sparse-execution/papers/04-sparse-1.md#如何以低代价筛块或筛-token-并真正跳算)
- <a name="decode-and-mixed-phases-read-fewer-kv-pages-or-amortize-their-selection"></a>[Decode and mixed phases: read fewer KV pages or amortize their selection](moe-sparse-execution/papers/04-sparse-1.md#decode-and-mixed-phases-read-fewer-kv-pages-or-amortize-their-selection)
- <a name="解码如何复用选页结果并减少历史读量"></a>[解码如何复用选页结果并减少历史读量？](moe-sparse-execution/papers/04-sparse-1.md#解码如何复用选页结果并减少历史读量)
- <a name="recover-omitted-attention-mass-or-make-host-resident-history-timely"></a><a name="estimate-the-attention-output-without-reading-all-values"></a>[Estimate the attention output without reading all values](moe-sparse-execution/papers/04-sparse-1.md#estimate-the-attention-output-without-reading-all-values)
- <a name="不读全部-value-如何估计输出"></a>[不读全部 value 如何估计输出？](moe-sparse-execution/papers/04-sparse-1.md#不读全部-value-如何估计输出)
- <a name="make-selected-host-kv-ready-before-use"></a>[Make selected host KV ready before use](moe-sparse-execution/papers/04-sparse-1.md#make-selected-host-kv-ready-before-use)
- <a name="主机-kv-如何赶上稀疏-attention"></a>[主机 KV 如何赶上稀疏 attention？](moe-sparse-execution/papers/04-sparse-1.md#主机-kv-如何赶上稀疏-attention)
- <a name="skip-ffn-channels-or-compress-experts-rather-than-select-history"></a><a name="select-or-prune-work-inside-the-ffn"></a>[Select or prune work inside the FFN](moe-sparse-execution/papers/04-sparse-1.md#select-or-prune-work-inside-the-ffn)
- <a name="ffn-的零值和低贡献通道能否转成批级跳算"></a>[FFN 的零值和低贡献通道能否转成批级跳算？](moe-sparse-execution/papers/04-sparse-1.md#ffn-的零值和低贡献通道能否转成批级跳算)

**Sparse Attention & Conditional Compute · 2/2**

- <a name="compress-expert-weights-before-inference"></a>[Compress expert weights before inference](moe-sparse-execution/papers/04-sparse-2.md#compress-expert-weights-before-inference)
- <a name="专家权重如何在推理前压缩"></a>[专家权重如何在推理前压缩？](moe-sparse-execution/papers/04-sparse-2.md#专家权重如何在推理前压缩)
- <a name="skip-whole-layers-or-prune-input-tokens-before-upper-layers"></a><a name="skip-layers-while-maintaining-serving-state"></a>[Skip layers while maintaining serving state](moe-sparse-execution/papers/04-sparse-2.md#skip-layers-while-maintaining-serving-state)
- <a name="跳过层以后如何维护服务状态"></a>[跳过层以后如何维护服务状态？](moe-sparse-execution/papers/04-sparse-2.md#跳过层以后如何维护服务状态)
- <a name="prune-tokens-before-the-upper-layers"></a>[Prune tokens before the upper layers](moe-sparse-execution/papers/04-sparse-2.md#prune-tokens-before-the-upper-layers)
- <a name="哪些-token-不再需要进入高层"></a>[哪些 token 不再需要进入高层？](moe-sparse-execution/papers/04-sparse-2.md#哪些-token-不再需要进入高层)
