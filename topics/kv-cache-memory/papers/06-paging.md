# KV 与上下文 · Paging & Cache Allocation

[← 专题入口](../../kv-cache-memory.md) · [工业实现](../industry.md) · [组织与固定平台](../platform.md) · [研究问题与论文](README.md) · [问题速查](README.md#问题速查) · [上一册](05-sharing.md)

<a name="paging--cache-allocation-6"></a>

### Paging & Cache Allocation (7)

#### A1 Map physical pages without blocking growth

把虚拟地址、物理页、分配粒度、碎片、引用和 I/O 注册分开度量。

##### 怎样隔离异构页、地址映射与动态增长？

**同题辨析** · vTensor 和 ConServe 关心地址连续与扩容，DiffKV 压实变长条目，Jenga 适配异质页。固定每轮增长轨迹，分列虚拟地址预留、实占物理页和扩容时的同步停顿。连续地址不保证物理页相邻。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2024 | [vTensor: Flexible Virtual Tensor Management for Efficient LLM Serving](https://arxiv.org/abs/2407.15309) | arXiv 2024 (preprint) | **[problem]** 状态连续增长的 KV 逻辑张量需要复用和共享，却不宜为每次扩展复制物理块。<br>**[gap]** 静态 tensor 预分配浪费容量，固定分页布局又可能限制可调用 kernel。<br>**[approach]** 为增长的逻辑张量保留连续虚拟地址、按需映射物理 chunk；物理 handle 的引用计数允许 fork 时共享映射，并让常规连续张量 kernel 使用该视图。<br>**[evidence]** §7 Figs. 9–10，8×A100 80 GB 服务器，Yi-6B/9B/34B 的单次生成用截取的 LV-Eval，前缀与多轮用 SGLang 合成负载。FlexInfer 报告跨模型平均吞吐为 1.86×，Fig. 10 的 Yi-6B 多轮对 vLLM 最高 2.42×。<br>**[takeaway]** §7 Fig. 10 把 prefix reuse 与 prefix-prefill kernel 分开：低计算量时两边都从缓存得益，高 batch 的差距还来自作者 kernel 实现，不能把总吞吐改善全归给虚拟地址。 [全文](https://arxiv.org/pdf/2407.15309) |
| 2025 | [DiffKV: Differentiated Memory Management for Large Language Models with Parallel KV Compaction](https://doi.org/10.1145/3731569.3764810) | SOSP 2025 | **[problem]** 跨 token、头和层的重要性不同，统一缓存格式浪费精度或内存。<br>**[gap]** 可变 bit/token 若没有紧凑的管理，会因碎片、分配与重排吃掉收益。<br>**[approach]** 多粒度裁剪/量化后用 GPU 并行 compaction 把活跃条目紧密组织，配套 attention 读取。<br>**[evidence]** §7，L40 48 GB、FP16 权重。Fig. 17 用 1,000 个 MATH 请求、QwQ-32B 输出上限 16K，吞吐相对 vLLM 为 5.4×，KIVI 为 3.4×；Table 3 另测 MATH 分数，DiffKV 与 FP16 同为 90.6，缓存用量为 FP16 的 26.8%。<br>**[takeaway]** 5.4× 包括准入更大 batch；Fig. 14 的逐步开销才隔离 allocator：所测 GPU compaction 在 prompt 阶段占总步时不足 0.2%、生成不足 0.9%，两者不是同一个分母。 [全文](https://arxiv.org/pdf/2412.03131) |
| 2025 | [Jenga: Effective Memory Management for Serving LLM with Heterogeneity](https://doi.org/10.1145/3731569.3764823) | SOSP 2025 | **[problem]** 不同层、头与模型需要保留的 token 数量不均时，齐整 block 组仍可浪费大量 HBM。<br>**[gap]** 仅统一缩小 block 无法适应不同层增长速度，固定分配也浪费可重用的映射。<br>**[approach]** 用分组和可重配置内存映射使块大小适配异质依赖，并保留常用 decode 路径。<br>**[evidence]** §7 Figs. 13–16：对所测 vLLM，H100 吞吐平均/最高为 1.80×/4.92×，L4 为 1.69×/3.29×；L4 跳过放不下的 Jamba，vLLM 也跑不完 Ministral 的最长 arXiv-QA 请求。在混合滑窗的 Ministral traces 上，过期窗口 KV 等浪费从 38.2% 降到 0.04%。<br>**[takeaway]** 普通 Llama 吞吐与基线接近；Llama Vision 高负载时容纳更大 batch 虽可降 TTFT，却让 TPOT 更高。要判断是不是分配器改善，先锁相同步内并发再比。 [全文](https://arxiv.org/pdf/2503.18292) |
| 2026 | [ConServe: Contiguity-Preserving Memory Management for Multi-Turn LLM Serving](https://doi.org/10.1109/ISCA66397.2026.00075) | ISCA 2026 | **全文待核。**<br>**[problem]** 多轮会话反复读取不断增长的 KV，如何在保留按需分配的同时减少块表查找和地址翻译开销？<br>**[gap]** 分页便于复用分散的物理显存，但跨块访问会降低翻译局部性。按轮重新分配也难以保持整个会话的连续视图。<br>**[approach]** 据 [IEEE 摘要](https://ieeexplore.ieee.org/document/11617719/)，ConServe 每会话预留连续虚拟地址，用 CUDA VMM 按需映射物理页，扩容时延迟重映射，避免复制 KV。<br>**[evidence]** [ISCA 第 5A 场](https://www.iscaconf.org/isca2026/program/)和[作者书目](https://libingyao.github.io/publications/)指向 Bingyao Li 的内存管理工作。摘要按 vLLM、vAttention-Turn、vAttention-Conv 分列 TTFT 和端到端吞吐，未给出每个峰值的配套配置。<br>**[takeaway]** 应分别测量稳定读取时的地址翻译开销和扩容时的同步停顿。另有同名的 [ICML 共服](https://proceedings.mlr.press/v306/qiao26i.html)和[会话调度](https://arxiv.org/abs/2606.01839)工作，不能借用其评测。<br>**待核问题** 按上述基线顺序，摘要所报 TTFT 最大降幅 74.4%、43.4%、19.1% 和吞吐最大增幅 35.1%、15.6%、12.1% 各落在哪个负载点？第 936–950 页是否给出等显存、等到达流的 p99 扩容停顿？ |

<a name="a2-fit-other-data-and-stage-device-reads"></a>

#### A2 Share HBM between model parameters and active KV

这里改变的是可分给 KV 的显存。若页数没变，只是内核提前把下一块搬到 L2，见[算子专题的 decode 访存](../../kernels-compilers/papers/01-attention-1.md#短-query-如何分摊-tile-并控制归并代价)。

<a name="kv-之外的数据如何与设备读缓冲共用容量"></a>

##### 权重与 KV 争用 HBM 时，哪些页值得让出？

**同题辨析** · Oneiros 要在层执行前补回权重，ELORA 要让适配器和前缀一起可用。ReFrame 即使能借到专家帧，整条轨迹也可能变慢。比较同配置关掉借页和等容量静态分池两个对照，分别记录新增准入、专家回迁和末批完成时刻。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2025 | [Oneiros: KV Cache Optimization through Parameter Remapping for Multi-tenant LLM Serving](https://doi.org/10.1145/3772052.3772215) | SoCC 2025 | **[problem]** 多租户推理遇到 KV 峰值时，稍后才会用到的权重仍占着显存。<br>**[gap]** 把活跃 KV 换到 CPU 再读回需要双向传输，丢弃则要重算。<br>**[approach]** Oneiros 把部分只读参数页改作 KV，按每层传输和可重叠计算时间限制借出层数，执行前从主存单向补回。<br>**[evidence]** GH200、vLLM 0.7.3，Table 1 和图 8，按 Azure 到达轨迹分时共享。每组跨 Alpaca 与 ShareGPT 取均值，对 vLLM，C1（OPT-13B、Llama-2-13B、Llama-3-8B）P99 TBT 降 54.4%、吞吐增 39.9%，C2（OPT-30B/6.7B）分别降 44.8%、增 45.3%。82.5% 属于图 9 的不均匀到达实验。<br>**[takeaway]** 图 17 的 OPT-13B、Alpaca、1 req/s 下激进借页降低尾延迟却抬高均值，移植要重测主机到设备带宽。 [全文](https://arxiv.org/pdf/2507.11507v2) |
| 2026 | [ELORA: Efficient LoRA and KV Cache Management for Multi-LoRA LLM Serving](https://2026.hpca-conf.org/details/hpca-2026-main-conference/13/ELORA-Efficient-LoRA-and-KV-Cache-Management-for-Multi-LoRA-LLM-Serving) | HPCA 2026 | **[problem]** 多 LoRA 服务中，显存若只留下历史 KV 却换走了对应适配器，请求仍要等权重。<br>**[gap]** 固定分池不能互借容量；论文中的 S-LoRA 虽有统一池，却不复用历史 KV。<br>**[approach]** ELORA 把 LoRA 和依赖它的前缀块组织成树，按收益选对象，从叶子换出、从根换入。<br>**[evidence]** §VIII 图 11，Llama3-8B、Llama2-34B、Llama3-70B 分别用 1/4/8×H800，各扫 20/50/100 个 LoRA，在聊天、翻译、个人助理负载上，相对 vLLM 和 S-LoRA，TTFT 平均降 45.7%/43.3%，TPOT 降 37.8%/31.4%，平均 TTFT 低于 500 ms 时的最大 QPS 增 78.9%/49.9%。<br>**[takeaway]** 减少前缀重算也能缓解同批 decode 被阻塞，TPOT 下降不等于 attention 内核加速。 [全文](https://www.cse.ust.hk/~weiwa/papers/elora-hpca26.pdf) |
| 2026 | [ReFrame: Elastic Expert–KV Memory Sharing for Mixture-of-Experts Serving](https://arxiv.org/abs/2612.41967v1) | [ICLR 2027 · Accept](https://openreview.net/forum?id=GYxHHEF2d0&noteId=i78NKb4iEY) | **[problem]** 长请求突发时，暂时不用的专家权重占着显存，KV 空间不足使请求等待。<br>**[gap]** 静态切分不能及时借页，若借走的专家很快被激活，权重恢复又可能拖慢 decode。<br>**[approach]** ReFrame 让同一物理帧在专家张量和原生 KV 块之间切换所有权，保留必要专家，从主机副本恢复归还帧上的权重。<br>**[evidence]** [§5.1、附录表 16](https://arxiv.org/pdf/2612.41967v1#page=24) 4×A100 80 GB、Qwen3-235B-A22B BF16，GovReport 与 WildChat 两组轨迹各 36 请求、每次生成 128 token。同配置禁用→启用借页，A2 完成时间 1,375.78→1,299.46 s，B2 却从 1,275.90 增至 1,330.11 s。<br>**[takeaway]** 两组各两次重复，A 组均快、B 组均慢。对外部卸载系统的整机优势不能单独归给借页，还要看等容量静态切分和专家恢复开销。 |

**Adjacent visual state:** [VLMCache](../../../reviews/KV_RUNTIME_EVIDENCE_FOLLOWUP_20261209.md#publication-and-scope) describes composite visual embeddings and LLM background KV in the paper. The checked public Qwen path confirms visual-embedding reuse, not the paper’s full prefix injection; this is distinct from text APC.

**Cross-topic boundary:** [Stream2LLM](../../runtime-scheduling.md) handles arriving inputs and incremental-prefill decisions. [BidKV](../../runtime-scheduling.md) ranks active requests under KV pressure, not cached-prefix eviction or pool routing.
