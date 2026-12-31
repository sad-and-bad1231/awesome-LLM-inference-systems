# KV 与上下文 · Sparse KV Retrieval

[← 专题入口](../../kv-cache-memory.md) · [工业实现](../industry.md) · [组织与固定平台](../platform.md) · [研究问题与论文](README.md) · [问题速查](README.md#问题速查) · [上一册](02-eviction-2.md) · [下一册](04-offload-1.md)

<a name="sparse-kv-retrieval-20"></a>

<a name="sparse-kv-retrieval-21"></a>

<a name="sparse-kv-retrieval-22"></a>

<a name="sparse-kv-retrieval-23"></a>

### Sparse KV Retrieval (28)

#### S1 Choose what to retrieve under an accuracy budget

按 Q/索引选择少量历史并读回，须支付索引开销并验证遗漏造成的质量变化。

##### 如何以近似索引缩小检索范围？

**同题辨析** · PQCache 先聚类，Twindex 多级精排，Self-Indexing 让压缩键兼作索引。Coarse Semantic Blocks 表 2 在 Qwen3.5-4B、512K、预算 1/16 下，用通用文本、RULER-5 样例、当前提示前 64K 拟合质心，MK-3 分别为 1%、91%、95%。换成未见领域，能否跨请求复用质心来省首次拟合？

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Twindex: Index Cache Offloading with Coarse-to-Fine Selection for Long-Context Sparse-Attention Serving](https://arxiv.org/abs/2611.25078) | arXiv 2026 (Nov preprint) | **[problem]** 原生稀疏模型虽少搬 payload，解码仍要扫全量 index key，长输入时索引本身占住 HBM。<br>**[gap]** 直接把原生索引搬 host 会拉高带宽开销，完全复制在设备又限制并发。<br>**[approach]** 用设备压缩残差索引初筛，host 原始索引精排，且保留最终 KV 的原生读路径。<br>**[evidence]** v1 表 3，GPU-A（179 GiB HBM）、992K prompt、并发 128。SGLang 中 HiSparse-Opt→Twindex 的平均 TPOT 在 DeepSeek V4.1-Flash（TP4）从 22.6 增到 24.1 ms，在 GLM-5.2（TP8）从 61.1 降到 33.8 ms。<br>**[takeaway]** 减索引 HBM 和更大可准入并发不是同一步加速；候选初筛不保证得到原生 Top-K。 [全文](https://arxiv.org/pdf/2611.25078v1) |
| 2025 | [PQCache: Product Quantization-based KVCache for Long Context LLM Inference](https://arxiv.org/abs/2407.12820v2) | PACMMOD / SIGMOD 2025 | **[problem]** 长上下文若保留全部 KV 在显存会挤掉请求，而每步读回完整键再做筛选也很慢。<br>**[gap]** 只保留高分 token 会失去未来召回；传统聚类的启动时间可能卡住首轮 decode。<br>**[approach]** CPU 聚类生成乘积量化 key 索引并和 GPU prefill 重叠，按 query 筛选后搬回真实 KV。<br>**[evidence]** v2 表 6 在 4×A800 80GB 做 Llama-3.1-70B 流水并行，并相对 8B 设置**模拟**每 GPU 的 CPU 资源为一半或相同；128K LongBench 的 Qasper 分数依次为 full 49.97、半份 49.25、同份 49.02，并非更多 CPU 必然提高质量。<br>**[takeaway]** 主要时间指标 TT2T 包含初次聚类影响，不能替换为 TTFT，也不等价于原注意力。 [全文](https://arxiv.org/html/2407.12820v2) |
| 2026 | [RetroInfer: A Vector Storage Engine for Scalable Long-Context LLM Inference](https://doi.org/10.14778/3796195.3796212) | PVLDB 2026 | **[problem]** 历史 KV 作为向量检索时，长输入和大 batch 会把索引、跨 PCIe 数据与注意力读相互耦合。<br>**[gap]** 逐 token 精查或每步把全部候选搬回 GPU 会限制并发。<br>**[approach]** 将粗/细索引、检索与近似贡献计算分派给 CPU/GPU，并用 wave buffer 管关键页。<br>**[evidence]** PVLDB 定稿图 12 的单 A100 80GB、Llama3-8B-1048K，30K/60K/120K 下峰值 decode 吞吐较 full attention 为 4.1×／4.4×／4.4×。<br>**[takeaway]** wave buffer 提升可用 batch，不能把峰值吞吐当作单请求延迟或所有候选都回查。 [全文](https://www.vldb.org/pvldb/vol19/p1016-lu.pdf) |
| 2026 | [Self-Indexing KVCache: Predicting Sparse Attention from Compressed Keys](https://doi.org/10.1609/aaai.v40i33.39988) | AAAI 2026 | **[problem]** 检索索引与 KV 各存一份会重复占显存，低比特缓存又容易失去相似性关系。<br>**[gap]** 全量点积筛选读量大，外加高精度索引让压缩打折。<br>**[approach]** 用旋转后的 sign-bit 表示兼作检索索引，查表近似打分并只对选中 token 做稀疏 attention。<br>**[evidence]** 图 5 的测试平台列 RTX 4090 和 A100 40GB。Llama3.1-8B、动态选 7.5% token 下，作者报告约 5× KV footprint 降幅；表 4 的 16K/batch 10 检索与内核数据单独测。<br>**[takeaway]** 表 4 的 16K、batch 10 中，以压缩 key 选块的检索为 0.039 ms（Quest 0.041），但都只读 7.5% 时自研 attention 为 0.116 ms，对照 paged attention 为 0.101 ms；索引收益与等预算内核收益可以异号。 [全文](https://arxiv.org/html/2603.14224) |
| 2026 | [Seer: Efficient KV Cache Management for LLM Acceleration via Mitigating Semantic Search Inefficiency](https://aclanthology.org/2026.emnlp-main.1852/) | EMNLP 2026 Main ([code](https://github.com/Acaciasama/Seer)) | **[problem]** 近似语义索引即使能少读 KV，也可能在空簇、扫描范围或码本计算上浪费时间。<br>**[gap]** 全查具有高 IO，普通 PQ 检索可能给无有效 token 的簇分配预算。<br>**[approach]** 分组聚类后用有效簇过滤与查表局部打分来缩小搜索空间。<br>**[evidence]** ACL 定稿附录表 7 在 A40 48GB、Llama-3.1-8B-Instruct、32K 的 attention 计时，Seer/PQ/full 为 0.17/0.51/0.90 ms；附录表 9 另用 LongBench 比搜索范围。<br>**[takeaway]** 算子计时不能写为请求延迟；扫描范围缩小会让质量和速度发生实际权衡。 [全文](https://aclanthology.org/2026.emnlp-main.1852.pdf) |
| 2026 | [Coarse Semantic Blocks for Efficient Training-Free Sparse Attention](https://arxiv.org/abs/2611.04313v1) | [ICLR 2027 · Accept](https://openreview.net/forum?id=ep5HPEq9qV&noteId=sHDKYLB2lv) | **[problem]** 超长输入即便能放进显存，逐 query 全扫仍使建缓存和读缓存都很慢。<br>**[gap]** ClusterKV 在稠密 prefill 中为以后建立索引，当前输入本身仍付全扫成本。<br>**[approach]** 在每层每个 KV head 上按当前 prompt 的 key 聚成约 2048-token 大块，汇总同组查询头的质心打分。prefill 与 decode 都对入选块及最近的原始 KV 做因果注意力。<br>**[evidence]** [表 13](https://arxiv.org/pdf/2611.04313v1#page=22) Qwen3.5-4B、单 H200、BF16、B1、512K、预算 L/16。对同栈稠密路径，计建索引的整模 prefill 40.69→17.39 s，decode 8.69→4.41 ms/token。[表 2](https://arxiv.org/pdf/2611.04313v1#page=9) 同样选法改用通用文本拟合质心，MK-3 准确率从 92.7% 降至 1.0%（稠密 96.0%）。<br>**[takeaway]** 保留整份 KV，整段拟合还会提高峰值显存。选集缩小与可并发条数是两个问题，连续批处理待测。 |

##### 如何按几何界、页和语义段限制候选？

**同题辨析** · 范围查询可以按界剪枝，Quest 给页排优先级，RocketKV 先永久删除再检索。CertK 分两步做决定，跨卡合并能证明没有漏掉候选中的高分项，本地初筛却仍可能漏掉原始高分键。先报初筛召回率，再报合并回退率。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Sparse Attention as a Range Searching Problem: Towards an Inference-Efficient Index for KV Cache (Louver)](https://arxiv.org/abs/2605.06763) | NeurIPS 2026 ([official program](https://neurips.cc/virtual/2026/poster/150458); author manuscript) | **[problem]** 稀疏读漏掉少数高相关 key 会使长距推理错过证据，固定 Top-K 又不掌握失去多少有效质量。<br>**[gap]** 近似最近邻通常用平均 recall 换速度，无法防止超过阈值的 key 漏选。<br>**[approach]** 把选择写成半空间范围查询，通过分空间几何上界安全剪枝，动态设阈值。<br>**[evidence]** 附录表 7 的 Llama-3.2-3B-Instruct 第 15 层、约 4500 条 key，时延测试平台是 RTX 5090 和 Threadripper 7970X。每组 4 条连续 key、S=16，扫描 16.3%、recall 100%、查询较暴扫快 2.42×；S=2 却约 0.87×。<br>**[takeaway]** 零漏检是相对既定阈值的索引性质，不是对 dense attention 的输出保真或服务加速承诺。 [全文](https://arxiv.org/html/2605.06763) |
| 2024 | [Quest: Query-Aware Sparsity for Efficient Long-Context LLM Inference](https://proceedings.mlr.press/v235/tang24l.html) | ICML 2024 | **[problem]** 解码流会随 query 改变而读不同历史位置，逐步扫全量 KV 成为带宽瓶颈。<br>**[gap]** 固定窗口可能误删旧事实，对每个 token 真算一次相似度又消耗要省下的流量。<br>**[approach]** 用页级最小/最大 key 估计当前 query 上界，选择少量页做真实注意力。<br>**[evidence]** 公开稿 §4.3.2 图 10，RTX 4090、Llama-2-7B、batch 1、32K 历史与 2048-token 预算。相对 FlashInfer 全 KV，计整模 decode 单步且排除采样，FP16 权重快 1.74×，4-bit 权重快 2.23×。图 9 的 7.03× 只计自注意力。<br>**[takeaway]** 2.23× 不是 prefill 或整服务吞吐；查询感知读只改变哪些页读，不自动释放完整后备 KV。 [全文](https://arxiv.org/html/2406.10774) |
| 2025 | [RocketKV: Accelerating Long-Context LLM Inference via Two-Stage KV Cache Compression](https://proceedings.mlr.press/v267/behnam25a.html) | ICML 2025 | **[problem]** 长输入的显存受限和解码阶段的读带宽不足是不同瓶颈，单一压缩维度往往牺牲质量。<br>**[gap]** 永久逐出压容量但失去召回，完全可召回的选择却不能单独消除全部存储成本。<br>**[approach]** 先永久去一部分 token，再对留存集合逐 query 作更细粒度注意力选择。<br>**[evidence]** 公开稿 §4.3 图 7 在 gpt-fast、Llama-3.1-8B-Instruct、FP16、batch 1 下对 Full KV 扫长度与预算，端到端加速最高 A100 3.7×、H100 3.3×，峰值显存降幅上限 32.6%。<br>**[takeaway]** 论文的 400× 是算法压缩口径，不是峰值 HBM 比或端到端加速，跨轮另有 RocketKV-MT。 [全文](https://arxiv.org/html/2502.14051) |
| 2026 | [LouisKV: Efficient KV Cache Retrieval for Long Input-Output Sequences](https://proceedings.iclr.cc/paper_files/paper/2026/hash/6b241c515433caae3051266668d808b7-Abstract-Conference.html) | ICLR 2026 | **[problem]** 长输出的 query 重访语义片段，若把 prefill 和 decode 缓存都当固定页，会取回过多不连贯位置。<br>**[gap]** ArkVale 的页粒度和时序布局难区分 prompt 的语义簇与逐步写入的输出段。<br>**[approach]** 对输入做语义聚类、将生成按时间语义切段，按 GQA 组一致取回并保留 GPU 最近段。<br>**[evidence]** 公开稿 §5 图 6，单 A6000 48GB、PCIe 4.0 ×16，比较 ArkVale。Llama-3.1-8B-Instruct 与 Qwen3-8B 的三种输入/输出形状 32K/512、500/16K、32K/16K，端到端加速上限依次为 1.9×、2.9×、4.7×。图 7 单独拆解每层。<br>**[takeaway]** 最后一个峰值不代表所有短输出请求；全 GPU 基线在部分大 batch 下 OOM，不宜只看可运行组。 [全文](https://arxiv.org/html/2510.11292) |
| 2026 | [Treecode Attention: Multipole Far-Field Approximations for Sub-Linear Long-Context LLM Decoding on GPUs](https://arxiv.org/abs/2612.18616v1) | arXiv 2026 (preprint; Dec 14 announcement) | **[problem]** 长上下文解码逐步扫全量 KV 费带宽，只读高分页面又会丢掉分散在远处的注意力权重。<br>**[gap]** 直接丢弃未选簇等于把它们对 softmax 分母和加权和的贡献同时置零。<br>**[approach]** BIRCH-HP 按 KV 头聚类，近场逐项精算，远场按重要性用质心或低秩二阶矩近似，再合并归一化。<br>**[evidence]** [表 2](https://arxiv.org/pdf/2612.18616v1#page=11)及[作者日志](https://gitlab.inria.fr/bramas/treecode-attention/-/blob/30e765bf175d43cbfdc0380a20fe252891ff3672/results/e2e_paper_128k_yarn.log#L38-120)：RTX 5090、B=1、Qwen2.5-7B + YaRN、128k Standard，SDPA→HP 为 26.1→18.0 ms/token，均找回 3/3 针；同树 DROP→HP 的 teacher-forced KL 为 0.0012→0.0007。<br>**[takeaway]** 64 个输出仅省约 0.52 s，另有 [prefill 后建树](https://gitlab.inria.fr/bramas/treecode-attention/-/blob/30e765bf175d43cbfdc0380a20fe252891ff3672/src/eval_e2e_qwen.py#L608-680) 4.53 s；若不共享、不重叠且每步差值不变，估算约 560 token 才能摊平。 |
| 2026 | [CertK: Distributed Certified Indexing for Sharded Sparse Attention in Long-Context Language Models](https://arxiv.org/abs/2612.31652v1) | arXiv 2026 (preprint) | **[problem]** 索引键按上下文分片后，每卡逐键跑全头打分，再把本地 top-k 全发出去，算力与跨节点带宽轮流成为瓶颈。<br>**[gap]** 简单缩短候选列表遇到高分键集中在少数卡时可能漏选。<br>**[approach]** 轻量打分器先筛选，再用完整索引器打分。CertK-Short 交换短名单和未发送项的最高分，不能证明合并结果正确就回退到完整候选交换。<br>**[evidence]** [§5.5 图 7](https://arxiv.org/pdf/2612.31652v1#page=10) DeepSeek-V3.2、FP8 KV、4 节点 16×GH200、TP16/DCP8、1M 输入，相对同子块大小的 vLLM，选键、prefill 步和 TTFT 分别加速 1.82×、1.30×、1.26×。<br>**[takeaway]** 严格 top-k 只覆盖初筛幸存项。[作者开关](https://github.com/hpdic/certk_release/blob/428f9450d85b476d1dc3ada1dd42ca025bf1d894/README.md#L95-L96)允许保留全头仅换交换策略。128 卡结果只回放一层的选键，不能替代整模 TTFT。 |

##### 如何提前发现并调度下一步要读的历史？

**同题辨析** · ALISA 从调度入手，Probe-and-Fetch 与 SpeContext 提前预测。分别统计用前命中、迟到补取与预取未用字节。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2024 | [ALISA: Accelerating Large Language Model Inference via Sparsity-Aware KV Caching](https://dl.acm.org/doi/10.1109/ISCA59077.2024.00077) | ISCA 2024 | **[problem]** 显存受限时 offload 传整份 KV 很慢，也可能因全部重算打爆计算。<br>**[gap]** FlexGen 类静态逐层搬运没有按实际会用的 token 区分数据移动成本。<br>**[approach]** 把稀疏注意力与三阶段 token 级调度结合，在 GPU 缓存、CPU 取回、按需重算间权衡。<br>**[evidence]** 图 9 的 Alpaca 负载输入 128、输出 512、KV 稀疏度 80%。7B/13B 配 V100、30B 配 H100，主机带宽 20 GB/s。对 FlexGen 吞吐为 1.4–3.0×，对当时的 vLLM 大批最高 1.9×，小批反而落后。<br>**[takeaway]** 先核准显存压力及基线是否允许同样 batch，不将旧版吞吐结果当现代引擎的默认提升。 [全文](https://arxiv.org/html/2403.17312) |
| 2026 | [Probe-and-Fetch: Dynamic KV Cache Pruning for Accelerated Long-Context Inference in Web-Scale AI Search](https://doi.org/10.1145/3774904.3792794) | The Web Conference 2026 | **[problem]** 长搜索上下文依靠 CPU 保存历史 KV 时，即使 target 只用少数条目，等 router 或 attention 选完才传也会阻塞验证。<br>**[gap]** 固定最近窗口无需预测，却会漏掉 draft 接下来用到的早期证据；全量预取又搬了太多无关字节。<br>**[approach]** 训练 draft probe 预测 target 各步所需的历史位置，取多步集合的并集并异步 H2D，target 用稀疏上下文做近似 rejection sampling。<br>**[evidence]** A100-80GB、Llama-3.1-8B、128K 的 [表 2](https://scholars.cityu.edu.hk/ws/portalfiles/portal/495507072/491107809.pdf#page=8)：原方案 52.0 tok/s、关异步 34.0，两者接受长度 5.45、LongBench-v2 分数 25.4；换为最近窗口则为 36.1、3.50、22.1。<br>**[takeaway]** 关异步隔离搬运是否重叠；换窗口同时改变质量与接受长度，不能解释为原全上下文 target 的等分布加速。 |
| 2026 | [SpeContext: Enabling Efficient Long-context Reasoning with Speculative Context Sparsity in LLMs](https://doi.org/10.1145/3779212.3790224) | ASPLOS 2026 | **[problem]** 长推理不断追加历史，等目标层算出 query 再选取并读回 KV，容易让 GPU 空等。<br>**[gap]** 只在输入时筛选，无法限制后续生成的 KV 工作集。<br>**[approach]** 轻量检索头在主模型执行前选出历史位置，异步补取相邻步的集合差，并随序列增长逐层卸载。<br>**[evidence]** 作者稿 §7.3.1 表 3，R1-Distill-Llama-8B、2K 入/32K 出、稀疏预算 2048：Eager 4 路 27.74、FlashInfer 8 路 314.25、SpeContext 32 路 690.59 tok/s（§7.1 写 A100，表 2 写 A800）。<br>**[takeaway]** 24.89× 和 2.20× 都含并发变化；图 10(a) 单请求长输入反而略慢于 FlashInfer，需在同并发下计检索代价。 [全文](https://arxiv.org/pdf/2512.00722v1) |

##### 哪些头可以共用检索下标？

**同题辨析** · SourceKV 让多个头使用同一组地址，取出的仍是各自的 KV。先固定单头预算比较最差头误差，再量源头扫描、实际读回与重叠。只共享地址不会自动减少每个目标头要读的字节。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [SourceKV: Efficient KV Retrieval for Long-Context LLM Inference via Head-Level Index Sharing](https://arxiv.org/abs/2612.41824v1) | arXiv 2026 (preprint) | **[problem]** 长上下文 decode 若每个 KV 头都扫描完整历史并从主机召回，选点与散读会抵消稀疏计算的节省。<br>**[gap]** FreeKV 投机重叠选点和传输，仍需为各层提供检索信息，预测还会争用 GPU。<br>**[approach]** SourceKV 离线按注意力输出误差挑源头并分配目标头。每步只让源头扫描常驻的完整 K，目标头用共享下标取回自己的 KV。<br>**[evidence]** [表 7–9](https://arxiv.org/pdf/2612.41824v1#page=7) 单 A800 80 GB、PCIe 4.0、Llama-3.1-8B-Instruct，128K 入、512 出、预算 2,048，FreeKV→SourceKV 的 decode 为 45.26→37.26 ms/token，其中选点 9.12→9.24、召回 11.55→8.73 ms/token。<br>**[takeaway]** 选点本身未加速。相同头数改为随机选源，RULER 低 28.25 点。对 FullKV 的 1.90× 总吞吐另把 batch 从 1 提至 21。 |

##### 相邻查询何时能复用上一步的注意力结果？

**同题辨析** · MAC-Attention 复用先前查询的输出并补算尾段。表 5 的 H100、匹配窗 1,024、KV 预算 1% 下，匹配和负载均衡共约 38 μs，已占 32K 注意力路径过半。保留完整 KV，缩短上下文并降低匹配率，测何时全扫更快及近似匹配的误差。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [MAC-Attention: a Match--Amend--Complete scheme for fast and accurate attention computation](https://proceedings.mlsys.org/paper_files/paper/2026/hash/7398289396de403d7d0505ed791e704a-Abstract-Conference.html) | MLSys 2026 | **[problem]** 相邻 decode step 的 query 有时相近，重扫所有历史 KV 会重复做部分 attention 工作。<br>**[gap]** 固定查历史、只凭 query 相似度复用，又无法处理新尾部或不匹配的 head。<br>**[approach]** 逐 head 用旋转前的 query 在局部窗做 L2 匹配；命中时修补边界并精确计算新尾部，再归并已有 attention 统计量，未命中仍扫全历史。<br>**[evidence]** [作者全文 Table 5](https://arxiv.org/html/2604.00235)：H100 SXM5、SGLang 0.4.9、FlashInfer 0.2.7，固定窗口 1,024、表列 KV 1% 时，相对 FlashInfer，32K 的 attention 路径 71.6→63.9µs，120K 为 234.2→63.6µs，两种长度下的 MAC 时延都含 Match 与负载平衡，FlashInfer 计全注意力。<br>**[takeaway]** 复用的是同一请求先前 query 的 attention 结果，不是另一请求的前缀块；匹配不等于 query 相同，完整 KV 始终保留，长上下文读流量才可能减少。 |

#### S2 Supply a live sparse read without stalling

关注可调度布局、Host/SSD 读取和 native sparse 已选择的集合；无损仅相对于同一原生选集。

##### 稀疏检索与分层存储如何共享接口？

**同题辨析** · 统一接口方便替换算法，AlayaDB 还把计算推向存储侧。固定选择结果重放，再决定收益来自更少召回还是更短的数据路径。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Unifying Sparse Attention with Hierarchical Memory for Scalable Long-Context LLM Serving (SPIN)](https://arxiv.org/abs/2604.26837) | arXiv 2026 (preprint) | **[problem]** 稀疏注意力可少读 payload，但不同索引的元数据、CPU I/O 及每步重复取回会吃掉理论收益。<br>**[gap]** 把现有稀疏算法直接接 paged KV，没有共享元数据分层和跨步热点保留。<br>**[approach]** 把三种选择算法接入统一层级索引，GPU buffer 保留近期被查的页并用 bucketed LRU 更新。<br>**[evidence]** §6 图 13 分别对 ShadowKV、RetroInfer、SeerAttention-R 的原实现，batch 1 时单步时延降 21%/22%/47%，各自峰值批下为 35%/8.4%/58%。图 12 另在 A100/B200 扫 32K–120K 的离线吞吐。<br>**[takeaway]** 层级缓存拿到的是更高可承载并发，不是每个 batch 更快：图 12(d–f) 的 B200 小 batch 下 SPIN 的 decode 吞吐反而低于 vLLM；到大 batch，CPU–GPU 层级容纳更多活动请求才重新领先。 [全文](https://arxiv.org/html/2604.26837) |
| 2025 | [AlayaDB: The Data Foundation for Efficient and Effective Long-context LLM Inference](https://doi.org/10.1145/3722212.3724428) | SIGMOD 2025 Companion | **[problem]** 跨实例复访长文档时，传统 KV 分离路径仍常需要先把 CPU 中的长文档完整搬到 GPU。<br>**[gap]** 只把存储远移、不同时下沉注意力检索，首 token 等待仍随被恢复上下文加长。<br>**[approach]** 提出动态内积范围检索与存储侧 attention，按 query 直接消费已下沉的 KV。<br>**[evidence]** 作者稿 §9.1.2 图 10，单 L20 48GB、BF16 Llama-3-8B-Instruct-262K，长上下文已放 CPU。以解出第一个 token 计，直接在卸载缓存上算比 LMCache 解压并恢复完整上下文快 19–42×，不含提前准备。<br>**[takeaway]** 这一大比值针对保留热状态后的启动路径，不是 decode、网络通用或端到端任务收益。 [全文](https://arxiv.org/html/2504.10326) |
| 2026 | [OPKV: A High-Throughput Plugin-Driven Framework for Recallable Sparsity in Paged KV Cache Systems](https://openreview.net/forum?id=EB5bgzv4qA) | MLSys 2026 | **[problem]** Recallable sparsity 需要频繁把跨页细粒度对象拉回，通用 paged 分配器不能直接擅长此种搬运。<br>**[gap]** 把每个 token/对象当单次传输，忽略数据聚合后可节省句柄与 PCIe 事务。<br>**[approach]** 插件以统一模型、稀疏、缓存接口连接不同方法，在计算迭代内部聚合召回与复用热页。<br>**[evidence]** MLSys 图 14 的单 L40 48GB、ShareGPT、LLaMA-8B、batch 8。5 层全留、27 层留 2%，总预算约 17%，OPKV 用 S3FIFO 时 decode 吞吐相对 OmniKV 高 33.55%。图 15 另测禁用聚合等消融。<br>**[takeaway]** 这是特定插件、逐出策略与预算的组合，并非任意后端都获得相同收益。 [全文](https://proceedings.mlsys.org/paper_files/paper/2026/file/71381211d0abef73ed1887b83c4547b1-Paper-Conference.pdf) |
| 2026 | [UlaCache: Unified Logical Addressing for Sparse LLM Serving](https://arxiv.org/abs/2610.29820v2) | arXiv 2026 (preprint; Oct 22 announcement) | **[problem]** 原生 sparse 服务中每请求私有 HBM buffer 及复制 index 会让可用总 KV 受限。<br>**[gap]** HiSparse 的私有 buffer 与 TP 模式索引复制限制高并发，仍要区分 DPA/TP 下可消除的那部分成本。<br>**[approach]** 用统一 CPU/GPU KV 地址、分布式 indexer 和 bucketed LRU 管全局设备槽。<br>**[evidence]** v2 §7.2 图 8，Multi-LexSum 64K–128K、FP8 KV、两步 MTP，对 HiSparse 的峰值 decode 吞吐，8×H200 GLM-5.3 TP 1.59×、DPA 1.10×；8×B300 HY4 Preview 对应 1.93× 和 1.27×。<br>**[takeaway]** 同预算但最大准入数不同，不把这些峰值当同 batch 改善；需匹配 attention 并行和 spec 模式。 [全文](https://arxiv.org/html/2610.29820v2) |
| 2026 | [Jumpin' Jack Flash: Enabling Long-context Decoding at Scale with ASU](https://arxiv.org/abs/2612.14543v1) | arXiv 2026 (preprint) | **[problem]** 稀疏 decode 把选中的历史变成密集的随机小读，峰值 IOPS 升高仍会因 flash program 和同 die 争用拉长整步。<br>**[gap]** 按顺序带宽或无写负载的读测量选盘，会漏掉注意力等最慢一批数据的时间。<br>**[approach]** ASU 在设备内复制热点可读副本并避开拥塞位置，运行时保留 HBM indexer、合批提交 KV 小读，用双微批重叠跨层计算与读回。<br>**[evidence]** [§7.1](https://arxiv.org/pdf/2612.14543v1#page=8) 的 8×Ascend 950DT、vLLM-Ascend 0.18、64 TB 样机上，[Table 3](https://arxiv.org/pdf/2612.14543v1#page=12) GLM-5.2/256K/B64 对商用 SSD，单换硬件达 1.3×，加副本达 2.0×，再加合批和流水达 2.4×；[Table 2](https://arxiv.org/pdf/2612.14543v1#page=9) 复制令顺序写从 40.3 降至 19.8 GB/s。<br>**[takeaway]** 先查尾延迟和可覆盖窗口，再查容量；这是定制样机和新运行时，不是普通 NVMe、910B2 或单个可安装后端的效果。 |
| 2026 | [SparseHBF: Efficient KV Management for Native Sparse Attention on High-Bandwidth Flash](https://arxiv.org/abs/2612.15728v1) | arXiv 2026 (preprint) | **[problem]** 把整份 KV 写入 HBF 会用慢 program 挡住急读；多 plane 的名义带宽也无法抵消单 plane 的不均衡。<br>**[gap]** 增大 flash 容量却不改变写入与映射，仍会让完整 indexer 扫描和后续主 KV 小读互相阻塞。<br>**[approach]** 按 prefill 的选择频率决定 HBF 写哪些热条目、SSD 保留完整 KV，给请求的 indexer key 跨 plane 条带并用闲槽预取后续层。<br>**[evidence]** [§V Table III](https://arxiv.org/pdf/2612.15728v1#page=6) 的 32 张 H100 级设备轨迹模拟、LongBench-512K/128 QPS，DeepSeek-V4-Flash 对 Raw HBF 为 1→2.21×（选择性写）→4.56×（加条带）→4.61×（加预取）；M3 在预取前已达 20.99×。<br>**[takeaway]** 条带主要解决 indexer，SSD 冷读仍在；AgentX 等仅有到达和长度的轨迹复用 LongBench selector 特征，不是样机实测，也不能预设同样的命中率。 |

##### 主 KV 还在时为什么仍要重算前缀？

**同题辨析** · UlaCache 映射已选地址，FolioKV 还保护下轮选址用的索引。表 6 固定解码端，四个 512K 会话只换读取计划，后续轮预填仍零命中。只换回收顺序则恢复完整前缀命中，冷启动稍慢。主机空间缩小时，回访几次才值得同时保留索引和 KV？

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [FolioKV: State-Complete Prefix Reuse for Disaggregated Sparse-Attention Serving](https://arxiv.org/abs/2612.34721v1) | arXiv 2026 (preprint) | **[problem]** 稀疏模型的会话回流时，主 KV 即使仍在主机，索引器的历史键缺一段也会迫使前缀重算。<br>**[gap]** HiSparse 能按选集读取主 KV，但上一轮的 top-k 不能代替下一条查询需要的索引键。<br>**[approach]** FolioKV 取各状态组连续有效前缀的交集。预填逐步解锁页时，先回收有有效主机副本且已无引用和在途读的主 KV，保护无后备的索引页。<br>**[evidence]** [§3.2、表 6](https://arxiv.org/pdf/2612.34721v1#page=10) GLM-5.3 W4A8、FP8 KV，P/D 各 8×H20，四个 512K 会话各四轮。固定解码端，仅改回收顺序，含初始化的总时长从调优 vLLM/HiSparse 的 1,981 s 降至 669 s，仅换读取计划为 1,510 s。<br>**[takeaway]** 该消融只跑一个顺序，488 s 的组合还换了解码器。主机装不下完整历史时，仅保护索引也恢复不了前缀。 |

##### 如何把零碎召回变成连续传输并隐藏等待？

**同题辨析** · ECHO 复用索引内部和跨查询的机会，FreeKV 投机取页，IceCache 先连续聚集。小页多时要比较 CPU 整理成本和 PCIe 节省。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [ECHO: Efficient KV Cache Offloading with Lossless Prefetching for Serving Native Sparse Attention LLMs](https://www.usenix.org/conference/osdi26/presentation/liu-guangda) | OSDI 2026 | **[problem]** 原生稀疏注意力可以少算少读，但索引确定出下一步目标后才去 host 抓页会暴露 PCIe。<br>**[gap]** 按用户请求滞后一拍取回或用近似预测替代模型本身选择会损害前者的时延、后者的保真。<br>**[approach]** 在精确索引内部与跨 query 做预取和融合，将传输接入 indexer 流水，最终用原生选出的集合。<br>**[evidence]** OSDI §6.2 图 12a 在 8×H20 上跑 4-bit DeepSeek-V3.2-Exp，预先建好 KV，InfiniteBench 318 条、输入 80–100K、输出 256。请求同时到达时，生成吞吐为 SGLang 0.5.4 的 2.15×，低到达率时两者接近。<br>**[takeaway]** 所谓 lossless 是预取不改变原生稀疏目标，不是把原生 sparse 变成全密集精确 attention。 [全文](https://www.usenix.org/system/files/osdi26-liu-guangda.pdf) |
| 2026 | [FreeKV: Boosting KV Cache Retrieval for Efficient LLM Inference](https://iclr.cc/virtual/2026/poster/10006722) | ICLR 2026 | **[problem]** 逐步 query-aware 找回历史 KV 若每次同步筛页并搬回，会降低长生成收益。<br>**[gap]** 逐出不可恢复，而琐碎的 host 到 device 取回即使近似质量好也吃带宽。<br>**[approach]** 用页摘要和 group-consistent 评分做投机取回，对遗漏细粒度补正，结合混合布局、流式召回。<br>**[evidence]** v5 §5.3 图 7 用 A100 40GB、PCIe Gen4、Qwen2.5-7B 与 Llama-3.1-8B，输入/输出 32K/512 与 600/16K 两种形状下，端到端相对 ArkVale 快至 13.7×。<br>**[takeaway]** 另有 Ascend 910B 端口对照，不应把 GPU 上限投射到 910B2 或固定工程基线。 [全文](https://arxiv.org/html/2505.13109v5) |
| 2026 | [IceCache: Memory-Efficient KV-cache Management for Long-Sequence LLMs](https://proceedings.iclr.cc/paper_files/paper/2026/hash/94de1ef32f1b564b885720ab89fd95af-Abstract-Conference.html) | ICLR 2026 | **[problem]** 从 CPU 找回注意力页时频繁小传输与隐含访问位置会拖慢读取，高压缩又会掉任务质量。<br>**[gap]** 逐页随机拷贝和只按粗粒度热点取回无法兼顾带宽与选择精度。<br>**[approach]** 估计重要页后将新页在 CPU 连续聚集、大块走 PCIe，再在 GPU 按映射散回。<br>**[evidence]** §5 表 1 的 A100 40GB PCIe、Llama-3.1-8B、LongBench，64 预算得 47.8，PQCache 256 预算得 47.3。<br>**[takeaway]** 该数字是质量–预算对照，不是固定预算 kernel 加速；bulk buffer 消耗与 CPU 线程也应计入。 [全文](https://arxiv.org/html/2604.10539) |

#### S3 Reduce prefill work without changing decode inference claims

每个 chunk 只读一部分历史，下一块仍可重选。与永久驱逐相比，节省的是本次 attention 的工作量，不是持久 KV 容量。

##### 只做稀疏预填充能省多少工作？

**同题辨析** · 同一块中，只有少数 query 需要某段历史时，按 query 平均会压低它的分数。QuoKA 表 10 在 Llama-3.2-3B-Instruct 的 32K RULER 上将均值换成最大值，得分从 45.53 到 52.48。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [QuoKA: Query-Oriented KV Selection for Efficient LLM Prefill](https://iclr.cc/virtual/2026/poster/10008892) | ICLR 2026 | **[problem]** 长输入分块预填充时，每块都要读不断增长的前缀。<br>**[gap]** 逐 query 单独选历史开销大，整块共用平均分又会漏掉少数 query 需要的键。<br>**[approach]** 算法 1 在超预算时优先抽取偏离均值的 query，在 GQA 组内平均归一化后的 query，再按各键的跨 query 最高余弦分数选 top-k。<br>**[evidence]** §4.6 图 5，A100、BF16 Qwen3-4B、128-token chunk、每点 100 次：相对稠密 FlashAttention 基线，30K 的 attention 约快 5×，50K 的整模型 TTFT 约快 3×。<br>**[takeaway]** 两个倍率的长度和测量范围不同；Xeon 与 RTX 2080 只测算子，A100 decode 另见附录图 6，均非在线 goodput。 [全文](https://arxiv.org/html/2602.08722) |
