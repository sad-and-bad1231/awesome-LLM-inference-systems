# Kernels & Compilers

[← Topics](README.md) · [← Home](../README.md)

**一条 attention 调用如何选中具体后端，编译和图回放又省了哪部分工作？**

| 阅读层 | 算子与编译 |
|---|---|
| [工业实现](kernels-compilers/industry.md) | 沿上游源码找入口、选择条件与回退，再核对企业公开的实现。 |
| [组织与固定平台](kernels-compilers/platform.md) | 锁定输入、图档位和布局，记录算子名、回退原因与数值误差。 |
| [研究问题与论文](kernels-compilers/papers/README.md) | 沿 8 个分册查同题对照、原始证据与外推边界。 |

[固定平台实验](kernels-compilers/platform.md#固定平台实验) · [同题对照](kernels-compilers/papers/README.md#同题对照) · [问题速查](kernels-compilers/papers/README.md#问题速查) · [上游](kernels-compilers/industry.md#open-source-ecosystem) · [企业实践](kernels-compilers/industry.md#industry-practice--engineering-developments)

## 旧链接索引

原有书签可从这里转到对应原文。

**工业实现**

- <a name="overview--principles"></a>[Overview & principles](kernels-compilers/industry.md#overview--principles)
- <a name="open-source-ecosystem"></a>[Open-source ecosystem](kernels-compilers/industry.md#open-source-ecosystem)
- <a name="上游与跨平台资料"></a>[上游与跨平台资料](kernels-compilers/industry.md#上游与跨平台资料)
- <a name="trace-the-dispatch-before-optimizing-a-kernel"></a>[Trace the dispatch before optimizing a kernel](kernels-compilers/industry.md#trace-the-dispatch-before-optimizing-a-kernel)
- <a name="少做一次准备还是换了一个算子"></a>[少做一次准备，还是换了一个算子？](kernels-compilers/industry.md#少做一次准备还是换了一个算子)
- <a name="industry-practice--engineering-developments"></a>[Industry practice & engineering developments](kernels-compilers/industry.md#industry-practice--engineering-developments)
- <a name="tile-level-compilation-and-native-kernel-jit"></a>[Tile-level compilation and native kernel JIT](kernels-compilers/industry.md#tile-level-compilation-and-native-kernel-jit)
- <a name="kernel-agents-goal-only-vs-kda-vs-compiler-agent-co-design"></a>[Kernel agents: goal-only vs. KDA vs. compiler-agent co-design](kernels-compilers/industry.md#kernel-agents-goal-only-vs-kda-vs-compiler-agent-co-design)

**组织与固定平台**

- <a name="固定平台实验"></a>[固定平台实验](kernels-compilers/platform.md#固定平台实验)
- <a name="组织资源--公开-mod"></a>[组织资源 · 公开 MOD](kernels-compilers/platform.md#组织资源--公开-mod)

**研究问题与论文**

- <a name="research-directions-6"></a>[Research directions (6)](kernels-compilers/papers/README.md#research-directions-6)
- <a name="research-literature--core-reading-routes"></a>[Research literature — core reading routes](kernels-compilers/papers/README.md#research-literature--core-reading-routes)
- <a name="同题对照"></a>[同题对照](kernels-compilers/papers/README.md#同题对照)
- <a name="问题速查"></a>[问题速查](kernels-compilers/papers/README.md#问题速查)
- <a name="papers-137"></a><a name="papers-138"></a><a name="papers-142"></a><a name="papers-143"></a><a name="papers-151"></a><a name="papers-159"></a><a name="papers-160"></a>[Papers (160)](kernels-compilers/papers/README.md#papers-160)
- <a name="foundations"></a>[Foundations](kernels-compilers/papers/README.md#foundations)

**Attention & Sparse Kernels · 1/2**

- <a name="attention--sparse-kernels-36"></a><a name="attention--sparse-kernels-37"></a><a name="attention--sparse-kernels-40"></a><a name="attention--sparse-kernels-39"></a>[Attention & Sparse Kernels (39)](kernels-compilers/papers/01-attention-1.md#attention--sparse-kernels-39)
- <a name="dense-attention-tiling-occupancy-and-split-reductions"></a>[Dense attention tiling, occupancy and split reductions](kernels-compilers/papers/01-attention-1.md#dense-attention-tiling-occupancy-and-split-reductions)
- <a name="短-query-如何分摊-tile-并控制归并代价"></a>[短 query 如何分摊 tile 并控制归并代价？](kernels-compilers/papers/01-attention-1.md#短-query-如何分摊-tile-并控制归并代价)
- <a name="长序列前向怎样匹配片上流水和向量宽度"></a>[长序列前向怎样匹配片上流水和向量宽度？](kernels-compilers/papers/01-attention-1.md#长序列前向怎样匹配片上流水和向量宽度)
- <a name="mixed-phases-shared-prefixes-and-non-chain-layouts"></a>[Mixed phases, shared prefixes and non-chain layouts](kernels-compilers/papers/01-attention-1.md#mixed-phases-shared-prefixes-and-non-chain-layouts)
- <a name="共享前缀树和私有后缀怎样分开算"></a>[共享前缀、树和私有后缀怎样分开算？](kernels-compilers/papers/01-attention-1.md#共享前缀树和私有后缀怎样分开算)
- <a name="不同阶段或长度的任务怎样填满同一批"></a>[不同阶段或长度的任务怎样填满同一批？](kernels-compilers/papers/01-attention-1.md#不同阶段或长度的任务怎样填满同一批)
- <a name="sparse-selection-index-construction-and-retrieval-cost"></a>[Sparse selection, index construction and retrieval cost](kernels-compilers/papers/01-attention-1.md#sparse-selection-index-construction-and-retrieval-cost)
- <a name="如何组织索引和稀疏块以减少不规则访问"></a>[如何组织索引和稀疏块以减少不规则访问？](kernels-compilers/papers/01-attention-1.md#如何组织索引和稀疏块以减少不规则访问)
- <a name="能否少做打分或复用旧选择"></a>[能否少做打分或复用旧选择？](kernels-compilers/papers/01-attention-1.md#能否少做打分或复用旧选择)
- <a name="找第-k-个阈值需要读完所有分数吗"></a>[找第 K 个阈值需要读完所有分数吗？](kernels-compilers/papers/01-attention-1.md#找第-k-个阈值需要读完所有分数吗)
- <a name="attention-variants-and-sparse-code-generation"></a>[Attention variants and sparse code generation](kernels-compilers/papers/01-attention-1.md#attention-variants-and-sparse-code-generation)
- <a name="如何把不同-mask-和稀疏结构降成高效内核"></a>[如何把不同 mask 和稀疏结构降成高效内核？](kernels-compilers/papers/01-attention-1.md#如何把不同-mask-和稀疏结构降成高效内核)

**Attention & Sparse Kernels · 2/2**

- <a name="low-bit-attention-kv-layout-and-numerical-cost"></a>[Low-bit attention, KV layout and numerical cost](kernels-compilers/papers/01-attention-2.md#low-bit-attention-kv-layout-and-numerical-cost)
- <a name="低位-attention-怎样兼顾尺度布局和累加误差"></a>[低位 attention 怎样兼顾尺度、布局和累加误差？](kernels-compilers/papers/01-attention-2.md#低位-attention-怎样兼顾尺度布局和累加误差)

**GEMM & Low-Bit Kernels**

- <a name="gemm--low-bit-kernels-13"></a><a name="gemm--low-bit-kernels-17"></a>[GEMM & Low-Bit Kernels (17)](kernels-compilers/papers/02-gemm.md#gemm--low-bit-kernels-17)
- <a name="accelerator-gemm-dispatch-and-fused-tile-pipelines"></a>[Accelerator GEMM dispatch and fused tile pipelines](kernels-compilers/papers/02-gemm.md#accelerator-gemm-dispatch-and-fused-tile-pipelines)
- <a name="矩阵形状改变后怎样选量化-gemm-与流水"></a>[矩阵形状改变后怎样选量化 GEMM 与流水？](kernels-compilers/papers/02-gemm.md#矩阵形状改变后怎样选量化-gemm-与流水)
- <a name="如何减少大矩阵乘法量并控制额外搬运"></a>[如何减少大矩阵乘法量并控制额外搬运？](kernels-compilers/papers/02-gemm.md#如何减少大矩阵乘法量并控制额外搬运)
- <a name="codebooks-nonuniform-formats-and-table-lookup"></a>[Codebooks, nonuniform formats and table lookup](kernels-compilers/papers/02-gemm.md#codebooks-nonuniform-formats-and-table-lookup)
- <a name="非均匀码本能否绕开逐元素解码"></a><a name="查表与分区特化怎样摊薄低位权重的解码成本"></a>[查表与分区特化怎样摊薄低位权重的解码成本？](kernels-compilers/papers/02-gemm.md#查表与分区特化怎样摊薄低位权重的解码成本)
- <a name="edge-integer-pipelines-and-sparse-weight-execution"></a>[Edge integer pipelines and sparse weight execution](kernels-compilers/papers/02-gemm.md#edge-integer-pipelines-and-sparse-weight-execution)
- <a name="整数和稀疏权重路径分别受什么执行限制"></a><a name="如何去掉整数-attention-中的浮点转换"></a>[如何去掉整数 attention 中的浮点转换？](kernels-compilers/papers/02-gemm.md#如何去掉整数-attention-中的浮点转换)
- <a name="少量请求如何高效读取剪枝权重"></a>[少量请求如何高效读取剪枝权重？](kernels-compilers/papers/02-gemm.md#少量请求如何高效读取剪枝权重)
- <a name="prefill-动态激活稀疏能否摊平选值与打包"></a>[prefill 动态激活稀疏能否摊平选值与打包？](kernels-compilers/papers/02-gemm.md#prefill-动态激活稀疏能否摊平选值与打包)

**Kernel DSL & Compilers**

- <a name="kernel-dsl--compilers-20"></a><a name="kernel-dsl--compilers-21"></a><a name="kernel-dsl--compilers-22"></a><a name="kernel-dsl--compilers-23"></a>[Kernel DSL & Compilers (23)](kernels-compilers/papers/03-dsl.md#kernel-dsl--compilers-23)
- <a name="search-spaces-tensor-layouts-and-schedule-synthesis"></a>[Search spaces, tensor layouts and schedule synthesis](kernels-compilers/papers/03-dsl.md#search-spaces-tensor-layouts-and-schedule-synthesis)
- <a name="编译器该搜索调度布局还是等价计算图"></a><a name="算子语义给定后编译器如何搜索调度和布局"></a>[算子语义给定后，编译器如何搜索调度和布局？](kernels-compilers/papers/03-dsl.md#算子语义给定后编译器如何搜索调度和布局)
- <a name="改写计算图时哪些中间结果能省掉或跨步复用"></a>[改写计算图时，哪些中间结果能省掉或跨步复用？](kernels-compilers/papers/03-dsl.md#改写计算图时哪些中间结果能省掉或跨步复用)
- <a name="portable-tile-languages-and-hardware-specific-lowering"></a>[Portable tile languages and hardware-specific lowering](kernels-compilers/papers/03-dsl.md#portable-tile-languages-and-hardware-specific-lowering)
- <a name="如何让-tile-程序适配不同设备"></a>[如何让 tile 程序适配不同设备？](kernels-compilers/papers/03-dsl.md#如何让-tile-程序适配不同设备)
- <a name="特定指令精度和搬运原语如何落到后端"></a>[特定指令、精度和搬运原语如何落到后端？](kernels-compilers/papers/03-dsl.md#特定指令精度和搬运原语如何落到后端)
- <a name="reducing-data-movement-and-composing-kernel-components"></a>[Reducing data movement and composing kernel components](kernels-compilers/papers/03-dsl.md#reducing-data-movement-and-composing-kernel-components)
- <a name="算子组件如何传递数据以少写一次中间结果"></a>[算子组件如何传递数据以少写一次中间结果？](kernels-compilers/papers/03-dsl.md#算子组件如何传递数据以少写一次中间结果)

**Fusion, Pipelines & Megakernels**

- <a name="fusion-pipelines--megakernels-24"></a><a name="fusion-pipelines--megakernels-26"></a><a name="fusion-pipelines--megakernels-27"></a>[Fusion, Pipelines & Megakernels (27)](kernels-compilers/papers/04-fusion.md#fusion-pipelines--megakernels-27)
- <a name="intermediate-tensors-epilogues-and-operator-fusion"></a>[Intermediate tensors, epilogues and operator fusion](kernels-compilers/papers/04-fusion.md#intermediate-tensors-epilogues-and-operator-fusion)
- <a name="融合哪段中间张量最能减少往返"></a>[融合哪段中间张量最能减少往返？](kernels-compilers/papers/04-fusion.md#融合哪段中间张量最能减少往返)
- <a name="pipelines-persistent-execution-and-dependency-signaling"></a>[Pipelines, persistent execution and dependency signaling](kernels-compilers/papers/04-fusion.md#pipelines-persistent-execution-and-dependency-signaling)
- <a name="如何表达跨块依赖与软件流水"></a>[如何表达跨块依赖与软件流水？](kernels-compilers/papers/04-fusion.md#如何表达跨块依赖与软件流水)
- <a name="如何让常驻工作单元动态领取任务"></a>[如何让常驻工作单元动态领取任务？](kernels-compilers/papers/04-fusion.md#如何让常驻工作单元动态领取任务)
- <a name="何时拆开大核让多个阶段重叠"></a>[何时拆开大核让多个阶段重叠？](kernels-compilers/papers/04-fusion.md#何时拆开大核让多个阶段重叠)
- <a name="dynamic-shape-adaptation-graph-execution-and-coexistence"></a>[Dynamic shape adaptation, graph execution and coexistence](kernels-compilers/papers/04-fusion.md#dynamic-shape-adaptation-graph-execution-and-coexistence)
- <a name="动态图形状变化与共驻任务怎样避免反复启动"></a><a name="动态形状怎样减少重放和调度开销"></a>[动态形状怎样减少重放和调度开销？](kernels-compilers/papers/04-fusion.md#动态形状怎样减少重放和调度开销)
- <a name="共驻内核如何在运行中让出资源"></a>[共驻内核如何在运行中让出资源？](kernels-compilers/papers/04-fusion.md#共驻内核如何在运行中让出资源)

**Communication, Memory & I/O**

- <a name="communication-memory--io-19"></a>[Communication, Memory & I/O (19)](kernels-compilers/papers/05-communication.md#communication-memory--io-19)
- <a name="network-and-collective-progress-at-tile-granularity"></a>[Network and collective progress at tile granularity](kernels-compilers/papers/05-communication.md#network-and-collective-progress-at-tile-granularity)
- <a name="跨设备-tile-何时就绪并允许下游开算"></a>[跨设备 tile 何时就绪并允许下游开算？](kernels-compilers/papers/05-communication.md#跨设备-tile-何时就绪并允许下游开算)
- <a name="谁发起通信谁决定何时换计划"></a>[谁发起通信，谁决定何时换计划？](kernels-compilers/papers/05-communication.md#谁发起通信谁决定何时换计划)
- <a name="io-memory-placement-and-heterogeneous-data-movement"></a>[I/O, memory placement and heterogeneous data movement](kernels-compilers/papers/05-communication.md#io-memory-placement-and-heterogeneous-data-movement)
- <a name="如何减少访存页映射与-io-控制开销"></a>[如何减少访存、页映射与 I/O 控制开销？](kernels-compilers/papers/05-communication.md#如何减少访存页映射与-io-控制开销)
- <a name="如何在受限设备间划分计算和数据"></a>[如何在受限设备间划分计算和数据？](kernels-compilers/papers/05-communication.md#如何在受限设备间划分计算和数据)
- <a name="recurrent-state-updates-caching-and-replay"></a>[Recurrent-state updates, caching and replay](kernels-compilers/papers/05-communication.md#recurrent-state-updates-caching-and-replay)
- <a name="循环状态何时写回缓存或重放"></a>[循环状态何时写回、缓存或重放？](kernels-compilers/papers/05-communication.md#循环状态何时写回缓存或重放)

**Kernel Automation & Tools · 1/2**

- <a name="kernel-automation--tools-26"></a><a name="kernel-automation--tools-31"></a><a name="kernel-automation--tools-34"></a><a name="kernel-automation--tools-35"></a>[Kernel Automation & Tools (35)](kernels-compilers/papers/06-automation-1.md#kernel-automation--tools-35)
- <a name="profiling-benchmarking-isolation-and-device-diagnostics"></a>[Profiling, benchmarking isolation and device diagnostics](kernels-compilers/papers/06-automation-1.md#profiling-benchmarking-isolation-and-device-diagnostics)
- <a name="如何把设备瓶颈与测量环境分离"></a>[如何把设备瓶颈与测量环境分离？](kernels-compilers/papers/06-automation-1.md#如何把设备瓶颈与测量环境分离)
- <a name="correctness-contracts-and-test-oracles"></a>[Correctness contracts and test oracles](kernels-compilers/papers/06-automation-1.md#correctness-contracts-and-test-oracles)
- <a name="访存数值与批不变性各需什么检查"></a><a name="访存合法和数值正确各能验证到哪一步"></a>[访存合法和数值正确各能验证到哪一步？](kernels-compilers/papers/06-automation-1.md#访存合法和数值正确各能验证到哪一步)
- <a name="同一请求换批量和位置后还能逐位复现吗"></a>[同一请求换批量和位置后还能逐位复现吗？](kernels-compilers/papers/06-automation-1.md#同一请求换批量和位置后还能逐位复现吗)
- <a name="kernel-search-compiler-feedback-and-evolving-workflows"></a>[Kernel search, compiler feedback and evolving workflows](kernels-compilers/papers/06-automation-1.md#kernel-search-compiler-feedback-and-evolving-workflows)
- <a name="给-agent-什么工具和真实任务上下文"></a>[给 agent 什么工具和真实任务上下文？](kernels-compilers/papers/06-automation-1.md#给-agent-什么工具和真实任务上下文)
- <a name="如何积累检索和复用历史搜索经验"></a>[如何积累、检索和复用历史搜索经验？](kernels-compilers/papers/06-automation-1.md#如何积累检索和复用历史搜索经验)
- <a name="怎样分配搜索预算并利用实测反馈"></a>[怎样分配搜索预算并利用实测反馈？](kernels-compilers/papers/06-automation-1.md#怎样分配搜索预算并利用实测反馈)

**Kernel Automation & Tools · 2/2**

- <a name="engine-level-optimization-and-continual-deployment"></a>[Engine-level optimization and continual deployment](kernels-compilers/papers/06-automation-2.md#engine-level-optimization-and-continual-deployment)
- <a name="单核优化如何进入引擎并持续验收"></a>[单核优化如何进入引擎并持续验收？](kernels-compilers/papers/06-automation-2.md#单核优化如何进入引擎并持续验收)
