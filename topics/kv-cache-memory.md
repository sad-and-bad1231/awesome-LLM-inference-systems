# KV Cache & Context Memory

[← Topics](README.md) · [← Home](../README.md)

**两次前缀命中一样长，为什么一个请求还在等首字？**

| 阅读层 | KV 与上下文 |
|---|---|
| [工业实现](kv-cache-memory/industry.md) | 沿上游源码找入口、选择条件与回退，再核对企业公开的实现。 |
| [组织与固定平台](kv-cache-memory/platform.md) | 分别记匹配长度、实际复用量、读回就绪时间与首个消费位置。 |
| [研究问题与论文](kv-cache-memory/papers/README.md) | 沿 10 个分册查同题对照、原始证据与外推边界。 |

[固定平台实验](kv-cache-memory/platform.md#固定平台实验) · [同题对照](kv-cache-memory/papers/README.md#同题对照) · [问题速查](kv-cache-memory/papers/README.md#问题速查) · [上游](kv-cache-memory/industry.md#open-source-ecosystem) · [企业实践](kv-cache-memory/industry.md#industry-practice--engineering-developments)

## 旧链接索引

原有书签可从这里转到对应原文。

**工业实现**

- <a name="overview--principles"></a>[Overview & principles](kv-cache-memory/industry.md#overview--principles)
- <a name="start-here-follow-one-request"></a>[Start here: follow one request](kv-cache-memory/industry.md#start-here-follow-one-request)
- <a name="open-source-ecosystem"></a>[Open-source ecosystem](kv-cache-memory/industry.md#open-source-ecosystem)
- <a name="上游与跨平台资料"></a>[上游与跨平台资料](kv-cache-memory/industry.md#上游与跨平台资料)
- <a name="read-the-main-path-as-a-state-machine"></a>[Read the main path as a state machine](kv-cache-memory/industry.md#read-the-main-path-as-a-state-machine)
- <a name="前缀空闲页和稀疏索引哪一个能直接用"></a>[前缀、空闲页和稀疏索引，哪一个能直接用？](kv-cache-memory/industry.md#前缀空闲页和稀疏索引哪一个能直接用)
- <a name="source-lab-ready-is-not-the-same-as-hit"></a>[Source lab: ready is not the same as hit](kv-cache-memory/industry.md#source-lab-ready-is-not-the-same-as-hit)
- <a name="同样命中-96-个-token数据从哪里来什么时候可用"></a>[同样命中 96 个 token，数据从哪里来、什么时候可用？](kv-cache-memory/industry.md#同样命中-96-个-token数据从哪里来什么时候可用)
- <a name="industry-practice--engineering-developments"></a>[Industry practice & engineering developments](kv-cache-memory/industry.md#industry-practice--engineering-developments)
- <a name="deepseek-production-kv-state-and-storage"></a>[DeepSeek production KV state and storage](kv-cache-memory/industry.md#deepseek-production-kv-state-and-storage)

**组织与固定平台**

- <a name="固定平台实验"></a>[固定平台实验](kv-cache-memory/platform.md#固定平台实验)
- <a name="组织资源--公开-mod"></a>[组织资源 · 公开 MOD](kv-cache-memory/platform.md#组织资源--公开-mod)

**研究问题与论文**

- <a name="research-directions-6"></a>[Research directions (6)](kv-cache-memory/papers/README.md#research-directions-6)
- <a name="同题对照"></a>[同题对照](kv-cache-memory/papers/README.md#同题对照)
- <a name="问题速查"></a>[问题速查](kv-cache-memory/papers/README.md#问题速查)
- <a name="papers-180"></a><a name="papers-179"></a><a name="papers-183"></a><a name="papers-184"></a><a name="papers-185"></a><a name="papers-192"></a><a name="papers-206"></a>[Papers (206)](kv-cache-memory/papers/README.md#papers-206)
- <a name="foundations"></a>[Foundations](kv-cache-memory/papers/README.md#foundations)
- <a name="surveys"></a>[Surveys](kv-cache-memory/papers/README.md#surveys)

**Prefix & Session Reuse · 1/3**

- <a name="prefix--session-reuse-45"></a><a name="prefix--session-reuse-47"></a><a name="prefix--session-reuse-49"></a><a name="prefix--session-reuse-48"></a>[Prefix & Session Reuse (48)](kv-cache-memory/papers/01-prefix-1.md#prefix--session-reuse-48)
- <a name="p1-find-the-right-prefix-and-preserve-its-identity"></a>[P1 Find the right prefix and preserve its identity](kv-cache-memory/papers/01-prefix-1.md#p1-find-the-right-prefix-and-preserve-its-identity)
- <a name="怎样暴露共享前缀并保持请求身份"></a>[怎样暴露共享前缀并保持请求身份？](kv-cache-memory/papers/01-prefix-1.md#怎样暴露共享前缀并保持请求身份)

**Prefix & Session Reuse · 2/3**

- <a name="p2-repair-a-moved-or-edited-context"></a>[P2 Repair a moved or edited context](kv-cache-memory/papers/01-prefix-2.md#p2-repair-a-moved-or-edited-context)
- <a name="如何识别拼接后需要补算的-token"></a>[如何识别拼接后需要补算的 token？](kv-cache-memory/papers/01-prefix-2.md#如何识别拼接后需要补算的-token)
- <a name="前文未知时能在离线构造阶段纠偏吗"></a>[前文未知时能在离线构造阶段纠偏吗？](kv-cache-memory/papers/01-prefix-2.md#前文未知时能在离线构造阶段纠偏吗)
- <a name="如何延迟绑定位置或修正错位注意力"></a>[如何延迟绑定位置或修正错位注意力？](kv-cache-memory/papers/01-prefix-2.md#如何延迟绑定位置或修正错位注意力)
- <a name="如何显式利用示例子图和片段依赖"></a>[如何显式利用示例、子图和片段依赖？](kv-cache-memory/papers/01-prefix-2.md#如何显式利用示例子图和片段依赖)
- <a name="修改删除或切换状态时旧影响如何处理"></a>[修改、删除或切换状态时旧影响如何处理？](kv-cache-memory/papers/01-prefix-2.md#修改删除或切换状态时旧影响如何处理)
- <a name="如何在预算内分配并执行修补"></a>[如何在预算内分配并执行修补？](kv-cache-memory/papers/01-prefix-2.md#如何在预算内分配并执行修补)
- <a name="能否训练模型适应非前缀复用"></a>[能否训练模型适应非前缀复用？](kv-cache-memory/papers/01-prefix-2.md#能否训练模型适应非前缀复用)

**Prefix & Session Reuse · 3/3**

- <a name="p3-keep-sessions-and-workflow-state-between-calls"></a>[P3 Keep sessions and workflow state between calls](kv-cache-memory/papers/01-prefix-3.md#p3-keep-sessions-and-workflow-state-between-calls)
- <a name="会话回流不确定时逐出谁"></a>[会话回流不确定时逐出谁？](kv-cache-memory/papers/01-prefix-3.md#会话回流不确定时逐出谁)
- <a name="会话状态放在哪层以及怎样恢复"></a>[会话状态放在哪层以及怎样恢复？](kv-cache-memory/papers/01-prefix-3.md#会话状态放在哪层以及怎样恢复)
- <a name="工作流如何暴露可保留或可丢弃的记忆"></a>[工作流如何暴露可保留或可丢弃的记忆？](kv-cache-memory/papers/01-prefix-3.md#工作流如何暴露可保留或可丢弃的记忆)

**Eviction, Compression & Quantization · 1/2**

- <a name="eviction-compression--quantization-61"></a><a name="eviction-compression--quantization-63"></a><a name="eviction-compression--quantization-64"></a>[Eviction, Compression & Quantization (64)](kv-cache-memory/papers/02-eviction-1.md#eviction-compression--quantization-64)
- <a name="c1-size-the-retained-working-set"></a>[C1 Size the retained working set](kv-cache-memory/papers/02-eviction-1.md#c1-size-the-retained-working-set)
- <a name="如何从近期注意力和连续片段选历史"></a>[如何从近期注意力和连续片段选历史？](kv-cache-memory/papers/02-eviction-1.md#如何从近期注意力和连续片段选历史)
- <a name="被删内容再次变重要时如何补回"></a>[被删内容再次变重要时如何补回？](kv-cache-memory/papers/02-eviction-1.md#被删内容再次变重要时如何补回)
- <a name="如何把总预算分到层头和上下文"></a>[如何把总预算分到层、头和上下文？](kv-cache-memory/papers/02-eviction-1.md#如何把总预算分到层头和上下文)
- <a name="能否学习未来价值并在写入时筛选"></a>[能否学习未来价值并在写入时筛选？](kv-cache-memory/papers/02-eviction-1.md#能否学习未来价值并在写入时筛选)
- <a name="如何减少观察窗口和位置偏差"></a>[如何减少观察窗口和位置偏差？](kv-cache-memory/papers/02-eviction-1.md#如何减少观察窗口和位置偏差)
- <a name="如何按输出扰动选择或补偿被删信息"></a>[如何按输出扰动选择或补偿被删信息？](kv-cache-memory/papers/02-eviction-1.md#如何按输出扰动选择或补偿被删信息)

**Eviction, Compression & Quantization · 2/2**

- <a name="c2-encode-the-retained-state-cheaply"></a>[C2 Encode the retained state cheaply](kv-cache-memory/papers/02-eviction-2.md#c2-encode-the-retained-state-cheaply)
- <a name="位宽怎样随通道位置或用途变化"></a>[位宽怎样随通道、位置或用途变化？](kv-cache-memory/papers/02-eviction-2.md#位宽怎样随通道位置或用途变化)
- <a name="如何消除跨层或低秩冗余"></a>[如何消除跨层或低秩冗余？](kv-cache-memory/papers/02-eviction-2.md#如何消除跨层或低秩冗余)
- <a name="如何联合编码相关块和变换分量"></a>[如何联合编码相关块和变换分量？](kv-cache-memory/papers/02-eviction-2.md#如何联合编码相关块和变换分量)
- <a name="如何把解码融入实际读取和乘法"></a>[如何把解码融入实际读取和乘法？](kv-cache-memory/papers/02-eviction-2.md#如何把解码融入实际读取和乘法)
- <a name="压缩表示如何支持查询时选择或重建"></a>[压缩表示如何支持查询时选择或重建？](kv-cache-memory/papers/02-eviction-2.md#压缩表示如何支持查询时选择或重建)
- <a name="c3-recover-quality-or-change-the-workload-contract"></a>[C3 Recover quality or change the workload contract](kv-cache-memory/papers/02-eviction-2.md#c3-recover-quality-or-change-the-workload-contract)
- <a name="如何验证压缩草稿或补偿被删文本"></a>[如何验证压缩草稿或补偿被删文本？](kv-cache-memory/papers/02-eviction-2.md#如何验证压缩草稿或补偿被删文本)
- <a name="音视频或分块任务怎样利用时序冗余"></a>[音视频或分块任务怎样利用时序冗余？](kv-cache-memory/papers/02-eviction-2.md#音视频或分块任务怎样利用时序冗余)

**Sparse KV Retrieval**

- <a name="sparse-kv-retrieval-20"></a><a name="sparse-kv-retrieval-21"></a><a name="sparse-kv-retrieval-22"></a><a name="sparse-kv-retrieval-23"></a><a name="sparse-kv-retrieval-28"></a>[Sparse KV Retrieval (28)](kv-cache-memory/papers/03-sparse.md#sparse-kv-retrieval-28)
- <a name="s1-choose-what-to-retrieve-under-an-accuracy-budget"></a>[S1 Choose what to retrieve under an accuracy budget](kv-cache-memory/papers/03-sparse.md#s1-choose-what-to-retrieve-under-an-accuracy-budget)
- <a name="如何以近似索引缩小检索范围"></a>[如何以近似索引缩小检索范围？](kv-cache-memory/papers/03-sparse.md#如何以近似索引缩小检索范围)
- <a name="如何按几何界页和语义段限制候选"></a>[如何按几何界、页和语义段限制候选？](kv-cache-memory/papers/03-sparse.md#如何按几何界页和语义段限制候选)
- <a name="如何提前发现并调度下一步要读的历史"></a>[如何提前发现并调度下一步要读的历史？](kv-cache-memory/papers/03-sparse.md#如何提前发现并调度下一步要读的历史)
- <a name="哪些头可以共用检索下标"></a>[哪些头可以共用检索下标？](kv-cache-memory/papers/03-sparse.md#哪些头可以共用检索下标)
- <a name="相邻查询何时能复用上一步的注意力结果"></a>[相邻查询何时能复用上一步的注意力结果？](kv-cache-memory/papers/03-sparse.md#相邻查询何时能复用上一步的注意力结果)
- <a name="s2-supply-a-live-sparse-read-without-stalling"></a>[S2 Supply a live sparse read without stalling](kv-cache-memory/papers/03-sparse.md#s2-supply-a-live-sparse-read-without-stalling)
- <a name="稀疏检索与分层存储如何共享接口"></a>[稀疏检索与分层存储如何共享接口？](kv-cache-memory/papers/03-sparse.md#稀疏检索与分层存储如何共享接口)
- <a name="主-kv-还在时为什么仍要重算前缀"></a>[主 KV 还在时为什么仍要重算前缀？](kv-cache-memory/papers/03-sparse.md#主-kv-还在时为什么仍要重算前缀)
- <a name="如何把零碎召回变成连续传输并隐藏等待"></a>[如何把零碎召回变成连续传输并隐藏等待？](kv-cache-memory/papers/03-sparse.md#如何把零碎召回变成连续传输并隐藏等待)
- <a name="s3-reduce-prefill-work-without-changing-decode-inference-claims"></a>[S3 Reduce prefill work without changing decode inference claims](kv-cache-memory/papers/03-sparse.md#s3-reduce-prefill-work-without-changing-decode-inference-claims)
- <a name="只做稀疏预填充能省多少工作"></a>[只做稀疏预填充能省多少工作？](kv-cache-memory/papers/03-sparse.md#只做稀疏预填充能省多少工作)

**Offloading & Tiered Storage · 1/2**

- <a name="offloading--tiered-storage-30"></a><a name="offloading--tiered-storage-34"></a><a name="offloading--tiered-storage-36"></a>[Offloading & Tiered Storage (36)](kv-cache-memory/papers/04-offload-1.md#offloading--tiered-storage-36)
- <a name="o1-restore-reusable-state-on-the-first-token-path"></a>[O1 Restore reusable state on the first-token path](kv-cache-memory/papers/04-offload-1.md#o1-restore-reusable-state-on-the-first-token-path)
- <a name="读压缩表示恢复中间态还是直接重算"></a>[读压缩表示、恢复中间态还是直接重算？](kv-cache-memory/papers/04-offload-1.md#读压缩表示恢复中间态还是直接重算)
- <a name="如何调度-ssd-和多层读回以赶上首-token"></a>[如何调度 SSD 和多层读回以赶上首 token？](kv-cache-memory/papers/04-offload-1.md#如何调度-ssd-和多层读回以赶上首-token)
- <a name="o2-feed-live-decode-history-or-move-attention-near-storage"></a>[O2 Feed live decode history or move attention near storage](kv-cache-memory/papers/04-offload-1.md#o2-feed-live-decode-history-or-move-attention-near-storage)
- <a name="哪些页应先取以及猜错怎么办"></a>[哪些页应先取以及猜错怎么办？](kv-cache-memory/papers/04-offload-1.md#哪些页应先取以及猜错怎么办)
- <a name="能否把部分-attention-移到数据旁"></a>[能否把部分 attention 移到数据旁？](kv-cache-memory/papers/04-offload-1.md#能否把部分-attention-移到数据旁)
- <a name="如何组织设备直读复用和流水缓冲"></a>[如何组织设备直读、复用和流水缓冲？](kv-cache-memory/papers/04-offload-1.md#如何组织设备直读复用和流水缓冲)
- <a name="超压时如何限制活跃集合与批量"></a>[超压时如何限制活跃集合与批量？](kv-cache-memory/papers/04-offload-1.md#超压时如何限制活跃集合与批量)

**Offloading & Tiered Storage · 2/2**

- <a name="o3-retain-idle-state-without-stalls-or-wear"></a>[O3 Retain idle state without stalls or wear](kv-cache-memory/papers/04-offload-2.md#o3-retain-idle-state-without-stalls-or-wear)
- <a name="等待工具期间何时逐出或预取"></a>[等待工具期间何时逐出或预取？](kv-cache-memory/papers/04-offload-2.md#等待工具期间何时逐出或预取)
- <a name="如何给闪存写入和寿命定价"></a>[如何给闪存写入和寿命定价？](kv-cache-memory/papers/04-offload-2.md#如何给闪存写入和寿命定价)
- <a name="如何分开管理完整历史与循环检查点"></a>[如何分开管理完整历史与循环检查点？](kv-cache-memory/papers/04-offload-2.md#如何分开管理完整历史与循环检查点)

**Distributed KV Sharing & Transfer**

- <a name="distributed-kv-sharing--transfer-18"></a><a name="distributed-kv-sharing--transfer-21"></a><a name="distributed-kv-sharing--transfer-23"></a>[Distributed KV Sharing & Transfer (23)](kv-cache-memory/papers/05-sharing.md#distributed-kv-sharing--transfer-23)
- <a name="d1-reuse-state-across-replicas-and-model-variants"></a>[D1 Reuse state across replicas and model variants](kv-cache-memory/papers/05-sharing.md#d1-reuse-state-across-replicas-and-model-variants)
- <a name="跨副本如何定位状态并避免重复生产"></a>[跨副本如何定位状态并避免重复生产？](kv-cache-memory/papers/05-sharing.md#跨副本如何定位状态并避免重复生产)
- <a name="权重不同的模型凭什么共享历史"></a>[权重不同的模型凭什么共享历史？](kv-cache-memory/papers/05-sharing.md#权重不同的模型凭什么共享历史)
- <a name="d2-place-and-move-state-for-an-active-request"></a>[D2 Place and move state for an active request](kv-cache-memory/papers/05-sharing.md#d2-place-and-move-state-for-an-active-request)
- <a name="链路上压多少才抵消编解码"></a>[链路上压多少才抵消编解码？](kv-cache-memory/papers/05-sharing.md#链路上压多少才抵消编解码)
- <a name="远端容量如何参与本次推理"></a>[远端容量如何参与本次推理？](kv-cache-memory/papers/05-sharing.md#远端容量如何参与本次推理)
- <a name="首批数据该按块热度还是层先发"></a>[首批数据该按块、热度还是层先发？](kv-cache-memory/papers/05-sharing.md#首批数据该按块热度还是层先发)

**Paging & Cache Allocation**

- <a name="paging--cache-allocation-6"></a><a name="paging--cache-allocation-7"></a>[Paging & Cache Allocation (7)](kv-cache-memory/papers/06-paging.md#paging--cache-allocation-7)
- <a name="a1-map-physical-pages-without-blocking-growth"></a>[A1 Map physical pages without blocking growth](kv-cache-memory/papers/06-paging.md#a1-map-physical-pages-without-blocking-growth)
- <a name="怎样隔离异构页地址映射与动态增长"></a>[怎样隔离异构页、地址映射与动态增长？](kv-cache-memory/papers/06-paging.md#怎样隔离异构页地址映射与动态增长)
- <a name="a2-fit-other-data-and-stage-device-reads"></a><a name="a2-share-hbm-between-model-parameters-and-active-kv"></a>[A2 Share HBM between model parameters and active KV](kv-cache-memory/papers/06-paging.md#a2-share-hbm-between-model-parameters-and-active-kv)
- <a name="kv-之外的数据如何与设备读缓冲共用容量"></a><a name="权重与-kv-争用-hbm-时哪些页值得让出"></a>[权重与 KV 争用 HBM 时，哪些页值得让出？](kv-cache-memory/papers/06-paging.md#权重与-kv-争用-hbm-时哪些页值得让出)
