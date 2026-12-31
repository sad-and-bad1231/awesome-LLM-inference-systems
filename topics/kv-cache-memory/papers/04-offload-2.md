# KV 与上下文 · Offloading & Tiered Storage · 2/2

[← 专题入口](../../kv-cache-memory.md) · [工业实现](../industry.md) · [组织与固定平台](../platform.md) · [研究问题与论文](README.md) · [问题速查](README.md#问题速查) · [上一册](04-offload-1.md) · [下一册](05-sharing.md)

#### O3 Retain idle state without stalls or wear

Agent 回流不及时或不回来时，预取移走了谁的带宽，保留消耗多少 DRAM byte-seconds 或 SSD 持久化预算？

##### 等待工具期间何时逐出或预取？

**同题辨析** · TripleKV 估计何时返回，MORI 更看重相对顺序，BraidKV 问返回后能隐藏多少回读。分开测回返时间误差、调度顺序和每层暴露的等待。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [TripleKV: Predict, Prefetch, Protect -- KV Cache Management for AI Agents](https://arxiv.org/abs/2611.25112) | arXiv 2026 (preprint) | **[problem]** 工具运行造成空档，长 agent 历史若等下一轮才从 SSD 读取会放大排队尾部。<br>**[gap]** 一直 pin 会牺牲别的会话，完全被动的分层策略不会利用工具时长。<br>**[approach]** 估计工具返回时间，在等待期间预取，并保护容易被逐出的活跃 KV。<br>**[evidence]** §6.2 图 15，H100 NVL 94GB、Qwen3-30B-A3B、64 GiB 主存缓存、1 TiB SSD，四组任务各以 12/16/20 个并发 Agent 线程运行。对 TokenCake，p95 TTFT 最多降 77%；TB4 多数短请求用不上 SSD，中位值未胜。<br>**[takeaway]** 收益来自尾部少等磁盘，不保证短请求 median 更快；真实工具预测误差仍重要。 [全文](https://arxiv.org/pdf/2611.25112) |
| 2026 | [Idleness is Relative: Exploiting Tool-Call Idle Windows for Offloading in Agentic Systems with MORI](https://arxiv.org/abs/2606.00866v2) | arXiv 2026 (preprint) | **[problem]** 多 agent 同时等工具时，何时 offload 与保留哪些 CPU 副本比单次等待时长更关键。<br>**[gap]** 固定 TTL 或按工具平均值会漏掉重尾和无工具标签环境，主存 LRU 还帮不了重算代价高的请求。<br>**[approach]** MORI 以已等待时间等信号相对排序，并按供给和重算代价在 HBM 和 CPU 层切分保留对象。<br>**[evidence]** §6 在单 H200 上以 SGLang 0.5.10 + HiCache 同栈比较。20 个 Qwen2.5-7B-1M 程序时各系统至少 89% 的 prompt token 命中，MORI 的输出吞吐在 TraceLab 最多领先最佳基线 1%，在 AgentX 领先 8%。换成池更小的 gpt-oss-120b，三组增益为 8–21%。<br>**[takeaway]** 这是程序身份和复用压力驱动的放置设计，不假定工具调度本身更快。 [全文](https://arxiv.org/pdf/2606.00866v2) |
| 2026 | [BraidKV: Bandwidth-Demand-Aware KV Cache Placement for Agentic LLM Serving](https://arxiv.org/abs/2612.16196v1) | arXiv 2026 (preprint; Dec 11 announcement) | **[problem]** 工具返回后，同样的长前缀配上越短的新输入，越没有时间用逐层 prefill 隐藏回读。<br>**[gap]** 即使 Belady 已知下次访问顺序，也不区分哪些请求必须从快层读取。<br>**[approach]** BraidKV 从工具类型估计下一轮后缀长度的保守下界，按可隐藏时间切分 HBM、DRAM、SSD，优先下沉新增等待最少的块。<br>**[evidence]** [图 13–14](https://arxiv.org/pdf/2612.16196v1#page=10) H20、Qwen3-30B-A3B、1P1D、TP2/EP2、SWE 300 请求/分，未被遮蔽的回读占 prefill 时间从 vLLM 的 26.9%、Belady 的 14.1% 降至 3.4%。<br>**[takeaway]** 把工具返回顺序固定、只换后缀长度，比较逐层空等；这个占比不是 TTFT 的降幅。 |

##### 如何给闪存写入和寿命定价？

**同题辨析** · HotPrefix 先筛出值得送到主机的热点，Gandalf 还把写入闪存的代价计入准入。固定容量与允许的漏失率，分别量主机下发的字节和介质实际写入的字节。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [Gandalf: Flash Shall Not Die! Increasing Flash Storage Lifetime for KV Cache Offloading in LLM Serving](https://arxiv.org/abs/2610.30791) | arXiv 2026 (preprint) | **[problem]** 将所有可复用前缀不断写进 SSD 会让写寿命先于容量成为瓶颈。<br>**[gap]** 纯命中率策略不区分对象写入成本和设备剩余寿命。<br>**[approach]** 同一前缀的 full-attention KV 与线性层 checkpoint 都要齐才可复用，但尺寸和复用规律不同；Gandalf 先按状态类型区分放置，再比较预计复用收益、被替换条目的损失与每写一字节摊销的 SSD 耐久成本。<br>**[evidence]** [§5、图 7](https://arxiv.org/pdf/2610.30791v1#page=8) 用 Kimi-K3、100 GB DRAM、1 TB SSD 模拟，LRU、Marconi、HotPrefix 等均配两层。写入费系数为 0 时，相对各轨迹漏失率最低的基线，TraceA、ClaudeCode、AIPerf 推算寿命分别为 2.0×、3.3×、6.5×。<br>**[takeaway]** 寿命按五年、1 DWPD、写放大为 1 估计。提高写入费会牺牲命中，应在同一漏失率上限下比 SSD 写入字节，另测设备写放大。 |

##### 如何分开管理完整历史与循环检查点？

**同题辨析** · HiState 按预期重算成本调存点，Revisiting Execution 固定执行块改变存点步长，PREMIX 比较多个合法恢复点的回读与重算。固定 HBM 和主机池容量，分别改变执行块、存点步长和恢复策略。再像 DASC 一样只缩单个检查点，检验多留恢复点能否抵消状态近似带来的质量损失。若等待中的页已经逐出，另看 [Obligo](../../runtime-scheduling/papers/06-agent-2.md#如何限制活跃会话避免缓存拥塞扩散) 是否仍为它保留恢复预算。

| Year | Paper | Venue | Distinct mechanism |
|---|---|---|---|
| 2026 | [HiState: Hierarchical Prefix Cache Management for Hybrid LLM Serving in Agentic Workloads](https://arxiv.org/abs/2610.41508) | arXiv 2026 (preprint; Oct 30 submission, Nov 2 listing) | **[problem]** 混合模型的重用需同时保存随长度增长的 attention KV 与位置固定的递归状态。<br>**[gap]** 每个前缀都按同一间隔和同一层级保存会挤压容量，只有末端状态又不能命中中间位置。<br>**[approach]** 对两类状态实施不对称分层，按可重用历史的期望重算成本动态调 checkpoint 密度。<br>**[evidence]** [§4.1–4.3、图 8、11](https://arxiv.org/pdf/2610.41508) 单 H100 80 GB、Qwen3.5-9B 回放 Weka 和 TraceLab，p99 TTFT 对仅用 GPU 的 vLLM-Marconi 最高加速 5.73×。改与同预算的 vLLM-Disk* 比，24 个并发合成会话中，发生上下文修改的请求平均 TTFT 降 18–21%。<br>**[takeaway]** 前者包含增加主机和磁盘容量的收益，后者才控制了容量。Weka 上 p50 对 vLLM-Disk* 略退，宜另报中间位置回退频率。 |
| 2026 | [Premix: Towards Optimal Caching for Hybrid LLM Serving](https://arxiv.org/abs/2612.17776v1) | arXiv 2026 (preprint; Dec 14 announcement) | **[problem]** 混合模型被会话分叉或回退打断时，KV 最长命中点和循环状态检查点未必对得上。<br>**[gap]** 独立逐出会留下孤立块；即使两者都在，回读远端检查点也可能比从较早位置重算更慢。<br>**[approach]** PREMIX 把每个恢复点依赖的 KV、检查点或窗口连成 RadixGraph，最小化回读加重算时间，按丢失恢复点增加的代价给对象定价。<br>**[evidence]** [图 16](https://arxiv.org/pdf/2612.17776v1#page=11)、[§7](https://arxiv.org/pdf/2612.17776v1#page=12) Qwen3.8-27B、2×B200、三组 Agent 轨迹用合成 token 保留前缀关系并回放，在 P 端 p99 TTFT≤10 s 下，相对同预算、带 CPU 卸载的 vLLM 0.34，以已完成请求的输入 token/s 计，状态下沉、稀疏存点和成组逐出合用达 1.12–1.22×，全系统达 1.32–2.04×。<br>**[takeaway]** 先用三条规则评估改造缓存管理器的必要性；[图 11](https://arxiv.org/pdf/2612.17776v1#page=10) 的离线最优差距来自模拟的回读和重算成本，不是实测吞吐上限。 |
| 2026 | [Revisiting Execution and Persistence Granularity for Hybrid LLM Prefill](https://arxiv.org/abs/2612.44169v1) | arXiv 2026 (preprint) | **[problem]** 流水预填用小块填满流水线时，混合模型每块都存循环状态，会过早挤掉后续要用的检查点。<br>**[gap]** SGLang 动态分块调整执行开销，若存点步长跟着块长走，减小执行块反会增加回流重算。<br>**[approach]** 逐步按队列和流水代价选执行块，另用较长窗口按状态池占用、逐出和复用调存点步长。<br>**[evidence]** [表 2、§3](https://arxiv.org/pdf/2612.44169v1#page=3) GLM-5.3-Flash、8×PCIe Pro6000D，主机 DRAM 卸载、4.94M token 轨迹、1 req/s。固定执行块 1,024，存点步长从 1,024 改为 4,096，重算从 4.42M 降至 1.13M token，p50 TTFT 从 40.24 降至 0.54 s。<br>**[takeaway]** 读回反从 0.52M 增至 3.81M token。该对照隔离的是容量压力下的存点密度，未测与 decode 混跑时的 TPOT。 |
| 2026 | [DASC: Decay-Aware State Compression for Hybrid Linear-Attention Serving](https://arxiv.org/abs/2608.30386v3) | [ICLR 2027 · Accept](https://openreview.net/forum?id=5KBYAraeHy&noteId=U5JjZr7Dln) | **[problem]** 混合模型的长前缀要同时保存 token KV 和循环状态，后者可能先耗尽检查点槽位。<br>**[gap]** Marconi 决定哪些前缀留下，保留的单个检查点仍存整份循环状态。缩小 token KV 也不改变这一项。<br>**[approach]** 从权重估算衰减时间，KDA 按通道、GDN 按头打包长记忆单元。命中时缺项补零或重放短后缀恢复，卷积状态与全注意力 KV 保持完整。<br>**[evidence]** [图 4、§5.4](https://arxiv.org/pdf/2608.30386v3#page=9) SGLang、Kimi-Linear、8×Hopper TP8，在[等状态显存](https://arxiv.org/pdf/2608.30386v3#page=23)下回放 WildChat-1M 的 256 段四轮对话。对完整检查点，W16、不刷新且不做 TP 重排时，五个种子全请求平均 TTFT 降 42.0%，E2E 降 10.2%。<br>**[takeaway]** MMLU-Pro 相差 0.56 分来自另一次质量测试。窗口变大可能丢失长程依赖，启用后缀重放又要抵扣恢复时间；未验证纯线性模型。 |
