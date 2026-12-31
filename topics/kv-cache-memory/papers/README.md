# KV 与上下文 · 研究问题与论文

[← 专题入口](../../kv-cache-memory.md) · [工业实现](../industry.md) · [组织与固定平台](../platform.md)

[同题对照](#同题对照) · [问题速查](#问题速查) · [分册目录](#papers-206)

## Research directions (6)

以长会话回访为例。完整前缀命中可以省去对应的预填充计算。若文档改序、历史被压缩或索引已逐出，命中长度就无法单独预测质量与首字时间。沿下表追踪状态是否有效、能否访问、能否在计算前送达。

| Direction | Papers | First problem to inspect |
|---|---:|---|
| [Prefix & Session Reuse](01-prefix-1.md#prefix--session-reuse-48) | 48 | 相同文本换了前文，还能复用哪段状态？ [P1](01-prefix-1.md#p1-find-the-right-prefix-and-preserve-its-identity) · [P2](01-prefix-2.md#p2-repair-a-moved-or-edited-context) · [P3](01-prefix-3.md#p3-keep-sessions-and-workflow-state-between-calls) |
| [Eviction, Compression & Quantization](02-eviction-1.md#eviction-compression--quantization-64) | 64 | 删掉哪些历史会伤及后续追问，保留部分怎样少占字节？ [C1](02-eviction-1.md#c1-size-the-retained-working-set) · [C2](02-eviction-2.md#c2-encode-the-retained-state-cheaply) · [C3](02-eviction-2.md#c3-recover-quality-or-change-the-workload-contract) |
| [Sparse KV Retrieval](03-sparse.md#sparse-kv-retrieval-28) | 28 | 每轮少读历史，能覆盖建索引和补取的时间吗？ [S1](03-sparse.md#s1-choose-what-to-retrieve-under-an-accuracy-budget) · [S2](03-sparse.md#s2-supply-a-live-sparse-read-without-stalling) · [S3](03-sparse.md#s3-reduce-prefill-work-without-changing-decode-inference-claims) |
| [Offloading & Tiered Storage](04-offload-1.md#offloading--tiered-storage-36) | 36 | 冷前缀来得及读回吗，何时重算更快？ [O1](04-offload-1.md#o1-restore-reusable-state-on-the-first-token-path) · [O2](04-offload-1.md#o2-feed-live-decode-history-or-move-attention-near-storage) · [O3](04-offload-2.md#o3-retain-idle-state-without-stalls-or-wear) |
| [Distributed KV Sharing & Transfer](05-sharing.md#distributed-kv-sharing--transfer-23) | 23 | 远端副本能否被当前请求及时读到，改过权重后还能否沿用？ [D1](05-sharing.md#d1-reuse-state-across-replicas-and-model-variants) · [D2](05-sharing.md#d2-place-and-move-state-for-an-active-request) |
| [Paging & Cache Allocation](06-paging.md#paging--cache-allocation-7) | 7 | 空闲字节能否组成下一步所需的页，代价由谁承担？ [A1](06-paging.md#a1-map-physical-pages-without-blocking-growth) · [A2](06-paging.md#a2-share-hbm-between-model-parameters-and-active-kv) |
| **Total** | **206** | |

## 同题对照

把一次命中拆成身份相符、物理可达、语义有效、消费前就绪。沿 [SAGE 复用](https://workbench.sage.org.ai/#/topics/kv-reuse)、[驱逐](https://workbench.sage.org.ai/#/topics/kv-eviction)和[稀疏 KV](https://workbench.sage.org.ai/#/topics/sparse-kv) 分开查三件事。哪些状态必须同时有效？哪些页仍有别处的有效副本？若现在不取，到下一次实际读取前还来得及吗？

**前沿问题 · 选页提前，为什么读盘仍会晚？** MFlashKV 从第 ℓ−2 层的 MoE 前开始选页，到第 ℓ 层 attention 前只有该 MoE 和第 ℓ−1 层的计算时间。选页、查缓存、规划和读回共用这段时间。固定选页结果，分别延后提交、打乱物理布局，区分提交太晚与随机读太慢。

**回流后还要验证什么？** [FolioKV](03-sparse.md#主-kv-还在时为什么仍要重算前缀) 的必要索引缺了一页，就无法从主 KV 的最长命中处继续。[PREMIX](04-offload-2.md#如何分开管理完整历史与循环检查点) 即使找到多个合法恢复点，也要比较回读与剩余重算。固定回流轨迹，依次记录主 KV 最长命中、所有必需状态共同可用的位置、实际恢复位置和首字时间。前两项之差查缺页，共同可用位置与实际恢复位置之差查代价决策，再用同一到达流验证排队是否抵消节省。

**从上游到企业实现**

| [上游决策点（独立快照）](../industry.md#上游与跨平台资料) | [企业公开证据与适用边界](../industry.md#industry-practice--engineering-developments) |
|---|---|
| [vLLM](https://docs.vllm.ai/en/stable/design/prefix_caching/)的块哈希确认前缀身份，[混合管理器](https://docs.vllm.ai/en/stable/design/hybrid_kv_cache_manager/)再求各组都能恢复的位置。[Ascend](https://docs.vllm.ai/projects/ascend/en/main/user_guide/feature_guide/kv_cache_pool_ascend_store.html) Store 处理跨实例共享。 | [MiniMax](https://github.com/MiniMax-AI/MiniMax-M4/blob/d9eb072eccf724f68ad96c53d0a57cd887d4843c/docs/MiniMax_M4_Technical_Report.pdf) M4 训练索引器提前选块，[MFlashKV](https://github.com/MiniMax-AI/MFlashKV/blob/d9abc9d4d152347b2ddcc4bfca6352596f69c326/README.md) 的公开传输接口接收已确定的读写地址。前缀恢复查 TTFT，逐层供数查超期页与 TPOT。 |

**重点问题** · 点击论文简称进入对应小组。中栏数字沿用作者实验，右栏的[验证范围](../../README.md#验证范围)针对[固定平台](../platform.md#固定平台实验)，均为实验建议。

| 小问题与论文 | 已经验证到哪一步 | 结论边界与固定平台验证 |
|---|---|---|
| **主机命中值得保留吗？**<br>[Prompt Cache](01-prefix-1.md#怎样暴露共享前缀并保持请求身份) · [HotPrefix](01-prefix-3.md#会话状态放在哪层以及怎样恢复) | Prompt Cache 在所测 Llama-7B 上相对重算，CPU 驻留的 TTFT 加速 1.5–3×，GPU 驻留 5–10×。HotPrefix 控制哪些逐出块进入主机，A6000 整批吞吐对仅 GPU 的 SGLang-LRU 为 1.55–2×。 | 前者量读回价值，后者还要支付写入。把只用一次的块分离出来，观察写队列是否拖慢热块恢复。<br>**本版观测** · 固定到达流、本地命中页与写回策略，分别省略请求级 max_load_tokens 和置零。先按两组全部请求比较，再按是否触发 H2D 拆分，逐请求核对读回字节、实际补算的提示 token、TTFT 和完整输出。 |
| **文档换位置后，旧 KV 能直接用吗？**<br>[Cache-Craft](01-prefix-2.md#如何识别拼接后需要补算的-token) · [CacheBlend](01-prefix-2.md#如何识别拼接后需要补算的-token) | CacheBlend 对每次六个 512-token 检索块选择性重算，TTFT 对全重算加速 2.2–3.3×。Cache-Craft 在 2WikiMQA、Llama3-8B 上重算 30% 得 71.2% 好评，直接复用 29.8%，全重算 76.9%。 | 旧状态携带旧前文。[SurroKV](01-prefix-2.md#前文未知时能在离线构造阶段纠偏吗) 在 LongBench 上给不同选择器加同一占位前文，收益有正有负。固定选择器与修补比例，再换构造方式。按位置变化与跨文档依赖分桶，同时报质量缺口和重算比例。普通 prefix hash 不能担保重排安全。<br>**代理实验** · 以重排后的完整重算作参考，记录严格前缀匹配在哪里终止。强制复用中间文档还需要修复实现，不能把普通未命中当作修复失败。 |
| **容量受限时删 token 还是限制 head？**<br>[H2O](02-eviction-1.md#如何从近期注意力和连续片段选历史) · [SnapKV](02-eviction-1.md#如何从近期注意力和连续片段选历史) · [DuoAttention](02-eviction-1.md#如何把总预算分到层头和上下文) | H2O 追踪重频与近期 token，SnapKV 从提示尾部选历史，A100 B2、16K 入、2K 缓存的 decode 约快 3.6×。DuoAttention 保留整头历史，所测 MHA/GQA 单针接近完整注意力分别用了 25%/50% 检索头。 | 同一显存预算下比较多针、长生成和后续追问。头比例不能直接换算成物理 KV 节省。<br>**额外条件** · 需可控的逐 token 驱逐或逐 head 保留。记录同一层分配给 KV 的完整物理页和有效槽，再核对提交与各 rank 确认。零填充保留原页时不计容量收益，零提交的提速不能归给压缩。 |
| **量化到底省了什么？**<br>[KIVI](02-eviction-2.md#位宽怎样随通道位置或用途变化) · [KVQuant](02-eviction-2.md#位宽怎样随通道位置或用途变化) | KIVI 分别处理 K/V 的异常分布，A100 实验逐步扩大 batch 至 OOM。KVQuant 在 LLaMA-7B、WikiText-2、3 bit 时把量化移到 RoPE 前，PPL 低 0.82。 | 前者支撑容量曲线，后者隔离变换位置。固定 batch 再测反量化读放大，别把能多装的请求计入单请求加速。<br>**代理实验** · 对可用缓存格式核算单页有效载荷、尺度、对齐后总字节和最大块数。若只能量化权重，就只报腾出的显存，不能归给 KV 量化。 |
| **选中的历史能及时送到吗？**<br>[PQCache](03-sparse.md#如何以近似索引缩小检索范围) · [Quest](03-sparse.md#如何按几何界页和语义段限制候选) · [ShadowKV](04-offload-1.md#哪些页应先取以及猜错怎么办) | PQCache 用压缩索引检索，70B 对照含模拟 CPU 配额。Quest 在 32K、预算 2048 时，整模型 decode 对 FlashInfer 随权重 FP16→4 bit 从 1.74× 变为 2.23×。ShadowKV 在 A100、Llama-3.1-8B、122K 下吞吐 80.78→245.90 tok/s（3.04×），batch 同时从 4 提至 24。 | 固定权重、并发与召回，分开计选页、规划和读回。<br>**额外条件** · 需有查询相关索引和分层读回。[固定版](../platform.md#固定平台实验)的稀疏卸载缺少 A2 主机绑定，普通前缀 H2D 无法替代逐层取数。在同一时钟上算余量：主计算流到达等待点的时刻减去最后一张必需页就绪的时刻。若前者为 8 ms、后者为 11 ms，缺口是 3 ms；改用已等完的实际消费时刻就看不到缺口。 |
| **复用边界跨到哪里？**<br>[LMCache](05-sharing.md#跨副本如何定位状态并避免重复生产) · [DroidSpeak](05-sharing.md#权重不同的模型凭什么共享历史) · [CacheGen](05-sharing.md#链路上压多少才抵消编解码) | LMCache 在单节点 H100 模拟多轮、同 TTFT 下 QPS 为对照 2.3–14×。CacheGen 在 3 Gbps 对传文本再预填充的 TTFT 改善 3.1–4.7×。DroidSpeak 在八对微调模型间对接收方完整 prefill 为 1.7–3.1×。 | 分开验证共享存储、链路编解码和跨权重修复。前两项成立也无法推出另一模型可直接消费。<br>**本版观测** · 共享池就绪后，固定模型修订、ID 和布局。对照第二个副本跨实例读回与本地重算，按 rank 记末页可读时刻和实际补算量，找贪心续写首次分叉。若只有单机卸载，跨实例一项留空。换模型后须重验状态语义。 |
| **空闲页足够为什么仍然分不出状态？**<br>[Marconi](01-prefix-3.md#会话回流不确定时逐出谁) · [vTensor](06-paging.md#怎样隔离异构页地址映射与动态增长) · [Jenga](06-paging.md#怎样隔离异构页地址映射与动态增长) | vTensor 处理虚实地址映射。Jenga 针对异构缓存，H100 对所测 vLLM 平均吞吐 1.80×。Marconi 还考虑混合模型状态的重建代价，Jamba-1.5-Mini 上单条 SWE-bench 轨迹对同准入、LRU 逐出的 SGLang+，p95 TTFT 降 22%，p5 升 6.3%。 | 按层组看碎片、过期窗口和可恢复检查点。缺失循环状态时，逻辑连续的 token 也可能需要重放。<br>**本版观测** · 在支持的混合模型上，对照同一步新产生与前一步已发布的循环状态。并列记录各组命中末端、共同恢复点与空闲页数。若推迟一轮后空闲页未增却分配成功，核查当步登记的循环状态哈希。 |

### 问题速查

括号为论文数。每篇只在一个小问题下完整收录，跨问题对照沿用同一条目。

- **Prefix & Session Reuse** · [怎样暴露共享前缀并保持请求身份？](01-prefix-1.md#怎样暴露共享前缀并保持请求身份)（4） · [如何识别拼接后需要补算的 token？](01-prefix-2.md#如何识别拼接后需要补算的-token)（7） · [前文未知时能在离线构造阶段纠偏吗？](01-prefix-2.md#前文未知时能在离线构造阶段纠偏吗)（1） · [如何延迟绑定位置或修正错位注意力？](01-prefix-2.md#如何延迟绑定位置或修正错位注意力)（3） · [如何显式利用示例、子图和片段依赖？](01-prefix-2.md#如何显式利用示例子图和片段依赖)（5） · [修改、删除或切换状态时旧影响如何处理？](01-prefix-2.md#修改删除或切换状态时旧影响如何处理)（4） · [如何在预算内分配并执行修补？](01-prefix-2.md#如何在预算内分配并执行修补)（7） · [能否训练模型适应非前缀复用？](01-prefix-2.md#能否训练模型适应非前缀复用)（2） · [会话回流不确定时逐出谁？](01-prefix-3.md#会话回流不确定时逐出谁)（4） · [会话状态放在哪层以及怎样恢复？](01-prefix-3.md#会话状态放在哪层以及怎样恢复)（5） · [工作流如何暴露可保留或可丢弃的记忆？](01-prefix-3.md#工作流如何暴露可保留或可丢弃的记忆)（6）
- **Eviction, Compression & Quantization** · [如何从近期注意力和连续片段选历史？](02-eviction-1.md#如何从近期注意力和连续片段选历史)（6） · [被删内容再次变重要时如何补回？](02-eviction-1.md#被删内容再次变重要时如何补回)（4） · [如何把总预算分到层、头和上下文？](02-eviction-1.md#如何把总预算分到层头和上下文)（5） · [能否学习未来价值并在写入时筛选？](02-eviction-1.md#能否学习未来价值并在写入时筛选)（6） · [如何减少观察窗口和位置偏差？](02-eviction-1.md#如何减少观察窗口和位置偏差)（4） · [如何按输出扰动选择或补偿被删信息？](02-eviction-1.md#如何按输出扰动选择或补偿被删信息)（6） · [位宽怎样随通道、位置或用途变化？](02-eviction-2.md#位宽怎样随通道位置或用途变化)（7） · [如何消除跨层或低秩冗余？](02-eviction-2.md#如何消除跨层或低秩冗余)（6） · [如何联合编码相关块和变换分量？](02-eviction-2.md#如何联合编码相关块和变换分量)（4） · [如何把解码融入实际读取和乘法？](02-eviction-2.md#如何把解码融入实际读取和乘法)（3） · [压缩表示如何支持查询时选择或重建？](02-eviction-2.md#压缩表示如何支持查询时选择或重建)（3） · [如何验证压缩草稿或补偿被删文本？](02-eviction-2.md#如何验证压缩草稿或补偿被删文本)（4） · [音视频或分块任务怎样利用时序冗余？](02-eviction-2.md#音视频或分块任务怎样利用时序冗余)（6）
- **Sparse KV Retrieval** · [如何以近似索引缩小检索范围？](03-sparse.md#如何以近似索引缩小检索范围)（6） · [如何按几何界、页和语义段限制候选？](03-sparse.md#如何按几何界页和语义段限制候选)（6） · [如何提前发现并调度下一步要读的历史？](03-sparse.md#如何提前发现并调度下一步要读的历史)（3） · [哪些头可以共用检索下标？](03-sparse.md#哪些头可以共用检索下标)（1） · [相邻查询何时能复用上一步的注意力结果？](03-sparse.md#相邻查询何时能复用上一步的注意力结果)（1） · [稀疏检索与分层存储如何共享接口？](03-sparse.md#稀疏检索与分层存储如何共享接口)（6） · [主 KV 还在时为什么仍要重算前缀？](03-sparse.md#主-kv-还在时为什么仍要重算前缀)（1） · [如何把零碎召回变成连续传输并隐藏等待？](03-sparse.md#如何把零碎召回变成连续传输并隐藏等待)（3） · [只做稀疏预填充能省多少工作？](03-sparse.md#只做稀疏预填充能省多少工作)（1）
- **Offloading & Tiered Storage** · [读压缩表示、恢复中间态还是直接重算？](04-offload-1.md#读压缩表示恢复中间态还是直接重算)（5） · [如何调度 SSD 和多层读回以赶上首 token？](04-offload-1.md#如何调度-ssd-和多层读回以赶上首-token)（8） · [哪些页应先取以及猜错怎么办？](04-offload-1.md#哪些页应先取以及猜错怎么办)（5） · [能否把部分 attention 移到数据旁？](04-offload-1.md#能否把部分-attention-移到数据旁)（3） · [如何组织设备直读、复用和流水缓冲？](04-offload-1.md#如何组织设备直读复用和流水缓冲)（4） · [超压时如何限制活跃集合与批量？](04-offload-1.md#超压时如何限制活跃集合与批量)（3） · [等待工具期间何时逐出或预取？](04-offload-2.md#等待工具期间何时逐出或预取)（3） · [如何给闪存写入和寿命定价？](04-offload-2.md#如何给闪存写入和寿命定价)（1） · [如何分开管理完整历史与循环检查点？](04-offload-2.md#如何分开管理完整历史与循环检查点)（4）
- **Distributed KV Sharing & Transfer** · [跨副本如何定位状态并避免重复生产？](05-sharing.md#跨副本如何定位状态并避免重复生产)（6） · [权重不同的模型凭什么共享历史？](05-sharing.md#权重不同的模型凭什么共享历史)（3） · [链路上压多少才抵消编解码？](05-sharing.md#链路上压多少才抵消编解码)（4） · [远端容量如何参与本次推理？](05-sharing.md#远端容量如何参与本次推理)（7） · [首批数据该按块、热度还是层先发？](05-sharing.md#首批数据该按块热度还是层先发)（3）
- **Paging & Cache Allocation** · [怎样隔离异构页、地址映射与动态增长？](06-paging.md#怎样隔离异构页地址映射与动态增长)（4） · [权重与 KV 争用 HBM 时，哪些页值得让出？](06-paging.md#权重与-kv-争用-hbm-时哪些页值得让出)（3）

<a name="papers-180"></a>

<a name="papers-179"></a>

<a name="papers-183"></a>

<a name="papers-184"></a>

<a name="papers-185"></a>

<a name="papers-192"></a>

## Papers (206)

- [Prefix & Session Reuse · 1/3](01-prefix-1.md)（4 篇）
- [Prefix & Session Reuse · 2/3](01-prefix-2.md)（29 篇）
- [Prefix & Session Reuse · 3/3](01-prefix-3.md)（15 篇）
- [Eviction, Compression & Quantization · 1/2](02-eviction-1.md)（31 篇）
- [Eviction, Compression & Quantization · 2/2](02-eviction-2.md)（33 篇）
- [Sparse KV Retrieval](03-sparse.md)（28 篇）
- [Offloading & Tiered Storage · 1/2](04-offload-1.md)（28 篇）
- [Offloading & Tiered Storage · 2/2](04-offload-2.md)（8 篇）
- [Distributed KV Sharing & Transfer](05-sharing.md)（23 篇）
- [Paging & Cache Allocation](06-paging.md)（7 篇）

## Foundations

| Paper | Venue | Representative affiliations | Why it matters |
|---|---|---|---|
| [Efficient Memory Management for Large Language Model Serving with PagedAttention](https://doi.org/10.1145/3600006.3613165) | SOSP 2023 | UC Berkeley · Stanford · UC San Diego | **[problem]** 不同请求 KV 随生成增长，预分配最长序列和要求物理连续会浪费 GPU 容量。<br>**[gap]** 动态 batching 本身不能收回分配碎片，也难高效共享并行候选的共同前缀。<br>**[approach]** 把 KV 划成页，以逻辑块表到物理槽的映射按需分配，并在候选分叉时 copy-on-write。<br>**[evidence]** [作者全文 Fig. 12–13](https://arxiv.org/html/2309.06180)：ShareGPT 的 basic-sampling 对照中，同近似延迟下 vLLM 比 Orca (Oracle) 可承受高 1.7–2.7× 的到达率。<br>**[takeaway]** 图 12(f) 的反例是 OPT-175B/Alpaca：短序列且 KV 空间充足，Orca 也能组大 batch，瓶颈转向计算，分页优势随之缩小；它没有让每个 token 的 KV 变小。 |
| [Mooncake: Trading More Storage for Less Computation — A KVCache-centric Architecture for Serving LLM Chatbot](https://www.usenix.org/conference/fast25/presentation/qin) | FAST 2025 | Moonshot AI · Tsinghua University | **[problem]** 长上下文服务在 prefill 与 decode 分离后，需要把已有 KV 及时提供给目标执行者。<br>**[gap]** 无条件复制或只看缓存命中率会漏掉网络传输、读层位置及排队。<br>**[approach]** 让 KV cache 作为共享状态与传输层，分别调度阶段资源及前缀缓存，并比较重算与恢复。<br>**[evidence]** [FAST 正文 Fig. 12](https://www.usenix.org/system/files/fast25-qin.pdf)：迁移 40GB 的 Llama3-70B/128K 等效数据、并发 64，4×200/8×400Gbps 配置达到 87/190GB/s，分别约为 TCP 的 2.4×/4.6×。<br>**[takeaway]** 不要把链路带宽倍率当作首 token 加速：图 14 的另一组 128K 请求中，前缀缓存比例从 0% 变为 95%，prefill 时间降 92%，含排队、传输与 HBM 装载的 TTFT 降 86%。 |
| [vAttention: Dynamic Memory Management for Serving LLMs without PagedAttention](https://doi.org/10.1145/3669940.3707256) | ASPLOS 2025 | Microsoft Research · IISc | **[problem]** KV 动态增长需要按需分配物理内存，但部分高性能 attention kernel 只接收虚拟连续的地址。<br>**[gap]** 为每个后端实现显式 PagedAttention 要改 kernel，也可能限制最新 kernel 的可用性。<br>**[approach]** 用 CUDA VMM 保留虚拟连续布局、按需绑定物理页，并把页分配和设备计算重叠。<br>**[evidence]** [作者全文 Fig. 11–12](https://arxiv.org/html/2405.04437)：arXiv-Summarization 离线一至两张 H100 的设置，Yi-6B 由 FA2_vAttention 换成 FA3_vAttention 最高再快 1.35×；图 12 单列分配重叠效应。<br>**[takeaway]** 图 11 的 1.35× 来自换 kernel；图 15 才对照物理页粒度：同一 OpenChat 7 QPS 动态轨迹下，Llama-3-8B 由 2 MB 页改为 64 KB 页，最大在跑 batch 从 203 增至 258。 |
| [Strata: Hierarchical Context Caching for Long Context Language Model Serving](https://www.usenix.org/conference/osdi26/presentation/xie-zhiqiang) | OSDI 2026 | Stanford · NVIDIA · collaborators | **[problem]** 长上下文 KV 分层缓存命中时，装载与 prefill/decode 仍会争资源并降低在线吞吐。<br>**[gap]** 仅靠按固定块计算命中率不会显示 I/O stall、CPU/设备干扰和存储 layout 流量。<br>**[approach]** 分开 GPU 工作布局和持久页布局，配合 I/O 路径与 cache-aware scheduling，让恢复与计算更好重叠。<br>**[evidence]** [OSDI 正文 Fig. 13](https://www.usenix.org/system/files/osdi26-xie-zhiqiang.pdf)：8×H20 的 DeepSeek-V3 存储实验、12 req/s，page-first 相对已使用较大页的对照平均 TTFT 快 2.1×、吞吐 1.3×。<br>**[takeaway]** 图 14–15 的 LooGLE 对照又把链路和调度拆开：即便 GH200 上改用 Strata I/O 后主机到 GPU 带宽由 40 升至 150 GB/s，只换 I/O 的系统仍未跑赢带完整调度器的 PCIe 版。 |

## Surveys

| Lens | Survey | Publication | Scope |
|---|---|---|---|
| Long-context CAP trade-offs | [The CAP Principle for LLM Serving: A Survey of Long-Context Large Language Model Serving](https://arxiv.org/abs/2405.11299) | arXiv 2024 (survey preprint) | **[problem]** 长上下文使有效上下文、任务质量和服务成本同时成为约束。<br>**[gap]** 只看组件提速无法知道用户牺牲哪一项。<br>**[approach]** 拆分模型层和 agent 层，并按 Context、Accuracy、Performance 六种目标组合整理。<br>**[evidence]** Table 1 标明文献目标，Table 2 对照模型记忆的组织、检索、更新和淘汰，两张表都不构成统一对照实验。<br>**[takeaway]** 把 CAP 当成提出质量和成本问题的框架，而不是形式化不可能性证明。 [全文](https://arxiv.org/html/2405.11299v2) |
| KV: token / model / systems | [A Survey on Large Language Model Acceleration based on KV Cache Management](https://openreview.net/forum?id=z3JZzu9EA3) | TMLR 2025 | **[problem]** KV 避免重算却增加长输入的容量及搬运开销。<br>**[gap]** 将所有释放 HBM 的做法归为压缩，会混淆表示变化、存放区域和访问策略。<br>**[approach]** 从 token、模型、系统三层整理选择、表示到硬件感知调度。<br>**[evidence]** TMLR 正式稿 §4.1 Table 2 将永久淘汰与动态选择作为两列：H₂O 会更新选择但被淘汰项不再可见，Quest 则可在后续步骤重选块；§7 Table 13 列任务覆盖，不是方案排名。<br>**[takeaway]** 查方案先问 KV 是否还在、谁来读取以及是否改变任务质量。 [全文](https://openreview.net/attachment?id=z3JZzu9EA3&name=pdf) |
| KV: system behavior | [Towards Efficient Large Language Model Serving: A Survey on System-Aware KV Cache Optimization](https://aclanthology.org/2026.findings-acl.1916/) | ACL Findings 2026 | **[problem]** 服务时 KV 管理会同时改变执行时机、物理放置与数据表示。<br>**[gap]** 以 prefill 或 decode 划分不能说明不同策略有哪些潜在协同。<br>**[approach]** 限于 serving-time 无重训优化，以时间、空间、结构建立行为、目标与共现关系。<br>**[evidence]** Table 7 汇总文献的优化目标，Tables 11–12 将论文内的加权共现作 Tanimoto 归一化；硬件感知执行与跨设备编排得 0.53，而非 53% 的实测性能增益。<br>**[takeaway]** 用来选择应做联合消融的组合，而不是估计两种优化相加的收益。 [全文](https://aclanthology.org/2026.findings-acl.1916.pdf) |
