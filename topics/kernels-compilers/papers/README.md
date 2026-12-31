# 算子与编译 · 研究问题与论文

[← 专题入口](../../kernels-compilers.md) · [工业实现](../industry.md) · [组织与固定平台](../platform.md)

[同题对照](#同题对照) · [问题速查](#问题速查) · [分册目录](#papers-160)

## Research directions (6)

先按真实批次找耗时最长的一段。长提示的注意力已有成熟的分块实现，短 query、稀疏选块和多卡归约还要按形状选路。下表从算子走到整步，重点看换成同机调优基线后，少读、少算或少等待是否仍能缩短交付时间。

| Direction | Papers | What to work on |
|---|---:|---|
| [Attention & Sparse Kernels](01-attention-1.md#attention--sparse-kernels-39) | 39 | 短 query 要不要拆，长序列该省哪一次读，稀疏选择是否抵消了省下的计算？ |
| [GEMM & Low-Bit Kernels](02-gemm.md#gemm--low-bit-kernels-17) | 17 | 压缩后瓶颈转到解包、查表还是不规则访存，在哪个 M 应切回稠密实现？ |
| [Kernel DSL & Compilers](03-dsl.md#kernel-dsl--compilers-23) | 23 | 合法变换、布局和流水由谁决定，换后端后能否胜过同机调优库？ |
| [Fusion, Pipelines & Megakernels](04-fusion.md#fusion-pipelines--megakernels-27) | 27 | 消除中间张量、跨块触发和常驻执行各能删去哪段等待，何时拆开更快？ |
| [Communication, Memory & I/O](05-communication.md#communication-memory--io-19) | 19 | 哪一块数据先到能让下游提前开算，哪些状态值得写回或重算？ |
| [Kernel Automation & Tools](06-automation-1.md#kernel-automation--tools-35) | 35 | 生成核在隐藏形状和混批下仍正确吗，搜索、编译、回退成本能否由引擎收益收回？ |
| **Total** | **160** | |

## Research literature — core reading routes

The most useful papers explain an execution principle or offer an inspectable implementation. The full bibliography below is retained for discovery; these routes prioritize a small number of works already present in the catalog.

| Route | Read in order | What to learn |
|---|---|---|
| **Exact attention** | [Foundations](#foundations): FlashAttention → FA2 → FA3 → [FA4 and LeanAttention](01-attention-1.md#attention--sparse-kernels-39) → FlashInfer | I/O-aware tiling and online softmax; sequence/work partition, async execution and hardware asymmetry; serving-specific decode and metadata. |
| **Attention variants** | [Foundations](#foundations): MQA/GQA → [Attention & Sparse Kernels](01-attention-1.md#attention--sparse-kernels-39): FlashDecoding++, Hydragen, FlexAttention, IndexCache, POD-Attention | Sharing, split/reduction, prefix reuse, programmable masking and mixed P/D overlap. Architecture background: [DeepSeek-V2 MLA](https://arxiv.org/abs/2405.04434), [GDN](https://arxiv.org/abs/2412.06464), [Kimi Linear / KDA](https://arxiv.org/abs/2510.26692); see [recurrent implementations](../../attention-fusion-map.md#shared-libraries-and-programming-models). |
| **GEMM / low precision** | [MARLIN, LiquidGEMM, CodeGEMM](02-gemm.md#gemm--low-bit-kernels-17) → DeepGEMM / CATLASS source | Small-M memory traffic, weight packing, dequantization and matrix-unit utilization; distinguish peak arithmetic from achieved layer latency. |
| **DSL / compiler** | [TVM → Ansor → TensorIR → ThunderKittens → TileLang](03-dsl.md#kernel-dsl--compilers-23) | Tensorization, scheduling/search, tile abstractions and compiler-managed layout/pipelines. Implement one GEMM/attention kernel from the examples before comparing frameworks. |
| **Fusion / megakernels** | [Foundations](#foundations): NanoFlow → [LightSeq, MPK, XY-Serve, FlashFuser, MegaOps, SubGPU](04-fusion.md#fusion-pipelines--megakernels-27) | Operation-level overlap, persistent execution, dynamic-shape handling and finer dependency scheduling. Not every method needs one launch or one persistent kernel. |
| **Communication / memory** | [TileLink, ParallelKittens, mKernel, DeltaLog](05-communication.md#communication-memory--io-19) | Tile-level compute/communication overlap, inter-device synchronization and recurrent-state materialization. |
| **Kernel agents** | [JustGoal → KDA → CAKE → ForgeKernel; CANNBot-CAKE / KOPE / Kanon](06-automation-1.md#kernel-automation--tools-35) | Compare agent scaffolding, IR constraints, profiler-backed evidence, reuse and benchmark integrity rather than leaderboard rank. |

Architecture background and engineering artifacts above are reading references, not additional catalog rows. [Attention & Fusion](../../attention-fusion-map.md#3-read-existing-papers-by-technical-question) provides the more granular attention/fusion cross-index.

## 同题对照

先锁定实际 dispatch。对同一批次记录形状、后端、回退比例与整步时间。若 attention 只占整步 30%，即使它快 2 倍，其余不变也只能把整步加速到约 1.18 倍。

**前沿问题 · 迁移到下一代设备，什么东西值得保留？** [Kanon 表 7](https://arxiv.org/pdf/2612.41831v1#page=13) 支持把附带硬件约束的经验带到 950PR 后重调。[引擎演进与 RSI](../../../frontiers/papers/evolution.md#autonomous-inference-engine-evolution-separate-engine-evolution-from-rsi) 还有更强的问题。清空旧实现，分别给相同 agent 旧记录、提炼规则或空白上下文，固定设备分钟与候选上限，观察未见算子首次正确、首次快过原生库的时间。若要归因给优化器自身的递归改进，下一轮还需比较它改进搜索策略的能力。

**从上游到企业实现**

| [上游决策点（独立快照）](../industry.md#上游与跨平台资料) | [企业公开证据与适用边界](../industry.md#industry-practice--engineering-developments) |
|---|---|
| [后端选择](https://docs.vllm.ai/en/latest/design/attention_backends/)与 [融合改写](https://docs.vllm.ai/en/latest/design/fusions/)分属不同决策。先核对 head size、dtype 和实际选中的实现，再检查图里是否还剩独立转换。 | 只看 DeepInfer 的 [decode 调用](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/deepinfer/model_executor/models/v4_modules/attn.py#L695-L729)，dense packed-KV 也会进入名为 `decode_mla_mqa_sparse` 的函数。按[模型条件](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/deepinfer/model_executor/models/v4_modules/attn.py#L88-L95)核对 `index_topk` 和 `n_packed_heads`，再看[融合参数](https://github.com/deepseek-ai/DeepInfer/blob/f894829c56c72ac9cfc5ecae95fbe3583c9b0e60/deepinfer/model_executor/models/v4_modules/attn.py#L184-L199)是否为空；函数名不能证明执行了稀疏选择或融合。 |

**重点问题** · 点击论文简称进入对应小组。中栏数字沿用作者实验，右栏的[验证范围](../../README.md#验证范围)针对[固定平台](../platform.md#固定平台实验)，均为实验建议。

| 小问题与论文 | 已经验证到哪一步 | 结论边界与固定平台验证 |
|---|---|---|
| **短 query 为什么吃不满卡？**<br>[FlashDecoding++](01-attention-1.md#短-query-如何分摊-tile-并控制归并代价) · [LeanAttention](01-attention-1.md#短-query-如何分摊-tile-并控制归并代价) | FlashDecoding++ 图 9 的整套 decode 在 A100 和 RTX 3090 上对 FlashDecoding 平均 1.21×，单看 A100 为 1.37×。LeanAttention 的 1.73×、1.52× 则是 A100、H100 上的 attention 算子均值。 | 先看末波空闲，再看归并成本。短历史若没有足够分块，增加 split 可能适得其反。<br>**本版观测** · 在同一 decode 档位扫 KV 长度，分桶看 PA/FIA 时间与整步占比。若短历史更慢，先查实际行数和图回退，分块归并须另看算子内部。 |
| **同批请求能共享什么？**<br>[Hydragen](01-attention-1.md#共享前缀树和私有后缀怎样分开算) · [POD-Attention](01-attention-1.md#不同阶段或长度的任务怎样填满同一批) | Hydragen 在同一长前缀下合并读取，32× 是对 vLLM 0.2.7 的解码吞吐峰值。POD-Attention 把互补的工作分给同一 SM，28% 是选定混批相对串行 FlashAttention 的平均算子提速。 | 共享数据和填补空闲是两个问题。<br>**代理实验** · 固定各请求长度，改变共享前缀占比。按每步页表分别算去重前后的 KV 载荷，有设备计数器再报 HBM 实读量。再固定共享比例，扫混批比例并对照同量串行 attention，另记最长输出停顿。 |
| **稀疏以后，找块比读块还贵吗？**<br>[IndexCache](01-attention-1.md#能否少做打分或复用旧选择) · [LiteTopK](01-attention-1.md#找第-k-个阈值需要读完所有分数吗) | IndexCache 跨层复用选择结果，30B DSA、200K 留四分之一 indexer，prefill 19.5→10.7 秒。LiteTopK 优化筛选本身，8×B200、1M、GLM-5.2 完整 prefill 为原生的 1.17×。 | 固定候选集测筛选，再放开跨层复用测召回。MiniMax M4 把逻辑块与计算 tile 解耦，还需计入地址生成和回退。<br>**额外条件** · 需要能回放候选块及独立计时的选择器。保留同一批命中块，对照预先给定索引与在线选块，二者的差才包含选块开销。 |
| **低位 attention 的收益能否外推？**<br>[SageAttention](01-attention-2.md#低位-attention-怎样兼顾尺度布局和累加误差) · [SageAttention2](01-attention-2.md#低位-attention-怎样兼顾尺度布局和累加误差) | SageAttention 表 7 在 RTX 4090、Llama2 形状上对 FA2 为 1.77×。SageAttention2 在 RTX 4090 上将 CogVideoX 完整生成从 1040 秒降到 577 秒。 | 两个结果分别支持算术路径和视频应用。长文本 decode 还需核对每步读量、类型转换与长程误差。<br>**额外条件** · 需能独立切换 QK 或 PV 精度且其余算术一致的实现。只改变 W8A8 Linear 不会验证 attention 的低位累加误差。 |
| **压缩权重后谁来解码？**<br>[MARLIN](02-gemm.md#矩阵形状改变后怎样选量化-gemm-与流水) · [T-MAC](02-gemm.md#查表与分区特化怎样摊薄低位权重的解码成本) | MARLIN 在 GPU 上把解包排入乘法流水，A6000、7B、64 入 64 出模拟服务 TPOT 对 FP16 vLLM 改善约 2.8×。T-MAC 在 M2 Ultra 单核用查表，7.34→8.97 tok/s 的快速聚合使 PPL 5.96→6.38。 | 分开记录打包布局、反量化、查表与近似累加。若必须守住 PPL，最快配置可能先出局。<br>**额外条件** · 须有对应打包与解码内核。先算权重、查表和尺度每步共读多少字节，再计解包到输出落地的时间。INT8 乘法不代表 W4 查表。 |
| **同一套 tile 抽象能跨芯片保持性能吗？**<br>[TileLang](03-dsl.md#如何让-tile-程序适配不同设备) · [HipKittens](03-dsl.md#如何让-tile-程序适配不同设备) | TileLang 在 H100 的 MLA 对 Triton 为 4.06–10.59×，对手调 FlashMLA 则接近。HipKittens 在 MI355X 的 BF16 GEMM 用专职搬运 wave 只达最佳约 80%。 | 先换成本机强基线，再重调驻留、搬运和跨芯粒复用。可编译只是第一步。<br>**额外条件** · 固定版本可留下一套真实形状和数值参考。跨芯片结论还需另一目标设备、本机调优库和相等搜索预算，分别报告编译失败与稳态时间。 |
| **融合应该在哪里停？**<br>[Event Tensor](04-fusion.md#如何表达跨块依赖与软件流水) · [One Megakernel is Not Enough](04-fusion.md#何时拆开大核让多个阶段重叠) | Event Tensor 在 B1 Qwen3-30B-A3B 对 vLLM 的 TPOT 加速 1.48×，dense 32B TP4 仅 0.99–1.06×。多段 megakernel 在 Qwen3-TTS、H100 NVL、B64 四段时反慢 3.2%。 | 画出可提前启动的依赖边。若节省的空隙短于同步和切段代价，保留 graph 对照。<br>**代理实验** · 先从重放时间线上找两个相邻算子间的空隙与中间张量写回。若二者都不在关键路径，不能把整段历时当成融合可省时间。 |
| **通信重叠是否改善整模型？**<br>[TileLink](05-communication.md#跨设备-tile-何时就绪并允许下游开算) · [ParallelKittens](05-communication.md#跨设备-tile-何时就绪并允许下游开算) | TileLink 在单机 8×H800、B4、8192 上八模型对 PyTorch 平均 1.32×。ParallelKittens 的 TP GEMM 组合对 Flux 为 0.97–2.33×。 | 计到最后一个消费者可读为止。拓扑、集合通信与 tile 形状改变时，局部收益可能消失。<br>**本版观测** · 锁定 TP、消息大小与拓扑，比较同一 collective 的结束时刻与下游计算开始时刻。若最慢的 rank 仍在等其他输入，缩短通信未必缩短整步。 |
| **自动生成的快核能否替换现网？**<br>[God Does Not Play Dice](06-automation-1.md#同一请求换批量和位置后还能逐位复现吗) · [CAKE](06-automation-1.md#怎样分配搜索预算并利用实测反馈) · [CANNBot-CAKE](06-automation-1.md#怎样分配搜索预算并利用实测反馈) | CAKE 在 B200 单项固定预算搜索中 IR 路线中位 1.144× tuned FlashML。CANNBot-CAKE 在 950PR 标准用例全过，隐藏用例逐算子全过仅 38/53。独立的批不变性研究发现 83 个适用产物中 19 个违规。 | 依次检查隐藏形状、换邻居后的数值、强基线时间和引擎回退。不同任务集不能串成一个成功率。<br>**代理实验** · 用留出的真实 shape 和填充边界回放，同一请求换邻居后复查输出。以全部回放调用为分母，先报满足替换条件的比例。有候选内核时另报真正进入该内核的比例，回退也留在分母。 |

### 问题速查

括号为论文数。每篇只在一个小问题下完整收录，跨问题对照沿用同一条目。先确定要缩短的是算子、解码步、整条请求还是生成候选的时间，再选同一层级的基线。

- **Attention & Sparse Kernels** · [短 query 如何分摊 tile 并控制归并代价？](01-attention-1.md#短-query-如何分摊-tile-并控制归并代价)（3） · [长序列前向怎样匹配片上流水和向量宽度？](01-attention-1.md#长序列前向怎样匹配片上流水和向量宽度)（2） · [共享前缀、树和私有后缀怎样分开算？](01-attention-1.md#共享前缀树和私有后缀怎样分开算)（4） · [不同阶段或长度的任务怎样填满同一批？](01-attention-1.md#不同阶段或长度的任务怎样填满同一批)（2） · [如何组织索引和稀疏块以减少不规则访问？](01-attention-1.md#如何组织索引和稀疏块以减少不规则访问)（4） · [能否少做打分或复用旧选择？](01-attention-1.md#能否少做打分或复用旧选择)（8） · [找第 K 个阈值需要读完所有分数吗？](01-attention-1.md#找第-k-个阈值需要读完所有分数吗)（4） · [如何把不同 mask 和稀疏结构降成高效内核？](01-attention-1.md#如何把不同-mask-和稀疏结构降成高效内核)（5） · [低位 attention 怎样兼顾尺度、布局和累加误差？](01-attention-2.md#低位-attention-怎样兼顾尺度布局和累加误差)（7）
- **GEMM & Low-Bit Kernels** · [矩阵形状改变后怎样选量化 GEMM 与流水？](02-gemm.md#矩阵形状改变后怎样选量化-gemm-与流水)（5） · [如何减少大矩阵乘法量并控制额外搬运？](02-gemm.md#如何减少大矩阵乘法量并控制额外搬运)（2） · [查表与分区特化怎样摊薄低位权重的解码成本？](02-gemm.md#查表与分区特化怎样摊薄低位权重的解码成本)（5） · [如何去掉整数 attention 中的浮点转换？](02-gemm.md#如何去掉整数-attention-中的浮点转换)（1） · [少量请求如何高效读取剪枝权重？](02-gemm.md#少量请求如何高效读取剪枝权重)（3） · [prefill 动态激活稀疏能否摊平选值与打包？](02-gemm.md#prefill-动态激活稀疏能否摊平选值与打包)（1）
- **Kernel DSL & Compilers** · [算子语义给定后，编译器如何搜索调度和布局？](03-dsl.md#算子语义给定后编译器如何搜索调度和布局)（6） · [改写计算图时，哪些中间结果能省掉或跨步复用？](03-dsl.md#改写计算图时哪些中间结果能省掉或跨步复用)（4） · [如何让 tile 程序适配不同设备？](03-dsl.md#如何让-tile-程序适配不同设备)（4） · [特定指令、精度和搬运原语如何落到后端？](03-dsl.md#特定指令精度和搬运原语如何落到后端)（4） · [算子组件如何传递数据以少写一次中间结果？](03-dsl.md#算子组件如何传递数据以少写一次中间结果)（5）
- **Fusion, Pipelines & Megakernels** · [融合哪段中间张量最能减少往返？](04-fusion.md#融合哪段中间张量最能减少往返)（6） · [如何表达跨块依赖与软件流水？](04-fusion.md#如何表达跨块依赖与软件流水)（5） · [如何让常驻工作单元动态领取任务？](04-fusion.md#如何让常驻工作单元动态领取任务)（6） · [何时拆开大核让多个阶段重叠？](04-fusion.md#何时拆开大核让多个阶段重叠)（4） · [动态形状怎样减少重放和调度开销？](04-fusion.md#动态形状怎样减少重放和调度开销)（5） · [共驻内核如何在运行中让出资源？](04-fusion.md#共驻内核如何在运行中让出资源)（1）
- **Communication, Memory & I/O** · [跨设备 tile 何时就绪并允许下游开算？](05-communication.md#跨设备-tile-何时就绪并允许下游开算)（4） · [谁发起通信，谁决定何时换计划？](05-communication.md#谁发起通信谁决定何时换计划)（3） · [如何减少访存、页映射与 I/O 控制开销？](05-communication.md#如何减少访存页映射与-io-控制开销)（5） · [如何在受限设备间划分计算和数据？](05-communication.md#如何在受限设备间划分计算和数据)（4） · [循环状态何时写回、缓存或重放？](05-communication.md#循环状态何时写回缓存或重放)（3）
- **Kernel Automation & Tools** · [如何把设备瓶颈与测量环境分离？](06-automation-1.md#如何把设备瓶颈与测量环境分离)（5） · [访存合法和数值正确各能验证到哪一步？](06-automation-1.md#访存合法和数值正确各能验证到哪一步)（5） · [同一请求换批量和位置后还能逐位复现吗？](06-automation-1.md#同一请求换批量和位置后还能逐位复现吗)（2） · [给 agent 什么工具和真实任务上下文？](06-automation-1.md#给-agent-什么工具和真实任务上下文)（4） · [如何积累、检索和复用历史搜索经验？](06-automation-1.md#如何积累检索和复用历史搜索经验)（6） · [怎样分配搜索预算并利用实测反馈？](06-automation-1.md#怎样分配搜索预算并利用实测反馈)（8） · [单核优化如何进入引擎并持续验收？](06-automation-2.md#单核优化如何进入引擎并持续验收)（5）

<a name="papers-137"></a>

<a name="papers-138"></a>

<a name="papers-142"></a>

<a name="papers-143"></a>

<a name="papers-151"></a>

<a name="papers-159"></a>

## Papers (160)

Performance and quality figures below are author-reported unless a linked review explicitly documents an independent reproduction. The 21 reading groups organize papers by the physical cost or engineering constraint they address. The five labels follow the [seven-question full-text review](../../../CURATION.md#seven-question-full-text-review). Check the explicit 全文待核 flag even on labeled entries. Admission provenance remains in the [review records](../../../reviews/README.md).

- [Attention & Sparse Kernels · 1/2](01-attention-1.md)（32 篇）
- [Attention & Sparse Kernels · 2/2](01-attention-2.md)（7 篇）
- [GEMM & Low-Bit Kernels](02-gemm.md)（17 篇）
- [Kernel DSL & Compilers](03-dsl.md)（23 篇）
- [Fusion, Pipelines & Megakernels](04-fusion.md)（27 篇）
- [Communication, Memory & I/O](05-communication.md)（19 篇）
- [Kernel Automation & Tools · 1/2](06-automation-1.md)（30 篇）
- [Kernel Automation & Tools · 2/2](06-automation-2.md)（5 篇）

## Foundations

| Paper | Venue | Representative affiliations | Why it matters |
|---|---|---|---|
| [Attention Is All You Need](https://papers.neurips.cc/paper_files/paper/2017/hash/3f5ee243547dee91fbd053c1c4a845aa-Abstract.html) | NeurIPS 2017 | Google Brain | **[problem]** 机器翻译的 RNN 顺序计算限制训练并行，卷积远距离交互需要堆深。<br>**[gap]** 逐位置递归增加了路径长度，且训练不能沿序列充分并行。<br>**[approach]** Transformer 用带位置编码的 MHA、前馈层与因果 decoder 取代循环作为序列建模主干。<br>**[evidence]** [NeurIPS §6.1、Table 2](https://papers.neurips.cc/paper_files/paper/2017/file/3f5ee243547dee91fbd053c1c4a845aa-Paper.pdf) 的 WMT14 英德翻译用 beam 4、长度惩罚 0.6：big 为 28.4 BLEU、base 为 27.3；big 的 8×P100、3.5 天是训练成本，不是这些序列的解码时延。<br>**[takeaway]** 训练并行不代表 autoregressive decode 可以一次输出全部 token，更不是现代 serving 的 SLO 实验。 [全文](https://arxiv.org/pdf/1706.03762) |
| [Fast Transformer Decoding: One Write-Head is All You Need](https://arxiv.org/abs/1911.02150) | arXiv 2019 | Google Research | **[problem]** incremental decode 反复从内存取每个 attention head 的全部 K/V 历史，带宽占比高。<br>**[gap]** 直接加 batch 能摊薄读权重，但每请求的 K/V 仍须按 head 读取。<br>**[approach]** MQA 让多个独立 query head 共享一组 key/value 投影，减少 KV 容量与加载量。<br>**[evidence]** Table 2 在**一台 8 核 TPUv2、batch 1,024 条**、输入和输出各 128 token 的 greedy 翻译中，MHA 和 MQA 每步为 47 和 3.9 ms；除以批大小才是 46 和 3.8 µs/output token，不是单用户 ITL。<br>**[takeaway]** 这是模型配置/训练的变更而非等价 runtime 开关，现代模型要重验质量与实际 kernel。 [全文](https://arxiv.org/pdf/1911.02150) |
| [FlashAttention: Fast and Memory-Efficient Exact Attention with IO-Awareness](https://papers.neurips.cc/paper_files/paper/2022/hash/67d57c32e20fd0a7a302cb81d36e40d5-Abstract-Conference.html) | NeurIPS 2022 | Stanford · University at Buffalo | **[problem]** 长序列稠密注意力的常规实现会把 N×N 的分数与概率反复写回 HBM，算力还够时也会卡在片外搬运。<br>**[gap]** 近似或稀疏方法减少 FLOPs 不等于减少实际访存，而且不是同一个精确稠密算子的对照。<br>**[approach]** FlashAttention 将 Q/K/V 分块，在片上用行最大值和指数和合并 softmax，反向靠前向统计重算分数与概率，不物化整张注意力矩阵。<br>**[evidence]** A100、L=1,024、batch 64 的前反向：[NeurIPS Fig. 2](https://papers.neurips.cc/paper_files/paper/2022/file/67d57c32e20fd0a7a302cb81d36e40d5-Paper-Conference.pdf) 报 35.3→4.4 GB、35.1→11.7 ms（含 padding mask、无 dropout）；[arXiv v2 Fig. 2](https://arxiv.org/html/2205.14135v2) 报 40.3→4.4 GB、41.7→7.3 ms，两版算量都从 66.6 增至 75.2 GFLOPs。<br>**[takeaway]** 对齐形状、精度、mask 和强融合基线后再谈收益：附录表 7 在 128 token 下为 Apex FMHA 0.27 ms 对 FlashAttention 0.28 ms，训练算子的结果更不是服务 ITL。 |
| [GQA: Training Generalized Multi-Query Transformer Models from Multi-Head Checkpoints](https://aclanthology.org/2023.emnlp-main.298/) | EMNLP 2023 | Google Research | **[problem]** 把 MHA 改成单 KV head 虽省带宽，但可能损害模型质量或需要昂贵重训。<br>**[gap]** 直接切到 MQA 无法充分在多个 query head 上分担表征。<br>**[approach]** GQA 将 query head 分组共享 KV，用组内均值初始化并继续训练原 checkpoint。<br>**[evidence]** EMNLP Table 1 同列比较 T5-XXL：MHA/MQA/GQA-8 的每样本每 TPUv4 chip 摊销推理时间为 1.51/0.24/0.28 s，WMT BLEU 为 28.4/28.5/28.4；后两者均以原预训练计算的 5% uptrain，各模型分别选择可容纳的批量和并行配置。<br>**[takeaway]** KV 头数是在质量和内存带宽间选折中，不能在既有权重上无损互换。 [全文](https://arxiv.org/pdf/2305.13245) |
| [FlashAttention-2: Faster Attention with Better Parallelism and Work Partitioning](https://proceedings.iclr.cc/paper_files/paper/2024/hash/98ed250b203d1ac6b24bbcf263e3d4a7-Abstract-Conference.html) | ICLR 2024 | Princeton · Stanford | **[problem]** FlashAttention 已降低片外流量，但当 batch×heads 较小时 CTA 数不足，warp 间交换和非矩阵运算也会拖慢精确注意力。<br>**[gap]** 沿用每个头独立分配 CTA 和按 K/V 划分 warp 的方式，不会仅靠继续省 HBM 就解决占用率低和片上归约的问题。<br>**[approach]** FlashAttention-2 让不同 CTA 按 Q 行块并行、CTA 内的 warp 也按 Q 分工，延迟归一化；反向按 K/V 列块分工并用原子加合并 dQ。<br>**[evidence]** 作者在 8×A100 80GB 的 GPT-3 2.7B、8K 训练配置上报告无 FA、FA1、FA2 分别为 80、175、225 TFLOPs/s/GPU，而同文的近 2× 是另一组算子实验（[§4、表 1](https://arxiv.org/html/2307.08691v1)）。<br>**[takeaway]** FA2 相对 FA1 在这组长序列训练是 225/175≈1.29×，相对无 FA 是 225/80≈2.81×；两者都不是 paged-KV 单 token decode 的 ITL。迁移时先量小 batch×heads 下可运行的 CTA 数。 |
| [FlashAttention-3: Fast and Accurate Attention with Asynchrony and Low-precision](https://proceedings.neurips.cc/paper_files/paper/2024/hash/7ede97c3e082c6df10a8d6103a2eebd2-Abstract-Conference.html) | NeurIPS 2024 | Colfax Research · NVIDIA · Meta · Princeton | **[problem]** 分块虽降低 HBM 流量，矩阵乘、softmax 和搬运不重叠仍会互相等待。<br>**[gap]** FA2 式的数据流不会自动用满 Hopper 的 TMA 与异步 WGMMA。<br>**[approach]** FA3 用生产者/消费者 warp 分工并交错 GEMM 与 softmax，另用块量化和非相干处理做 FP8。<br>**[evidence]** H100、batch 4、L=8448、16 头、head 128 的流水消融，完整 3.538 ms，去 GEMM–softmax 重叠 4.021 ms，去 warp 分工 4.105 ms（[v2 表 2](https://arxiv.org/pdf/2407.08608v2)）。<br>**[takeaway]** 另看 Table 3 的数值消融：带 outlier 的 FP8 attention，基线和 FA3 的 RMSE 为 2.4e−2 与 9.1e−3，移除 incoherent processing 回到 2.4e−2；这个数值收益与 Table 2 的流水时延收益不是同一机制。 |
| [FlashInfer: Efficient and Customizable Attention Engine for LLM Inference Serving](https://proceedings.mlsys.org/paper_files/paper/2025/hash/dbf02b21d77409a2db30e56866a8ab3a-Abstract-Conference.html) | MLSys 2025 | University of Washington · NVIDIA · CMU | **[problem]** 服务批次包含变长请求、分页 KV 和不同掩码，少数重请求会让同一步不均衡。<br>**[gap]** FlashAttention 的片上 softmax 不解决批内动态工作分配和 CUDA Graph 固定布局之间的冲突。<br>**[approach]** FlashInfer 以可组合布局和 JIT 特化表达注意力，CPU plan 按长度分任务，GPU run 沿用固定网格和缓冲地址。<br>**[evidence]** 单 H100、Llama-3.1-8B、合成变长输入，按 P99 TTFT<200 ms 调请求率的 SGLang 对照中，Triton v3.0→FlashInfer v0.2 的中位 ITL 为 29.6→9.1 ms（[MLSys 图 7](https://proceedings.mlsys.org/paper_files/paper/2025/file/dbf02b21d77409a2db30e56866a8ab3a-Paper-Conference.pdf)）。<br>**[takeaway]** Fig. 7 同为单 H100、8B，ShareGPT 的中位 ITL 是 21.7→13.5 ms，合成变长负载才是 29.6→9.1 ms；请求率分别调到同一尾 TTFT 约束，不能把两组混成同请求率的后端倍数。 |
| [NanoFlow: Towards Optimal Large Language Model Serving Throughput](https://www.usenix.org/conference/osdi25/presentation/zhu-kan) | OSDI 2025 | University of Washington · collaborators | **[problem]** 单个 LLM kernel 能用满自己的瓶颈资源，但 decode attention、GEMM、collective 顺序执行时其他资源闲置。<br>**[gap]** 每次只调一个 kernel 或只做跨设备流水，不能在同设备重叠不同资源类型。<br>**[approach]** NanoFlow 分解 nano-batches，按实测干扰搜索设备内 compute／memory／network 流水并管理 KV。<br>**[evidence]** OSDI Figs. 7–8：Llama-2-70B、8×A100 在三种数据集长度分布上，离线吞吐对 TensorRT-LLM 平均为 1.91×，对 vLLM 则为 4.18×；1.64× 是 LMSys-Chat-1M 里对 TensorRT-LLM 的可承载到达率，约束是**平均**每请求 E2E/输出 token ≤200 ms。<br>**[takeaway]** 不是 P99 或逐 token SLA：低到达率时，大 dense batch 反使 NanoFlow 延迟略高。对拆成 nano-batch 的收益应同时看跨资源重叠、重复读权重和排队。 [全文](https://www.usenix.org/system/files/osdi25-zhu-kan.pdf) |
